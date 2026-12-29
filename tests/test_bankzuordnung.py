"""Bankumsatzimport: bestätigte Zuordnung und Storno."""
import json
from datetime import date

import pytest

from app.models import Einheit, Immobilie, Mieter
from app.models_extensions import AuditEreignis
from app.services.mietkonto import naechster_monat

CSV = """Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID
10.01.2026;1000,00;Mieter E;Miete 800 und Kaution 200;T-1
06.01.2026;-79,50;Reparatur GmbH;Reparatur R-1;T-2
11.01.2026;-900,00;Kreditbank;Kreditrate;T-3
13.01.2026;-23,90;Privater Einkauf;Privat;T-4
09.01.2026;1200,00;Mieter C;WE3 und WE4;T-5
08.01.2026;-500,00;Eigenes Konto B;Umbuchung;T-6
05.01.2026;850,00;Mieter A;Miete Januar 2026;T-7
"""


@pytest.fixture()
def stamm(db_session):
    immo = Immobilie(name="Bankhaus", adresse="Weg 9", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    e1, e2 = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 3"), Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 4")
    m1, m2 = Mieter(vorname="C.", nachname="Eins"), Mieter(vorname="C.", nachname="Zwei")
    db_session.add_all([e1, e2, m1, m2])
    db_session.commit()
    return {"immobilie_id": immo.id, "e1": e1.id, "e2": e2.id, "m1": m1.id, "m2": m2.id}


