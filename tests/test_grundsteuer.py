from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from app.api import grundsteuer
from test_kostenserien import plan, post, stamm  # noqa: F401

PFAD = "/grundsteuerbescheide"


@pytest.fixture(autouse=True)
def stichtag(monkeypatch):
    class Stichtag(date):
        @classmethod
        def today(cls):
            return date(2026, 10, 15)

    monkeypatch.setattr(grundsteuer, "date", Stichtag)


def bescheiddaten(stamm, raten=None, **kw):
    objekt, einheit, _, konto, _ = stamm
    return {
        "anlage_id": str(uuid4()), "immobilie_id": objekt, "einheit_id": einheit, "bankkonto_id": konto,
        "leistung_von": "2026-01-01", "leistung_bis": "2026-12-31", "jahresbetrag": "1000.00",
        "lieferant": "TEST-Stadtkasse", "referenz": "TEST-2026", "raten": [
            {"termin": tag, "betrag": betrag} for tag, betrag in (raten or [("2026-02-15", "490.00"), ("2026-12-20", "510.00")])
        ], **kw,
    }


@pytest.mark.parametrize("raten", [
    [("2026-02-15", "490.00"), ("2026-12-20", "510.00")],
    [("2026-02-15", "245.00"), ("2026-11-15", "245.00"), ("2026-11-30", "245.00"), ("2026-12-20", "265.00")],
])
def test_bescheidanlagen_raten_und_serienausschnitt(client, stamm, raten):
    daten = bescheiddaten(stamm, raten)
    post(client, PFAD, {**daten, "jahresbetrag": "999.99"}, 422)
    post(client, PFAD, {**daten, "jahresbetrag": "1000.001"}, 422)
    assert client.get("/ausgaben").json() == []
    b = post(client, PFAD, daten)
    assert post(client, PFAD, daten) == b
    assert [(r["termin"], Decimal(r["offen"])) for r in b["raten"]] == [(t, Decimal(b)) for t, b in raten]
    assert list(plan(client, f"/kostenserien/einzel/{b['id']}")) == [t for t, _ in raten[:2]]
    assert client.get("/vorlagen").json() == []
    ausgaben = client.get("/ausgaben").json()
    assert sum(Decimal(str(a["summe"])) for a in ausgaben) == Decimal("1000.00")
    assert {a["grundsteuerbescheid_id"] for a in ausgaben} == {b["id"]}
    assert {(a["leistung_von"], a["leistung_bis"]) for a in ausgaben} == {("2026-01-01", "2026-12-31")}
    assert client.delete(f"/ausgaben/{ausgaben[0]['id']}").status_code == 409
    assert client.patch(f"/ausgaben/{ausgaben[0]['id']}", json={"bezahlt_am": "2026-02-15"}).status_code == 422


def test_altbeleg_nur_nach_auswahl_uebernehmen(client, stamm):
    daten = bescheiddaten(stamm)
    rechnung = {
        "immobilie_id": daten["immobilie_id"], "einheit_id": daten["einheit_id"],
        "datum": "2026-02-12", "bezahlt_am": "2026-02-13", "lieferant": "TEST-Stadtkasse",
        "rechnungsnummer": daten["referenz"],
        "positionen": [{"kategorie": "grundsteuer", "betrag": "490.00"}],
    }
    a = post(client, "/ausgaben", rechnung)
    alternativ = post(client, "/ausgaben", {**rechnung, "rechnungsnummer": "TEST-Anderer Beleg"})
    p = post(client, PFAD + "/vorschau", daten, 200)
    assert {k["id"] for k in p["raten"][0]["altbestand"] if k["uebernehmbar"]} == {a["id"], alternativ["id"]}
    post(client, PFAD, daten, 409)
    b = post(client, PFAD, {
        **daten, "auswahl": [{"termin": "2026-02-15", "ausgabe_id": a["id"]}],
    })
    assert b["raten"][0]["status"] == "bezahlt"
    assert b["raten"][0]["ausgabe_id"] == a["id"]
    nachher = client.get(f"/ausgaben/{a['id']}").json()
    for feld in ("datum", "bezahlt_am", "rechnungsnummer", "positionen", "dokument_id"):
        assert nachher[feld] == a[feld]
    assert nachher["vorlage_termin"] == "2026-02-15"
    assert client.get(f"/ausgaben/{alternativ['id']}").json()["grundsteuerbescheid_id"] is None


