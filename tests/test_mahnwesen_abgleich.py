"""Mietkonto, Gebühren, Fristen und Folgestufen mit erfundenen Daten."""
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import Forderung, Mietvertrag, Zahlung, ZahlungZuordnung
from app.models_betriebskosten import BetriebskostenAbloesung, BetriebskostenAbrechnung, BetriebskostenFassung
from app.models_mahnwesen import Mahnstufe, Mahnvorgang
from app.services import gkg, mahnakte, mietkonto
from test_betriebskosten import _daten, stamm  # noqa: F401


def _akte(client, vid, art="mahnbescheid", tag="2026-03-15", **felder):
    vorgang = _daten(client.post(f"/miete/vertraege/{vid}/mahnvorgaenge", json={"bezeichnung": "Testakte"}), 201)
    pfad = f"/mahnwesen/vorgaenge/{vorgang['id']}"
    stufe = _daten(client.post(pfad + "/stufen", json={"art": art, "datum": tag, **felder}), 201)
    return pfad, f"/mahnwesen/stufen/{stufe['id']}"


def _posten(client, pfad, name, betrag, **felder):
    return _daten(client.post(pfad + "/posten", json={
        "art": "hauptforderung", "bezeichnung": name, "betrag": betrag, **felder,
    }), 201)


def _zahlung(client, vid, tag, betrag):
    return _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": tag, "betrag": betrag, "status": "bezahlt",
    }), 201)


def test_abgleich_mit_zahlung_und_wirksamer_abloesung(client, stamm, db_session):
    _, vid = stamm
    vertrag = db_session.get(Mietvertrag, vid)
    januar = date(2026, 1, 1)
    mietkonto.sollstellung(db_session, vertrag, januar, ab_monat=januar)
    db_session.flush()
    kalt, nk = sorted((f for f in vertrag.forderungen if f.monat == januar), key=lambda f: f.typ)
    kalt.betrag = Decimal("500")
    buchung = Zahlung(mietvertrag_id=vid, datum=date(2026, 1, 10), betrag=Decimal("300"), status="bezahlt")
    db_session.add(ZahlungZuordnung(zahlung=buchung, forderung=kalt, betrag=Decimal("300"), methode="manuell"))
    abrechnung = BetriebskostenAbrechnung(mietvertrag_id=vid, einheit_id=vertrag.einheit_id,
                                          von=januar, bis=date(2026, 1, 31), umfang="vertrag")
    fassung = BetriebskostenFassung(nummer=1, einheiten_ids=[vertrag.einheit_id],
                                    nutzung_von=abrechnung.von, nutzung_bis=abrechnung.bis,
                                    saldo=Decimal("0"), erstellt_am=datetime(2026, 3, 1))
    abrechnung.fassungen.append(fassung)
    db_session.add(abrechnung)
    db_session.add(BetriebskostenAbloesung(fassung=fassung, forderung=nk, betrag=Decimal("100"),
                                            wirksam_am=date(2026, 3, 1)))
    db_session.commit()
    vorgang, stufe = _akte(client, vid)
    daten = _posten(client, stufe, "Januar", "600.00", forderung_ids=[kalt.id, nk.id])
    ohne_link = _posten(client, stufe, "Weitere Forderung", "1.00")
    aufstellung = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2026-03-15"}))
    posten = {p["posten_id"]: p for p in aufstellung["posten"]}
    assert Decimal(posten[daten["id"]]["mietkonto_zum_bescheid"]) == 200
    assert Decimal(posten[daten["id"]]["mietkonto_differenz"]) == 400
    assert posten[ohne_link["id"]]["mietkonto_abgeglichen"] is False
    assert posten[ohne_link["id"]]["mietkonto_zum_bescheid"] is None
    korrigiert = _daten(client.post(f"/mahnwesen/posten/{daten['id']}/berechtigt-aus-mietkonto"))
    assert Decimal(korrigiert["berechtigt_betrag"]) == 200
    assert korrigiert["berechtigt_begruendung"] == "Laut Mietkonto am 15.03.2026"
    assert db_session.scalar(select(Forderung.betrag).where(Forderung.id == kalt.id)) == 500


