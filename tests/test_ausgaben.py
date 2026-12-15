"""Ausgaben, Kategorien und Buchungsjournal."""


def _objekt(client, name="Haus"):
    return client.post("/immobilien/", json={"name": name, "adresse": "A", "bundesland": "NW"}).json()["id"]


def test_kategorien(client):
    k = client.get("/ausgaben/kategorien").json()
    grund = {x["schluessel"]: x for x in k["grund"]}
    assert grund["grundsteuer"]["umlagefaehig"] is True
    assert grund["weg_ruecklage"]["werbungskosten"] is False
    r = client.post("/ausgaben/kategorien", json={"grundkategorie": "instandhaltung", "name": "Heizungswartung"})
    assert r.status_code == 201
    assert client.post("/ausgaben/kategorien", json={"grundkategorie": "gibtsnicht", "name": "x"}).status_code == 422


def test_hausgeld_aufgeteilt_und_summe(client):
    o = _objekt(client)
    r = client.post("/ausgaben", json={
        "datum": "2026-03-01", "bezahlt_am": "2026-03-01", "lieferant": "WEG Lindenhof", "immobilie_id": o,
        "leistung_von": "2026-03-01", "leistung_bis": "2026-03-31",
        "positionen": [
            {"kategorie": "hausgeld_umlagefaehig", "betrag": 180},
            {"kategorie": "hausgeld_nicht_umlagefaehig", "betrag": 45.5},
            {"kategorie": "weg_ruecklage", "betrag": 60},
        ]})
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["summe"] == 285.5
    assert [p["umlagefaehig"] for p in a["positionen"]] == [True, False, False]


def test_pruefungen(client):
    o, anderes = _objekt(client), _objekt(client, "B")
    e = client.post("/einheiten/", json={"immobilie_id": anderes, "typ": "Wohnung"}).json()["id"]
    basis = {"datum": "2026-03-01", "immobilie_id": o, "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]}
    assert client.post("/ausgaben", json={**basis, "einheit_id": e}).status_code == 422
    assert client.post("/ausgaben", json={**basis, "positionen": []}).status_code == 422
    assert client.post("/ausgaben", json={**basis, "positionen": [{"kategorie": "x", "betrag": 1}]}).status_code == 422
    assert client.post("/ausgaben", json={**basis, "positionen": [{"kategorie": "instandhaltung", "betrag": 0}]}).status_code == 422
    assert client.post("/ausgaben", json={**basis, "leistung_von": "2026-02-01", "leistung_bis": "2026-01-01"}).status_code == 422


def _beleg(client, typ, ziel_id, inhalt):
    r = client.post("/dokumente", data={"objekt_typ": typ, "objekt_id": ziel_id, "kategorie": "rechnung"},
                    files={"datei": ("TEST-Beleg.pdf", b"%PDF-1.4\n%" + inhalt + b"\n%%EOF\n", "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_beleg_muss_zum_objekt_gehoeren(client, db_session):
    """Review #47: Ein neu gewählter Beleg eines anderen Objekts wird abgelehnt, alte Verknüpfungen bleiben bearbeitbar."""
    from app.models import Ausgabe

    o, anderes = _objekt(client), _objekt(client, "B")
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    eigener = _beleg(client, "einheit", e, b"TEST-eigen")
    fremder = _beleg(client, "immobilie", anderes, b"TEST-fremd")
    basis = {"datum": "2026-03-01", "immobilie_id": o, "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]}
    r = client.post("/ausgaben", json={**basis, "dokument_id": fremder})
    assert r.status_code == 422 and "anderen Objekt" in r.text
    r = client.post("/ausgaben", json={**basis, "dokument_id": eigener})
    assert r.status_code == 201, r.text
    pfad = f"/ausgaben/{r.json()['id']}"
    assert client.patch(pfad, json={"dokument_id": fremder}).status_code == 422
    # Altbestand mit fremdem Beleg: andere Felder bleiben änderbar.
    a = db_session.get(Ausgabe, r.json()["id"])
    a.dokument_id = fremder
    db_session.commit()
    assert client.patch(pfad, json={"beschreibung": "TEST-geändert"}).status_code == 200


def test_aendern_offen_filter_loeschen(client):
    o = _objekt(client)
    a = client.post("/ausgaben", json={"datum": "2026-03-01", "immobilie_id": o, "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]}).json()
    assert [x["id"] for x in client.get("/ausgaben", params={"offen": True}).json()] == [a["id"]]
    r = client.patch(f"/ausgaben/{a['id']}", json={"bezahlt_am": "2026-03-10", "positionen": [{"kategorie": "instandhaltung", "betrag": 120, "umlagefaehig": False}]})
    assert r.json()["summe"] == 120.0
    assert client.get("/ausgaben", params={"offen": True}).json() == []
    assert client.delete(f"/ausgaben/{a['id']}").status_code == 204


def test_journal(client):
    o = _objekt(client)
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "M", "nachname": "TEST-Becker"}).json()["id"]
    v = client.post("/miete/vertraege", json={"einheit_id": e, "mieter_id": m, "startdatum": "2026-01-01", "erste_kondition": {"kaltmiete": 600}}).json()["id"]
    client.post("/miete/zahlungen", json={"mietvertrag_id": v, "datum": "2026-03-03", "betrag": 600})
    client.post("/ausgaben", json={"datum": "2026-03-01", "bezahlt_am": "2026-03-15", "immobilie_id": o, "lieferant": "Stadtwerke",
                                  "positionen": [{"kategorie": "grundsteuer", "betrag": 90}]})
    client.post("/ausgaben", json={"datum": "2026-03-20", "immobilie_id": o, "positionen": [{"kategorie": "instandhaltung", "betrag": 50}]})  # unbezahlt
    j = client.get("/buchungen", params={"von": "2026-03-01", "bis": "2026-03-31"}).json()
    assert [(b["art"], b["betrag"]) for b in j] == [("miete", 600.0), ("ausgabe", -90.0)]
    assert client.get("/buchungen", params={"von": "2026-03-01", "bis": "2026-03-31", "immobilie_id": o + 99}).json() == []
