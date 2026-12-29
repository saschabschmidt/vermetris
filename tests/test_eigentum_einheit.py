"""Eigentum je Einheit: Prüfregeln mit Brüchen, Auswertung je Eigentümer."""

import pytest


def _stamm(client, einheiten=1):
    o = client.post("/immobilien/", json={"name": "Lindenhof", "adresse": "A"}).json()["id"]
    ids = [client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": f"WE {i + 1}"}).json()["id"] for i in range(einheiten)]
    m = client.post("/miete/mieter", json={"vorname": "M.", "nachname": "TEST-Becker"}).json()["id"]
    v = client.post("/miete/vertraege", json={"einheit_id": ids[0], "mieter_id": m, "startdatum": "2025-01-01", "erste_kondition": {"kaltmiete": 1000}}).json()["id"]
    a = client.post("/eigentum/eigentuemer", json={"name": "Anna"}).json()["id"]
    b = client.post("/eigentum/eigentuemer", json={"name": "Ben"}).json()["id"]
    return o, ids, v, a, b


def _anteil(client, einheiten, eid, anteil, ab, bis=None):
    return client.post("/eigentum/anteile", json={"einheit_ids": einheiten, "eigentuemer_id": eid, "anteil": anteil, "gueltig_ab": ab, "gueltig_bis": bis})


def test_pruefregeln(client):
    o, (we,), _, a, b = _stamm(client)
    r = _anteil(client, [we], a, "3/5", "2025-01-01")
    assert r.status_code == 201, r.text
    assert (r.json()[0]["anteil"], r.json()[0]["prozent"]) == ("3/5", 60.0)
    r = _anteil(client, [we], b, "1/2", "2025-01-01")
    assert r.status_code == 422 and "Mehr als das Ganze" in r.json()["detail"]
    assert _anteil(client, [we], a, "1/10", "2025-06-01").status_code == 422  # Überlappung beim selben Eigentümer
    for falsch in ("0", "3/2", "50 %", "1/0"):
        assert _anteil(client, [we], b, falsch, "2025-01-01").status_code == 422
    assert _anteil(client, [we], b, "2/5", "2025-01-01", "2024-12-31").status_code == 422
    aid = _anteil(client, [we], b, "2/5", "2025-01-01").json()[0]["id"]
    assert client.patch(f"/eigentum/anteile/{aid}", json={"anteil": "1/2"}).status_code == 422
    assert client.patch(f"/eigentum/anteile/{aid}", json={"gueltig_bis": "2025-06-30"}).status_code == 200
    assert _anteil(client, [we], b, "2/5", "2025-07-01").status_code == 201
    assert len(client.get(f"/eigentum/immobilien/{o}/anteile").json()) == 3


def test_anlegen_fuer_mehrere_einheiten_alles_oder_nichts(client):
    o, (we1, we2), _, a, b = _stamm(client, einheiten=2)
    assert _anteil(client, [we2], b, "1", "2025-01-01").status_code == 201
    r = _anteil(client, [we1, we2], a, "1/2", "2025-01-01")
    assert r.status_code == 422 and "WE 2" in r.json()["detail"]
    assert [x["einheit_id"] for x in client.get(f"/eigentum/immobilien/{o}/anteile").json()] == [we2]


def test_auswertung_taggenau_und_steuer_je_eigentuemer(client):
    o, ids, v, a, b = _stamm(client, einheiten=2)
    _anteil(client, ids, a, "1", "2025-01-01", "2025-06-30")
    _anteil(client, ids, a, "1/2", "2025-07-01")
    _anteil(client, ids, b, "1/2", "2025-07-01")
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    for f in [f for f in konto["forderungen"] if f["monat"].startswith("2025")]:
        tag = f["monat"][:8] + "05"
        zid = client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": tag, "betrag": f["betrag"], "art": "miete"}).json()["id"]
        client.post(f"/miete/zahlungen/{zid}/zuordnungen", json=[{"forderung_id": f["id"], "betrag": f["betrag"]}])
    d = client.get("/eigentum/eigentuemer-auswertung", params={"jahr": 2025}).json()
    je = {e["name"]: e for e in d["eigentuemer"]}
    anteil_a = (181 * 1 + 184 * 0.5) / 365
    anteil_b = 184 * 0.5 / 365
    assert je["Anna"]["objekte"][0]["anteil"] == pytest.approx(anteil_a)
    assert je["Anna"]["einnahmen"] == pytest.approx(12000 * anteil_a, abs=0.01)
    assert je["Ben"]["einnahmen"] == pytest.approx(12000 * anteil_b, abs=0.01)
    assert "vereinfachte wirtschaftliche Modellverteilung" in d["hinweise"][0]
    # Mehrere Beteiligte ohne bestätigten Zurechnungskreis -> nur Hinweis, Zahlen bleiben.
    assert len(d["hinweise"]) == 2 and "Steuerliche Zuordnung nicht geklärt" in d["hinweise"][1]
    assert je["Anna"]["steuer_ergebnis"] is not None

    s = client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025, "eigentuemer_id": b}).json()
    assert s["einnahmen_summe"] == pytest.approx(12000 * anteil_b, abs=0.01) and "Anteil Ben" in s["name"]
    assert any("keine steuerliche Einzelzuordnung" in h for h in s["hinweise"])
    assert client.get("/steuer/aufstellung/pdf", params={"immobilie_id": o, "jahr": 2025, "eigentuemer_id": b}).status_code == 200
    fremd = client.post("/eigentum/eigentuemer", json={"name": "Carla"}).json()["id"]
    assert client.get("/steuer/aufstellung", params={"immobilie_id": o, "jahr": 2025, "eigentuemer_id": fremd}).status_code == 422
    assert client.get(f"/reports/immobilien/{o}/bank").status_code == 200