def test_fehlende_mietzahlung_uebernehmen(client, stamm):
    _, vid = stamm
    vorgang, _ = _akte(client, vid, zugestellt_am="2026-03-18")
    z = _zahlung(client, vid, "2026-03-20", 80)
    assert [p["id"] for p in _daten(client.get(vorgang))["fehlende_mietzahlungen"]] == [z["id"]]
    pfad = f"{vorgang}/mietzahlungen/{z['id']}/uebernehmen"
    mahn = _daten(client.post(pfad), 201)
    assert (mahn["zahlung_id"], mahn["datum"], Decimal(mahn["betrag"]), mahn["anrechnung"]) == (
        z["id"], "2026-03-20", Decimal("80"), "gesetzlich",
    )
    daten = _daten(client.get(vorgang))
    assert daten["fehlende_mietzahlungen"] == []
    assert daten["zahlungen_seit_mahnbescheid"] == [mahn]
    assert Decimal(daten["summe_seit_mahnbescheid"]) == 80
    assert client.post(pfad).status_code == 409


@pytest.mark.parametrize(("wert", "tag", "gebuehr"), [
    ("3000", "2025-07-01", "62.75"), ("465", "2025-07-01", "38.00"),
    ("465", "2025-03-01", "36.00"), ("500000.01", "2025-06-01", "2174.00"),
    ("550000", "2025-05-31", "2049.50"), ("10001", "2025-06-01", "156.75"),
])
def test_gkg(wert, tag, gebuehr):
    assert gkg.mahngebuehr(Decimal(wert), date.fromisoformat(tag)) == Decimal(gebuehr)


def test_gerichtskosten_gehoeren_nicht_zum_streitwert(client, stamm):
    _, vid = stamm
    vorgang, stufe = _akte(client, vid, beantragt_am="2025-07-01")
    _posten(client, stufe, "Hauptforderung", 3000)
    _posten(client, stufe, "Zinsen", 100, art="zinsen")
    _posten(client, stufe, "Mahnkosten", 50, art="kosten", kostenart="mahnkosten")
    assert client.post(stufe + "/posten", json={
        "art": "zinsen", "bezeichnung": "Test", "betrag": 8, "kostenart": "gerichtskosten",
    }).status_code == 422
    a = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2026-03-15"}))
    assert any("62,75" in h for h in a["hinweise"])
    bezahlt = _daten(client.put(stufe, params={"gerichtskosten_anlegen": True}, json={
        "art": "mahnbescheid", "datum": "2026-03-15", "beantragt_am": "2025-07-01",
    }))
    assert [Decimal(p["betrag"]) for p in bezahlt["posten"] if p["kostenart"] == "gerichtskosten"] == [Decimal("62.75")]
    assert not any("Gerichtskosten" in h for h in _daten(client.get(
        vorgang + "/forderungsaufstellung", params={"stichtag": "2026-03-15"},
    ))["hinweise"])


@pytest.mark.parametrize(("land", "tag", "ende", "ab"), [
    ("NW", "2026-05-21", "2026-06-05", "2026-06-06"),
    ("BE", "2026-05-21", "2026-06-04", "2026-06-05"),
    ("NW", "2026-05-30", "2026-06-15", "2026-06-16"),
    (None, "2026-05-21", "2026-06-05", "2026-06-06"),
])
def test_widerspruch(client, stamm, land, tag, ende, ab):
    _, vid = stamm
    pfad, _ = _akte(client, vid, gericht_bundesland=land, zugestellt_am=tag)
    fristen = _daten(client.get(pfad))["fristen"]
    assert fristen["widerspruch_bis"] == ende
    assert fristen["vollstreckungsbescheid_ab"] == ab
    assert ("Bundesland des Gerichts fehlt" in fristen["hinweise"]) == (land is None)
    liste = _daten(client.get(f"/miete/vertraege/{vid}/mahnvorgaenge"))
    assert liste[0]["fristen"] == fristen


def test_sechsmonatsfrist_und_einspruch():
    vorgang = Mahnvorgang(stufen=[Mahnstufe(
        id=1, art="mahnbescheid", datum=date(2026, 8, 29), zugestellt_am=date(2026, 8, 31), gericht_bundesland="NW",
    )])
    assert mahnakte.fristen(vorgang, date(2027, 1, 30)).warnstufe is None
    f = mahnakte.fristen(vorgang, date(2027, 1, 31))
    assert (f.wirkungsverlust_am, f.wirkungsverlust_verschoben, f.warnstufe) == (
        date(2027, 2, 28), date(2027, 3, 1), "naht",
    )
    assert mahnakte.fristen(vorgang, date(2027, 3, 1)).warnstufe == "abgelaufen"
    vorgang.stufen.append(Mahnstufe(id=2, art="vollstreckungsbescheid", datum=date(2026, 12, 3),
                                   zugestellt_am=date(2026, 12, 5), gericht_bundesland="NW"))
    f = mahnakte.fristen(vorgang, date(2027, 2, 20))
    assert f.einspruch_bis == date(2026, 12, 21)
    assert f.wirkungsverlust_am is f.warnstufe is None