def _vertrag(client, einheit, mieter, kalt):
    r = client.post("/miete/vertraege", json={"einheit_id": einheit, "mieter_id": mieter, "startdatum": "2026-01-01",
                                              "erste_kondition": {"kaltmiete": kalt}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture()
def umsaetze(client):
    k = client.post("/bankkonten", json={"name": "Mietkonto"}).json()["id"]
    files = {"datei": ("a.csv", CSV.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    return {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def _zuordnen(client, umsatz, *anteile):
    return client.post(f"/bankumsaetze/{umsatz}/zuordnungen", json={"anteile": list(anteile)})


def test_miete_und_kaution_aufgeteilt(client, stamm, umsaetze):
    """1.000 € = 800 € Miete + 200 € Kaution, niemals 1.000 € Miete."""
    v = _vertrag(client, stamm["e1"], stamm["m1"], 800)
    r = _zuordnen(client, umsaetze["T-1"], {"ziel": "mietzahlung", "betrag": 800, "mietvertrag_id": v},
                  {"ziel": "kaution", "mietvertrag_id": v})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "zugeordnet" and d["rest"] == 0 and [z["betrag"] for z in d["zuordnungen"]] == [800, 200]
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    mieten = [z for z in konto["zahlungen"] if z["art"] == "miete"]
    assert [z["betrag"] for z in mieten] == [800]
    assert client.get(f"/miete/vertraege/{v}/kaution").json()["eingezahlt"] == 200
    assert _zuordnen(client, umsaetze["T-1"], {"ziel": "privat"}).status_code == 409


def test_zwei_vertraege_und_betragserhaltung(client, stamm, umsaetze):
    """1.200 € für zwei Verträge à 600 €; Überschreitung wird abgelehnt, ohne Teilbuchung."""
    v1, v2 = _vertrag(client, stamm["e1"], stamm["m1"], 600), _vertrag(client, stamm["e2"], stamm["m2"], 600)
    zu_viel = _zuordnen(client, umsaetze["T-5"], {"ziel": "mietzahlung", "betrag": 600, "mietvertrag_id": v1},
                        {"ziel": "mietzahlung", "betrag": 700, "mietvertrag_id": v2})
    assert zu_viel.status_code == 422
    assert client.get(f"/miete/vertraege/{v1}/mietkonto").json()["zahlungen"] == []  # nichts halb gebucht
    r = _zuordnen(client, umsaetze["T-5"], {"ziel": "mietzahlung", "betrag": 600, "mietvertrag_id": v1},
                  {"ziel": "mietzahlung", "mietvertrag_id": v2}).json()
    assert r["status"] == "zugeordnet"
    for v in (v1, v2):
        assert [z["betrag"] for z in client.get(f"/miete/vertraege/{v}/mietkonto").json()["zahlungen"]] == [600]


def test_vorzeichen_und_teilweise(client, stamm, umsaetze):
    v = _vertrag(client, stamm["e1"], stamm["m1"], 850)
    assert _zuordnen(client, umsaetze["T-4"], {"ziel": "mietzahlung", "mietvertrag_id": v}).status_code == 422
    assert _zuordnen(client, umsaetze["T-7"], {"ziel": "ausgabe", "ausgabe_id": 1}).status_code == 422
    d = _zuordnen(client, umsaetze["T-7"], {"ziel": "mietzahlung", "betrag": 500, "mietvertrag_id": v}).json()
    assert d["status"] == "teilweise" and d["rest"] == 350
    assert [u["id"] for u in client.get("/bankumsaetze", params={"status": "teilweise"}).json()] == [umsaetze["T-7"]]


def test_mietmonat_gezielt_waehlen_rest_bleibt_guthaben(client, stamm, umsaetze):
    """Gezielter Mietmonat zuerst, der Rest der Zahlung (50 €)
    bleibt als offenes Guthaben – keine automatische Verteilung auf den ältesten Rückstand."""
    v = _vertrag(client, stamm["e1"], stamm["m1"], 800)
    monat = naechster_monat(date.today()).isoformat()
    r = _zuordnen(client, umsaetze["T-7"], {"ziel": "mietzahlung", "mietvertrag_id": v, "mietmonat": monat})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "zugeordnet"
    zuordnung = r.json()["zuordnungen"][0]
    assert (zuordnung["mietmonate"], zuordnung["mietguthaben"]) == ([monat], 50)
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    offen = {f["monat"]: f["offen"] for f in konto["forderungen"]}
    assert offen["2026-01-01"] == 800  # Januar bleibt vollständig offen (kein automatischer Ausgleich)
    assert offen[monat] == 0
    assert konto["zahlungen"][0]["datum"] == "2026-01-05"


def test_bankmietmonat_korrigieren_und_fehler_atomar(client, stamm, umsaetze):
    v = _vertrag(client, stamm["e1"], stamm["m1"], 1000)
    r = _zuordnen(client, umsaetze["T-1"], {"ziel": "mietzahlung", "mietvertrag_id": v})
    assert r.status_code == 201, r.text
    alt = r.json()["zuordnungen"][0]
    assert alt["mietmonate"] == ["2026-01-01"]
    pfad = f"/bankzuordnungen/{alt['id']}/mietmonat"
    r = client.post(pfad, json={"mietmonat": "2026-02-01"})
    assert r.status_code == 200, r.text
    neu = r.json()["zuordnungen"][0]
    assert (neu["zahlung_id"], neu["betrag"], neu["mietmonate"]) == (alt["zahlung_id"], 1000, ["2026-02-01"])
    for monat in ("2025-12-01", "2026-02-02"):
        assert client.post(pfad, json={"mietmonat": monat}).status_code == 422
    konto = client.get(f"/miete/vertraege/{v}/mietkonto").json()
    assert len(konto["zahlungen"]) == 1
    offen = {f["monat"]: f["offen"] for f in konto["forderungen"]}
    assert (offen["2026-01-01"], offen["2026-02-01"]) == (1000, 0)


def test_vorhandene_ausgabe_verknuepfen_und_storno(client, stamm, umsaetze):
    """Zahlung mit vorhandener Rechnung verknüpfen; keine zweite Ausgabe."""
    a = client.post("/ausgaben", json={"datum": "2026-01-02", "lieferant": "Reparatur GmbH", "immobilie_id": stamm["immobilie_id"],
                                       "positionen": [{"kategorie": "instandhaltung", "betrag": 79.5}]}).json()
    anzahl = len(client.get("/ausgaben").json())
    d = _zuordnen(client, umsaetze["T-2"], {"ziel": "ausgabe", "ausgabe_id": a["id"]}).json()
    assert d["status"] == "zugeordnet"
    assert client.get(f"/ausgaben/{a['id']}").json()["bezahlt_am"] == "2026-01-06"
    assert len(client.get("/ausgaben").json()) == anzahl
    assert client.delete(f"/ausgaben/{a['id']}").status_code == 409  # nur über Storno
    z = d["zuordnungen"][0]["id"]
    assert client.post(f"/bankzuordnungen/{z}/stornieren", json={"grund": ""}).status_code == 422
    s = client.post(f"/bankzuordnungen/{z}/stornieren", json={"grund": "falsche Rechnung"}).json()
    assert s["status"] == "offen" and s["zuordnungen"][0]["status"] == "storniert" and s["zuordnungen"][0]["storno_grund"] == "falsche Rechnung"
    assert client.get(f"/ausgaben/{a['id']}").json()["bezahlt_am"] is None
    assert client.post(f"/bankzuordnungen/{z}/stornieren", json={"grund": "nochmal"}).status_code == 409


def test_neue_ausgabe_aus_umsatz_und_storno(client, stamm, umsaetze):
    d = _zuordnen(client, umsaetze["T-2"], {"ziel": "ausgabe", "ausgabe_neu": {"immobilie_id": stamm["immobilie_id"], "kategorie": "instandhaltung"}}).json()
    a = client.get(f"/ausgaben/{d['zuordnungen'][0]['ausgabe_id']}").json()
    assert (a["summe"], a["lieferant"], a["bezahlt_am"], a["beschreibung"]) == (79.5, "Reparatur GmbH", "2026-01-06", "Reparatur R-1")
    client.post(f"/bankzuordnungen/{d['zuordnungen'][0]['id']}/stornieren", json={"grund": "doppelt erfasst"})
    assert client.get(f"/ausgaben/{a['id']}").status_code == 404
    audit = client.get("/audit/ereignisse", params={"quelle": "ausgaben", "quelle_id": a["id"]}).json()
    assert audit and "doppelt erfasst" in audit[0]["begruendung"]


def test_mietzahlung_storno_mit_audit(client, stamm, umsaetze):
    v = _vertrag(client, stamm["e1"], stamm["m1"], 850)
    d = _zuordnen(client, umsaetze["T-7"], {"ziel": "mietzahlung", "mietvertrag_id": v}).json()
    zahlung = d["zuordnungen"][0]["zahlung_id"]
    assert client.delete(f"/miete/zahlungen/{zahlung}").status_code == 409
    assert client.post(f"/miete/zahlungen/{zahlung}/stornieren", json={"grund": "falsch gebucht, bitte korrigieren"}).status_code == 409
    assert client.patch(f"/miete/zahlungen/{zahlung}", json={"betrag": 1}).status_code == 409
    client.post(f"/bankzuordnungen/{d['zuordnungen'][0]['id']}/stornieren", json={"grund": "falscher Vertrag"})
    assert client.get(f"/miete/vertraege/{v}/mietkonto").json()["zahlungen"] == []
    audit = client.get("/audit/ereignisse", params={"quelle": "zahlungen", "quelle_id": zahlung}).json()
    assert audit and "falscher Vertrag" in audit[0]["begruendung"]


def test_darlehensrate_ohne_erfundenen_zinsanteil(client, stamm, umsaetze):
    """900 € Abfluss als Darlehensrate, aber keine erfundene Zins-/Tilgungsaufteilung."""
    darlehen = client.post("/finanzierung/darlehen", json={"immobilie_id": stamm["immobilie_id"], "kreditgeber": "Kreditbank",
                                                          "ursprungsbetrag": 100000}).json()["id"]
    anzahl = len(client.get("/ausgaben").json())
    assert _zuordnen(client, umsaetze["T-3"], {"ziel": "darlehensrate"}).status_code == 422
    d = _zuordnen(client, umsaetze["T-3"], {"ziel": "darlehensrate", "darlehen_id": darlehen}).json()
    assert d["status"] == "zugeordnet" and d["zuordnungen"][0]["darlehen_id"] == darlehen
    assert len(client.get("/ausgaben").json()) == anzahl


def test_privat_und_umbuchung_ohne_buchung(client, stamm, umsaetze):
    """Umbuchung und Privates erzeugen weder Ertrag noch Aufwand."""
    anzahl = len(client.get("/ausgaben").json())
    for t, ziel in (("T-4", "privat"), ("T-6", "umbuchung")):
        assert _zuordnen(client, umsaetze[t], {"ziel": ziel, "notiz": "Test"}).json()["status"] == "zugeordnet"
    assert len(client.get("/ausgaben").json()) == anzahl
    journal = client.get("/buchungen", params={"von": "2026-01-01", "bis": "2026-01-31"}).json()
    assert journal == []


def _ruecklage(client, stamm, **felder):
    r = client.post("/ruecklagen", json={"immobilie_id": stamm["immobilie_id"], "einheit_id": stamm["e1"], "name": "TEST-Topf", "beginn": "2026-01-01", **felder})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _topf(client, rid, stichtag="2026-01-31"):
    return next(r for r in client.get("/ruecklagen", params={"stichtag": stichtag}).json() if r["id"] == rid)


def test_ueberweisung_auf_ruecklagen_verteilen_und_stornieren(client, stamm, umsaetze, db_session):
    """500 € Überweisung = 300 € und 200 € Einlage in zwei Töpfe; das Storno entfernt die Bewegung mit Protokoll."""
    a, b = _ruecklage(client, stamm), _ruecklage(client, stamm, einheit_id=None, name="TEST-Dach")
    r = _zuordnen(client, umsaetze["T-6"], {"ziel": "ruecklage", "betrag": 300, "ruecklage_id": a}, {"ziel": "ruecklage", "ruecklage_id": b})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "zugeordnet"
    assert [(z["ruecklage_id"], z["ruecklage_typ"], z["betrag"]) for z in r.json()["zuordnungen"]] == [(a, "einlage", 300), (b, "einlage", 200)]
    topf = _topf(client, a)
    bewegung = topf["bewegungen"][0]
    assert (topf["bestand"], topf["einlagen_gesamt"], bewegung["typ"], bewegung["datum"]) == (300, 300, "einlage", "2026-01-08")
    assert bewegung["bankumsatz_id"] == umsaetze["T-6"]
    # Nur über das Storno entfernbar, damit Bankabgleich und Rücklage zusammenpassen
    assert client.delete(f"/ruecklagen/bewegungen/{bewegung['id']}").status_code == 409
    assert client.delete(f"/ruecklagen/{a}").status_code == 409

    z = r.json()["zuordnungen"][0]["id"]
    storno = client.post(f"/bankzuordnungen/{z}/stornieren", json={"grund": "TEST falscher Topf"})
    assert storno.status_code == 200, storno.text
    assert storno.json()["rest"] == 300
    assert _topf(client, a)["bewegungen"] == [] and _topf(client, b)["bestand"] == 200
    protokoll = db_session.query(AuditEreignis).filter_by(quelle="ruecklage_bewegungen", quelle_id=bewegung["id"]).one()
    assert json.loads(protokoll.vorher_json)["betrag"] == "300.00"
    assert client.delete(f"/ruecklagen/{a}").status_code == 204


def test_ruecklage_richtung_und_pruefungen(client, stamm, umsaetze):
    rid = _ruecklage(client, stamm, anfangsbestand=5000)
    # Eingang ohne Angabe = Entnahme; auf dem importierten Rücklagenkonto ist ein Eingang eine Einlage
    assert _zuordnen(client, umsaetze["T-1"], {"ziel": "ruecklage", "ruecklage_id": rid}).json()["zuordnungen"][0]["ruecklage_typ"] == "entnahme"
    assert _zuordnen(client, umsaetze["T-5"], {"ziel": "ruecklage", "ruecklage_id": rid, "ruecklage_typ": "einlage"}).status_code == 201
    assert _topf(client, rid)["bestand"] == 5000 - 1000 + 1200
    assert _zuordnen(client, umsaetze["T-6"], {"ziel": "ruecklage"}).status_code == 422
    assert _zuordnen(client, umsaetze["T-6"], {"ziel": "ruecklage", "ruecklage_id": 999}).status_code == 422
    assert _zuordnen(client, umsaetze["T-6"], {"ziel": "umbuchung", "ruecklage_id": rid}).status_code == 422


def test_ruecklage_nur_gebuchte_einlagen(client, stamm, umsaetze):
    """Zählen nur gebuchte Einlagen, ist der Plan der Vergleich und mindert „frei verfügbar“ nicht zusätzlich."""
    rid = _ruecklage(client, stamm, zufuehrung_wert=500)
    _zuordnen(client, umsaetze["T-6"], {"ziel": "ruecklage", "ruecklage_id": rid})
    assert _topf(client, rid)["bestand"] == 1000  # Plan und Einlage
    grund = {"immobilie_id": stamm["immobilie_id"], "einheit_id": stamm["e1"], "name": "TEST-Topf", "beginn": "2026-01-01", "zufuehrung_wert": 500}
    assert client.put(f"/ruecklagen/{rid}", json={**grund, "zufuehrung_gebucht": True}).status_code == 200
    topf = _topf(client, rid)
    assert (topf["bestand"], topf["einlagen_gesamt"], topf["zufuehrung_gesamt"], topf["zufuehrung_aktuell"]) == (500, 500, 500, 500)
    u = client.get("/bewirtschaftung/uebersicht", params={"jahr": 2026}).json()["summe"]
    assert (u["ruecklagen"]["zufuehrung"], u["ruecklagen"]["einlagen"], u["ruecklagen"]["bestand"]) == (0, 500, 500)
    assert u["cashflow"]["nach_ruecklagen"] == u["cashflow"]["nach_kapitaldienst"] - 500


def test_ruecklage_wie_zuletzt_vorgeschlagen(client, stamm):
    k = client.post("/bankkonten", json={"name": "TEST-Mietkonto"}).json()["id"]
    csv = ("Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID\n08.01.2026;-500,00;TEST-Tagesgeld;Rücklage Januar;R-1\n"
           "08.02.2026;-500,00;TEST-Tagesgeld;Rücklage Februar;R-2\n10.02.2026;-650,00;TEST-Tagesgeld;Rücklage;R-3\n11.02.2026;500,00;TEST-Tagesgeld;zurück;R-4\n")
    files = {"datei": ("a.csv", csv.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    ids = {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}
    a, b = _ruecklage(client, stamm), _ruecklage(client, stamm, name="TEST-Dach")
    assert _zuordnen(client, ids["R-1"], {"ziel": "ruecklage", "betrag": 300, "ruecklage_id": a}, {"ziel": "ruecklage", "ruecklage_id": b}).status_code == 201

    def vorschlaege(bank_id):
        return [v for v in client.get(f"/bankumsaetze/{ids[bank_id]}/vorschlaege").json() if v["ziel"] == "ruecklage"]

    # Gleicher Betrag: ganze Aufteilung wie im Vormonat, in der Sammelprüfung vorab markiert
    muster = vorschlaege("R-2")[0]
    assert muster["sicher"] and [(x["ruecklage_id"], x["ruecklage_typ"], x["betrag"]) for x in muster["anteile"]] == [(a, "einlage", 300), (b, "einlage", 200)]
    assert _zuordnen(client, ids["R-2"], *muster["anteile"]).status_code == 201
    # Anderer Betrag: je Topf ein Vorschlag, nicht vorab markiert; andere Richtung: keiner
    einzeln = vorschlaege("R-3")
    assert {v["ruecklage_id"] for v in einzeln} == {a, b} and not any(v["sicher"] for v in einzeln)
    assert vorschlaege("R-4") == []