def test_belegter_gesamtbetrag_wird_nicht_als_rate_gedoppelt(client, stamm):
    daten = bescheiddaten(stamm)
    alt = post(client, "/ausgaben", {
        "immobilie_id": daten["immobilie_id"], "einheit_id": daten["einheit_id"],
        "datum": "2027-01-20", "bezahlt_am": "2027-01-20", "rechnungsnummer": daten["referenz"],
        "positionen": [{"kategorie": "grundsteuer", "betrag": "1000.00"}],
    })
    p = post(client, PFAD + "/vorschau", daten, 200)
    assert [a["id"] for a in p["konflikte"]] == [alt["id"]]
    post(client, PFAD, daten, 409)
    assert [a["id"] for a in client.get("/ausgaben").json()] == [alt["id"]]


def test_gesamtbeleg_ohne_referenz_wird_als_konflikt_vorgelegt(client, stamm):
    from test_abrechnung import _anteil
    immo, einheit = stamm[0], stamm[1]
    eigentuemer = post(client, "/eigentum/eigentuemer", {"name": "TEST-Eigentümer"}, 200)["id"]
    _anteil(client, [einheit], eigentuemer, "1", "2026-01-01")
    alt = post(client, "/ausgaben", {
        "immobilie_id": immo, "einheit_id": einheit, "datum": "2026-06-15", "bezahlt_am": "2026-06-15",
        "leistung_von": "2026-01-01", "leistung_bis": "2026-12-31", "lieferant": "TEST-Stadtkasse",
        "positionen": [{"kategorie": "grundsteuer", "betrag": "1000.00"}],
    })
    daten = bescheiddaten(stamm, referenz=None, dokument_id=None)
    p = post(client, PFAD + "/vorschau", daten, 200)
    assert [a["id"] for a in p["konflikte"]] == [alt["id"]]
    post(client, PFAD, daten, 409)
    abr = client.get("/eigentum/abrechnung", params={"jahr": 2026}).json()
    assert abr["eigentuemer"][0]["ausgaben"] == 1000


def test_rate_eines_anderen_bescheids_ist_kein_altbeleg(client, stamm):
    erster = post(client, PFAD, bescheiddaten(stamm, [("2026-02-15", "1000.00")]))
    daten = bescheiddaten(stamm, referenz="TEST-2026-Zweiter-Bescheid")
    assert post(client, PFAD + "/vorschau", daten, 200)["konflikte"] == []
    assert post(client, PFAD, daten)["id"] != erster["id"]
    post(client, PFAD, {**daten, "anlage_id": str(uuid4())}, 409)


def test_teilabgeglichene_ausgabe_wird_nicht_uebernommen(client, stamm):
    from test_kostenserien import importieren
    immo, einheit, _, konto, _ = stamm
    a = post(client, "/ausgaben", {
        "immobilie_id": immo, "einheit_id": einheit, "datum": "2026-02-15", "bezahlt_am": "2026-02-15",
        "leistung_von": "2026-01-01", "leistung_bis": "2026-12-31", "lieferant": "TEST-Stadtkasse",
        "positionen": [{"kategorie": "grundsteuer", "betrag": "490.00"}],
    })
    umsatz = importieren(client, konto, ("15.02.2026", "-200,00", "TEST-Stadtkasse"))[0]
    r = client.post(f"/bankumsaetze/{umsatz['id']}/zuordnungen", json={
        "anteile": [{"ziel": "ausgabe", "ausgabe_id": a["id"], "betrag": "200.00"}]})
    assert r.status_code in (200, 201), r.text
    daten = bescheiddaten(stamm, referenz=None, dokument_id=None)
    p = post(client, PFAD + "/vorschau", daten, 200)
    assert [k["id"] for k in p["raten"][0]["altbestand"]] == [a["id"]]
    assert p["raten"][0]["altbestand"][0]["uebernehmbar"] is False
    post(client, PFAD, daten, 409)
    post(client, PFAD, {**daten, "auswahl": [{"termin": "2026-02-15", "ausgabe_id": a["id"]}]}, 409)
    nachher = client.get(f"/ausgaben/{a['id']}").json()
    assert nachher["bezahlt_am"] == "2026-02-15"
    assert nachher["grundsteuerbescheid_id"] is None


