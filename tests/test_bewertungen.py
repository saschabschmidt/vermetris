"""Bewertungen und gemeinsame Beleihung (5.1)."""
from datetime import date

from app.services.finanzierung import beleihung


def _objekt_mit_kauf(client, kaufpreis=400000):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1"}).json()["id"]
    client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": kaufpreis, "einheit_ids": [e]})
    client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 300000, "restschuld": 200000})
    return o


def _kpi(client, o):
    return next(x for x in client.get("/finanzierung/kpis/portfolio").json()["pro_objekt"] if x["immobilie_id"] == o)


def test_bewertung_crud_und_wertbasis(client):
    o = _objekt_mit_kauf(client)
    assert _kpi(client, o)["wert_basis"] == 400000 and _kpi(client, o)["ltv"] == 0.5
    r = client.post("/bewertungen", json={"immobilie_id": o, "datum": "2024-06-01", "methode": "gutachten", "betrag": 500000, "quelle": "Gutachter X"})
    assert r.status_code == 201, r.text
    bid = r.json()["id"]
    client.post("/bewertungen", json={"immobilie_id": o, "datum": "2099-01-01", "methode": "schaetzung", "betrag": 900000})  # Zukunft zählt nicht
    k = _kpi(client, o)
    assert (k["wert_basis"], k["ltv"], k["bewertung_datum"], k["bewertung_methode"]) == (500000, 0.4, "2024-06-01", "gutachten")
    assert [b["datum"] for b in client.get("/bewertungen", params={"immobilie_id": o}).json()] == ["2099-01-01", "2024-06-01"]
    assert client.put(f"/bewertungen/{bid}", json={"immobilie_id": o, "datum": "2024-06-01", "methode": "bank", "betrag": 250000}).status_code == 200
    assert _kpi(client, o)["ltv"] == 0.8
    assert client.delete(f"/bewertungen/{bid}").status_code == 204
    assert _kpi(client, o)["wert_basis"] == 400000
    assert client.post("/bewertungen", json={"immobilie_id": o, "datum": "2024-06-01", "methode": "irgendwas", "betrag": 1}).status_code == 422
    assert client.post("/bewertungen", json={"immobilie_id": 9999, "datum": "2024-06-01", "methode": "bank", "betrag": 1}).status_code == 422


def test_beleihung_stichtag_und_bankbericht(client, db_session):
    o = _objekt_mit_kauf(client)
    client.post("/bewertungen", json={"immobilie_id": o, "datum": "2024-06-01", "methode": "gutachten", "betrag": 500000})
    assert beleihung(db_session, o, date(2024, 5, 31)).quelle == "kaufpreis"
    b = beleihung(db_session, o, date(2024, 6, 1))
    assert (b.quelle, float(b.wert_basis), b.ltv) == ("bewertung", 500000.0, 0.4)
    r = client.get(f"/reports/immobilien/{o}/bank")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_restschuld_fehlt_ergibt_hinweis(client):
    o = client.post("/immobilien/", json={"name": "Ohne", "adresse": "B"}).json()["id"]
    client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "TEST-TEST-Sparkasse", "ursprungsbetrag": 100000})
    k = _kpi(client, o)
    assert k["restschuld"] is None and k["ltv"] is None
    assert any("TEST-TEST-Sparkasse" in h for h in k["hinweise"])
    gesamtes = client.get("/finanzierung/kpis/portfolio").json()["portfolio"]
    assert gesamtes["restschuld"] is None and gesamtes["ltv"] is None


def test_unbekannte_restschuld_entwertet_nicht_bekannte_werte(client, db_session):
    """Null ist unbekannt, nicht schuldenfrei: auch bei gemischten Daten."""
    o = _objekt_mit_kauf(client)
    client.post("/finanzierung/darlehen", json={
        "immobilie_id": o, "kreditgeber": "Zweite Bank", "ursprungsbetrag": 50000
    })
    b = beleihung(db_session, o, date.today())
    assert b.restschuld == 200000  # bekannte Teilsumme bleibt intern nachvollziehbar
    assert not b.restschuld_vollstaendig
    assert b.restschuld_anzeige is None
    assert b.ltv is None
    k = _kpi(client, o)
    assert k["restschuld"] is None and k["ltv"] is None

    from app.models import Immobilie
    from app.services.kennzahlen import objekt_kennzahlen
    erg = objekt_kennzahlen(db_session, db_session.get(Immobilie, o), 2025, date(2025, 12, 31), "wert")
    assert erg["eigenkapital"] is None and erg["ek_rendite"] is None


def test_restschuld_null_in_bank_pdf(client):
    o = client.post("/immobilien/", json={"name": "Banktest", "adresse": "B"}).json()["id"]
    client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank ohne Saldo", "ursprungsbetrag": 100000})
    # Berichte bleiben generierbar, aber dürfen keine erfundene Schuldensumme berechnen.
    pdf = client.get(f"/reports/immobilien/{o}/bank")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
