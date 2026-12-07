"""Kautionskonto (Entscheidung 3.5)."""


def _vertrag(client, kaution=1800, raten=None, kaltmiete=600, start="2026-01-15", anlage=None):
    o = client.post("/immobilien/", json={"name": "H", "adresse": "A", "bundesland": "NW"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "A", "nachname": "B"}).json()["id"]
    body = {"einheit_id": e, "mieter_id": m, "startdatum": start, "kaution": kaution, "erste_kondition": {"kaltmiete": kaltmiete, "nk_vorauszahlung": 150}}
    if raten:
        body["kaution_raten"] = raten
    if anlage:
        body["kaution_anlage"] = anlage
    r = client.post("/miete/vertraege", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_ratenplan_drei_raten(client):
    vid = _vertrag(client, kaution=1000, raten=3)
    k = client.get(f"/miete/vertraege/{vid}/kaution").json()
    assert [(r["faellig_am"], r["betrag"]) for r in k["ratenplan"]] == [("2026-01-15", 333.33), ("2026-02-04", 333.33), ("2026-03-04", 333.34)]
    assert client.patch(f"/miete/vertraege/{vid}", json={"kaution_raten": 4}).status_code == 422


def test_einzahlung_rueckzahlung_bestand(client):
    vid = _vertrag(client, anlage="Mietkautionskonto TEST-TEST-Sparkasse")
    client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-01-15", "betrag": 1800, "art": "kaution"})
    k = client.get(f"/miete/vertraege/{vid}/kaution").json()
    assert (k["eingezahlt"], k["bestand"], k["offen"], k["status"]) == (1800.0, 1800.0, 0.0, "vollstaendig")
    assert k["hinweise"] == []
    r = client.post(f"/miete/vertraege/{vid}/kaution/bewegungen", json={"datum": "2028-12-31", "typ": "zinsen", "betrag": 12.5})
    assert r.json()["bestand"] == 1812.5
    assert client.post(f"/miete/vertraege/{vid}/kaution/bewegungen", json={"datum": "2029-01-31", "typ": "rueckzahlung", "betrag": 5000}).status_code == 422
    client.post(f"/miete/vertraege/{vid}/kaution/bewegungen", json={"datum": "2029-01-31", "typ": "einbehalt", "betrag": 300, "notiz": "Schönheitsreparaturen"})
    k = client.post(f"/miete/vertraege/{vid}/kaution/bewegungen", json={"datum": "2029-01-31", "typ": "rueckzahlung", "betrag": 1512.5}).json()
    assert (k["bestand"], k["status"]) == (0.0, "abgerechnet")
    assert client.delete(f"/miete/kaution/bewegungen/{k['bewegungen'][0]['id']}").status_code == 204


def test_hinweise_obergrenze_und_anlage(client):
    vid = _vertrag(client, kaution=2000, kaltmiete=600)
    hinweise = client.get(f"/miete/vertraege/{vid}/kaution").json()["hinweise"]
    assert any("§ 551 Abs. 1" in h and "1.800,00 €" in h for h in hinweise)
    assert any("Anlage" in h for h in hinweise)


def test_kaution_zahlung_zaehlt_nicht_auf_mietkonto(client):
    vid = _vertrag(client)
    client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-01-15", "betrag": 1800, "art": "kaution"})
    assert client.get(f"/miete/vertraege/{vid}/mietkonto").json()["summen"]["guthaben"] == 0.0
