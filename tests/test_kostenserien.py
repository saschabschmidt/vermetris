"""Serien und Bankabgleich am synthetischen Stichtag 15.10.2026."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from uuid import uuid4

import pytest
from app import security
from app.api import bewirtschaftung
from app.models_auth import Rolle
from app.models_extensions import Bankkonto
from app.services import benutzer, cashflow
from fastapi.testclient import TestClient

OKTOBER = date(2026, 10, 15)


def post(client, pfad, daten, status=201):
    r = client.post(pfad, json=daten)
    assert r.status_code == status, r.text
    return r.json()


@pytest.fixture
def stamm(client, monkeypatch):
    class Stichtag(date):
        @classmethod
        def today(cls):
            return OKTOBER

    monkeypatch.setattr(bewirtschaftung, "date", Stichtag)
    i = post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Straße"})["id"]
    w, p = [post(client, "/einheiten/", {"immobilie_id": i, "typ": t, "bezeichnung": f"TEST-{t}"})["id"]
            for t in ("Wohnung", "Stellplatz")]
    a, b = [post(client, "/bankkonten", {"name": name, "einheit_ids": ids})["id"]
            for name, ids in (("TEST-Konto A", [w, p]), ("TEST-Konto B", [p]))]
    return i, w, p, a, b


def vorlage(stamm, **kw):
    i, w, _, a, _ = stamm
    return {"bezeichnung": "TEST-Hausgeld", "immobilie_id": i, "einheit_id": w, "bankkonto_id": a,
            "lieferant": "TEST-Verwaltung", "erster_termin": "2026-01-01", "letzter_termin": "2026-12-01",
            "turnus": "monatlich", "positionen": [{"kategorie": "sonstiges", "betrag": 100}], **kw}


def vorlagengruppe(stamm, **kw):
    _, w, p, a, _ = stamm
    return {"bezeichnung": "TEST-Gruppe", "lieferant": "TEST-Verwaltung", "bankkonto_id": a,
            "gesamtbetrag": "100.00", "grundlage": "bescheid", "turnus": "monatlich",
            "erster_termin": "2026-01-01", "letzter_termin": "2026-02-01",
            "teile": [{"einheit_id": e, "kategorie": "sonstiges", "betrag": b} for e, b in ((w, "85.00"), (p, "15.00"))],
            **kw}


def plan(client, pfad):
    r = client.get(pfad)
    assert r.status_code == 200, r.text
    return {t["termin"]: t for t in r.json()["termine"]}


def importieren(client, konto, *zeilen):
    csv = "\n".join(["Buchungstag;Betrag;Name;Transaktions-ID"] + [
        f"{tag};{betrag};{name};TEST-ID-{i}" for i, (tag, betrag, name) in enumerate(zeilen)
    ]).encode()
    datei = {"datei": ("TEST-umsatz.csv", csv, "text/csv")}
    v = client.post("/bankimporte/vorschau", files=datei, data={"bankkonto_id": str(konto)})
    assert v.status_code == 200, v.text
    r = client.post("/bankimporte", files=datei, data={"bankkonto_id": str(konto), "profil": json.dumps(v.json()["profil"])})
    assert r.status_code == 201, r.text
    return client.get("/bankumsaetze", params={"bankkonto_id": konto}).json()


def zahlung(termin, treffer):
    return {"termin": termin, "umsatz_id": treffer["umsatz_id"], "vorschlag_hash": treffer["vorschlag_hash"]}


def test_terminplan_und_wiederholte_erfassung(client, stamm, monkeypatch):
    schluessel = uuid4()
    pfad = f"/vorlagen?anlage_id={schluessel}"
    id_ = post(client, pfad, vorlage(stamm))["id"]
    assert post(client, pfad, vorlage(stamm))["id"] == id_
    serie = f"/kostenserien/einzel/{id_}"
    p = plan(client, serie)
    assert list(p) == [f"2026-{m:02d}-01" for m in range(1, 12)]
    assert [t["termin"] for t in p.values() if not t["faellig"]] == ["2026-11-01"]

    erfassung = {"termine": list(p)[:-1]}
    post(client, serie, erfassung, 200)
    ids = {d: t["ausgabe_id"] for d, t in plan(client, serie).items() if t["faellig"]}
    post(client, serie, erfassung, 200)
    p = plan(client, serie)
    assert {d: t["ausgabe_id"] for d, t in p.items() if t["faellig"]} == ids
    assert {t["status"] for t in p.values() if t["faellig"]} == {"offen"}
    ausgaben = client.get("/ausgaben").json()
    assert len(ausgaben) == 10 and sum(a["summe"] for a in ausgaben) == 1000
    jan = next(a for a in ausgaben if a["vorlage_termin"] == "2026-01-01")
    assert (jan["datum"], jan["leistung_von"], jan["leistung_bis"], jan["bezahlt_am"]) == (
        "2026-01-01", "2026-01-01", "2026-01-31", None,
    )
    post(client, serie, {"termine": ["2026-11-01"]}, 422)
    for letzte, naechste in [("2026-09-01", []), (None, ["2026-11-01"])]:
        v = post(client, "/vorlagen", vorlage(stamm, letzter_termin=letzte))
        p = plan(client, f"/kostenserien/einzel/{v['id']}")
        assert [d for d, t in p.items() if not t["faellig"]] == naechste
    monkeypatch.setattr(bewirtschaftung, "date", type("November", (date,), {"today": classmethod(lambda cls: date(2026, 11, 1))}))
    p = plan(client, serie)
    assert [(d, t["status"]) for d, t in p.items()][-2:] == [
        ("2026-11-01", "nicht_erfasst"), ("2026-12-01", "geplant"),
    ]


def test_bankvorschlaege_mehrdeutigkeit_storno_und_cashflow(client, stamm, db_session):
    _, _, _, konto, anderes = stamm
    importieren(client, anderes, ("02.04.2026", "-100,00", "TEST-Verwaltung"))
    importieren(client, konto, ("03.01.2026", "-100,00", "TEST-Verwaltung"),
                ("02.02.2026", "-100,00", "TEST-Verwaltung"), ("03.02.2026", "-100,00", "TEST-Verwaltung"),
                ("13.03.2026", "-100,00", "TEST-Verwaltung"), ("02.05.2026", "-100,00", "TEST-fremd"))
    v = post(client, "/vorlagen", vorlage(stamm))
    serie = f"/kostenserien/einzel/{v['id']}"
    p = plan(client, serie)
    jan, feb, maerz, apr, mai = (f"2026-{m:02d}-01" for m in range(1, 6))
    assert [len(p[d]["bankvorschlaege"]) for d in (jan, feb, maerz, apr, mai)] == [1, 2, 1, 0, 0]
    assert p[jan]["bankvorschlaege"][0]["eindeutig"]
    assert all(not t["eindeutig"] for t in p[feb]["bankvorschlaege"])
    assert "Betrag entspricht der Rechnung" in p[jan]["bankvorschlaege"][0]["gruende"]
    z = [zahlung(d, p[d]["bankvorschlaege"][0]) for d in (jan, feb, maerz)]
    post(client, serie, {"termine": [apr], "zahlungen": z}, 200)
    post(client, serie, {"zahlungen": z}, 409)
    p = plan(client, serie)
    assert [p[d]["status"] for d in (jan, feb, maerz, apr)] == ["bezahlt", "bezahlt", "bezahlt", "offen"]
    ausgaben = client.get("/ausgaben").json()
    assert len(ausgaben) == 4 and sum(a["summe"] for a in ausgaben) == 400
    assert next(a for a in ausgaben if a["vorlage_termin"] == jan)["bezahlt_am"] == "2026-01-03"
    punkte = cashflow.berechnen(db_session, date(2026, 1, 1), heute=OKTOBER, prognose_jahre=1)["punkte"]
    assert punkte[0]["ausgaben"] == 100 and punkte[3]["ausgaben"] is None
    assert punkte[3]["faellige_serienausgaben"] == 100 and punkte[10]["ausgaben"] == 200

    umsatz = client.get(f"/bankumsaetze/{z[0]['umsatz_id']}").json()
    post(client, f"/bankzuordnungen/{umsatz['zuordnungen'][0]['id']}/stornieren", {"grund": "TEST-Storno"}, 200)
    assert plan(client, serie)[jan]["status"] == "offen"
    assert client.get(f"/bankumsaetze/{z[0]['umsatz_id']}").json()["rest"] == 100
    post(client, serie, {"zahlungen": z[:1]}, 409)
    neu = plan(client, serie)[jan]["bankvorschlaege"][0]
    post(client, serie, {"zahlungen": [zahlung(jan, neu)]}, 200)
    assert plan(client, serie)[jan]["ausgabe_id"] == p[jan]["ausgabe_id"]


def test_altbestand_und_vorhandene_gruppe(client, stamm):
    i, w, _, konto, _ = stamm
    jan, feb = "2026-01-01", "2026-02-01"
    einzel = post(client, "/ausgaben", {"datum": jan, "immobilie_id": i, "einheit_id": w,
                                     "positionen": [{"kategorie": "sonstiges", "betrag": 100}]})
    v = post(client, "/vorlagen", vorlage(stamm))
    serie = f"/kostenserien/einzel/{v['id']}"
    p = plan(client, serie)
    assert [(a["id"], a["uebernehmbar"]) for a in p[jan]["altbestand"]] == [(einzel["id"], True)]
    post(client, serie, {"termine": [jan]}, 409)
    post(client, serie, {"bestand": [{"termin": jan, "art": "ausgabe", "id": einzel["id"]}]}, 200)
    assert plan(client, serie)[jan]["ausgabe_id"] == einzel["id"]

    gruppe = vorlagengruppe(stamm)
    alt = {k: v for k, v in gruppe.items() if k not in {"bankkonto_id", "erster_termin", "letzter_termin", "turnus"}}
    g = post(client, "/ausgabengruppen", alt | {"datum": jan})["id"]
    v = post(client, "/vorlagengruppen", gruppe)
    serie = f"/kostenserien/gruppe/{v['id']}"
    assert plan(client, serie)[jan]["altbestand"][0]["uebernehmbar"]
    post(client, serie, {"bestand": [{"termin": jan, "art": "gruppe", "id": g}], "termine": [feb]}, 200)
    assert plan(client, serie)[jan]["ausgabe_gruppe_id"] == g
    importieren(client, konto, ("03.02.2026", "-100,00", "TEST-Verwaltung"))
    p = plan(client, serie)
    z = zahlung(feb, p[feb]["bankvorschlaege"][0])
    post(client, serie, {"zahlungen": [z]}, 200)
    assert plan(client, serie)[feb]["ausgabe_gruppe_id"] == p[feb]["ausgabe_gruppe_id"]
    bank = client.get(f"/bankumsaetze/{z['umsatz_id']}").json()
    assert sorted(k["betrag"] for k in bank["zuordnungen"]) == [15, 85]
    post(client, f"/bankzuordnungen/{bank['zuordnungen'][0]['id']}/stornieren", {"grund": "TEST-Gruppe"}, 200)
    assert plan(client, serie)[feb]["status"] == "offen"
    assert client.get(f"/bankumsaetze/{z['umsatz_id']}").json()["rest"] == 100


def test_veralteter_bankstand_kontogrenze_und_parallele_bestaetigung(client, stamm, db_session, monkeypatch):
    _, _, _, konto, anderes = stamm
    post(client, "/vorlagen", vorlage(stamm, bankkonto_id=anderes), 422)
    v = post(client, "/vorlagen", vorlage(stamm))
    serie = f"/kostenserien/einzel/{v['id']}"
    importieren(client, konto, ("03.01.2026", "-100,00", "TEST-Verwaltung"), ("02.02.2026", "-100,00", "TEST-Verwaltung"))
    jan, feb = "2026-01-01", "2026-02-01"
    p = plan(client, serie)
    a, b = [zahlung(d, p[d]["bankvorschlaege"][0]) for d in (jan, feb)]
    post(client, f"/bankumsaetze/{a['umsatz_id']}/zuordnungen", {"anteile": [{"ziel": "sonstiges", "betrag": 10}]})
    assert client.post(serie, json={"zahlungen": [a, b]}).status_code == 409
    assert client.get("/ausgaben").json() == []
    db_session.get(Bankkonto, konto).abgeglichen_bis = date(2026, 2, 3)
    db_session.commit()
    assert not plan(client, serie)[feb]["bankvorschlaege"]
    post(client, serie, {"zahlungen": [b]}, 409)
    db_session.get(Bankkonto, konto).abgeglichen_bis = None
    db_session.commit()

    # Je HTTP-Anfrage eine eigene Datenbankverbindung wie im Betrieb.
    from app.db import get_db
    from app.main import app
    from sqlalchemy.orm import sessionmaker

    session = sessionmaker(bind=db_session.get_bind(), autoflush=False)

    def get_test_db():
        with session() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    start = Barrier(2, timeout=5)

    def bestaetigen():
        start.wait()
        return client.post(serie, json={"zahlungen": [b]}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b_future = [pool.submit(bestaetigen) for _ in range(2)]
        assert sorted([a.result(timeout=10), b_future.result(timeout=10)]) == [200, 409]
    assert len(client.get("/ausgaben").json()) == 1


def test_eigentuemer_und_unangemeldet_sehen_keine_bankvorschlaege(client, stamm, db_session):
    v = post(client, "/vorlagen", vorlage(stamm))
    g = post(client, "/vorlagengruppen", vorlagengruppe(stamm))
    db_session.add(Rolle(schluessel="eigentuemer"))
    db_session.flush()
    passwort = "TEST-Eigentuemer-Kostenserien"
    benutzer.anlegen(db_session, "TEST-Rolle", "TEST-Rolle", rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
    db_session.commit()

    with TestClient(client.app) as eigentuemer:
        for pfad in (f"/kostenserien/einzel/{v['id']}", f"/kostenserien/gruppe/{g['id']}"):
            assert eigentuemer.get(pfad).status_code == 401
        r = post(eigentuemer, "/auth/login", {"benutzername": "TEST-Rolle", "passwort": passwort}, 200)
        eigentuemer.headers["X-Vermetris-CSRF"] = r["csrf_token"]
        for pfad in (f"/kostenserien/einzel/{v['id']}", f"/kostenserien/gruppe/{g['id']}"):
            assert eigentuemer.get(pfad).status_code == 403
            assert eigentuemer.post(pfad, json={}).status_code == 403


def test_teilzahlungen_in_ist_monaten_und_rest_am_faelligkeitstag(client, stamm, db_session):
    _, _, _, konto, _ = stamm
    jan = "2026-01-01"
    v = post(client, "/vorlagen", vorlage(stamm, letzter_termin=jan))
    serie = f"/kostenserien/einzel/{v['id']}"
    post(client, serie, {"termine": [jan]}, 200)
    ausgabe = plan(client, serie)[jan]["ausgabe_id"]
    bank = importieren(client, konto, ("03.01.2026", "-40,00", "TEST-Verwaltung"),
                      ("02.02.2026", "-60,00", "TEST-Verwaltung"))
    ids = {u["buchungstag"]: u["id"] for u in bank}
    zuerst = post(client, f"/bankumsaetze/{ids['2026-01-03']}/zuordnungen", {
        "anteile": [{"ziel": "ausgabe", "ausgabe_id": ausgabe}],
    })
    assert plan(client, serie)[jan]["status"] == "offen"
    assert client.get(f"/ausgaben/{ausgabe}").json()["bezahlt_am"] is None
    punkte = cashflow.berechnen(db_session, date(2026, 1, 1), heute=OKTOBER)["punkte"]
    assert (punkte[0]["ausgaben"], punkte[0]["faellige_serienausgaben"]) == (40, 60)

    nachzahlung = plan(client, serie)[jan]["bankvorschlaege"][0]
    assert nachzahlung["umsatz_id"] == ids["2026-02-02"]
    post(client, serie, {"zahlungen": [zahlung(jan, nachzahlung)]}, 200)
    assert client.get(f"/ausgaben/{ausgabe}").json()["bezahlt_am"] == "2026-02-02"
    punkte = cashflow.berechnen(db_session, date(2026, 1, 1), heute=OKTOBER)["punkte"]
    assert (punkte[0]["ausgaben"], punkte[0]["faellige_serienausgaben"], punkte[1]["ausgaben"]) == (40, 0, 60)

    post(client, f"/bankzuordnungen/{zuerst['zuordnungen'][0]['id']}/stornieren", {"grund": "TEST-Teilzahlung"}, 200)
    assert plan(client, serie)[jan]["status"] == "offen"
    assert client.get(f"/ausgaben/{ausgabe}").json()["bezahlt_am"] is None
    punkte = cashflow.berechnen(db_session, date(2026, 1, 1), heute=OKTOBER)["punkte"]
    assert (punkte[0]["ausgaben"], punkte[0]["faellige_serienausgaben"], punkte[1]["ausgaben"]) == (None, 40, 60)


def test_konkurrenz_auf_demselben_konto_erfordert_einzelauswahl(client, stamm):
    _, _, _, konto, _ = stamm
    jan = "2026-01-01"
    v = post(client, "/vorlagen", vorlage(stamm))
    serie = f"/kostenserien/einzel/{v['id']}"
    importieren(client, konto, ("03.01.2026", "-100,00", "TEST-Verwaltung"))
    vorher = plan(client, serie)[jan]["bankvorschlaege"][0]
    assert vorher["eindeutig"]
    post(client, "/vorlagengruppen", vorlagengruppe(stamm))
    nachher = plan(client, serie)[jan]["bankvorschlaege"][0]
    assert not nachher["eindeutig"]
    post(client, serie, {"zahlungen": [zahlung(jan, vorher)]}, 409)
    post(client, serie, {"zahlungen": [zahlung(jan, nachher)]}, 200)
