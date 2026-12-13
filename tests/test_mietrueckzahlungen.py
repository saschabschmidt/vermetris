"""Rückzahlung von Mietguthaben mit erfundenen Daten."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.models import Mietrueckzahlung
from app.services import analytics, datev, uebersicht
from test_betriebskosten import _bankumsatz, _daten, _konto, _steuer, stamm  # noqa: F401
from test_mahnwesen_abgleich import _akte, _posten
from test_mahnwesen_titelbuchung import _buchungspfad, _titelzahlung


def _zahlung(client, vid, tag, betrag):
    return _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": tag, "betrag": betrag, "status": "bezahlt", "zuordnungen": [],
    }), 201)


def _pfad(vid):
    return f"/miete/vertraege/{vid}/rueckzahlungen"


def _rueckzahlung(client, vid, betrag, **felder):
    return client.post(_pfad(vid), json={
        "datum": "2026-02-02", "grund": "Überzahlung zurückgezahlt", "betrag": betrag, **felder,
    })


def test_mietguthaben_zurueckzahlen_aelteste_zuerst_und_jahreswechsel(client, stamm, db_session):
    immo, vid = stamm
    zuerst = _zahlung(client, vid, "2025-12-20", 80)
    zweite = _zahlung(client, vid, "2025-12-21", 40)
    assert _konto(client, vid)["summen"]["guthaben"] == 120
    assert _rueckzahlung(client, vid, 150).status_code == 422
    steuer_vorjahr = _steuer(client, immo, 2025)["einnahmen_summe"]
    steuer_vorher = _steuer(client, immo, 2026)["einnahmen_summe"]
    erfasst = _daten(_rueckzahlung(client, vid, 100), 201)
    konto = _konto(client, vid)
    assert konto["summen"]["guthaben"] == konto["rueckzahlbares_guthaben"] == 20
    assert konto["rueckzahlungen"] == [erfasst]
    r = db_session.get(Mietrueckzahlung, erfasst["id"])
    assert [(a.zahlung_id, a.betrag) for a in r.anteile] == [(zuerst["id"], 80), (zweite["id"], 20)]
    assert client.delete(f"/miete/zahlungen/{zuerst['id']}").status_code == 409
    assert client.patch(f"/miete/zahlungen/{zweite['id']}", json={"betrag": 10}).status_code == 409

    assert _steuer(client, immo, 2025)["einnahmen_summe"] == steuer_vorjahr
    steuer = _steuer(client, immo, 2026)
    assert steuer["einnahmen_summe"] - steuer_vorher == -100
    assert next(z["betrag"] for z in steuer["einnahmen"] if z["zeile"] == "Rückzahlung an Mieter (Abfluss)") == -100
    assert "Steuerliche Zuordnung mit der Steuerberatung klären" in steuer["hinweise"]
    u = _daten(client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 2}))
    assert u["summen"]["rueckzahlungen"] == 100 and u["summen"]["zufluss"] == -100
    assert analytics.miete_monate(db_session, date(2026, 2, 28), anzahl=1, immobilie_id=immo)["punkte"][0]["zufluss"] == -100
    from app.models import Immobilie

    objekt = uebersicht.objekt_uebersicht(db_session, db_session.get(Immobilie, immo), 2026, date(2026, 2, 28))
    assert objekt["einnahmen"]["summe"] == -100
    auszug = _daten(client.get(f"/miete/vertraege/{vid}/kontoauszug", params={"bis": "2026-02-28"}))
    zeile = next(z for z in auszug["zeilen"] if z["art"] == "rueckzahlung")
    assert zeile["soll"] == 100 and zeile["text"] == "Rückzahlung an Mieter"
    assert client.request("DELETE", f"/miete/rueckzahlungen/{r.id}", json={"grund": "Testkorrektur"}).status_code == 204
    assert _konto(client, vid)["summen"]["guthaben"] == 120


def test_mahnrueckzahlung_verbraucht_titelrest_und_ist_eigenes_ereignis(client, stamm):
    immo, _ = stamm
    einheit = _daten(client.post("/einheiten/", json={"immobilie_id": immo, "typ": "Wohnung"}), 201)
    mieter = _daten(client.post("/miete/mieter", json={"vorname": "Test", "nachname": "Titelrest"}), 201)
    v = _daten(client.post("/miete/vertraege", json={
        "einheit_id": einheit["id"], "mieter_id": mieter["id"], "startdatum": "2026-01-01",
    }), 201)
    vid = v["id"]
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag="2026-01-15")
    _posten(client, stufe, "Testkosten", 100, art="kosten", kostenart="gerichtskosten")
    z, mahn = _titelzahlung(client, vid, vorgang, betrag=150, titelanteil=150)
    assert Decimal(_daten(client.post(_buchungspfad(mahn)))["gebucht_rest"]) == 50

    def stand(tag):
        return _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": tag}))["berichtigt"]

    assert Decimal(stand("2026-02-02")["ueberzahlung"]) == 50
    vorgang_id = int(vorgang.split("/")[-1])
    assert _rueckzahlung(client, vid, 51, mahnvorgang_id=vorgang_id).status_code == 422
    _daten(_rueckzahlung(client, vid, 50, mahnvorgang_id=vorgang_id), 201)
    assert Decimal(stand("2026-02-01")["ueberzahlung"]) == 50
    nachher = stand("2026-02-02")
    assert Decimal(nachher["ueberzahlung"]) == 0
    e = next(e for e in nachher["ereignisse"] if e["rueckzahlung_id"] is not None)
    assert e["bezeichnung"] == "Rückzahlung an Mieter" and Decimal(e["zahlung"]) == -50
    assert next(p["rest"] for p in _konto(client, vid)["zahlungen"] if p["id"] == z["id"]) == 0
    assert Decimal(_daten(client.post(_buchungspfad(mahn)))["gebucht_rest"]) == 0


def test_bank_rueckzahlung_storno_und_datev_als_prueffall(client, stamm, db_session):
    _, vid = stamm
    _zahlung(client, vid, "2026-02-01", 120)
    umsatz, konto = _bankumsatz(client, "2026-02-03", -50)
    pfad = f"/bankumsaetze/{umsatz}/zuordnungen"
    details = _daten(client.post(pfad, json={"anteile": [{"ziel": "mietrueckzahlung", "mietvertrag_id": vid}]}), 201)
    assert details["status"] == "zugeordnet"
    z = details["zuordnungen"][0]
    r = _konto(client, vid)["rueckzahlungen"][0]
    assert r["bank_zuordnung_id"] == z["id"] and r["datum"] == "2026-02-03"
    assert _konto(client, vid)["summen"]["guthaben"] == 70
    assert client.request("DELETE", f"/miete/rueckzahlungen/{r['id']}", json={"grund": "Testkorrektur"}).status_code == 409

    auswahl = datev.DatevAuswahl(bankkonto_id=konto, monat=date(2026, 2, 1))
    posten, prueffaelle, _, _ = datev._bankdaten(db_session, auswahl, date(2026, 2, 28))
    assert posten == [] and [(p.betrag, p.grund) for p in prueffaelle] == [
        (-50, "Rückzahlung an Mieter: steuerliche Zuordnung mit der Steuerberatung klären"),
    ]
    storno = _daten(client.post(f"/bankzuordnungen/{z['id']}/stornieren", json={"grund": "Testkorrektur"}))
    assert storno["status"] == "offen"
    assert _konto(client, vid)["summen"]["guthaben"] == 120
    assert db_session.scalar(select(Mietrueckzahlung)) is None
