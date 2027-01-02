"""Tatsächlich gezahlte Darlehensraten (Ist) getrennt vom Plan, auch aus Bankumsätzen."""
import json

import pytest


@pytest.fixture()
def darlehen(client):
    o = client.post("/immobilien/", json={"name": "Ist-Haus", "adresse": "Weg 6"}).json()["id"]
    d = client.post("/finanzierung/darlehen", json={
        "immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "zinssatz": 3.0, "art": "annuitaet",
        "rate": 500, "laufzeit_beginn": "2026-01-01", "zinsmethode": "30/360"}).json()
    return d["id"]


def test_ist_zahlung_aufteilung_aus_plan(client, darlehen):
    z = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={"datum": "2026-02-01", "betrag": 500}).json()
    assert (z["quelle"], z["zinsen"], z["tilgung"], z["plan_rate"]) == ("manuell", None, None, 500.0)
    assert z["plan_zinsen"] == 250.0 and z["plan_tilgung"] == 250.0
    r = client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"aus_plan": True}).json()
    assert (r["zinsen"], r["tilgung"], r["aufteilung"]) == (250.0, 250.0, "plan")
    assert client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"zinsen": 200, "tilgung": 200}).status_code == 422
    assert client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"zinsen": 200}).status_code == 422
    r = client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"zinsen": 240, "tilgung": 260}).json()
    assert (r["zinsen"], r["aufteilung"]) == (240.0, "manuell")
    audit = client.get("/audit/ereignisse", params={"quelle": "darlehenszahlungen", "quelle_id": z["id"]}).json()
    assert audit  # Änderung einer bestehenden Aufteilung ist protokolliert


def test_ist_plan_vergleich_und_hinweise(client, darlehen):
    client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={"datum": "2026-02-01", "betrag": 500})
    abweichend = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={"datum": "2026-03-01", "betrag": 520}).json()
    assert client.patch(f"/finanzierung/ist-zahlungen/{abweichend['id']}", json={"aus_plan": True}).status_code == 422
    v = client.get(f"/finanzierung/darlehen/{darlehen}/ist-plan", params={"jahr": 2026}).json()
    m = {x["monat"]: x for x in v["monate"]}
    assert (m["2026-02-01"]["plan_rate"], m["2026-02-01"]["ist"], m["2026-02-01"]["differenz"]) == (500.0, 500.0, 0.0)
    assert m["2026-03-01"]["differenz"] == 20.0
    assert v["summe_ist"] == 1020.0
    assert any("weicht die gezahlte Rate vom Plan ab" in h for h in v["hinweise"])
    assert any("Keine Ist-Zahlung erfasst für 04/2026" in h for h in v["hinweise"])
    assert any("ohne Aufteilung" in h for h in v["hinweise"])


def test_ist_aus_bankumsatz_und_schutz(client, darlehen):
    k = client.post("/bankkonten", json={"name": "Darlehenskonto"}).json()["id"]
    roh = "Buchungstag;Betrag;Name;Verwendungszweck\n01.02.2026;-500,00;TEST-Bank;Rate\n".encode()
    files = {"datei": ("a.csv", roh, "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files)
    u = client.get("/bankumsaetze", params={"bankkonto_id": k}).json()[0]["id"]
    d = client.post(f"/bankumsaetze/{u}/zuordnungen", json={"anteile": [{"ziel": "darlehensrate", "darlehen_id": darlehen}]}).json()
    ist = client.get(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen").json()
    assert len(ist) == 1 and ist[0]["quelle"] == "bank" and ist[0]["betrag"] == 500.0 and ist[0]["zinsen"] is None
    assert client.delete(f"/finanzierung/ist-zahlungen/{ist[0]['id']}").status_code == 409
    assert client.delete(f"/finanzierung/darlehen/{darlehen}").status_code == 409
    client.post(f"/bankzuordnungen/{d['zuordnungen'][0]['id']}/stornieren", json={"grund": "falsches Darlehen"})
    assert client.get(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen").json() == []


def test_manuelle_ist_zahlung_loeschen(client, darlehen):
    z = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={"datum": "2026-02-01", "betrag": 500, "zinsen": 250, "tilgung": 250}).json()
    assert z["aufteilung"] == "manuell"
    assert client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={"datum": "2026-02-01", "betrag": 500, "zinsen": 300, "tilgung": 100}).status_code == 422
    assert client.delete(f"/finanzierung/ist-zahlungen/{z['id']}").status_code == 204
    assert client.get(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen").json() == []


def _ist(client, darlehen, **params):
    return client.get(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", params=params).json()


def test_uebernommene_aufteilung_nach_geaenderter_zinsmethode(client, darlehen):
    """Die übernommene Aufteilung ist gespeichert; ändert sich der Plan, weist die Zahlung darauf hin."""
    uebernommen = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={"datum": "2026-02-01", "betrag": 500}).json()
    von_hand = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={
        "datum": "2026-03-01", "betrag": 500, "zinsen": 240, "tilgung": 260}).json()
    assert client.patch(f"/finanzierung/ist-zahlungen/{uebernommen['id']}", json={"aus_plan": True}).json()["aufteilung_veraltet"] is False

    assert client.patch(f"/finanzierung/darlehen/{darlehen}", json={"zinsmethode": "act/365"}).status_code == 200
    z = {x["id"]: x for x in _ist(client, darlehen)}
    # 100.000 € × 3 % × 31 / 365 = 254,79 €
    alt = z[uebernommen["id"]]
    assert (alt["zinsen"], alt["plan_zinsen"], alt["plan_tilgung"], alt["aufteilung_veraltet"]) == (250.0, 254.79, 245.21, True)
    assert z[von_hand["id"]]["aufteilung_veraltet"] is False  # von Hand darf abweichen

    neu = client.patch(f"/finanzierung/ist-zahlungen/{uebernommen['id']}", json={"aus_plan": True}).json()
    assert (neu["zinsen"], neu["tilgung"], neu["aufteilung"], neu["aufteilung_veraltet"]) == (254.79, 245.21, "plan", False)
    assert client.get("/audit/ereignisse", params={"quelle": "darlehenszahlungen", "quelle_id": uebernommen["id"]}).json()


def test_uebernommene_aufteilung_ohne_planrate_ist_veraltet(client, darlehen):
    z = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={"datum": "2026-02-01", "betrag": 500}).json()
    client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"aus_plan": True})
    assert client.patch(f"/finanzierung/darlehen/{darlehen}", json={"erste_rate_am": "2026-04-01"}).status_code == 200
    (gelesen,) = _ist(client, darlehen)
    assert (gelesen["plan_zinsen"], gelesen["aufteilung_veraltet"]) == (None, True)


def test_januarrate_ende_dezember_gezahlt_ist_nicht_veraltet(client, darlehen):
    """Der Ratenmonat liegt nach dem abgefragten Jahr; der Plan muss trotzdem bis dahin reichen."""
    z = client.post(f"/finanzierung/darlehen/{darlehen}/ist-zahlungen", json={
        "datum": "2026-12-30", "betrag": 500, "ratenmonat": "2027-01-01"}).json()
    client.patch(f"/finanzierung/ist-zahlungen/{z['id']}", json={"aus_plan": True})
    (gelesen,) = _ist(client, darlehen, jahr=2026)
    assert gelesen["plan_zinsen"] == gelesen["zinsen"] and gelesen["aufteilung_veraltet"] is False
