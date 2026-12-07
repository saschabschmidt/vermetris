"""Ratenmonat einer Darlehensrate (06.12.2026): optionaler Monatserster auf DarlehensZahlung.

Abnahme: Dezemberrate wird am 02.01. abgebucht. Nach Wahl "Dezember" ist im Dezember die
erwartete Rate gedeckt, im Januar der Abfluss (Zahlungsdatum) sichtbar; Bankreferenz, Betrag
und Zahlungsdatum bleiben unverändert. Nur synthetische TEST-Daten.
"""
import json
from datetime import date, datetime

import pytest

from app.models import Immobilie, Darlehen
from app.models_extensions import DarlehensZahlung
from app.services.finanzierungsanalyse import berechnen


@pytest.fixture()
def darlehen(client):
    o = client.post("/immobilien/", json={"name": "RM-Haus", "adresse": "Weg 7"}).json()["id"]
    d = client.post("/finanzierung/darlehen", json={
        "immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "zinssatz": 3.0, "art": "annuitaet",
        "rate": 500, "laufzeit_beginn": "2026-01-01", "zinsmethode": "30/360"}).json()
    return d["id"]


def bankumsatz(client, buchungstag: str, betrag: str = "-500,00"):
    k = client.post("/bankkonten", json={"name": "RM-Konto"}).json()["id"]
    roh = f"Buchungstag;Betrag;Name;Verwendungszweck\n{buchungstag};{betrag};TEST-Bank;Rate\n".encode()
    files = {"datei": ("a.csv", roh, "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files)
    return client.get("/bankumsaetze", params={"bankkonto_id": k}).json()[0]["id"]


def test_ratenmonat_im_bankabgleich_dezemberrate_am_02_01(client, darlehen):
    u = bankumsatz(client, "02.01.2027")
    client.post(f"/bankumsaetze/{u}/zuordnungen",
                json={"anteile": [{"ziel": "darlehensrate", "darlehen_id": darlehen, "ratenmonat": "2026-12-01"}]})
    ist = client.get(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen").json()
    assert len(ist) == 1
    z = ist[0]
    # Bankreferenz, Betrag und Zahlungsdatum unverändert; Ratenmonat = Dezember
    assert (z["datum"], z["ratenmonat"], z["betrag"], z["quelle"], z["bank_zuordnung_id"]) == ("2027-01-02", "2026-12-01", 500.0, "bank", z["bank_zuordnung_id"])
    assert z["bank_zuordnung_id"] is not None
    dez = client.get(f"/finanzierung/darlehen/{darlehen}/ist-plan", params={"jahr": 2026}).json()
    m = {x["monat"]: x for x in dez["monate"]}
    assert (m["2026-12-01"]["plan_rate"], m["2026-12-01"]["ist"], m["2026-12-01"]["differenz"]) == (500.0, 500.0, 0.0)
    assert dez["summe_ist"] == 500.0
    # Im Januar 2027 ist die Rate im Soll/Ist nicht sichtbar; der Abfluss bleibt am Zahlungsdatum (Bankumsatz)
    jan = client.get(f"/finanzierung/darlehen/{darlehen}/ist-plan", params={"jahr": 2027}).json()
    assert {x["monat"]: x for x in jan["monate"]}["2027-01-01"]["anzahl"] == 0
    umsatz = client.get(f"/bankumsaetze/{u}").json()
    assert umsatz["buchungstag"] == "2027-01-02" and umsatz["betrag"] == -500.0
    # Ratenmonat nur beim Ziel darlehensrate, und nur als Monatserster
    u2 = bankumsatz(client, "03.01.2027")
    assert client.post(f"/bankumsaetze/{u2}/zuordnungen", json={
        "anteile": [{"ziel": "darlehensrate", "darlehen_id": darlehen, "ratenmonat": "2026-12-15"}]}).status_code == 422
    assert client.post(f"/bankumsaetze/{u2}/zuordnungen", json={
        "anteile": [{"ziel": "darlehen_auszahlung", "darlehen_id": darlehen, "ratenmonat": "2026-12-01"}]}).status_code == 422


def test_ratenmonat_nachtraeglich_geaendert(client, darlehen):
    u = bankumsatz(client, "02.01.2027")
    client.post(f"/bankumsaetze/{u}/zuordnungen", json={"anteile": [{"ziel": "darlehensrate", "darlehen_id": darlehen}]})
    z = client.get(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen").json()[0]
    assert z["ratenmonat"] is None
    jan = client.get(f"/finanzierung/darlehen/{darlehen}/ist-plan", params={"jahr": 2027}).json()
    assert {x["monat"]: x for x in jan["monate"]}["2027-01-01"]["ist"] == 500.0
    r = client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"ratenmonat": "2026-12-01"}).json()
    assert (r["datum"], r["ratenmonat"], r["betrag"]) == ("2027-01-02", "2026-12-01", 500.0)
    dez = client.get(f"/finanzierung/darlehen/{darlehen}/ist-plan", params={"jahr": 2026}).json()
    m = {x["monat"]: x for x in dez["monate"]}
    assert (m["2026-12-01"]["ist"], m["2026-12-01"]["differenz"]) == (500.0, 0.0)
    jan = client.get(f"/finanzierung/darlehen/{darlehen}/ist-plan", params={"jahr": 2027}).json()
    assert {x["monat"]: x for x in jan["monate"]}["2027-01-01"]["anzahl"] == 0
    audit = client.get("/audit/ereignisse", params={"quelle": "darlehenszahlungen", "quelle_id": z["id"]}).json()
    assert any("Ratenmonat" in e["begruendung"] for e in audit)


def test_planaufteilung_beim_ratenmonat_wechsel_neu_aus_plan(client, darlehen):
    z = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={"datum": "2026-02-01", "betrag": 500}).json()
    r = client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"aus_plan": True}).json()
    assert (r["aufteilung"], r["zinsen"], r["tilgung"]) == ("plan", 250.0, 250.0)
    r = client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"ratenmonat": "2026-03-01"}).json()
    assert (r["ratenmonat"], r["aufteilung"]) == ("2026-03-01", "plan")
    assert r["zinsen"] == r["plan_zinsen"] and r["tilgung"] == r["plan_tilgung"]  # neu aus dem Plan des März
    assert r["zinsen"] != 250.0


