"""15-%-Grenze mit direkt und über die WEG getragenen Bauleistungen."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app import security
from app.models_auth import Rolle
from app.services import benutzer
from app.services.anschaffungspruefung import frist_bis
from test_betriebskosten import _beleg, _daten
from test_mietzugriff import _anmelden


@pytest.fixture()
def erwerbspruefung(client):
    o = _daten(client.post("/immobilien/", json={"name": "WEG NK-20", "adresse": "Weg 20"}), 201)
    e = _daten(client.post("/einheiten/", json={"immobilie_id": o["id"], "typ": "Wohnung", "bezeichnung": "WE 1"}), 201)
    erwerb = _daten(client.post("/erwerbe", json={
        "bezeichnung": "Kauf WE 1", "datum": "2021-01-01", "kaufpreis": "145000.00",
        "nebenkosten": "5000.00", "gebaeudeanteil": "80", "einheit_ids": [e["id"]],
    }), 201)
    pfad = f"/erwerbe/{erwerb['id']}/anschaffungspruefung/{e['id']}"
    grundbeleg = _beleg(client, erwerb["id"], "NK20-Kauf", objekt_typ="erwerb")
    direkt = _beleg(client, erwerb["id"], "NK20-Direkt", objekt_typ="erwerb")
    weg = _beleg(client, e["id"], "NK20-WEG", objekt_typ="einheit")
    return pfad, o, e, erwerb, grundbeleg, direkt, weg


def _grundlage(client, pfad, beleg, **werte):
    return _daten(client.put(pfad, json={
        "gebaeudeanschaffung": 120000, "stichtag": "2021-01-01", "beginnart": "tagesbeginn",
        "beleg_id": beleg, "grundlage": "Kaufvertrag und belegte Gebäudeaufteilung.", **werte,
    }))


def _position(beleg, **werte):
    return {
        "quelle": "direkt", "bezeichnung": "Bauleistung", "einstufung": "einbeziehen",
        "beleg_id": beleg, "belegstelle": "Seite 2, Pos. 1", "begruendung": "Geprüfte Instandsetzung.",
        "leistung_von": "2021-03-01", "leistung_bis": "2021-03-31", "verausgabt_am": "2021-04-02",
        "nettoanteil": 12000, "umsatzsteueranteil": 2280, "erstattung_netto": 0, **werte,
    }


def test_nk20_direkt_und_weg_mit_spaeterer_verausgabung_und_erstattung(client, erwerbspruefung):
    pfad, o, _, _, grundbeleg, direkt, weg = erwerbspruefung
    steuer_vorher = _daten(client.get("/steuer/aufstellung", params={"immobilie_id": o["id"], "jahr": 2021}))
    leer = _daten(client.get(pfad))
    assert leer["basis_vorschlag"] == "120000.00"
    assert leer["status"] == "grundlage_offen"
    assert leer["grenzbetrag"] is None

    start = _grundlage(client, pfad, grundbeleg)
    assert start["frist_bis"] == "2023-12-31"
    assert Decimal(start["grenzbetrag"]) == Decimal("18000")
    _daten(client.post(pfad + "/positionen", json=_position(direkt)), 201)
    weg_daten = _position(
        weg, quelle="weg", mittelherkunft="ruecklage", nettoanteil=6000, umsatzsteueranteil=1140,
        leistung_von="2023-11-01", leistung_bis="2023-12-31", verausgabt_am=None,
    )
    exakt = _daten(client.post(pfad + "/positionen", json=weg_daten), 201)
    assert exakt["summe"] == "18000.00"
    assert exakt["status"] == "erreicht"
    assert exakt["moeglich_betroffene_vorjahre"] == []
    assert "tatsächliche Verausgabung" in exakt["positionen"][-1]["hinweise"][0]

    weg_pfad = pfad + f"/positionen/{exakt['positionen'][-1]['id']}"
    weg_daten.update(nettoanteil=7000, umsatzsteueranteil=1330, verausgabt_am="2024-01-10")
    darueber = _daten(client.put(weg_pfad, json=weg_daten))
    assert darueber["summe"] == "19000.00"
    assert darueber["status"] == "ueberschritten"
    assert darueber["moeglich_betroffene_vorjahre"] == [2021, 2024]
    assert darueber["positionen"][-1]["hinweise"] == []
    assert _daten(client.get("/steuer/aufstellung", params={"immobilie_id": o["id"], "jahr": 2021})) == steuer_vorher

    danach = _daten(client.put(weg_pfad, json={**weg_daten, "erstattung_netto": 1000}))
    assert danach["summe"] == "18000.00"
    assert danach["status"] == "erreicht"
    assert danach["rueckwirkung_pruefen"] is True
    assert danach["moeglich_betroffene_vorjahre"] == [2021, 2024]
    assert client.delete(f"/dokumente/{weg}").status_code == 409


def test_leistungsgrenze_offene_nachweise_und_doppelter_beleg(client, erwerbspruefung):
    pfad, _, _, _, grundbeleg, direkt, weg = erwerbspruefung
    _grundlage(client, pfad, grundbeleg)
    zeile = _position(direkt, leistung_von="2023-12-16", leistung_bis="2024-01-15", erstattung_netto=2000)
    offen = _daten(client.post(pfad + "/positionen", json=zeile), 201)
    assert offen["status"] == "offene_positionen"
    assert offen["summe"] == "0.00"
    assert offen["positionen"][0]["status"] == "offen"
    doppelt = client.post(pfad + "/positionen", json={**zeile, "belegstelle": "SEITE   2,  POS. 1"})
    assert doppelt.status_code == 409

    zeilenpfad = pfad + f"/positionen/{offen['positionen'][0]['id']}"
    geteilt = _daten(client.put(zeilenpfad, json={
        **zeile, "teilleistung_netto": 2500, "teilerstattung_netto": 500, "abgrenzung": "Belegte Teilleistungsaufstellung.",
    }))
    assert geteilt["summe"] == "2000.00"
    assert geteilt["positionen"][0]["status"] == "einbezogen"
    bezahlt_im_fenster = _position(weg, leistung_von="2024-01-01", leistung_bis="2024-01-15")
    ausserhalb = _daten(client.post(pfad + "/positionen", json=bezahlt_im_fenster), 201)
    assert ausserhalb["summe"] == "2000.00"
    assert ausserhalb["positionen"][-1]["status"] == "ausserhalb"
    assert client.delete(zeilenpfad).status_code == 204
    assert _daten(client.get(pfad))["summe"] == "0.00"


def test_beleg_und_ausgabeposition_im_richtigen_bereich(client, erwerbspruefung):
    pfad, o, e, erwerb, grundbeleg, direkt, _ = erwerbspruefung
    _grundlage(client, pfad, grundbeleg)
    quelle = _daten(client.post("/ausgaben", json={
        "immobilie_id": o["id"], "einheit_id": e["id"], "datum": "2021-04-02", "dokument_id": direkt,
        "positionen": [{"kategorie": "instandhaltung", "betrag": "14280.00"}],
    }), 201)["positionen"][0]["id"]
    _daten(client.post(pfad + "/positionen", json=_position(direkt, ausgabe_position_id=quelle)), 201)
    assert client.post(pfad + "/positionen", json=_position(
        direkt, belegstelle="Andere Stelle", ausgabe_position_id=quelle,
    )).status_code == 409
    anderes = _daten(client.post("/immobilien/", json={"name": "Anderes Objekt", "adresse": "Str. 9"}), 201)
    fremdbeleg = _beleg(client, anderes["id"], "Fremder Beleg", objekt_typ="immobilie")
    assert client.post(pfad + "/positionen", json=_position(fremdbeleg)).status_code == 422
    andere_einheit = _daten(client.post("/einheiten/", json={"immobilie_id": anderes["id"], "typ": "Wohnung"}), 201)
    assert client.get(f"/erwerbe/{erwerb['id']}/anschaffungspruefung/{andere_einheit['id']}").status_code == 404


def test_geplante_arbeit_bleibt_offen(client, erwerbspruefung):
    pfad, _, _, _, grundbeleg, direkt, _ = erwerbspruefung
    heute = date.today()
    _grundlage(client, pfad, grundbeleg, stichtag=heute.isoformat())
    zeile = _position(direkt, leistung_von=heute.isoformat(),
                      leistung_bis=(heute + timedelta(days=1)).isoformat(), verausgabt_am=None)
    offen = _daten(client.post(pfad + "/positionen", json=zeile), 201)
    assert offen["status"] == "offene_positionen"
    assert offen["summe"] == "0.00"
    assert "bereits ausgeführten" in offen["positionen"][0]["hinweise"][0]


def test_ruecklagenzufuehrung_und_verausgabte_weg_massnahme(client, erwerbspruefung):
    pfad, _, _, _, grundbeleg, _, weg = erwerbspruefung
    _grundlage(client, pfad, grundbeleg)
    zufuehrung = _position(
        weg, quelle="weg", einstufung="ruecklagenzufuehrung", begruendung="Ansparung laut WEG-Abrechnung.",
        bezeichnung="Zuführung", nettoanteil=200, umsatzsteueranteil=0,
    )
    stand = _daten(client.post(pfad + "/positionen", json=zufuehrung), 201)
    assert stand["positionen"][0]["status"] == "ausgeschlossen"
    assert stand["summe"] == "0.00"
    massnahme = _position(
        weg, quelle="weg", mittelherkunft="ruecklage", belegstelle="Seite 5, Verausgabung",
        nettoanteil=600, umsatzsteueranteil=114, verausgabt_am="2022-01-14",
    )
    stand = _daten(client.post(pfad + "/positionen", json=massnahme), 201)
    assert stand["summe"] == "600.00"
    assert stand["positionen"][-1]["status"] == "einbezogen"


def test_mehrere_einheiten_eigene_gebaeudebasis(client, erwerbspruefung):
    pfad, objekt, einheit, erwerb, grundbeleg, direkt, _ = erwerbspruefung
    weitere = _daten(client.post("/einheiten/", json={
        "immobilie_id": objekt["id"], "typ": "Wohnung", "erwerb_id": erwerb["id"],
    }), 201)
    stamm = f"/erwerbe/{erwerb['id']}/anschaffungspruefung"
    assert {e["id"] for e in _daten(client.get(stamm))} == {einheit["id"], weitere["id"]}
    zweiter_pfad = f"{stamm}/{weitere['id']}"
    assert _daten(client.get(pfad))["basis_vorschlag"] is None
    assert _daten(client.get(zweiter_pfad))["basis_vorschlag"] is None
    _grundlage(client, pfad, grundbeleg, gebaeudeanschaffung=65000)
    zweiter_stand = _grundlage(client, zweiter_pfad, grundbeleg, gebaeudeanschaffung=55000)
    assert Decimal(zweiter_stand["grenzbetrag"]) == Decimal(8250)
    erster_stand = _daten(client.post(pfad + "/positionen", json=_position(direkt)), 201)
    assert Decimal(erster_stand["grenzbetrag"]) == Decimal(9750)
    assert erster_stand["summe"] == "12000.00"
    assert _daten(client.get(zweiter_pfad))["summe"] == "0.00"


def test_eigentuemer_hat_keinen_zugriff_auf_anschaffungspruefung(client, db_session, erwerbspruefung):
    pfad, _, _, _, beleg, _, _ = erwerbspruefung
    _grundlage(client, pfad, beleg)
    passwort = "Test-Passwort-einmalig-Anschaffungspruefung"
    db_session.add(Rolle(schluessel="eigentuemer"))
    db_session.flush()
    benutzer.anlegen(db_session, "TEST-St", "TEST-St", rolle="eigentuemer", passwort_hash=security.password_hash(passwort))
    db_session.commit()
    client.headers.update(_anmelden(client, "TEST-St", passwort))
    assert client.get(pfad).status_code == 403
    assert client.put(pfad, json={}).status_code == 403
    assert client.post(pfad + "/positionen", json=_position(beleg)).status_code == 403


@pytest.mark.parametrize(("anfang", "ende"), [
    (date(2021, 1, 1), date(2023, 12, 31)),
    (date(2023, 7, 15), date(2026, 7, 14)),
    (date(2020, 2, 29), date(2023, 2, 28)),
])
def test_dreijahresfrist_taggenau(anfang, ende):
    assert frist_bis(anfang) == ende


def test_uebergangszeitpunkt_entscheidet_ueber_beide_grenztage(client, erwerbspruefung):
    pfad, _, _, _, grundbeleg, direkt, weg = erwerbspruefung
    _grundlage(client, pfad, grundbeleg, beginnart=None)
    erste = _position(direkt, leistung_von="2021-01-01", leistung_bis="2021-01-01")
    letzte = _position(weg, leistung_von="2024-01-01", leistung_bis="2024-01-01", verausgabt_am="2024-01-01")
    _daten(client.post(pfad + "/positionen", json=erste), 201)
    offen = _daten(client.post(pfad + "/positionen", json=letzte), 201)
    assert [p["status"] for p in offen["positionen"]] == ["offen", "offen"]
    assert offen["summe"] == "0.00"
    ereignis = _grundlage(client, pfad, grundbeleg, beginnart="ereignis")
    assert (ereignis["frist_von"], ereignis["frist_bis"]) == ("2021-01-02", "2024-01-01")
    assert [p["status"] for p in ereignis["positionen"]] == ["ausserhalb", "einbezogen"]
    tagesbeginn = _grundlage(client, pfad, grundbeleg)
    assert (tagesbeginn["frist_von"], tagesbeginn["frist_bis"]) == ("2021-01-01", "2023-12-31")
    assert [p["status"] for p in tagesbeginn["positionen"]] == ["einbezogen", "ausserhalb"]
