"""Eine neue API-Route braucht eine ausdrückliche Zugriffsregel."""

import re
from datetime import date

from fastapi import HTTPException, Request
from fastapi.routing import APIRoute

from app import security
from app.main import app
from app.models import Einheit, Immobilie
from app.models_auth import BenutzerEigentuemer, BenutzerRolle, Rolle
from app.models_extensions import Eigentuemer, EigentumsAnteil
from app.services import benutzer
from app.zugriff import OHNE_SITZUNG, Zugriffsregel


def _api_routen(routen):
    for route in routen:
        enthalten = getattr(route, "original_router", None)
        if enthalten is not None:
            yield from _api_routen(enthalten.routes)
        else:
            assert isinstance(route, APIRoute), getattr(route, "path", route)
            yield route


def test_jede_api_route_deklariert_genau_eine_zugriffsregel():
    ohne_sitzung = set()
    maschine = set()
    admin = set()
    for route in _api_routen(app.routes):
        regeln = [d.dependency for d in route.dependencies if isinstance(d.dependency, Zugriffsregel)]
        assert len(regeln) == 1, route.path
        regel = regeln[0].zugang
        assert regel in {"admin", "index", "eigenes_konto", "oeffentlich", "ruecksetzung",
                         "totp_vorstufe", "bestand_lesen", "eigentuemer_lesen", "eigentuemer_vorschlag"}, route.path
        if regel in {"bestand_lesen", "eigentuemer_lesen"}:
            # Lesende Eigentümerregeln nur für Abrufe; die Suche nimmt ihre Kriterien als POST-Körper entgegen.
            assert route.methods <= {"GET", "HEAD"} or (route.methods, route.path) == ({"POST"}, "/suche"), route.path
        if regel == "eigentuemer_vorschlag":
            assert route.methods == {"POST"}, route.path
        if regel in {"oeffentlich", "ruecksetzung", "totp_vorstufe"}:
            ohne_sitzung.update((methode, route.path) for methode in route.methods)
        if regel == "index":
            maschine.update((methode, route.path) for methode in route.methods)
        if regel == "admin":
            admin.update((methode, route.path) for methode in route.methods)
    assert ohne_sitzung == OHNE_SITZUNG
    assert maschine == {("POST", "/index/vpi"), ("PUT", "/index/vpi/{monat}")}
    assert ("GET", "/miete/vertraege/ueberschneidungen") in admin
    assert {(methode, pfad) for methode, pfad in admin
            if pfad.startswith(("/ausgabengruppen", "/vorlagengruppen"))} == {
        ("GET", "/ausgabengruppen"), ("POST", "/ausgabengruppen"),
        ("POST", "/ausgabengruppen/vorschlag"),
        ("GET", "/ausgabengruppen/{gruppe_id}"), ("PUT", "/ausgabengruppen/{gruppe_id}"),
        ("DELETE", "/ausgabengruppen/{gruppe_id}"),
        ("GET", "/vorlagengruppen"), ("POST", "/vorlagengruppen"),
        ("GET", "/vorlagengruppen/{gruppe_id}"), ("PUT", "/vorlagengruppen/{gruppe_id}"),
        ("DELETE", "/vorlagengruppen/{gruppe_id}"), ("POST", "/vorlagengruppen/{gruppe_id}/erfassen"),
    }
    # Vertragsparteien: alle neuen Routen nur admin
    assert {(methode, pfad) for methode, pfad in admin
            if pfad.startswith("/miete/vertraege/") and "/parteien" in pfad} == {
        ("POST", "/miete/vertraege/{vertrag_id}/parteien"),
        ("POST", "/miete/vertraege/{vertrag_id}/parteien/{partei_id}/austritt"),
        ("PATCH", "/miete/vertraege/{vertrag_id}/parteien/{partei_id}"),
    }
    # Kautionsanteile: alle neuen Routen nur admin
    assert {(methode, pfad) for methode, pfad in admin
            if "/kautionsanteile" in pfad or pfad.endswith("/kaution/verrechnung")} == {
        ("GET", "/miete/vertraege/{vertrag_id}/kautionsanteile"),
        ("POST", "/miete/vertraege/{vertrag_id}/kautionsanteile"),
        ("PATCH", "/miete/kautionsanteile/{anteil_id}"),
        ("DELETE", "/miete/kautionsanteile/{anteil_id}"),
        ("POST", "/miete/kautionsanteile/{anteil_id}/bewegungen"),
        ("GET", "/miete/vertraege/{vertrag_id}/kaution/verrechnung"),
    }


def test_fehlende_regel_wird_zur_laufzeit_abgewiesen(client):
    @app.get("/test-ohne-zugriffsregel", include_in_schema=False)
    def unbeabsichtigte_route():
        raise AssertionError("Route ohne Regel darf nicht ausgeführt werden")

    route = app.routes[-1]
    try:
        assert client.get("/test-ohne-zugriffsregel").status_code == 403
    finally:
        app.routes.remove(route)


