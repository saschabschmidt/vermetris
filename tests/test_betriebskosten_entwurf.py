"""Vorbelegung „Abrechnung erstellen“ (07.12.2026): Zeitraum, Mietzeit darin, Anschrift, Vorjahreszeilen."""
from datetime import date


def _vertrag(client, start="2025-04-15", ende=None):
    o = client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "Testweg 1, 12345 Teststadt"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 2"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "Tina", "nachname": "TEST-Mieterin"}).json()["id"]
    body = {"einheit_id": e, "mieter_id": m, "startdatum": start, "nebenkosten_art": "vorauszahlung",
            "erste_kondition": {"kaltmiete": 500, "nk_vorauszahlung": 80}}
    if ende:
        body["enddatum"] = ende
    r = client.post("/miete/vertraege", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_entwurf_ohne_vorjahr(client):
    v = _vertrag(client)
    d = client.get(f"/betriebskosten/vertraege/{v}/entwurf").json()
    jahr = date.today().year - 1
    assert (d["von"], d["bis"]) == (f"{jahr}-01-01", f"{jahr}-12-31")  # Kostenzeitraum, nicht Mietbeginn
    if jahr == 2025:
        assert (d["nutzung_von"], d["nutzung_bis"]) == ("2025-04-15", "2025-12-31")
    assert d["empfaengeranschrift"].splitlines() == ["Tina TEST-Mieterin", "Testweg 1", "12345 Teststadt"]
    assert d["positionen"] == [] and d["absender"] == "" and d["vorlage_von"] is None


def test_entwurf_unbekannter_vertrag(client):
    assert client.get("/betriebskosten/vertraege/999999/entwurf").status_code == 404


def test_entwurf_absender_aus_eigentuemern(client):
    """Ohne frühere Abrechnung steht der Name des Vermieters (Eigentümer der Einheit) als Absender."""
    v = _vertrag(client)
    e = client.get(f"/miete/vertraege/{v}").json()["einheit_id"]
    for name in ("Anna TEST-Eigen", "Ben TEST-Eigen"):
        eid = client.post("/eigentum/eigentuemer", json={"name": name}).json()["id"]
        r = client.post("/eigentum/anteile", json={"einheit_ids": [e], "eigentuemer_id": eid, "anteil": "1/2", "gueltig_ab": "2020-01-01"})
        assert r.status_code in (200, 201), r.text
    d = client.get(f"/betriebskosten/vertraege/{v}/entwurf").json()
    assert d["absender"] == "Anna TEST-Eigen und Ben TEST-Eigen"
    assert "WE 2" not in d["empfaengeranschrift"]
