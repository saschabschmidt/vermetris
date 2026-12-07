"""Abgleich, Übersichten, Schreiben, Dokumentordner bei mehreren Vertragsparteien.

Nur synthetische TEST-Daten (siehe tests/TESTDATEN.md). Die Abnahmefälle 1 und 2 sind direkt in diesem Test beschrieben.
"""
import json
from datetime import date

from app.models import Mietvertrag
from app.services import vertragsparteien

CSV_KOPF = "Buchungstag;Betrag;Name;IBAN;Verwendungszweck;Saldo nach Buchung\n"


def _einheit(client, bezeichnung="TEST-WE 1"):
    o = client.post("/immobilien/", json={"name": "TEST-Haus MM4", "adresse": "TEST-Weg 1", "bundesland": "NW"}).json()["id"]
    return client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": bezeichnung}).json()["id"]


def _mieter(client, vorname, nachname):
    return client.post("/miete/mieter", json={"vorname": vorname, "nachname": nachname}).json()["id"]


def _vertrag(client, einheit_id, parteien, start="2026-01-01", ende="2026-12-31", kaltmiete=800):
    r = client.post("/miete/vertraege", json={
        "einheit_id": einheit_id, "startdatum": start, "enddatum": ende,
        "parteien": parteien, "erste_kondition": {"kaltmiete": kaltmiete},
    })
    assert r.status_code == 201, r.text
    return r.json()


