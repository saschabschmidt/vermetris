"""Steueraufstellung je Aktenzeichen laut Grundsteuermessbescheid (S-1, 23.11.2026).

Einheitsbezogene Kosten gehören zu ihrem Aktenzeichen; Kosten ohne Einheitsbezug werden als Vorschlag
nach Wohnfläche oder Kaufpreisanteil aufgeteilt.
"""


def _stamm(client):
    o = client.post("/immobilien/", json={"name": "MFH", "adresse": "Weg 1"}).json()["id"]
    we = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE", "flaeche": 80, "grundsteuer_aktenzeichen": "A"}).json()["id"]
    ga = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Garage", "bezeichnung": "Garage", "flaeche": 20, "grundsteuer_aktenzeichen": "B"}).json()["id"]
    for einheit, betrag in ((we, 1000), (None, 500)):
        r = client.post("/ausgaben", json={"datum": "2025-03-01", "bezahlt_am": "2025-03-01", "immobilie_id": o, "einheit_id": einheit,
                                           "positionen": [{"kategorie": "instandhaltung", "betrag": betrag}]})
        assert r.status_code == 201, r.text
    return o, we, ga


def _a(client, o, **params):
    r = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025, **params})
    assert r.status_code == 200, r.text
    return r.json()


def test_je_aktenzeichen_nach_flaeche(client):
    o, we, ga = _stamm(client)
    gesamt = _a(client, o)
    assert gesamt["werbungskosten_summe"] == 1500 and gesamt["auswahl_aktenzeichen"] is None
    assert any("bitte oben das Aktenzeichen wählen" in h for h in gesamt["hinweise"])
    a = _a(client, o, aktenzeichen="A")
    assert a["werbungskosten_summe"] == 1400 and a["anteil_gemeinsame_kosten"] == 0.8 and a["schluessel"] == "flaeche"
    assert a["auswahl_einheiten"] == ["WE"] and "Aktenzeichen A" in a["name"]
    assert any("80,00 %" in h and "Vorschlag" in h for h in a["hinweise"])
    b = _a(client, o, aktenzeichen="B")
    assert b["werbungskosten_summe"] == 100


def test_kaufpreisschluessel_fehlt(client):
    o, we, ga = _stamm(client)
    a = _a(client, o, aktenzeichen="A", schluessel="kaufpreis")
    assert a["werbungskosten_summe"] == 1000 and a["anteil_gemeinsame_kosten"] is None
    assert any("Kaufpreisanteil fehlt" in h for h in a["hinweise"])
    assert any("nicht enthalten" in h and "500,00" in h for h in a["hinweise"])


def test_kaufpreisschluessel(client):
    o, we, ga = _stamm(client)
    client.patch(f"/einheiten/{we}", json={"kaufpreisanteil": 270000})
    client.patch(f"/einheiten/{ga}", json={"kaufpreisanteil": 30000})
    a = _a(client, o, aktenzeichen="A", schluessel="kaufpreis")
    assert a["werbungskosten_summe"] == 1450 and a["anteil_gemeinsame_kosten"] == 0.9


def test_unbekanntes_aktenzeichen_und_export(client):
    o, we, ga = _stamm(client)
    r = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025, "aktenzeichen": "X"})
    assert r.status_code == 422
    csv = client.get("/steuer/aufstellung/csv", params={"immobilie_id": o, "jahr": 2025, "aktenzeichen": "B"})
    assert csv.status_code == 200 and "Aktenzeichen_B" in csv.headers["content-disposition"]