def test_alle_routen_am_http_eingang_mit_admin_und_zwei_eigentuemer_sitzungen(client, db_session, monkeypatch):
    admin = (client.cookies[security.COOKIE_NAME], client.headers.pop("X-Vermetris-CSRF"))
    db_session.add(Rolle(schluessel="eigentuemer"))
    db_session.flush()
    heute = date.today()
    passwort = "TEST-Passwort-lang-genug-Routenabnahme"
    sitzungen = {"admin": admin}
    for kennzeichen in ("A", "B"):
        name = f"TEST-Routenabnahme-{kennzeichen}"
        objekt = Immobilie(name=name, adresse=name)
        person = Eigentuemer(name=name)
        db_session.add_all([objekt, person])
        db_session.flush()
        einheit = Einheit(immobilie_id=objekt.id, typ="Wohnung")
        db_session.add(einheit)
        konto = benutzer.anlegen(db_session, name, name, rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
        db_session.flush()
        db_session.add_all([
            EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=1, gueltig_ab=heute),
            BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=heute),
        ])
        db_session.commit()
        client.cookies.clear()
        login = client.post("/auth/login", json={"benutzername": name, "passwort": passwort})
        assert login.status_code == 200
        sitzungen[kennzeichen] = (client.cookies[security.COOKIE_NAME], login.json()["csrf_token"])

    regeln = Zugriffsregel.__call__

    async def nach_zugriffspruefung_stoppen(self, request: Request):
        await regeln(self, request)
        # Der HTTP-Test prüft Middleware, Routing und die echte Regel. Fachaktionen laufen in den Fachtests.
        raise HTTPException(418, request.scope["route"].path)

    monkeypatch.setattr(Zugriffsregel, "__call__", nach_zugriffspruefung_stoppen)
    for akteur, sitzung in {"anonym": None, **sitzungen}.items():
        client.cookies.clear()
        headers = {}
        if sitzung is not None:
            cookie, csrf = sitzung
            client.cookies.set(security.COOKIE_NAME, cookie)
            headers["X-Vermetris-CSRF"] = csrf
        for route in _api_routen(app.routes):
            regel = next(d.dependency.zugang for d in route.dependencies if isinstance(d.dependency, Zugriffsregel))
            pfad = re.sub(r"\{[^}]+\}", "1", route.path)
            for methode in sorted(route.methods):
                antwort = client.request(methode, pfad, headers=headers, follow_redirects=False)
                fall = (akteur, methode, route.path)
                if akteur == "anonym" and (methode, route.path) not in OHNE_SITZUNG:
                    assert antwort.status_code == 401, fall
                elif akteur in {"A", "B"} and regel in {"admin", "index"}:
                    assert antwort.status_code == 403, fall
                    if methode != "HEAD":
                        assert antwort.json() == {"detail": "Für diese Aktion fehlt die Berechtigung."}, fall
                else:
                    assert antwort.status_code == 418, fall
                    if methode != "HEAD":
                        assert antwort.json() == {"detail": route.path}, fall
                assert antwort.headers["Cache-Control"] == "no-store", fall


def test_anmeldestatus_ist_eigenes_konto(client):
    assert client.get("/auth/status").json()["benutzername"] == "TEST-Admin"
    client.cookies.clear()
    status = client.get("/auth/status")
    assert status.status_code == 401
    assert status.json() == {"detail": "Anmeldung erforderlich."}
    gesund = client.get("/health")
    assert gesund.status_code == 200
    assert gesund.json() == {"status": "ok"}


def test_eigentuemer_sitzung_kommt_nicht_in_admin_bereiche(auth_unangemeldet, db_session):
    passwort = "TEST-Passwort-lang-genug-Eigentuemer"
    konto = benutzer.anlegen(db_session, "TEST-Eigentuemer", "TEST-Eigentuemer",
                            passwort_hash=security.password_hash(passwort))
    db_session.add(Rolle(schluessel="eigentuemer"))
    db_session.flush()
    db_session.delete(db_session.get(BenutzerRolle, (konto.id, "admin")))
    db_session.add(BenutzerRolle(benutzer_id=konto.id, rolle="eigentuemer"))
    db_session.commit()
    login = auth_unangemeldet.post("/auth/login", json={"benutzername": konto.login, "passwort": passwort})
    assert login.status_code == 200
    assert auth_unangemeldet.get("/auth/sitzungen").status_code == 200
    for pfad in ("/benutzer", "/einstellungen/system", "/audit/ereignisse", "/openapi.json", "/docs", "/redoc"):
        assert auth_unangemeldet.get(pfad).status_code == 403, pfad
    antwort = auth_unangemeldet.post("/benutzer", json={"login": "TEST-X", "anzeigename": "TEST-X"},
                                     headers={"X-Vermetris-CSRF": login.json()["csrf_token"]})
    assert antwort.status_code == 403
    assert auth_unangemeldet.get("/miete/vertraege/1/indexanpassung/bezug", params={"wirksam_ab": "2025-01-01"}).status_code == 403
    for pfad in (
        "/miete/vertraege/1/indexanpassungen/historisch/vorschau", "/miete/vertraege/1/indexanpassungen/historisch",
        "/miete/forderungen/1/erlasse", "/miete/erlasse/1/stornieren", "/bankzuordnungen/1/mietmonat",
    ):
        assert auth_unangemeldet.post(pfad, json={}, headers={"X-Vermetris-CSRF": login.json()["csrf_token"]}).status_code == 403, pfad


