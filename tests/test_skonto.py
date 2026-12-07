"""Skonto bei Ausgaben (Entscheidung 02.12.2026): Verteilung, Validierung, PATCH, Bankzuordnung."""
import json
from datetime import date
from decimal import Decimal

import pytest

from app.models import Darlehen
from app.models_extensions import DarlehensBelastung


CSV = """Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID
06.01.2026;-98,00;Reparatur GmbH;Reparatur R-1;T-1
07.01.2026;-100,00;Reparatur GmbH;Reparatur R-2;T-2
"""


def _objekt(client, name="Haus"):
    return client.post("/immobilien/", json={"name": name, "adresse": "A", "bundesland": "NW"}).json()["id"]


def _ausgabe(client, o, betraege=(100.0, 33.33, 66.67), skonto=None, **extra):
    body = {"datum": "2026-03-01", "immobilie_id": o,
            "positionen": [{"kategorie": "instandhaltung", "betrag": b} for b in betraege]}
    if skonto is not None:
        body["skonto"] = skonto
    body.update(extra)
    r = client.post("/ausgaben", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_skonto_verteilung_exakt_mit_rundungsrest(client):
    """2 % Skonto auf drei Positionen (200,00 € Rechnungssumme): Summe der Kürzungen exakt 4,00 €."""
    o = _objekt(client)
    a = _ausgabe(client, o, skonto=4.00)
    assert a["skonto"] == 4.0
    assert a["rechnungssumme"] == 200.0
    assert a["summe"] == 196.0
    assert [p["rechnungsbetrag"] for p in a["positionen"]] == [100.0, 33.33, 66.67]
    # Verteilung nach dem größten Rest: 2,00 / 0,67 / 1,33
    assert [p["betrag"] for p in a["positionen"]] == [98.0, 32.66, 65.34]
    assert sum(p["betrag"] for p in a["positionen"]) == 196.0


def test_skonto_validierung(client, db_session):
    o = _objekt(client)
    basis = {"datum": "2026-03-01", "immobilie_id": o, "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]}
    # Skonto >= Rechnungssumme
    assert client.post("/ausgaben", json={**basis, "skonto": 100}).status_code == 422
    assert client.post("/ausgaben", json={**basis, "skonto": 150}).status_code == 422
    # negatives Skonto
    assert client.post("/ausgaben", json={**basis, "skonto": -1}).status_code == 422
    # nicht ausschließlich positive Positionen
    r = client.post("/ausgaben", json={**basis, "skonto": 5, "positionen": [
        {"kategorie": "instandhaltung", "betrag": 100}, {"kategorie": "sonstiges", "betrag": -20}]})
    assert r.status_code == 422 and "positiv" in r.json()["detail"]
    # Teilausgabe einer Ausgabengruppe
    e1 = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung"}).json()["id"]
    e2 = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE 2"}).json()["id"]
    gruppe = client.post("/ausgabengruppen", json={
        "bezeichnung": "TEST-Gruppe", "datum": "2026-03-01", "grundlage": "bescheid", "gesamtbetrag": "100.00",
        "teile": [{"einheit_id": e1, "kategorie": "grundsteuer", "betrag": "60.00"},
                  {"einheit_id": e2, "kategorie": "grundsteuer", "betrag": "40.00"}],
    }).json()
    teil = next(a for a in client.get("/ausgaben").json() if a["gruppe_id"] == gruppe["id"])
    assert client.patch(f"/ausgaben/{teil['id']}", json={"skonto": 5}).status_code == 422
    # Ausgabe einer Darlehensbelastung (bestehende Sperre _belastung_sperren)
    a = _ausgabe(client, o, betraege=(100,))
    darlehen = Darlehen(immobilie_id=o, kreditgeber="Bank", ursprungsbetrag=10000)
    db_session.add(darlehen)
    db_session.flush()
    db_session.add(DarlehensBelastung(darlehen_id=darlehen.id, datum=date(2026, 3, 1), betrag=10, art="gebuehr", ausgabe_id=a["id"]))
    db_session.commit()
    assert client.patch(f"/ausgaben/{a['id']}", json={"skonto": 5}).status_code in (409, 422)


def test_skonto_entfernen(client):
    o = _objekt(client)
    a = _ausgabe(client, o, skonto=4.00)
    r = client.patch(f"/ausgaben/{a['id']}", json={"skonto": 0})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["skonto"] is None
    assert a["summe"] == 200.0 and a["rechnungssumme"] == 200.0
    assert all(p["rechnungsbetrag"] is None and p["betrag"] == rb
               for p, rb in zip(a["positionen"], (100.0, 33.33, 66.67)))


def test_patch_positionen_behaelt_skonto(client):
    """Update der Positionen ohne skonto bei bestehendem Skonto: Skonto bleibt und wird neu verteilt."""
    o = _objekt(client)
    a = _ausgabe(client, o, skonto=4.00)
    r = client.patch(f"/ausgaben/{a['id']}", json={"positionen": [
        {"kategorie": "instandhaltung", "betrag": 150}, {"kategorie": "sonstiges", "betrag": 50}]})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["skonto"] == 4.0
    assert a["rechnungssumme"] == 200.0 and a["summe"] == 196.0
    assert [p["betrag"] for p in a["positionen"]] == [147.0, 49.0]


def test_skonto_aendern_auf_bestehender_ausgabe(client):
    o = _objekt(client)
    a = _ausgabe(client, o, skonto=4.00)
    r = client.patch(f"/ausgaben/{a['id']}", json={"skonto": 2.00})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["skonto"] == 2.0 and a["summe"] == 198.0 and a["rechnungssumme"] == 200.0


def test_audit_schnappschuss_mit_skonto_und_rechnungsbetraegen(client):
    """PATCH mit Skonto-Änderung hinterlässt im vorher-Snapshot altes Skonto und alte Rechnungsbeträge."""
    o = _objekt(client)
    a = _ausgabe(client, o, skonto=4.00)
    r = client.patch(f"/ausgaben/{a['id']}", json={"skonto": 2.00})
    assert r.status_code == 200, r.text
    audit = client.get("/audit/ereignisse", params={"quelle": "ausgaben", "quelle_id": a["id"]}).json()
    aenderung = next(e for e in audit if e["aktion"] == "korrigiert")
    assert aenderung["vorher"]["skonto"] == "4.00"
    assert [p["rechnungsbetrag"] for p in aenderung["vorher"]["positionen"]] == ["100.00", "33.33", "66.67"]
    assert aenderung["nachher"]["skonto"] == 2.0


def test_patch_darf_bestaetigte_bankzuordnungen_nicht_uebersteigen(client, umsatz):
    """PATCH, der die Positionssumme unter die zugeordneten Bankzahlungen drückt, wird mit 422 abgelehnt."""
    o = _objekt(client)
    a = _ausgabe(client, o, betraege=(100.0,), datum="2026-01-05")
    assert client.get(f"/ausgaben/{a['id']}").json()["bankzugeordnet"] is False
    r = client.post(f"/bankumsaetze/{umsatz['T-2']}/zuordnungen",
                    json={"anteile": [{"ziel": "ausgabe", "ausgabe_id": a["id"]}]})
    assert r.status_code == 201, r.text
    assert client.get(f"/ausgaben/{a['id']}").json()["bankzugeordnet"] is True
    r = client.patch(f"/ausgaben/{a['id']}", json={"skonto": 5})
    assert r.status_code == 422 and "Bankzahlungen" in r.json()["detail"]
    r = client.patch(f"/ausgaben/{a['id']}", json={"positionen": [{"kategorie": "instandhaltung", "betrag": 90}]})
    assert r.status_code == 422 and "Bankzahlungen" in r.json()["detail"]
    assert client.patch(f"/ausgaben/{a['id']}", json={"beschreibung": "Notiz"}).status_code == 200


@pytest.fixture()
def umsatz(client):
    k = client.post("/bankkonten", json={"name": "Giro"}).json()["id"]
    files = {"datei": ("a.csv", CSV.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    return {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def test_skonto_ueber_bankzuordnung_und_storno(client, umsatz):
    o = _objekt(client)
    a = _ausgabe(client, o, betraege=(100.0,), datum="2026-01-05")
    # unzulässig: Anteil == Positionssumme
    r = client.post(f"/bankumsaetze/{umsatz['T-2']}/zuordnungen", json={
        "anteile": [{"ziel": "ausgabe", "ausgabe_id": a["id"], "skonto_uebernehmen": True}]})
    assert r.status_code == 422
    # zulässig: 98,00 € von 100,00 € → Skonto 2,00 €
    r = client.post(f"/bankumsaetze/{umsatz['T-1']}/zuordnungen", json={
        "anteile": [{"ziel": "ausgabe", "ausgabe_id": a["id"], "skonto_uebernehmen": True}]})
    assert r.status_code == 201, r.text
    a = client.get(f"/ausgaben/{a['id']}").json()
    assert a["skonto"] == 2.0 and a["summe"] == 98.0 and a["rechnungssumme"] == 100.0
    assert a["positionen"][0]["rechnungsbetrag"] == 100.0 and a["positionen"][0]["betrag"] == 98.0
    assert a["bezahlt_am"] == "2026-01-06"
    audit = client.get("/audit/ereignisse", params={"quelle": "ausgaben", "quelle_id": a["id"]}).json()
    assert any("Skonto bei Bankzuordnung übernommen" in e["begruendung"] for e in audit)
    # unzulässig: bereits bestätigte Bankzuordnung bzw. bereits Skonto vorhanden
    r = client.post(f"/bankumsaetze/{umsatz['T-2']}/zuordnungen", json={
        "anteile": [{"ziel": "ausgabe", "ausgabe_id": a["id"], "skonto_uebernehmen": True, "betrag": 2}]})
    assert r.status_code == 422
    # Storno setzt das übernommene Skonto zurück
    zid = client.get(f"/bankumsaetze/{umsatz['T-1']}").json()["zuordnungen"][0]["id"]
    s = client.post(f"/bankzuordnungen/{zid}/stornieren", json={"grund": "falsch zugeordnet"})
    assert s.status_code == 200, s.text
    a = client.get(f"/ausgaben/{a['id']}").json()
    assert a["skonto"] is None and a["summe"] == 100.0 and a["bezahlt_am"] is None
    assert a["positionen"][0]["rechnungsbetrag"] is None and a["positionen"][0]["betrag"] == 100.0
    # Audit-Ereignis des Stornos snapshotet das Skonto vor dem Entfernen
    audit = client.get("/audit/ereignisse", params={"quelle": "ausgaben", "quelle_id": a["id"]}).json()
    storno = next(e for e in audit if "Skonto zurückgesetzt" in e["begruendung"])
    assert storno["vorher"]["skonto"] == "2.00"
    assert storno["vorher"]["positionen"][0]["rechnungsbetrag"] == "100.00"
