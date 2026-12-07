"""Mietkonditionen-API (Plan-Schritt 2.1): lesen, anlegen, ändern, löschen, prüfen."""
from datetime import date

import pytest

from app.models import Einheit, Immobilie, Mieter, Mietvertrag


@pytest.fixture()
def vertrag(db_session):
    immo = Immobilie(name="Test", adresse="Testweg 1")
    db_session.add(immo)
    db_session.commit()
    einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", flaeche=50.0)
    mieter = Mieter(vorname="Max", nachname="Mustermann")
    db_session.add_all([einheit, mieter])
    db_session.commit()
    v = Mietvertrag(einheit_id=einheit.id, mieter_id=mieter.id, startdatum=date(2023, 4, 1), enddatum=date(2028, 3, 31))
    db_session.add(v)
    db_session.commit()
    return v


def _anlegen(client, vertrag_id, ab, bis=None, query="", **betraege):
    body = {"mietvertrag_id": vertrag_id, "gueltig_ab": ab, "gueltig_bis": bis}
    body.update(betraege or {"kaltmiete": 590.0, "nk_vorauszahlung": 170.0})
    return client.post(f"/miete/kondition{query}", json=body)


def test_vertrag_ohne_miete_brutto_anlegen(client, db_session):
    immo = Immobilie(name="T", adresse="W")
    db_session.add(immo)
    db_session.commit()
    einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", flaeche=50.0)
    mieter = Mieter(vorname="A", nachname="B")
    db_session.add_all([einheit, mieter])
    db_session.commit()
    r = client.post("/miete/vertraege", json={"einheit_id": einheit.id, "mieter_id": mieter.id, "startdatum": "2026-01-01"})
    assert r.status_code == 201
    assert r.json()["miete_brutto"] is None


def test_anlegen_und_lesen_sortiert(client, vertrag):
    assert _anlegen(client, vertrag.id, "2025-04-01", kaltmiete=620.0, nk_vorauszahlung=180.0, stellplatzmiete=45.0).status_code == 201
    assert _anlegen(client, vertrag.id, "2023-04-01", "2025-03-31").status_code == 201
    r = client.get(f"/miete/vertraege/{vertrag.id}/konditionen")
    assert r.status_code == 200
    assert [k["gueltig_ab"] for k in r.json()] == ["2023-04-01", "2025-04-01"]


def test_lesen_unbekannter_vertrag_404(client):
    assert client.get("/miete/vertraege/999/konditionen").status_code == 404
    assert _anlegen(client, 999, "2025-01-01").status_code == 404


@pytest.mark.parametrize("ab,bis,betraege,meldung", [
    ("2025-05-01", "2025-04-30", {"kaltmiete": 500.0}, "vor „Gültig ab“"),
    ("2025-05-01", None, {"kaltmiete": None, "nk_vorauszahlung": None, "stellplatzmiete": None}, "Mindestens ein Betrag"),
    ("2025-05-01", None, {"kaltmiete": -1.0}, "nicht negativ"),
    ("2023-03-01", None, {"kaltmiete": 500.0}, "vor dem Vertragsbeginn"),
    ("2028-05-01", None, {"kaltmiete": 500.0}, "nach dem Vertragsende"),
    ("2027-01-01", "2028-12-31", {"kaltmiete": 500.0}, "endet nach dem Vertragsende"),
])
def test_ungueltige_kondition_422(client, vertrag, ab, bis, betraege, meldung):
    r = _anlegen(client, vertrag.id, ab, bis, **betraege)
    assert r.status_code == 422
    assert meldung in r.json()["detail"]


def test_ueberlappung_wird_abgelehnt(client, vertrag):
    assert _anlegen(client, vertrag.id, "2023-04-01").status_code == 201  # unbefristet
    r = _anlegen(client, vertrag.id, "2025-04-01")
    assert r.status_code == 422
    assert "Überschneidet sich" in r.json()["detail"]
    assert len(client.get(f"/miete/vertraege/{vertrag.id}/konditionen").json()) == 1


def test_vorherige_beenden_auf_wunsch(client, vertrag):
    assert _anlegen(client, vertrag.id, "2023-04-01").status_code == 201
    r = _anlegen(client, vertrag.id, "2025-04-01", query="?vorherige_beenden=true", kaltmiete=620.0)
    assert r.status_code == 201
    konditionen = client.get(f"/miete/vertraege/{vertrag.id}/konditionen").json()
    assert [(k["gueltig_ab"], k["gueltig_bis"]) for k in konditionen] == [
        ("2023-04-01", "2025-03-31"),
        ("2025-04-01", None),
    ]


def test_aendern_und_ueberlappung_beim_aendern(client, vertrag):
    alt = _anlegen(client, vertrag.id, "2023-04-01", "2025-03-31").json()
    neu = _anlegen(client, vertrag.id, "2025-04-01").json()

    r = client.patch(f"/miete/konditionen/{neu['id']}", json={"nk_vorauszahlung": 195.0})
    assert r.status_code == 200
    assert r.json()["nk_vorauszahlung"] == 195.0

    r = client.patch(f"/miete/konditionen/{alt['id']}", json={"gueltig_bis": None})
    assert r.status_code == 422
    assert "Überschneidet sich" in r.json()["detail"]


def test_aendern_unbekannt_404_und_vertrag_nicht_aenderbar(client, vertrag):
    assert client.patch("/miete/konditionen/999", json={"kaltmiete": 1.0}).status_code == 404
    k = _anlegen(client, vertrag.id, "2023-04-01").json()
    assert client.patch(f"/miete/konditionen/{k['id']}", json={"mietvertrag_id": 2}).status_code == 422


def test_loeschen(client, vertrag):
    k = _anlegen(client, vertrag.id, "2023-04-01").json()
    assert client.delete(f"/miete/konditionen/{k['id']}").status_code == 204
    assert client.get(f"/miete/vertraege/{vertrag.id}/konditionen").json() == []
    assert client.delete(f"/miete/konditionen/{k['id']}").status_code == 404