def test_admin_behaelt_zugriff_auf_api_dokumentation(client):
    for pfad in ("/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"):
        assert client.get(pfad).status_code == 200, pfad
        assert client.head(pfad).status_code == 200, pfad


def test_admin_legt_eigentuemer_an_und_widerruft_zuordnung(auth_unangemeldet, db_session):
    c = auth_unangemeldet
    heute = date.today()
    haus = Immobilie(name="TEST-Haus", adresse="TEST-Adresse")
    person = Eigentuemer(name="TEST-Person")
    db_session.add_all([Rolle(schluessel="eigentuemer"), haus, person])
    db_session.flush()
    einheit = Einheit(immobilie_id=haus.id, typ="Wohnung")
    db_session.add(einheit)
    db_session.flush()
    db_session.add(EigentumsAnteil(
        einheit_id=einheit.id, eigentuemer_id=person.id, zaehler=1, nenner=1, gueltig_ab=heute,
    ))
    db_session.commit()

    def anmelden(name, passwort):
        r = c.post("/auth/login", json={"benutzername": name, "passwort": passwort})
        assert r.status_code == 200
        return {"X-Vermetris-CSRF": r.json()["csrf_token"]}

    admin_passwort = "TEST-Passwort-lang-genug-Admin"
    eigentuemer_passwort = "TEST-Passwort-lang-genug-Eigentuemer"
    admin = anmelden("TEST-Admin", admin_passwort)
    admin_id = c.get("/benutzer").json()[0]["id"]
    assert c.put(f"/benutzer/{admin_id}/rolle", json={"rolle": "eigentuemer"}, headers=admin).status_code == 409

    neu = c.post("/benutzer", json={"login": "TEST-Eigentum", "anzeigename": "TEST-Eigentum", "rolle": "eigentuemer"},
                 headers=admin)
    assert neu.status_code == 201
    ziel = neu.json()["benutzer_id"]
    pfad = f"/benutzer/{ziel}/eigentuemer"
    zuordnung = c.post(pfad, json={"eigentuemer_id": person.id, "gueltig_ab": heute.isoformat()}, headers=admin)
    assert zuordnung.status_code == 201
    zuordnung_id = zuordnung.json()["id"]

    c.cookies.clear()
    assert c.post("/auth/ruecksetzung", json={"token": neu.json()["token"], "neues_passwort": eigentuemer_passwort}).status_code == 204
    eigentuemer = anmelden("TEST-Eigentum", eigentuemer_passwort)
    cookie = c.cookies[security.COOKIE_NAME]
    assert [x["id"] for x in c.get("/immobilien/").json()] == [haus.id]
    assert c.put(f"/benutzer/{ziel}/rolle", json={"rolle": "admin"}, headers=eigentuemer).status_code == 403
    assert c.post(pfad, json={"eigentuemer_id": person.id, "gueltig_ab": heute.isoformat()},
                  headers=eigentuemer).status_code == 403

    c.cookies.clear()
    admin = anmelden("TEST-Admin", admin_passwort)
    assert c.post(f"{pfad}/{zuordnung_id}/widerrufen", headers=admin).status_code == 204
    c.cookies.clear()
    assert c.get("/immobilien/", headers={"Cookie": f"{security.COOKIE_NAME}={cookie}"}).status_code == 401
    anmelden("TEST-Eigentum", eigentuemer_passwort)
    assert c.get("/immobilien/").json() == []


def test_keine_asynchrone_route_nutzt_die_datenbank():
    """Asynchrone Routen laufen in der Ereignisschleife. Wartet eine dort auf eine freie Datenbankverbindung, kann
    keine andere Anfrage ihre Verbindung zurückgeben, und der Server steht bis zum Zeitlimit von 30 Sekunden."""
    from inspect import iscoroutinefunction

    from app.db import get_db

    def nutzt_db(abhaengigkeit) -> bool:
        return abhaengigkeit.call is get_db or any(nutzt_db(d) for d in abhaengigkeit.dependencies)

    routen = list(_api_routen(app.routes))
    assert any(nutzt_db(r.dependant) for r in routen)
    assert [r.path for r in routen if iscoroutinefunction(r.endpoint) and nutzt_db(r.dependant)] == []