def _konto_import(client, zeilen):
    k = client.post("/bankkonten", json={"name": "TEST-Konto MM4"}).json()["id"]
    roh = (CSV_KOPF + "".join(z + "\n" for z in zeilen)).encode()
    files = {"datei": ("umsatz.csv", roh, "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    r = client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files)
    assert r.status_code in (200, 201), r.text
    umsaetze = {(u["buchungstag"], u["betrag"]): u for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}
    return k, umsaetze


def _vorschlaege(client, umsatz_id):
    return client.get(f"/bankumsaetze/{umsatz_id}/vorschlaege").json()


def test_abnahmefall_1_vorschlag_ueber_zweite_partei(client, db_session):
    """Abnahmefall 1: Ehepaar TEST-Muster (Anna, Ben; Ben Reihenfolge 2) – Umsatz mit Gegenseite
    „TEST-Ben TEST-Muster“ ergibt einen Mietvorschlag für diesen Vertrag."""
    e = _einheit(client)
    anna = _mieter(client, "TEST-Anna", "TEST-Muster")
    ben = _mieter(client, "TEST-Ben", "TEST-Muster")
    v = _vertrag(client, e, [{"mieter_id": anna}, {"mieter_id": ben}])
    assert [p["reihenfolge"] for p in v["parteien"]] == [1, 2]
    assert v["parteien"][1]["mieter_id"] == ben
    _, umsaetze = _konto_import(client, ["05.01.2026;800,00;TEST-Ben TEST-Muster;;Miete;1.600,00"])
    u = umsaetze[("2026-01-05", 800.0)]["id"]
    vs = _vorschlaege(client, u)
    treffer = [x for x in vs if x.get("mietvertrag_id") == v["id"]]
    assert treffer, f"kein Vorschlag für Vertrag {v['id']}: {vs}"
    assert treffer[0]["ziel"] == "mietzahlung"
    assert "Name der Gegenseite enthält eine Vertragspartei" in treffer[0]["gruende"]


def test_vorschlag_ausgetretene_partei_nur_im_fenster(client, db_session):
    """Eine ausgetretene Partei zählt, solange ihr Zeitraum (auf die Vertragslaufzeit begrenzt)
    das Fenster [Buchungstag-62, Buchungstag+31] berührt: 15.07.2026 ja, 15.10.2026 nein."""
    e = _einheit(client)
    a = _mieter(client, "TEST-V", "TEST-A")
    c = _mieter(client, "TEST-V", "TEST-C")
    v = _vertrag(client, e, [{"mieter_id": a}, {"mieter_id": c}])
    partei_c = next(p["id"] for p in v["parteien"] if p["mieter_id"] == c)
    r = client.post(f"/miete/vertraege/{v['id']}/parteien/{partei_c}/austritt",
                    json={"austritt": "2026-06-30", "austritt_notiz": "TEST-Austritt C zum 30.06.2026"})
    assert r.status_code == 200, r.text
    _, umsaetze = _konto_import(client, [
        "15.07.2026;800,00;TEST-C;;Miete;800,00",
        "15.10.2026;800,00;TEST-C;;Miete;1.600,00",
    ])
    vs_juli = _vorschlaege(client, umsaetze[("2026-07-15", 800.0)]["id"])
    assert any(x.get("mietvertrag_id") == v["id"] and "Name der Gegenseite enthält eine Vertragspartei" in x["gruende"] for x in vs_juli), vs_juli
    vs_okt = _vorschlaege(client, umsaetze[("2026-10-15", 800.0)]["id"])
    assert not any(x.get("mietvertrag_id") == v["id"] for x in vs_okt), vs_okt


def _wg_vertrag(client, db_session):
    """Abnahmefall 2: WG TEST-A/B/C ab 01.01.2026; C Austritt 30.06.2026, D Eintritt 01.07.2026."""
    e = _einheit(client)
    ids = {n: _mieter(client, "TEST-V", n) for n in ("TEST-A", "TEST-B", "TEST-C", "TEST-D")}
    v = _vertrag(client, e, [{"mieter_id": ids[n]} for n in ("TEST-A", "TEST-B", "TEST-C")])
    partei_c = next(p for p in v["parteien"] if p["mieter_id"] == ids["TEST-C"])
    r = client.post(f"/miete/vertraege/{v['id']}/parteien/{partei_c['id']}/austritt",
                    json={"austritt": "2026-06-30", "austritt_notiz": "TEST-Austritt C zum 30.06.2026"})
    assert r.status_code == 200, r.text
    r = client.post(f"/miete/vertraege/{v['id']}/parteien",
                    json={"mieter_id": ids["TEST-D"], "eintritt": "2026-07-01", "eintritt_notiz": "TEST-Eintritt D zum 01.07.2026"})
    assert r.status_code == 201, r.text
    return e, v["id"]


def test_abnahmefall_2_banktabelle_3_stichtag(client, db_session):
    """Abnahmefall 2: Banktabelle 3 nennt alle Parteien am Stichtag (Vollnamen, „ / “ verbunden)."""
    e, _vid = _wg_vertrag(client, db_session)
    frueh = client.get("/banktabellen/vorschau", params={"stichtag": "2026-03-31", "einheit_ids": [e]}).json()
    spaet = client.get("/banktabellen/vorschau", params={"stichtag": "2026-07-31", "einheit_ids": [e]}).json()
    assert frueh["adressen"][0]["mieter"] == "TEST-V TEST-A / TEST-V TEST-B / TEST-V TEST-C"
    assert spaet["adressen"][0]["mieter"] == "TEST-V TEST-A / TEST-V TEST-B / TEST-V TEST-D"


def test_namen_vertrag_auf_laufzeit_begrenzt(client, db_session):
    """Namen_vertrag begrenzt den Tag auf die Vertragslaufzeit (vor Beginn → startdatum, nach Ende → enddatum)."""
    _e, vid = _wg_vertrag(client, db_session)
    db_session.expire_all()
    vertrag = db_session.get(Mietvertrag, vid)
    assert vertragsparteien.namen_vertrag(vertrag, date(2025, 12, 31)) == "TEST-V TEST-A / TEST-V TEST-B / TEST-V TEST-C"
    assert vertragsparteien.namen_vertrag(vertrag, date(2026, 3, 31)) == "TEST-V TEST-A / TEST-V TEST-B / TEST-V TEST-C"
    assert vertragsparteien.namen_vertrag(vertrag, date(2026, 7, 31)) == "TEST-V TEST-A / TEST-V TEST-B / TEST-V TEST-D"
    assert vertragsparteien.namen_vertrag(vertrag, date(2027, 6, 1)) == "TEST-V TEST-A / TEST-V TEST-B / TEST-V TEST-D"
