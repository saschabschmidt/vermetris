"""Restschuld und Beleihung je Einheit (Wunsch vom 23.11.2026)."""


def _objekt(client, name="MFH"):
    return client.post("/immobilien/", json={"name": name, "adresse": "Weg 1"}).json()["id"]


def _einheit(client, o, bez, flaeche=None):
    return client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": bez, "flaeche": flaeche}).json()["id"]


def _darlehen(client, o, betrag, **extra):
    r = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "TEST-Bank", "ursprungsbetrag": betrag,
                                                   "restschuld": betrag, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _je_einheit(client):
    return {z["einheit_id"]: z for z in client.get("/finanzierung/kpis/einheiten").json()}


def test_etw_eigenes_darlehen_und_kaufpreis(client):
    o = _objekt(client, "WEG-Haus")
    we1, we2 = _einheit(client, o, "WE 1"), _einheit(client, o, "WE 2")
    erwerb1 = client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": 200000, "einheit_ids": [we1]}).json()["id"]
    client.post("/erwerbe", json={"datum": "2021-01-01", "kaufpreis": 300000, "einheit_ids": [we2]})
    d = _darlehen(client, o, 150000, erwerb_id=erwerb1)
    assert d["einheit_ids"] == [] and d["einheit_ids_wirksam"] == [we1]
    k = _je_einheit(client)
    assert k[we1]["restschuld"] == 150000 and k[we1]["wert_basis"] == 200000 and k[we1]["ltv"] == 0.75
    assert k[we1]["anteilig"] is False and k[we1]["quelle"] == "kaufpreis"
    assert k[we2]["restschuld"] == 0 and k[we2]["darlehen"] == 0 and k[we2]["ltv"] == 0


def test_mfh_ein_darlehen_anteilig_nach_flaeche(client):
    o = _objekt(client)
    a, b = _einheit(client, o, "WE A", 60), _einheit(client, o, "WE B", 40)
    _darlehen(client, o, 100000)
    k = _je_einheit(client)
    assert k[a]["restschuld"] == 60000 and k[b]["restschuld"] == 40000
    assert k[a]["anteilig"] is True and any("Fläche" in h and "Vorschlag" in h for h in k[a]["hinweise"])


def test_ausdrueckliche_zuordnung_und_pruefung(client):
    o, fremd = _objekt(client), _objekt(client, "Anderes")
    a, b = _einheit(client, o, "WE A", 60), _einheit(client, o, "WE B", 40)
    x = _einheit(client, fremd, "WE X")
    d = _darlehen(client, o, 80000, einheit_ids=[b])
    assert d["einheit_ids"] == [b] and d["einheit_ids_wirksam"] == [b]
    k = _je_einheit(client)
    assert k[b]["restschuld"] == 80000 and k[a]["restschuld"] == 0 and k[b]["anteilig"] is False
    r = client.patch(f"/finanzierung/darlehen/{d['id']}", json={"einheit_ids": [x]})
    assert r.status_code == 422
    assert client.patch(f"/finanzierung/darlehen/{d['id']}", json={"einheit_ids": []}).json()["einheit_ids_wirksam"] == [a, b]


def test_bewertung_je_einheit(client):
    o = _objekt(client)
    a, b = _einheit(client, o, "WE A", 50), _einheit(client, o, "WE B", 50)
    fremd = _einheit(client, _objekt(client, "Anderes"), "WE X")
    _darlehen(client, o, 100000)
    assert client.post("/bewertungen", json={"immobilie_id": o, "einheit_id": fremd, "datum": "2024-01-01", "methode": "gutachten", "betrag": 1}).status_code == 422
    client.post("/bewertungen", json={"immobilie_id": o, "einheit_id": a, "datum": "2024-01-01", "methode": "gutachten", "betrag": 250000})
    client.post("/bewertungen", json={"immobilie_id": o, "einheit_id": b, "datum": "2024-01-01", "methode": "portal", "betrag": 150000})
    k = _je_einheit(client)
    assert k[a]["wert_basis"] == 250000 and k[a]["ltv"] == 0.2 and k[a]["quelle"] == "bewertung"
    p = next(x for x in client.get("/finanzierung/kpis/portfolio").json()["pro_objekt"] if x["immobilie_id"] == o)
    assert p["wert_basis"] == 400000 and p["ltv"] == 0.25


def test_objektbewertung_anteilig(client):
    o = _objekt(client)
    a, b = _einheit(client, o, "WE A", 75), _einheit(client, o, "WE B", 25)
    client.post("/bewertungen", json={"immobilie_id": o, "datum": "2024-01-01", "methode": "gutachten", "betrag": 400000})
    k = _je_einheit(client)
    assert k[a]["wert_basis"] == 300000 and k[a]["anteilig"] is True and any("Objektbewertung" in h for h in k[a]["hinweise"])


def test_einheit_mit_bewertung_nicht_still_loeschen(client):
    o = _objekt(client)
    a = _einheit(client, o, "WE A")
    client.post("/bewertungen", json={"immobilie_id": o, "einheit_id": a, "datum": "2024-01-01", "methode": "gutachten", "betrag": 1000})
    assert client.delete(f"/einheiten/{a}").status_code == 409


def test_hinweis_darlehen_auf_aufgeteiltem_objekt(client):
    """Bei aufgeteilten Objekten gibt es eigentlich keine Darlehen auf Objektebene."""
    o = _objekt(client, "WEG")
    a = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 1", "mea_zaehler": 500, "mea_nenner": 1000}).json()["id"]
    b = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 2", "mea_zaehler": 500, "mea_nenner": 1000}).json()["id"]
    d = _darlehen(client, o, 100000)
    assert any("aufgeteilt" in h for h in d["hinweise"])
    assert any("finanzierten Einheiten wählen" in h for h in _je_einheit(client)[a]["hinweise"])
    d = client.patch(f"/finanzierung/darlehen/{d['id']}", json={"einheit_ids": [b]}).json()
    assert d["hinweise"] == []


def test_kein_hinweis_ohne_aufteilung(client):
    o = _objekt(client, "MFH ungeteilt")
    _einheit(client, o, "WE 1", 50), _einheit(client, o, "WE 2", 50)
    assert _darlehen(client, o, 100000)["hinweise"] == []
