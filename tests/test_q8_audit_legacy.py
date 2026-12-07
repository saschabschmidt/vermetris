"""Forderung ist einziger Soll-Datentyp; Storno-Audit bleibt abrufbar."""
from app.models import Forderung
from app.models_extensions import AuditEreignis


def test_legacy_soll_endpunkte_entfernt(client):
    assert client.get("/miete/soll/2025-01-01").status_code == 404
    assert client.post("/miete/soll", json={}).status_code == 404


def test_zugeordnete_zahlung_nur_mit_storno_und_grund(client, db_session):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE1"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "A", "nachname": "B"}).json()["id"]
    v = client.post("/miete/vertraege", json={
        "einheit_id": e, "mieter_id": m, "startdatum": "2025-01-01",
        "erste_kondition": {"kaltmiete": 600}
    }).json()["id"]
    f = client.get(f"/miete/vertraege/{v}/mietkonto").json()["forderungen"]
    januar = next(x for x in f if x["monat"] == "2025-01-01" and x["typ"] == "kaltmiete")
    z = client.post("/miete/zahlungen", json={
        "mietvertrag_id": v, "datum": "2025-01-05", "betrag": 600, "art": "miete"
    }).json()["id"]
    assert client.post(f"/miete/zahlungen/{z}/zuordnungen", json=[{
        "forderung_id": januar["id"], "betrag": 600
    }]).status_code == 201
    assert client.delete(f"/miete/zahlungen/{z}").status_code == 409
    assert client.post(f"/miete/zahlungen/{z}/stornieren", json={"grund": "Bankrueckbuchung"}).status_code == 204
    audit = client.get("/audit/ereignisse", params={"quelle": "zahlungen", "quelle_id": z}).json()
    assert len(audit) == 1
    assert audit[0]["aktion"] == "storniert"
    assert audit[0]["vorher"]["zuordnungen"][0]["forderung_id"] == januar["id"]
    assert audit[0]["vorher"]["betrag"] == "600.00"
    assert audit[0]["akteur_benutzer_id"] is not None
    assert db_session.query(AuditEreignis).filter_by(quelle="zahlungen").count() == 1
    assert db_session.get(Forderung, januar["id"]) is not None


def test_loeschung_ausgabe_hinterlaesst_snapshot(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]
    r = client.post("/ausgaben", json={"immobilie_id": o, "datum": "2025-05-01",
        "bezahlt_am": "2025-05-01",
        "positionen": [{"kategorie": "instandhaltung", "betrag": 250}]})
    assert r.status_code == 201, r.text
    ident = r.json()["id"]
    assert client.delete(f"/ausgaben/{ident}").status_code == 204
    a = client.get("/audit/ereignisse", params={"quelle": "ausgaben", "quelle_id": ident}).json()
    assert len(a) == 1
    assert a[0]["vorher"]["positionen"][0]["betrag"] == "250.00"