@pytest.mark.parametrize("altperiode, ratentermin, steuerjahr", [
    (True, "2026-12-30", 2026), (False, "2026-12-30", 2026), (True, "2026-12-29", 2027),
])
def test_uebernahme_prueft_bestaetigte_q5_jahreskorrektur(client, stamm, monkeypatch, altperiode, ratentermin, steuerjahr):
    from app.services import steuer

    immo, einheit = stamm[0], stamm[1]
    eigentuemer = post(client, "/eigentum/eigentuemer", {"name": "TEST-ST"}, 200)["id"]
    a = post(client, "/ausgaben", {
        "immobilie_id": immo, "einheit_id": einheit, "datum": "2026-12-30", "bezahlt_am": "2027-01-03",
        **({"leistung_von": "2026-01-01", "leistung_bis": "2026-12-31"} if altperiode else {}),
        "lieferant": "TEST-Stadtkasse",
        "positionen": [{"kategorie": "grundsteuer", "betrag": "510.00"}],
    })
    pos_id = a["positionen"][0]["id"]
    kreis = post(client, "/steuer/q5/kreise", {
        "name": "TEST-ST-Altbestand", "rechtsform": "alleineigentum", "auswertbar": True, "gueltig_ab": "2026-01-01",
        "einheiten": [{"einheit_id": einheit, "gueltig_ab": "2026-01-01", "afa_status": "keine"}],
        "beteiligte": [{"eigentuemer_id": eigentuemer, "gueltig_ab": "2026-01-01",
                         "zaehler": 1, "nenner": 1, "rolle": "miteigentuemer"}],
    })["id"]
    with monkeypatch.context() as bestand:
        bestand.setattr(steuer, "ausgabe_jahreswechsel", lambda *_: False)
        korrektur = post(client, "/steuer/q5/jahreskorrekturen", {
            "ausgabe_position_id": pos_id, "zahlungsjahr": 2027, "zieljahr": 2026, "faellig_am": "2026-12-30",
            "regelmaessig_bestaetigt": True, "begruendung": "TEST bestätigte Fälligkeit", "bestaetigt": True,
        })

    def zugeordnetes_jahr():
        r = client.get("/steuer/q5/quellen", params={"kreis_id": kreis, "jahr": 2026})
        assert r.status_code == 200, r.text
        return next(q["steuerjahr"] for q in r.json() if q["quell_id"] == pos_id)

    assert zugeordnetes_jahr() == 2026
    aufstellung = client.get("/steuer/aufstellung", params={"immobilie_id": immo, "jahr": 2027})
    assert aufstellung.status_code == 200, aufstellung.text
    assert any("für Leistungsjahr 2026" in h for h in aufstellung.json()["hinweise"]) == altperiode

    daten = bescheiddaten(stamm, [(ratentermin, "510.00"), ("2026-02-15", "490.00")],
                           referenz=None, dokument_id=None,
                           auswahl=[{"termin": ratentermin, "ausgabe_id": a["id"]}])
    post(client, PFAD, daten, 201)
    assert zugeordnetes_jahr() == steuerjahr
    r = client.put(f"/steuer/q5/kreise/{kreis}/jahr", params={"jahr": 2026}, json={
        "verfahren": {"status": "einzel"}, "regel": {"art": "beteiligungsquote", "bestaetigt": True},
    })
    assert r.status_code == 200, r.text
    assert any(p.get("jahreskorrektur_id") == korrektur["id"] for p in r.json()["pruefliste"]) == (steuerjahr == 2026)
