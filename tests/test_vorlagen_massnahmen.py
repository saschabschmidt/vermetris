"""Wiederkehrende Kosten und Maßnahmen."""


def _objekt(client):
    return client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]


def test_vorlage_termine_und_abgleich(client):
    o = _objekt(client)
    r = client.post("/vorlagen", json={"bezeichnung": "Grundsteuer", "immobilie_id": o, "turnus": "vierteljaehrlich", "erster_termin": "2026-02-15",
                                      "positionen": [{"kategorie": "grundsteuer", "betrag": 112.5}]})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    termine = client.get("/vorlagen/termine", params={"bis": "2026-12-31"}).json()
    assert [t["termin"] for t in termine] == ["2026-02-15", "2026-05-15", "2026-08-15", "2026-11-15"]
    assert all(t["ausgabe_id"] is None and t["betrag"] == 112.5 for t in termine)
    a = client.post("/ausgaben", json={"datum": "2026-02-15", "bezahlt_am": "2026-02-15", "immobilie_id": o, "vorlage_id": vid, "vorlage_termin": "2026-02-15",
                                      "positionen": [{"kategorie": "grundsteuer", "betrag": 112.5}]}).json()
    termine = client.get("/vorlagen/termine", params={"bis": "2026-12-31"}).json()
    assert termine[0]["ausgabe_id"] == a["id"] and termine[1]["ausgabe_id"] is None
    assert client.delete(f"/vorlagen/{vid}").status_code == 204
    assert client.get(f"/ausgaben/{a['id']}").json()["vorlage_id"] is None


def test_monatlich_am_31(client):
    o = _objekt(client)
    client.post("/vorlagen", json={"bezeichnung": "Hausgeld", "immobilie_id": o, "turnus": "monatlich", "erster_termin": "2026-01-31", "letzter_termin": "2026-04-30",
                                  "positionen": [{"kategorie": "hausgeld_umlagefaehig", "betrag": 180}, {"kategorie": "weg_ruecklage", "betrag": 60}]})
    termine = client.get("/vorlagen/termine", params={"bis": "2026-12-31"}).json()
    assert [t["termin"] for t in termine] == ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]
    assert termine[0]["betrag"] == 240.0


def test_massnahme_mit_angeboten_rechnungen_budget(client):
    o = _objekt(client)
    m = client.post("/massnahmen", json={"titel": "Dachsanierung", "immobilie_id": o, "gemeldet_am": "2026-04-01", "budget": 20000}).json()
    assert m["status"] == "gemeldet"
    client.post(f"/massnahmen/{m['id']}/angebote", json={"anbieter": "Dach GmbH", "gewerk": "Dach", "betrag": 18000, "angenommen": True})
    client.post(f"/massnahmen/{m['id']}/angebote", json={"anbieter": "Teuer AG", "betrag": 25000})
    r = client.patch(f"/massnahmen/{m['id']}", json={"status": "beauftragt"}).json()
    assert r["beauftragt_am"] is not None and r["angenommen_summe"] == 18000.0
    client.post("/ausgaben", json={"datum": "2026-06-01", "immobilie_id": o, "massnahme_id": m["id"], "positionen": [{"kategorie": "instandhaltung", "betrag": 21000}]})
    r = client.get("/massnahmen", params={"immobilie_id": o}).json()[0]
    assert (r["rechnungen_summe"], r["rechnungen_anzahl"]) == (21000.0, 1)
    assert any("Budget" in h for h in r["hinweise"])
    assert client.delete(f"/massnahmen/{m['id']}").status_code == 409
    assert client.patch(f"/massnahmen/{m['id']}", json={"status": "erledigt"}).json()["erledigt_am"] is not None
    assert client.get("/massnahmen", params={"offen": True}).json() == []


def test_massnahme_fremdes_objekt(client):
    o, p = _objekt(client), _objekt(client)
    m = client.post("/massnahmen", json={"titel": "X", "immobilie_id": o, "gemeldet_am": "2026-04-01"}).json()
    r = client.post("/ausgaben", json={"datum": "2026-06-01", "immobilie_id": p, "massnahme_id": m["id"], "positionen": [{"kategorie": "instandhaltung", "betrag": 1}]})
    assert r.status_code == 422
