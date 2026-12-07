"""Ratenänderungen bei Darlehen (05.12.2026): neue Rate, Tilgungsaussetzung, Ratenaussetzung.

Nur synthetische TEST-Daten.
"""
import json
from datetime import date
from decimal import Decimal

import pytest


def _objekt(client):
    return client.post("/immobilien/", json={"name": "TEST-Ratenänderung", "adresse": "TEST-Weg 1"}).json()["id"]


def _darlehen(client, o, **extra):
    body = {"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "zinssatz": 3.0,
            "laufzeit_beginn": "2024-01-01", "art": "annuitaet", "rate": 500}
    body.update(extra)
    r = client.post("/finanzierung/darlehen", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _plan(client, d):
    r = client.get(f"/finanzierung/darlehen/{d['id']}/plan")
    assert r.status_code == 200, r.text
    return r.json()


def _aenderung(client, d, **body):
    body.setdefault("darlehen_id", d["id"])
    return client.post(f"/finanzierung/darlehen/{d['id']}/ratenaenderungen", json=body)


def _zeile(plan, datum):
    return next(z for z in plan["zeilen"] if z["datum"] == datum)


# --- neue Rate ---

def test_neue_rate_ab_termin_kuerzere_laufzeit(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    basis = _plan(client, d)
    r = _aenderung(client, d, art="rate", ab="2026-06-15", rate=700)  # ab muss kein Termin sein: erster Termin >= ab ist der 01.07.2026
    assert r.status_code == 201, r.text
    p = _plan(client, d)
    assert _zeile(p, "2026-06-01")["zahlung"] == 500
    assert _zeile(p, "2026-07-01")["zahlung"] == 700
    assert p["rate"] == 700
    assert p["getilgt_am"] < basis["getilgt_am"]


def test_reduzierte_rate_laengere_laufzeit(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    basis = _plan(client, d)
    assert _aenderung(client, d, art="rate", ab="2026-01-01", rate=450).status_code == 201
    p = _plan(client, d)
    assert _zeile(p, "2026-02-01")["zahlung"] == 450
    assert p["getilgt_am"] > basis["getilgt_am"]


def test_vorrang_zinsperiode_und_ratenaenderung(client):
    o = _objekt(client)
    # Gleiches Wirksamkeitsdatum: Ratenänderung gewinnt
    d = _darlehen(client, o)
    client.post(f"/finanzierung/darlehen/{d['id']}/zinsperioden",
                json={"darlehen_id": d["id"], "beginn": "2026-01-01", "ende": "2030-12-31", "zinssatz": 3.0, "rate": 550})
    assert _aenderung(client, d, art="rate", ab="2026-01-01", rate=700).status_code == 201
    p = _plan(client, d)
    assert _zeile(p, "2026-02-01")["zahlung"] == 700
    # Späteres Wirksamkeitsdatum der Zinsperiode gewinnt
    d2 = _darlehen(client, o)
    client.post(f"/finanzierung/darlehen/{d2['id']}/zinsperioden",
                json={"darlehen_id": d2["id"], "beginn": "2026-06-01", "ende": "2030-12-31", "zinssatz": 3.0, "rate": 550})
    assert _aenderung(client, d2, art="rate", ab="2026-01-01", rate=700).status_code == 201
    p2 = _plan(client, d2)
    assert _zeile(p2, "2026-05-01")["zahlung"] == 700
    assert _zeile(p2, "2026-07-01")["zahlung"] == 550


# --- Tilgungsaussetzung ---

def test_tilgungsaussetzung_sechs_monate(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    basis = _plan(client, d)
    r = _aenderung(client, d, art="tilgungsaussetzung", ab="2027-03-01", bis="2027-08-01")
    assert r.status_code == 201, r.text
    p = _plan(client, d)
    for monat in ("2027-03-01", "2027-04-01", "2027-05-01", "2027-06-01", "2027-07-01", "2027-08-01"):
        z = _zeile(p, monat)
        assert z["art"] == "rate" and z["tilgung"] == 0 and z["zahlung"] == z["zinsen"] and z["aussetzung"] == "tilgungsaussetzung"
    nach = _zeile(p, "2027-09-01")
    assert nach["zahlung"] == 500 and nach["tilgung"] > 0 and nach["aussetzung"] is None  # danach alte Rate
    assert p["getilgt_am"] > basis["getilgt_am"]  # späteres Laufzeitende
    assert any("Tilgungsaussetzung 03/2027–08/2027" in h for h in p["hinweise"])


def test_tilgungsaussetzung_mit_rate_danach(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    assert _aenderung(client, d, art="tilgungsaussetzung", ab="2027-03-01", bis="2027-08-01", rate=600).status_code == 201
    p = _plan(client, d)
    assert _zeile(p, "2027-08-01")["zahlung"] == _zeile(p, "2027-08-01")["zinsen"]
    assert _zeile(p, "2027-09-01")["zahlung"] == 600


# --- Ratenaussetzung ---

def test_ratenaussetzung_drei_monate_mit_zinseszins(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    r = _aenderung(client, d, art="ratenaussetzung", ab="2027-01-01", bis="2027-03-01", rate=600)
    assert r.status_code == 201, r.text
    p = _plan(client, d)
    jan, feb, mrz = (_zeile(p, m) for m in ("2027-01-01", "2027-02-01", "2027-03-01"))
    for z in (jan, feb, mrz):
        assert z["art"] == "aussetzung" and z["zahlung"] == 0 and z["tilgung"] == 0 and z["zinsen"] > 0
    # Saldo steigt um die zugeschlagenen Zinsen; Zinsen auf Zinsen ab dem Folgemonat
    assert feb["restschuld"] == jan["restschuld"] + feb["zinsen"]
    assert mrz["restschuld"] == feb["restschuld"] + mrz["zinsen"]
    assert feb["zinsen"] > jan["zinsen"]
    assert _zeile(p, "2027-04-01")["zahlung"] == 600  # danach die Rate der Änderung
    summe = round(jan["zinsen"] + feb["zinsen"] + mrz["zinsen"], 2)
    assert any(f"Ratenaussetzung 01/2027–03/2027: {summe:.2f} € Zinsen zugeschlagen" in h for h in p["hinweise"])


def test_ratenaussetzung_zaehlt_nicht_als_gezahlte_zinsen(client, db_session):
    """Zugeschlagene Zinsen sind kein Zinsaufwand des Zeitraums: nicht in kapitaldienst (Steuerhinweis
    „noch nicht übernommen“, Kennzahlen, Übersicht) und nicht im Cashflow (Fachentscheidung)."""
    from app.services import darlehensplan

    o = _objekt(client)
    d = _darlehen(client, o)
    von, bis = date(2027, 1, 1), date(2027, 3, 31)
    ohne = darlehensplan.kapitaldienst(db_session, o, von, bis)
    assert _aenderung(client, d, art="ratenaussetzung", ab="2027-01-01", bis="2027-03-01").status_code == 201
    db_session.expire_all()
    mit = darlehensplan.kapitaldienst(db_session, o, von, bis)
    assert ohne.zinsen > 0 and mit.zinsen == 0 and mit.zinsen_offen == 0 and mit.tilgung == 0
    p = _plan(client, d)
    zugeschlagen = sum(Decimal(str(_zeile(p, m)["zinsen"])) for m in ("2027-01-01", "2027-02-01", "2027-03-01"))
    assert mit.zinsen_zugeschlagen == zugeschlagen
    # Das erste Quartal 2027 hat danach weder Zinsen noch Tilgung im Plan-Kapitaldienst; April zahlt wieder
    april = darlehensplan.kapitaldienst(db_session, o, date(2027, 4, 1), date(2027, 4, 30))
    assert april.zinsen > 0 and april.zinsen_zugeschlagen == 0


# --- Validierung (422) ---

def test_validierung_422(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    assert _aenderung(client, d, art="tilgungsaussetzung", ab="2027-01-01").status_code == 422  # bis fehlt
    assert _aenderung(client, d, art="tilgungsaussetzung", ab="2027-06-01", bis="2027-01-01").status_code == 422  # ab > bis
    assert _aenderung(client, d, art="rate", ab="2027-01-01").status_code == 422  # Rate fehlt
    assert _aenderung(client, d, art="rate", ab="2027-01-01", rate=0).status_code == 422  # rate > 0
    assert _aenderung(client, d, art="tilgungsaussetzung", ab="2027-01-01", bis="2027-06-01").status_code == 201
    assert _aenderung(client, d, art="ratenaussetzung", ab="2027-03-01", bis="2027-05-01").status_code == 422  # Überlappung
    assert _aenderung(client, d, art="ratenaussetzung", ab="2027-07-01", bis="2027-09-01").status_code == 201


# --- Endfällige Darlehen ---

def test_endfaellig_tilgungsaussetzung_ohne_wirkung_und_ratenaussetzung(client):
    o = _objekt(client)
    e = _darlehen(client, o, art="endfaellig", rate=250, laufzeitende="2030-01-01")
    assert _aenderung(client, e, art="tilgungsaussetzung", ab="2027-01-01", bis="2027-06-01").status_code == 201
    p = _plan(client, e)
    assert all(z["tilgung"] == 0 for z in p["zeilen"])
    assert not any(z["art"] == "aussetzung" or z.get("aussetzung") for z in p["zeilen"])
    assert any("ohne Wirkung" in h for h in p["hinweise"])
    e2 = _darlehen(client, o, art="endfaellig", rate=250, laufzeitende="2030-01-01")
    assert _aenderung(client, e2, art="ratenaussetzung", ab="2027-01-01", bis="2027-03-01").status_code == 201
    p2 = _plan(client, e2)
    auss = [z for z in p2["zeilen"] if z["art"] == "aussetzung"]
    assert len(auss) == 3 and all(z["zahlung"] == 0 for z in auss)
    assert p2["zeilen"][-1]["restschuld"] > 100000  # zugeschlagene Zinsen erhöhen den Saldo


# --- Regression: Plan ohne Änderungen bitidentisch ---

def test_regression_plan_ohne_aenderungen_unveraendert(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    p1 = _plan(client, d)
    assert (p1["zeilen"][0]["datum"], p1["zeilen"][0]["zinsen"], p1["zeilen"][0]["tilgung"], p1["zeilen"][0]["restschuld"]) == \
        ("2024-02-01", 250.0, 250.0, 99750.0)
    assert p1["rate"] == 500 and all(z["aussetzung"] is None and z["art"] != "aussetzung" for z in p1["zeilen"])
    # Anlegen und Löschen einer Änderung ändert den Plan nicht
    r = _aenderung(client, d, art="rate", ab="2026-01-01", rate=700)
    assert r.status_code == 201
    rid = r.json()["id"]
    assert _plan(client, d)["zeilen"] != p1["zeilen"]
    assert client.delete(f"/finanzierung/ratenaenderungen/{rid}").status_code == 204
    assert _plan(client, d) == p1


# --- Vorschau (ohne Speichern) ---

def test_vorschau_berechnet_plan_ohne_speichern(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    basis = _plan(client, d)
    r = client.post(f"/finanzierung/darlehen/{d['id']}/ratenaenderungen/vorschau",
                    json={"darlehen_id": d["id"], "art": "tilgungsaussetzung", "ab": "2027-03-01", "bis": "2027-08-01"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["rate_danach"] == 500 and v["zugeschlagene_zinsen"] == 0
    assert v["laufzeitende_neu"] > basis["getilgt_am"]  # späteres Laufzeitende in der Vorschau
    r2 = client.post(f"/finanzierung/darlehen/{d['id']}/ratenaenderungen/vorschau",
                     json={"darlehen_id": d["id"], "art": "ratenaussetzung", "ab": "2027-01-01", "bis": "2027-03-01"})
    assert r2.status_code == 200 and r2.json()["zugeschlagene_zinsen"] > 0
    assert client.get(f"/finanzierung/darlehen/{d['id']}/ratenaenderungen").json() == []  # nichts gespeichert


# --- Audit ---

def test_audit_beim_anlegen_aendern_loeschen(client, db_session):
    from app.models_extensions import AuditEreignis

    o = _objekt(client)
    d = _darlehen(client, o)
    r = _aenderung(client, d, art="rate", ab="2026-01-01", rate=700)
    assert r.status_code == 201
    rid = r.json()["id"]
    assert db_session.query(AuditEreignis).filter_by(aktion="ratenaenderung_angelegt", quelle_id=rid).count() == 1
    r2 = client.patch(f"/finanzierung/ratenaenderungen/{rid}", json={"rate": 650})
    assert r2.status_code == 200
    assert db_session.query(AuditEreignis).filter_by(aktion="ratenaenderung_geaendert", quelle_id=rid).count() == 1
    assert client.delete(f"/finanzierung/ratenaenderungen/{rid}").status_code == 204
    assert db_session.query(AuditEreignis).filter_by(aktion="ratenaenderung_geloescht", quelle_id=rid).count() == 1


# --- Bankvorschlag erkennt die Rate laut Plan zum Datum ---

KOPF = "Buchungstag;Betrag;Name;IBAN;Verwendungszweck;Saldo nach Buchung\n"


def _konto(client):
    return client.post("/bankkonten", json={"name": "TEST-Konto"}).json()["id"]


def _import(client, k, zeilen):
    roh = (KOPF + "".join(z + "\n" for z in zeilen)).encode()
    files = {"datei": ("a.csv", roh, "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files)


def test_bankvorschlag_erkennt_neue_rate_ab_datum(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    assert _aenderung(client, d, art="rate", ab="2026-07-01", rate=700).status_code == 201
    k = _konto(client)
    _import(client, k, ["01.07.2026;-700,00;TEST-Bank;;Darlehen;300,00",
                        "01.08.2026;-500,00;TEST-Bank;;Darlehen alt;200,00"])
    umsaetze = {(u["buchungstag"], u["betrag"]): u for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}
    vs = client.get(f"/bankumsaetze/{umsaetze[('2026-07-01', -700.0)]['id']}/vorschlaege").json()
    dar = next(v for v in vs if v["ziel"] == "darlehensrate" and v["darlehen_id"] == d["id"])
    assert "Betrag entspricht der Rate laut Plan" in dar["gruende"]
    # Vor der Änderung gilt die alte Rate: 500 € am 01.08.2026 ist keine Rate laut Plan mehr
    vs2 = client.get(f"/bankumsaetze/{umsaetze[('2026-08-01', -500.0)]['id']}/vorschlaege").json()
    dar2 = [v for v in vs2 if v["ziel"] == "darlehensrate" and v["darlehen_id"] == d["id"]]
    assert not any("Betrag entspricht der Rate laut Plan" in v["gruende"] for v in dar2)


def test_bankvorschlag_in_tilgungsaussetzung_nur_zins(client):
    o = _objekt(client)
    d = _darlehen(client, o)
    assert _aenderung(client, d, art="tilgungsaussetzung", ab="2027-03-01", bis="2027-08-01").status_code == 201
    p = _plan(client, d)
    zins = _zeile(p, "2027-03-01")["zinsen"]
    k = _konto(client)
    betrag = f"{zins:.2f}".replace(".", ",")  # deutsches Dezimalkomma; Datum bleibt TT.MM.JJJJ
    _import(client, k, [f"01.03.2027;-{betrag};TEST-Bank;;Zins;900,00"])
    umsaetze = {(u["buchungstag"], u["betrag"]): u for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}
    vs = client.get(f"/bankumsaetze/{umsaetze[('2027-03-01', -zins)]['id']}/vorschlaege").json()
    dar = next(v for v in vs if v["ziel"] == "darlehensrate" and v["darlehen_id"] == d["id"])
    assert "Betrag entspricht der Rate laut Plan" in dar["gruende"]