def test_folgestufe_aus_berichtigtem_stand(client, stamm):
    _, vid = stamm
    forderung = _daten(client.get(f"/miete/vertraege/{vid}/mietkonto"))["forderungen"][0]
    vorgang, stufe = _akte(client, vid, art="mahnung", tag="2026-01-15")
    a = _posten(client, stufe, "A", 500, rang=1, zins_art="fest", zins_wert=0, zinsen_ab="2026-01-10",
                forderung_ids=[forderung["id"]], berechtigt_betrag=500, berechtigt_begruendung="Test")
    _posten(client, stufe, "B", 300, rang=2)
    _posten(client, stufe, "C", 0)
    _daten(client.post(vorgang + "/zahlungen", json={
        "datum": "2026-01-20", "betrag": 200, "anrechnung": "posten", "posten_id": a["id"],
        "im_titel_beruecksichtigt": False,
    }), 201)
    neu = _daten(client.post(stufe + "/folgestufe", json={"datum": "2026-01-23"}), 201)
    assert neu["art"] == "mahnbescheid" and neu["aus_vorstufe"]
    assert neu["zinsen_berechnet_bis"] == "2026-01-22"
    a_neu, b_neu = neu["posten"]
    assert [(p["bezeichnung"], Decimal(p["betrag"]), p["rang"]) for p in neu["posten"]] == [
        ("A", Decimal("300"), 1), ("B", Decimal("300"), 2),
    ]
    assert a_neu["zins_art"] == "fest" and a_neu["zinsen_ab"] == "2026-01-10"
    assert a_neu["forderung_ids"] == [forderung["id"]] and a_neu["berechtigt_betrag"] is None
    assert b_neu["berechtigt_begruendung"] is None
    a = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2026-01-23"}))
    assert Decimal(a["berichtigt"]["stand_gesamt"]) == 600


def test_folgestufe_als_abgeglichen_markieren(client, stamm):
    _, vid = stamm
    vorgang, stufe = _akte(client, vid, art="mahnung", tag="2026-01-15")
    _posten(client, stufe, "A", 500, rang=1)
    neu = _daten(client.post(stufe + "/folgestufe", json={"datum": "2026-01-23"}), 201)
    felder = {"art": neu["art"], "datum": neu["datum"], "zinsen_berechnet_bis": neu["zinsen_berechnet_bis"]}
    pfad = f"/mahnwesen/stufen/{neu['id']}"
    assert _daten(client.put(pfad, json=felder))["aus_vorstufe"]
    assert not _daten(client.put(pfad, json=felder, params={"abgeglichen": True}))["aus_vorstufe"]


def test_kosten_aus_dem_mahnbescheid_gelten_ab_dem_mahnbescheid(client, stamm):
    _, vid = stamm
    vorgang, mahnbescheid = _akte(client, vid, tag="2026-04-01")
    _posten(client, mahnbescheid, "Forderung", "500.00", rang=1)
    _posten(client, mahnbescheid, "Gerichtskosten", "38.00", art="kosten", kostenart="gerichtskosten")
    neu = _daten(client.post(mahnbescheid + "/folgestufe", json={"art": "vollstreckungsbescheid", "datum": "2026-05-31"}), 201)
    felder = {"art": neu["art"], "datum": neu["datum"], "zinsen_berechnet_bis": neu["zinsen_berechnet_bis"]}
    _daten(client.put(f"/mahnwesen/stufen/{neu['id']}", json=felder, params={"abgeglichen": True}))
    _daten(client.post(vorgang + "/zahlungen", json={"datum": "2026-04-15", "betrag": "100.00",
                                                    "anrechnung": "gesetzlich", "im_titel_beruecksichtigt": False}), 201)
    aufstellung = _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": "2026-06-01"}))
    stand = {p["bezeichnung"]: Decimal(p["eroeffnung_berichtigt"]) for p in aufstellung["posten"] if p["posten_id"]}
    assert stand == {"Forderung": Decimal("438.00"), "Gerichtskosten": Decimal("0.00")}

