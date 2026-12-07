"""Bankumsatzimport: Vorschläge, Rücklastschrift, Kontoabgleich und Export."""
import json

import pytest

from app.models import Einheit, Immobilie, Mieter

KOPF = "Buchungstag;Betrag;Name;IBAN;Verwendungszweck;Saldo nach Buchung\n"


@pytest.fixture()
def stamm(db_session):
    immo = Immobilie(name="Abgleichhaus", adresse="Weg 7", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 7")
    m = Mieter(vorname="Max", nachname="TEST-Becker")
    db_session.add_all([e, m])
    db_session.commit()
    return {"immobilie_id": immo.id, "einheit_id": e.id, "mieter_id": m.id}


def _konto(client):
    return client.post("/bankkonten", json={"name": "Mietkonto"}).json()["id"]


def _import(client, k, zeilen):
    roh = (KOPF + "".join(z + "\n" for z in zeilen)).encode()
    files = {"datei": ("a.csv", roh, "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    return client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files)


def _umsaetze(client, k):
    return {(u["buchungstag"], u["betrag"]): u for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def _vertrag(client, stamm):
    r = client.post("/miete/vertraege", json={"einheit_id": stamm["einheit_id"], "mieter_id": stamm["mieter_id"],
                                              "startdatum": "2026-01-01", "erste_kondition": {"kaltmiete": 850}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_vorschlag_miete_dann_iban(client, stamm):
    v = _vertrag(client, stamm)
    k = _konto(client)
    _import(client, k, ["05.01.2026;850,00;Max TEST-Becker;DE89370400440532013000;Miete WE 7;1.850,00",
                        "05.02.2026;850,00;M. B.;DE89370400440532013000;Dauerauftrag;2.700,00"])
    u = _umsaetze(client, k)
    jan, feb = u[("2026-01-05", 850.0)]["id"], u[("2026-02-05", 850.0)]["id"]
    vs = client.get(f"/bankumsaetze/{jan}/vorschlaege").json()
    assert vs[0]["ziel"] == "mietzahlung" and vs[0]["mietvertrag_id"] == v and vs[0]["staerke"] == "hoch"
    # Grund nennt die Vertragspartei (alle Parteien im Zeitfenster werden verglichen)
    assert "Name der Gegenseite enthält eine Vertragspartei" in vs[0]["gruende"] and "Einheit im Verwendungszweck genannt" in vs[0]["gruende"]
    assert client.get("/bankumsaetze", params={"bankkonto_id": k, "status": "zugeordnet"}).json() == []  # Vorschlag bucht nichts
    client.post(f"/bankumsaetze/{jan}/zuordnungen", json={"anteile": [{"ziel": "mietzahlung", "mietvertrag_id": v}]})
    vs = client.get(f"/bankumsaetze/{feb}/vorschlaege").json()  # anderer Name, gleiche IBAN
    # Gesamtmuster "gleicher Betrag" + Einzelziel-Grund werden zusammengeführt, sicher
    assert vs[0]["mietvertrag_id"] == v and vs[0]["sicher"] is True and len(vs[0]["anteile"]) == 1
    assert vs[0]["gruende"][0] == "IBAN wie bei der Buchung vom 05.01.2026 (gleicher Betrag)"
    assert any(g.startswith("IBAN wie bei früherer Zuordnung") for g in vs[0]["gruende"])


def test_vorschlag_ausgabe_und_darlehen(client, stamm):
    a = client.post("/ausgaben", json={"datum": "2026-01-02", "lieferant": "Heizung TEST-Müller", "rechnungsnummer": "R-77",
                                       "immobilie_id": stamm["immobilie_id"], "positionen": [{"kategorie": "instandhaltung", "betrag": 240}]}).json()
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": stamm["immobilie_id"], "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000}).json()
    k = _konto(client)
    _import(client, k, ["06.01.2026;-240,00;Heizung TEST-Müller GmbH;;Rechnung R-77;760,00",
                        "30.01.2026;-512,00;TEST-Bank;;Darlehen 4711;248,00"])
    u = _umsaetze(client, k)
    vs = client.get(f"/bankumsaetze/{u[('2026-01-06', -240.0)]['id']}/vorschlaege").json()
    assert vs[0]["ziel"] == "ausgabe" and vs[0]["ausgabe_id"] == a["id"] and len(vs[0]["gruende"]) == 3
    vs = client.get(f"/bankumsaetze/{u[('2026-01-30', -512.0)]['id']}/vorschlaege").json()
    assert vs[0]["ziel"] == "darlehensrate" and vs[0]["darlehen_id"] == d["id"]


def test_ruecklastschrift(client, stamm):
    """Rücklastschrift macht die Mietzahlung rückgängig; nichts verschwindet spurlos."""
    v = _vertrag(client, stamm)
    k = _konto(client)
    _import(client, k, ["05.01.2026;850,00;Max TEST-Becker;DE89370400440532013000;Miete;1.850,00",
                        "12.01.2026;-850,00;Max TEST-Becker;DE89370400440532013000;RUECKLASTSCHRIFT Miete;1.000,00"])
    u = _umsaetze(client, k)
    gut, rueck = u[("2026-01-05", 850.0)]["id"], u[("2026-01-12", -850.0)]["id"]
    client.post(f"/bankumsaetze/{gut}/zuordnungen", json={"anteile": [{"ziel": "mietzahlung", "mietvertrag_id": v}]})
    vs = client.get(f"/bankumsaetze/{rueck}/vorschlaege").json()
    assert vs[0]["ziel"] == "ruecklastschrift" and vs[0]["bezug_umsatz_id"] == gut
    assert client.post(f"/bankumsaetze/{rueck}/zuordnungen", json={"anteile": [{"ziel": "ruecklastschrift", "bezug_umsatz_id": gut, "betrag": 100}]}).status_code == 422
    r = client.post(f"/bankumsaetze/{rueck}/zuordnungen", json={"anteile": [{"ziel": "ruecklastschrift", "bezug_umsatz_id": gut}]})
    assert r.status_code == 201, r.text
    assert client.get(f"/miete/vertraege/{v}/mietkonto").json()["zahlungen"] == []  # Forderung wieder offen
    g = client.get(f"/bankumsaetze/{gut}").json()
    assert g["status"] == "zugeordnet" and [(z["ziel"], z["status"]) for z in g["zuordnungen"]] == [("mietzahlung", "storniert"), ("zurueckgebucht", "bestaetigt")]
    gegen = g["zuordnungen"][1]["id"]
    assert client.post(f"/bankzuordnungen/{gegen}/stornieren", json={"grund": "falsch"}).status_code == 409
    rz = client.get(f"/bankumsaetze/{rueck}").json()["zuordnungen"][0]["id"]
    client.post(f"/bankzuordnungen/{rz}/stornieren", json={"grund": "doch keine Rücklastschrift"})
    assert client.get(f"/bankumsaetze/{gut}").json()["status"] == "offen"


def test_abgleich_mit_saldo_und_sperre(client, stamm):
    k = _konto(client)
    _import(client, k, ["01.03.2026;100,00;A;;x;1.100,00", "02.03.2026;-50,00;B;;y;1.050,00",
                        "05.03.2026;20,00;C;;z;1.200,00"])  # Lücke: vor 1.200 fehlt ein Umsatz über 130 €
    a = client.get(f"/bankkonten/{k}/abgleich").json()
    assert (a["anzahl"], a["eingang"], a["ausgang"], a["offen_anzahl"]) == (3, 120.0, -50.0, 3)
    assert [x["saldo_vorher_erwartet"] for x in a["saldo_luecken"]] == [1180.0] and a["kann_abschliessen"] is False
    assert a["erster_saldo"] == 1000.0
    assert client.post(f"/bankkonten/{k}/abgleich", json={"bis": "2026-03-02"}).status_code == 409  # offene Umsätze
    for x in client.get("/bankumsaetze", params={"bankkonto_id": k}).json():
        client.post(f"/bankumsaetze/{x['id']}/zuordnungen", json={"anteile": [{"ziel": "privat"}]})
    assert client.post(f"/bankkonten/{k}/abgleich", json={"bis": "2026-03-31"}).status_code == 409  # Saldolücke
    r = client.post(f"/bankkonten/{k}/abgleich", json={"bis": "2026-03-02"})
    assert r.status_code == 200 and r.json()["abgeglichen_bis"] == "2026-03-02"
    x = client.get("/bankumsaetze", params={"bankkonto_id": k, "bis": "2026-03-01"}).json()[0]
    zid = client.get(f"/bankumsaetze/{x['id']}").json()["zuordnungen"][0]["id"]
    assert client.post(f"/bankzuordnungen/{zid}/stornieren", json={"grund": "Test"}).status_code == 409
    assert _import(client, k, ["02.03.2026;7,00;D;;spät;1.057,00"]).status_code == 409
    assert client.post(f"/bankkonten/{k}/abgleich", json={"bis": None}).json()["abgeglichen_bis"] is None


def test_export_csv_ohne_formel(client):
    k = _konto(client)
    _import(client, k, ["01.03.2026;100,00;=HYPERLINK(1);;@x;1.100,00"])
    r = client.get("/bankumsaetze/export.csv", params={"bankkonto_id": k})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    zeilen = r.text.lstrip("﻿").splitlines()
    assert zeilen[0].startswith("Buchungstag;Valuta;Betrag")
    assert "'=HYPERLINK(1)" in zeilen[1] and ";'@x;" in zeilen[1] and "100,00" in zeilen[1]
