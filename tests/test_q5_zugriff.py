"""Persönliche Felder der steuerlichen Zuordnung, begrenzte Freigaben und unveränderte Admin-Auswertung."""

from datetime import date, timedelta

from app import security
from app.models_auth import BenutzerEigentuemer, Rolle
from app.services import benutzer
from test_q5_stufe_2a import (
    BIS, JAHR, P, _auswertung, _bestaetigen, _jahr, _kreis, _kreis_payload, _miete, _stamm,
)

PASSWORT = "TEST-Passwort-lang-genug-ST"


def _konto(db, login, person, **daten):
    konto = benutzer.anlegen(db, login, login, rolle="eigentuemer", passwort_hash=security.password_hash(PASSWORT))
    z = BenutzerEigentuemer(benutzer_id=konto.id, eigentuemer_id=person.id, gueltig_ab=date.today(), **daten)
    db.add(z)
    return konto, z


def test_q5_auszug_und_feldfreigaben_bleiben_an_konto_kreis_jahr_und_version_gebunden(client, db_session):
    db = db_session
    _, einheiten, (a, b) = _stamm(db)
    zahlung = _miete(db, einheiten[0], "1200")
    kreis = _kreis(client, _kreis_payload(einheiten, [a, b], quoten=[(1, 3), (2, 3)]))
    _jahr(client, kreis)
    admin_auswertung = _bestaetigen(client, kreis)
    assert admin_auswertung["gemeinsam"]["einnahmen"] == "1200.00"

    _, fremde_einheiten, (c,) = _stamm(db, anzahl=1)
    _miete(db, fremde_einheiten[0], "9999")
    fremder_kreis = _kreis(client, _kreis_payload(fremde_einheiten, [c], form="alleineigentum"))
    _jahr(client, fremder_kreis, verfahren="einzel")
    _bestaetigen(client, fremder_kreis)

    db.add(Rolle(schluessel="eigentuemer"))
    db.flush()
    konto_a, _ = _konto(db, "TEST-ST-A", a)
    _, zuordnung_b = _konto(db, "TEST-ST-B", b)
    _konto(db, "TEST-ST-C", c)
    db.commit()

    liste = f"{P}/eigene-kreise"
    pfad = f"{liste}/{kreis}"
    admin_pfad = f"{P}/kreise/{kreis}/freigaben"
    jahr = {"jahr": JAHR}

    sitzungen = {"TEST-Admin": (client.cookies.get(security.COOKIE_NAME), client.headers["X-Vermetris-CSRF"])}

    def als(login):
        client.cookies.clear()
        if login not in sitzungen:
            antwort = client.post("/auth/login", json={"benutzername": login, "passwort": PASSWORT})
            assert antwort.status_code == 200
            sitzungen[login] = (client.cookies.get(security.COOKIE_NAME), antwort.json()["csrf_token"])
        cookie, csrf = sitzungen[login]
        client.cookies.set(security.COOKIE_NAME, cookie)
        client.headers["X-Vermetris-CSRF"] = csrf

    def freigeben(*felder, **zusatz):
        return client.post(admin_pfad, params=jahr, json={
            "benutzer_id": konto_a.id, "felder": list(felder),
            "zweck": "TEST-Jahresauszug", "grundlage": "TEST-geprüfte Freigabe", **zusatz,
        })

    gruppe = {"feld": "einnahmen"}
    einzel = {"eigentuemer_id": b.id, "feld": "einnahmen"}
    freigabe = freigeben(gruppe)
    assert freigabe.status_code == 201, freigabe.text
    assert freigeben({"feld": "sondereinnahmen"}).status_code == 422

    als("TEST-ST-A")
    assert client.get(liste, params=jahr).json() == [{"kreis_id": kreis, "jahr": JAHR}]
    auszug = client.get(pfad, params=jahr)
    assert auszug.status_code == 200, auszug.text
    a_ergebnis = auszug.json()
    assert len(a_ergebnis["eigene_anteile"]) == 1
    assert a_ergebnis["eigene_anteile"][0]["eigentuemer_id"] == a.id
    assert a_ergebnis["eigene_anteile"][0]["ergebnis"] == "400.00"
    assert a_ergebnis["gemeinsame_felder"] == {}
    assert a_ergebnis["weitere_anteile"] == []
    csv = client.get(f"{pfad}/csv", params=jahr)
    assert csv.status_code == 200
    assert "400,00" in csv.text and "800,00" not in csv.text and "1200,00" not in csv.text
    assert "TEST-KREIS" not in csv.text
    assert client.get(f"{pfad}/pdf", params=jahr).content.startswith(b"%PDF")
    assert client.get(f"{liste}/{fremder_kreis}", params=jahr).status_code == 404
    assert client.get(f"{liste}/{fremder_kreis}/csv", params=jahr).status_code == 404
    assert client.get(f"{liste}/{fremder_kreis}/pdf", params=jahr).status_code == 404
    assert client.get(f"{P}/aufstellung", params={**jahr, "kreis_id": kreis}).status_code == 403
    assert client.get(admin_pfad, params=jahr).status_code == 403
    assert freigeben(einzel).status_code == 403

    als("TEST-ST-C")
    assert client.get(liste, params=jahr).json() == [{"kreis_id": fremder_kreis, "jahr": JAHR}]
    assert client.get(pfad, params=jahr).status_code == 404

    als("TEST-Admin")
    assert freigeben(einzel, gueltig_ab=(date.today() + timedelta(days=1)).isoformat()).status_code == 201
    als("TEST-ST-A")
    assert client.get(pfad, params=jahr).json()["gemeinsame_felder"] == {}

    als("TEST-Admin")
    freigabe = freigeben(einzel)
    assert freigabe.status_code == 201, freigabe.text
    einzeln_id = freigabe.json()[0]["id"]
    assert freigeben(einzel).json()[0]["id"] == einzeln_id
    assert _auswertung(client, kreis) == admin_auswertung

    als("TEST-ST-A")
    ergebnis = client.get(pfad, params=jahr).json()
    assert ergebnis["gemeinsame_felder"] == {"einnahmen": "1200.00"}
    assert ergebnis["weitere_anteile"] == [{"eigentuemer_id": b.id, "werte": {"einnahmen": "800.00"}}]
    assert client.get(pfad, params={"jahr": JAHR + 1}).status_code == 404
    csv = client.get(f"{pfad}/csv", params=jahr)
    assert "400,00" in csv.text and "800,00" in csv.text and "1200,00" in csv.text

    als("TEST-ST-B")
    ergebnis = client.get(pfad, params=jahr).json()
    assert ergebnis["eigene_anteile"][0]["ergebnis"] == "800.00"
    assert ergebnis["gemeinsame_felder"] == {} and ergebnis["weitere_anteile"] == []
    zuordnung_b.daten_bis = BIS - timedelta(days=1)
    db.commit()
    assert client.get(pfad, params=jahr).status_code == 404
    assert client.get(liste, params=jahr).json() == []

    als("TEST-Admin")
    assert client.post(f"{P}/freigaben/{einzeln_id}/widerrufen").status_code == 204
    als("TEST-ST-A")
    assert client.get(pfad, params=jahr).json()["weitere_anteile"] == []
    assert client.get(pfad, params=jahr).json()["gemeinsame_felder"] == {}

    als("TEST-Admin")
    assert freigeben(einzel).status_code == 201
    zahlung.betrag += 300
    db.commit()
    als("TEST-ST-A")
    assert client.get(pfad, params=jahr).status_code == 404
    als("TEST-Admin")
    _bestaetigen(client, kreis)
    als("TEST-ST-A")
    neuer_auszug = client.get(pfad, params=jahr).json()
    assert neuer_auszug["eigene_anteile"][0]["ergebnis"] == "500.00"
    assert neuer_auszug["gemeinsame_felder"] == {} and neuer_auszug["weitere_anteile"] == []

    als("TEST-Admin")
    abschluesse_pfad = f"{P}/jahresabschluesse"
    parameter = {"kreis_id": kreis, **jahr}
    alter_abschluss = client.get(abschluesse_pfad, params=parameter).json()[0]
    _bestaetigen(client, kreis)
    aktueller_abschluss = client.get(abschluesse_pfad, params=parameter).json()[0]
    assert aktueller_abschluss["version"] == alter_abschluss["version"]
    assert aktueller_abschluss["id"] != alter_abschluss["id"]
    assert freigeben(einzel, abschluss_id=alter_abschluss["id"]).status_code == 409
    zeilen = client.get(admin_pfad, params=jahr).json()
    assert all(z["abschluss_id"] != aktueller_abschluss["id"] for z in zeilen)
    anlage = freigeben(einzel, abschluss_id=aktueller_abschluss["id"])
    assert anlage.status_code == 201, anlage.text
    assert anlage.json()[0]["abschluss_id"] == aktueller_abschluss["id"]


