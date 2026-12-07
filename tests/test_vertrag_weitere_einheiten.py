"""Weitere Einheiten eines Mietvertrags auch aus anderen Objekten (E4b).

Das Backend nimmt weitere_einheit_ids objektübergreifend entgegen (PUT/PATCH und POST,
app/api/miete.py::_weitere_einheiten). Diese Tests halten fest, was mit bereits
gebuchten Forderungen passiert, wenn eine weitere Einheit nachträglich entfernt oder
hinzugefügt wird (Zuordnung der Stellplatzmiete über app/services/mietkonto.py::_einheit_fuer).
"""
import pytest

from app.models import Einheit, Immobilie, Mieter


@pytest.fixture()
def stamm(db_session):
    haus = Immobilie(name="TEST-Haus E4b", adresse="TEST-Straße 1")
    hof = Immobilie(name="TEST-Hof E4b", adresse="TEST-Weg 2")
    db_session.add_all([haus, hof])
    db_session.commit()
    wohnung = Einheit(immobilie_id=haus.id, typ="Wohnung", bezeichnung="TEST-WE 1")
    stellplatz = Einheit(immobilie_id=hof.id, typ="Stellplatz", bezeichnung="TEST-TG 1")
    mieter = Mieter(vorname="TEST-E4b", nachname="Mieterin")
    db_session.add_all([wohnung, stellplatz, mieter])
    db_session.commit()
    return {"wohnung": wohnung.id, "stellplatz": stellplatz.id, "mieter": mieter.id}


def _vertrag_anlegen(client, stamm, weitere=None):
    r = client.post("/miete/vertraege", json={
        "einheit_id": stamm["wohnung"], "mieter_id": stamm["mieter"], "startdatum": "2026-01-01",
        "weitere_einheit_ids": weitere or [],
        "erste_kondition": {"kaltmiete": 500, "stellplatzmiete": 50},
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _forderung(client, vid, monat, typ):
    konto = client.get(f"/miete/vertraege/{vid}/mietkonto").json()
    treffer = [f for f in konto["forderungen"] if f["monat"] == monat and f["typ"] == typ]
    assert len(treffer) == 1, (monat, typ, konto["forderungen"])
    return treffer[0]


def test_put_nimmt_weitere_einheit_aus_anderem_objekt(client, stamm):
    vid = _vertrag_anlegen(client, stamm)
    r = client.put(f"/miete/vertraege/{vid}", json={"weitere_einheit_ids": [stamm["stellplatz"]]})
    assert r.status_code == 200, r.text
    assert r.json()["weitere_einheit_ids"] == [stamm["stellplatz"]]
    assert r.json()["einheit_ids"] == [stamm["wohnung"], stamm["stellplatz"]]
    # Die Haupteinheit zählt nicht doppelt
    r = client.put(f"/miete/vertraege/{vid}", json={"weitere_einheit_ids": [stamm["wohnung"], stamm["stellplatz"]]})
    assert r.status_code == 200
    assert r.json()["weitere_einheit_ids"] == [stamm["stellplatz"]]
    # Unbekannte Einheit bleibt 422
    assert client.put(f"/miete/vertraege/{vid}", json={"weitere_einheit_ids": [999]}).status_code == 422


def test_post_nimmt_weitere_einheit_aus_anderem_objekt(client, stamm):
    vid = _vertrag_anlegen(client, stamm, weitere=[stamm["stellplatz"]])
    v = client.get(f"/miete/vertraege/{vid}").json()
    assert v["weitere_einheit_ids"] == [stamm["stellplatz"]]
    assert v["einheit_ids"] == [stamm["wohnung"], stamm["stellplatz"]]


def test_entfernte_weitere_einheit_gebuchte_forderung_bleibt_zugeordnet(client, stamm):
    vid = _vertrag_anlegen(client, stamm, weitere=[stamm["stellplatz"]])
    # Stellplatzmiete-Forderung für Januar ist dem Stellplatz zugeordnet (anderes Objekt)
    jan = _forderung(client, vid, "2026-01-01", "stellplatzmiete")
    assert jan["einheit_id"] == stamm["stellplatz"]
    # Zahlung und Zuordnung auf die Januar-Stellplatzmiete buchen
    z = client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": "2026-01-05", "betrag": 50, "art": "miete",
        "zuordnungen": [{"forderung_id": jan["id"], "betrag": 50}],
    })
    assert z.status_code == 201, z.text
    # Stellplatz nachträglich entfernen
    r = client.put(f"/miete/vertraege/{vid}", json={"weitere_einheit_ids": []})
    assert r.status_code == 200
    assert r.json()["weitere_einheit_ids"] == []
    # Die gebuchte Forderung bleibt unverändert dem entfernten Stellplatz zugeordnet
    # (kein stiller Wechsel, keine Löschung) und bleibt offen 0.
    jan2 = _forderung(client, vid, "2026-01-01", "stellplatzmiete")
    assert jan2["einheit_id"] == stamm["stellplatz"]
    assert jan2["offen"] == 0.0
    # Unbezahlte Forderungen (hier Februar) ordnet die Sollstellung neu der Haupteinheit zu.
    feb = _forderung(client, vid, "2026-02-01", "stellplatzmiete")
    assert feb["einheit_id"] == stamm["wohnung"]
    assert feb["offen"] == 50.0


def test_hinzugefuegte_weitere_einheit_unbezahlte_forderung_wandert_zum_stellplatz(client, stamm):
    vid = _vertrag_anlegen(client, stamm)
    # Ohne Stellplatz in weiteren Einheiten gehört die Stellplatzmiete der Haupteinheit
    jan = _forderung(client, vid, "2026-01-01", "stellplatzmiete")
    assert jan["einheit_id"] == stamm["wohnung"]
    # Stellplatz aus dem anderen Objekt nachträglich hinzufügen
    r = client.put(f"/miete/vertraege/{vid}", json={"weitere_einheit_ids": [stamm["stellplatz"]]})
    assert r.status_code == 200
    # Unbezahlte Forderungen wechseln auf den Stellplatz, Betrag bleibt gleich
    jan2 = _forderung(client, vid, "2026-01-01", "stellplatzmiete")
    assert jan2["einheit_id"] == stamm["stellplatz"]
    assert jan2["betrag"] == 50.0
    assert jan2["offen"] == 50.0
