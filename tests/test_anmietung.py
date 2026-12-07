"""Anmietung zur Untervermietung – mit oder ohne späteren Erwerb,
ein Hauptmietvertrag über mehrere Einheiten. Nur synthetische TEST-Daten."""
from datetime import date

from app.models import Einheit, Erwerb, Immobilie
from app.services import anmietung as svc
from app.services.kategorien import grundkategorie


def _bestand(db):
    o = Immobilie(name="TEST-Mietshaus", adresse="Weg 1")
    db.add(o)
    db.flush()
    whg = Einheit(immobilie_id=o.id, typ="Wohnung", bezeichnung="WE 3")
    garage = Einheit(immobilie_id=o.id, typ="Garage", bezeichnung="G 1")
    db.add_all([whg, garage])
    db.commit()
    return o, whg, garage


def _anmieten(client, *einheiten, beginn="2025-01-01", **extra):
    r = client.post("/anmietungen", json={"hauptvermieter": "TEST-Hauptvermieter", "beginn": beginn,
                                          "einheiten": [{"einheit_id": e} for e in einheiten], **extra})
    return r


def test_ohne_kauf_zwei_einheiten(client, db_session):
    _, whg, garage = _bestand(db_session)
    r = _anmieten(client, whg.id, garage.id, kaution=1500, ortsuebliche_miete=900)
    assert r.status_code == 201, r.text
    a = r.json()
    assert [e["bezeichnung"] for e in a["einheiten"]] == ["WE 3", "G 1"]
    assert all(e["bis"] is None and not e["durch_erwerb"] for e in a["einheiten"])
    assert a["hinweise"] == []
    assert svc.angemietet(db_session, whg.id, date(2030, 1, 1), date(2030, 12, 31))  # läuft ohne Kauf weiter
    assert not svc.angemietet(db_session, whg.id, date(2024, 1, 1), date(2024, 12, 31))
    assert [x["id"] for x in client.get("/anmietungen", params={"einheit_id": garage.id}).json()] == [a["id"]]


def test_spaeterer_kauf_nur_der_wohnung(client, db_session):
    _, whg, garage = _bestand(db_session)
    a = _anmieten(client, whg.id, garage.id).json()
    erwerb = Erwerb(datum=date(2026, 7, 1), kaufpreis=150000, bezeichnung="Kauf WE 3")
    db_session.add(erwerb)
    db_session.flush()
    whg.erwerb_id = erwerb.id
    db_session.commit()
    gelesen = client.get("/anmietungen").json()[0]
    whg_z, garage_z = gelesen["einheiten"]
    assert (whg_z["bis"], whg_z["durch_erwerb"]) == ("2026-06-30", True)
    assert (garage_z["bis"], garage_z["durch_erwerb"]) == (None, False)  # Garage bleibt angemietet
    assert any("01.07.2026" in h and "regelt der Vertrag" in h for h in gelesen["hinweise"])
    assert not svc.angemietet(db_session, whg.id, date(2026, 7, 1), date(2026, 12, 31))
    assert svc.angemietet(db_session, garage.id, date(2026, 7, 1), date(2026, 12, 31))
    # mieten_ab laut Notarvertrag geht dem Übergang vor
    erwerb.mieten_ab = date(2026, 8, 1)
    db_session.commit()
    assert client.get("/anmietungen").json()[0]["einheiten"][0]["bis"] == "2026-07-31"
    assert a["id"] == gelesen["id"]


def test_pruefungen(client, db_session):
    _, whg, garage = _bestand(db_session)
    assert _anmieten(client, whg.id, whg.id).status_code == 422
    assert _anmieten(client, whg.id, beginn="2025-01-01", ende="2024-12-31").status_code == 422
    assert client.post("/anmietungen", json={"hauptvermieter": "  ", "beginn": "2025-01-01",
                                             "einheiten": [{"einheit_id": whg.id}]}).status_code == 422
    assert _anmieten(client, whg.id).status_code == 201
    doppelt = _anmieten(client, whg.id, beginn="2025-06-01")
    assert doppelt.status_code == 409 and "schon angemietet" in doppelt.json()["detail"]
    # schon vor Beginn erworben → keine Anmietung möglich
    erwerb = Erwerb(datum=date(2020, 1, 1), kaufpreis=10000)
    db_session.add(erwerb)
    db_session.flush()
    garage.erwerb_id = erwerb.id
    db_session.commit()
    r = _anmieten(client, garage.id)
    assert r.status_code == 422 and "gehört dir" in r.json()["detail"]


def test_aendern_loeschen_und_einheit_geschuetzt(client, db_session):
    _, whg, garage = _bestand(db_session)
    a = _anmieten(client, whg.id, garage.id).json()
    r = client.put(f"/anmietungen/{a['id']}", json={"hauptvermieter": "TEST-Neu", "beginn": "2025-01-01",
                                                   "einheiten": [{"einheit_id": whg.id}, {"einheit_id": garage.id, "ende": "2025-06-30"}]})
    assert r.status_code == 200, r.text
    assert r.json()["einheiten"][1]["bis"] == "2025-06-30"
    assert not svc.angemietet(db_session, garage.id, date(2025, 7, 1), date(2025, 12, 31))
    assert client.delete(f"/einheiten/{garage.id}").status_code == 409
    assert client.delete(f"/anmietungen/{a['id']}").status_code == 204
    assert client.get("/anmietungen").json() == []
    assert client.delete(f"/einheiten/{garage.id}").status_code == 204


def test_kategorie_hauptmiete():
    k = grundkategorie("hauptmiete")
    assert k is not None and not k.umlagefaehig and "Untervermietung" in k.steuergruppe


def test_kategorie_nur_mit_anmietung_angeboten(client, db_session):
    def schluessel():
        return {k["schluessel"] for k in client.get("/ausgaben/kategorien").json()["grund"]}

    assert "hauptmiete" not in schluessel()
    _, whg, _ = _bestand(db_session)
    assert _anmieten(client, whg.id).status_code == 201
    assert "hauptmiete" in schluessel()