def test_q5_altanspruch_verlangt_zugriff_auf_den_belegten_leistungszeitraum(client, db_session):
    from test_q5_stufe_2b import _mehrjahreskreis, _post
    from test_q5_stufe_2c2 import _mietvertrag, _zahlung

    db = db_session
    _, einheiten, (alt, neu) = _stamm(db)
    vertrag = _mietvertrag(db, einheiten[0])
    vertrag.startdatum = date(2024, 1, 1)
    zuordnung = _zahlung(db, vertrag, einheiten[0], date(2025, 3, 15), date(2024, 12, 1), 1200)
    payload = _mehrjahreskreis(einheiten, [alt, neu], quoten=[(1, 1), (1, 1)])
    payload["gueltig_ab"] = "2024-01-01"
    payload["einheiten"][0]["gueltig_ab"] = "2024-01-01"
    payload["beteiligte"][0].update(gueltig_ab="2024-01-01", gueltig_bis="2024-12-31")
    kreis = _kreis(client, payload)
    _jahr(client, kreis)
    _post(client, "/postenzurechnungen", {
        "kreis_id": kreis, "jahr": JAHR, "quellart": "zahlung_zuordnung", "quell_id": zuordnung.id,
        "art": "person", "eigentuemer_id": alt.id, "begruendung": "TEST-Altanspruch",
        "bestaetigt": True,
    })
    _bestaetigen(client, kreis)
    db.add(Rolle(schluessel="eigentuemer"))
    db.flush()
    _, mandatszeit = _konto(db, "TEST-ST-Alt", alt, daten_ab=date(2024, 12, 1))
    db.commit()

    client.cookies.clear()
    assert client.post("/auth/login", json={"benutzername": "TEST-ST-Alt", "passwort": PASSWORT}).status_code == 200
    pfad, jahr = f"{P}/eigene-kreise/{kreis}", {"jahr": JAHR}
    antwort = client.get(pfad, params=jahr)
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["eigene_anteile"][0]["ergebnis"] == "1200.00"
    mandatszeit.daten_ab = date(2025, 1, 1)
    db.commit()
    assert client.get(pfad, params=jahr).status_code == 404
