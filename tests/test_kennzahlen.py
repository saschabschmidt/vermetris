"""Rendite-Kennzahlen (5.4) und Bankbericht (5.5)."""
import pytest


def _stamm(client):
    o = client.post("/immobilien/", json={"name": "Lindenhof", "adresse": "A"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1"}).json()["id"]
    client.post("/erwerbe", json={"datum": "2024-10-01", "kaufpreis": 300000, "nebenkosten": 30000, "einheit_ids": [e]})
    client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "Bank", "ursprungsbetrag": 250000, "zinssatz": 3.0,
                                               "laufzeit_beginn": "2025-01-01", "art": "annuitaet", "rate": 1000, "end_zinsbindung": "2034-12-31"})
    m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": "TEST-Becker"}).json()["id"]
    v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2025-01-01", "erste_kondition": {"kaltmiete": 1500}}).json()["id"]
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    for f in [f for f in konto["forderungen"] if f["monat"].startswith("2025")]:
        zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": f["monat"][:8] + "05", "betrag": f["betrag"], "art": "miete"}).json()["id"]
        client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]}])
    client.post("/ausgaben", json={"datum": "2025-03-01", "bezahlt_am": "2025-03-01", "immobilie_id": o, "positionen": [
        {"kategorie": "grundsteuer", "betrag": 400}, {"kategorie": "verwaltung", "betrag": 300},
        {"kategorie": "instandhaltung", "betrag": 1200}, {"kategorie": "weg_ruecklage", "betrag": 600}]})
    return o


def test_rendite_auf_anschaffungskosten(client):
    o = _stamm(client)
    d = client.get("/kennzahlen", params={"jahr": 2025}).json()
    k = d["objekte"][0]
    assert (k["anschaffungskosten"], k["grundlage"], k["eigenkapital"]) == (330000, 330000, 80000)
    assert (k["soll_kaltmiete"], k["einnahmen"], k["bewirtschaftungskosten"]) == (18000, 18000, 2100)
    assert k["kapitaldienst"] == pytest.approx(11000, abs=0.01)
    assert k["cashflow"] == pytest.approx(18000 - 2500 - 11000, abs=0.01)
    assert k["bruttorendite"] == pytest.approx(18000 / 330000)
    assert k["nettorendite"] == pytest.approx(15900 / 330000)
    assert k["kaufpreisfaktor"] == pytest.approx(330000 / 18000)
    assert k["dscr"] == pytest.approx(15900 / 11000, rel=1e-6)
    assert k["ek_rendite"] == pytest.approx(4500 / 80000, rel=1e-4)
    assert k["ek_rendite_mit_tilgung"] == pytest.approx((4500 + k["tilgung"]) / 80000, rel=1e-6)
    assert k["vollstaendiges_jahr"] and d["summe"]["nettorendite"] == pytest.approx(k["nettorendite"])
    assert d["hinweise"] == []

    client.post("/bewertungen", json={"immobilie_id": o, "datum": "2025-06-01", "methode": "gutachten", "betrag": 400000})
    w = client.get("/kennzahlen", params={"jahr": 2025, "basis": "wert"}).json()["objekte"][0]
    assert w["grundlage"] == 400000 and w["bruttorendite"] == pytest.approx(18000 / 400000)
    assert 400000 - 250000 < w["eigenkapital"] < 400000 - 240000  # Wert minus Restschuld Ende 2025


def test_laufendes_jahr_und_fehlende_basis(client):
    o = client.post("/immobilien/", json={"name": "Ohne Kauf", "adresse": "B"}).json()["id"]
    d = client.get("/kennzahlen").json()
    k = next(x for x in d["objekte"] if x["immobilie_id"] == o)
    assert k["bruttorendite"] is None and any("Anschaffungskosten" in h for h in k["hinweise"])
    assert d["summe"]["bruttorendite"] is None and d["hinweise"]


def test_bankberichte(client):
    o = _stamm(client)
    r = client.get("/reports/portfolio/bank", params={"jahr": 2025})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    r = client.get(f"/reports/immobilien/{o}/bank")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