def _ausgabe(client, objekt, betrag, einheit=None):
    r = client.post("/ausgaben", json={"datum": "2025-03-01", "bezahlt_am": "2025-03-01", "immobilie_id": objekt, "einheit_id": einheit,
                                       "positionen": [{"kategorie": "instandhaltung", "betrag": betrag}]})
    assert r.status_code == 201, r.text


def test_gemischtes_eigentum_rechnet_je_einheit(client):
    """Beträge einer Einheit gehen nur an deren Eigentümer, gemeinsame nach Miteigentumsanteilen."""
    o, (we1, we2), _, a, b = _stamm(client, einheiten=2)
    _anteil(client, [we1], a, "1", "2025-01-01")
    _anteil(client, [we2], a, "1/2", "2025-01-01")
    _anteil(client, [we2], b, "1/2", "2025-01-01")
    _ausgabe(client, o, 100, we1)
    _ausgabe(client, o, 200, we2)

    def auswertung():
        d = client.get("/eigentum/eigentuemer-auswertung", params={"jahr": 2025}).json()
        return {e["name"]: e for e in d["eigentuemer"]}, d["hinweise"]

    # Ohne MEA: Werte der Einheiten, kein Anteil am Objekt und kein steuerlicher Modellwert
    je, hinweise = auswertung()
    assert (je["Anna"]["ausgaben"], je["Ben"]["ausgaben"]) == (200, 100)
    assert (je["Anna"]["cashflow"], je["Ben"]["cashflow"]) == (-200, -100)
    assert je["Ben"]["objekte"][0]["anteil"] is None and je["Ben"]["steuer_ergebnis"] is None
    assert any("unterschiedliche Eigentümer" in h and "der steuerliche Modellwert fehlt." in h for h in hinweise)

    # Gemeinsame Kosten bleiben ohne MEA außen vor und werden genannt
    _ausgabe(client, o, 1000)
    je, hinweise = auswertung()
    assert (je["Anna"]["ausgaben"], je["Ben"]["ausgaben"]) == (200, 100)
    assert any("gemeinsame Beträge des Hauses" in h for h in hinweise)

    # Mit MEA 3:1: Ben trägt ein Achtel der gemeinsamen Kosten, weiter nichts von WE 1
    for einheit, mea in ((we1, 750), (we2, 250)):
        assert client.patch(f"/einheiten/{einheit}", json={"mea_zaehler": mea, "mea_nenner": 1000}).status_code == 200
    je, hinweise = auswertung()
    assert (je["Anna"]["ausgaben"], je["Ben"]["ausgaben"]) == (1075, 225)
    assert je["Ben"]["objekte"][0]["anteil"] == pytest.approx(0.125)
    assert not any("MEA" in h for h in hinweise)


def test_gemischtes_eigentum_nennt_einheit_mit_luecke(client):
    o, (we1, we2), _, a, b = _stamm(client, einheiten=2)
    _anteil(client, [we1], a, "1", "2025-01-01")
    _anteil(client, [we2], b, "1/2", "2025-01-01")
    h = client.get("/eigentum/eigentuemer-auswertung", params={"jahr": 2025}).json()["hinweise"]
    assert any("WE 2" in x and "nur 50,0 %" in x for x in h) and not any("WE 1" in x for x in h)


def test_hinweis_bei_unvollstaendiger_zuordnung(client):
    o, ids, _, a, _ = _stamm(client)
    client.post("/immobilien/", json={"name": "Ohne Eigentümer", "adresse": "B"})
    o2 = client.post("/immobilien/", json={"name": "Ohne Eigentümer 2", "adresse": "C"}).json()["id"]
    client.post("/einheiten/", json={"immobilie_id": o2, "typ": "Wohnung"})
    _anteil(client, ids, a, "1/2", "2025-01-01")
    h = client.get("/eigentum/eigentuemer-auswertung", params={"jahr": 2025}).json()["hinweise"]
    assert any("nur 50,0 %" in x for x in h) and any("Ohne Eigentümer 2" in x for x in h)


def test_eigentuemer_mit_anteil_wird_nicht_geloescht(client):
    _, ids, _, a, _ = _stamm(client)
    _anteil(client, ids, a, "1", "2025-01-01")
    assert client.delete(f"/eigentum/eigentuemer/{a}").status_code == 409