def test_manuelle_aufteilung_bleibt_mit_hinweis(client, darlehen):
    z = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen",
                    json={"datum": "2026-02-01", "betrag": 500, "zinsen": 240, "tilgung": 260}).json()
    assert z["aufteilung"] == "manuell"
    r = client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"ratenmonat": "2026-03-01"}).json()
    assert (r["ratenmonat"], r["aufteilung"], r["zinsen"], r["tilgung"]) == ("2026-03-01", "manuell", 240.0, 260.0)
    assert r["hinweis"] and "manuelle Aufteilung" in r["hinweis"].lower() or (r["hinweis"] or "").startswith("Manuelle")
    audit = client.get("/audit/ereignisse", params={"quelle": "darlehenszahlungen", "quelle_id": z["id"]}).json()
    assert any("Ratenmonat" in e["begruendung"] for e in audit)


def test_dscr_ratenabdeckung_nach_ratenmonat(db_session):
    db = db_session
    i = Immobilie(name="RM-Objekt", adresse="Testweg")
    db.add(i)
    db.flush()
    d = Darlehen(immobilie_id=i.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000, art="annuitaet",
                 laufzeit_beginn=date(2025, 12, 1), zinssatz=2, rate=250)
    db.add(d)
    db.flush()
    for monat in range(1, 12):
        db.add(DarlehensZahlung(darlehen_id=d.id, datum=date(2026, monat, 1), betrag=250,
                               quelle="manuell", erstellt_am=datetime(2026, monat, 1)))
    # Dezemberrate am 02.01.2027 abgebucht, Ratenmonat Dezember 2026
    db.add(DarlehensZahlung(darlehen_id=d.id, datum=date(2027, 1, 2), ratenmonat=date(2026, 12, 1), betrag=250,
                           quelle="bank", erstellt_am=datetime(2027, 1, 2)))
    db.flush()
    r = berechnen(db, heute=date(2027, 1, 31))
    j26 = next(x for x in r["dscr"] if x["jahr"] == 2026)
    j27 = next(x for x in r["dscr"] if x["jahr"] == 2027)
    assert j26["kapitaldienst"] == 3000  # alle 12 Ratenmonate 2026 gedeckt, auch Dezember
    assert j27["kapitaldienst"] is None  # Januar 2027 erwartet, aber keine Rate zugeordnet
    # Ohne Ratenmonat wäre Dezember 2026 offen (nur Zahlungsdatum 2027 zählen)
    db.query(DarlehensZahlung).filter(DarlehensZahlung.datum == date(2027, 1, 2)).update({"ratenmonat": None})
    db.flush()
    j26 = next(x for x in berechnen(db, heute=date(2027, 1, 31))["dscr"] if x["jahr"] == 2026)
    assert j26["kapitaldienst"] is None


def test_zahlung_am_abloesetag_hat_keine_planrate_auch_mit_rate_im_selben_monat(db_session):
    """07.12.2026: Ohne gewählten Ratenmonat gilt für die Ablösung das Zahlungsdatum. Vorher fiel eine Zahlung am
    Ablösetag auf die Planrate vom Monatsersten zurück (datumsabhängiger Fehler in test_objektaenderungen)."""
    from datetime import date
    from app.models import Darlehen, Immobilie
    from app.models_extensions import DarlehensZahlung
    from app.services import darlehen_ist as di

    o = Immobilie(name="TEST-Ablösung", adresse="Weg 1")
    db_session.add(o)
    db_session.flush()
    d = Darlehen(immobilie_id=o.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000, laufzeit_beginn=date(2025, 1, 1),
                 art="annuitaet", zinssatz=3.5, rate=730, abgeloest_am=date(2025, 6, 18))
    db_session.add(d)
    db_session.flush()
    assert di.plan_monat(d, date(2025, 6, 1)) is not None  # Junirate vom 01.06. liegt vor der Ablösung
    am_ablosetag = DarlehensZahlung(darlehen_id=d.id, datum=date(2025, 6, 18), betrag=730)
    assert di.plan_monat(d, di.monat_der(am_ablosetag), tag=di.stichtag(am_ablosetag)) is None
    als_junirate = DarlehensZahlung(darlehen_id=d.id, datum=date(2025, 6, 18), betrag=730, ratenmonat=date(2025, 6, 1))
    assert di.plan_monat(d, di.monat_der(als_junirate), tag=di.stichtag(als_junirate)) is not None
