"""Mietvertrag mit erster Kondition anlegen (Plan-Schritt 2.4)."""
from datetime import date

import pytest

from app.models import Einheit, Immobilie, Mieter, Mietvertrag
from app.models_extensions import Mietkondition


@pytest.fixture()
def stamm(db_session):
    immo = Immobilie(name="Am Kanal 4", adresse="Am Kanal 4")
    db_session.add(immo)
    db_session.commit()
    einheit = Einheit(immobilie_id=immo.id, typ="Stellplatz", bezeichnung="TG 4")
    mieter = Mieter(vorname="J.", nachname="TEST-Hoffmann")
    db_session.add_all([einheit, mieter])
    db_session.commit()
    return {"einheit_id": einheit.id, "mieter_id": mieter.id}


def test_vertrag_mit_erster_kondition(client, db_session, stamm):
    r = client.post("/miete/vertraege", json={**stamm, "startdatum": "2026-03-01", "kaution": 150, "erste_kondition": {"stellplatzmiete": 50}})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    konds = client.get(f"/miete/vertraege/{vid}/konditionen").json()
    assert [(k["gueltig_ab"], k["gueltig_bis"], k["stellplatzmiete"]) for k in konds] == [("2026-03-01", None, 50.0)]
    assert client.get(f"/miete/vertraege/{vid}").json()["kaution"] == 150


def test_befristeter_vertrag_kondition_endet_mit_vertrag(client, stamm):
    r = client.post("/miete/vertraege", json={**stamm, "startdatum": "2026-03-01", "enddatum": "2027-02-28", "erste_kondition": {"kaltmiete": 400}})
    assert r.status_code == 201
    k = client.get(f"/miete/vertraege/{r.json()['id']}/konditionen").json()[0]
    assert k["gueltig_bis"] == "2027-02-28"


@pytest.mark.parametrize("kondition", [{}, {"kaltmiete": -1}])
def test_ungueltige_kondition_speichert_auch_keinen_vertrag(client, db_session, stamm, kondition):
    r = client.post("/miete/vertraege", json={**stamm, "startdatum": "2026-03-01", "erste_kondition": kondition})
    assert r.status_code == 422
    assert db_session.query(Mietvertrag).count() == 0
    assert db_session.query(Mietkondition).count() == 0


def test_ende_vor_beginn(client, stamm):
    r = client.post("/miete/vertraege", json={**stamm, "startdatum": "2026-03-01", "enddatum": "2026-02-01"})
    assert r.status_code == 422
    assert "vor dem Vertragsbeginn" in r.json()["detail"]


def test_unbekannte_einheit_ergibt_409(client, db_session, stamm):
    r = client.post("/miete/vertraege", json={**stamm, "einheit_id": 999, "startdatum": "2026-03-01", "erste_kondition": {"kaltmiete": 1}})
    assert r.status_code == 409
    assert db_session.query(Mietvertrag).count() == 0


def test_vertrag_ohne_kondition_weiter_moeglich(client, stamm):
    assert client.post("/miete/vertraege", json={**stamm, "startdatum": "2026-03-01"}).status_code == 201


def test_einzelnen_vertrag_lesen_404(client):
    assert client.get("/miete/vertraege/999").status_code == 404


def test_einheit_ohne_flaeche(client, stamm, db_session):
    immo_id = db_session.query(Immobilie).first().id
    r = client.post("/einheiten/", json={"immobilie_id": immo_id, "typ": "Stellplatz", "bezeichnung": "SP 14"})
    assert r.status_code == 201, r.text
    assert r.json()["flaeche"] is None
