"""Zwangsvollstreckung mit erfundenen Verfahren, Kosten und Zahlungen."""
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models_extensions import AuditEreignis
from app.models_mahnwesen import Mahnvorgang
from app.services import mahnakte, mahnwesen
from test_betriebskosten import _beleg, _daten, stamm  # noqa: F401
from test_mahnwesen_abgleich import _akte, _posten
from test_mahnwesen_titelbuchung import _aufteilung, _buchungspfad, _jan_kaltmiete, _konto


TITELDATUM = "2026-05-31"
FOLGEZAHLUNG = "2026-06-20"
STICHTAG = "2026-06-30"
MASSNAHME = {"art": "gerichtsvollzieher", "beantragt_am": "2026-06-05",
             "stelle": "Testgericht", "aktenzeichen": "TEST 12/26"}
KOSTEN = {"bezeichnung": "Vorschuss Vollstreckung", "betrag": "50.00", "entstanden_am": "2026-06-10",
          "kostenart": "auslagen"}


def _massnahme(client, vorgang, **werte):
    daten = _daten(client.post(vorgang + "/vollstreckung", json={**MASSNAHME, **werte}), 201)
    return f"/mahnwesen/vollstreckung/{daten['id']}"


def _kosten(client, massnahme, **werte):
    return _daten(client.post(massnahme + "/kosten", json={**KOSTEN, **werte}), 201)


def _aufstellung(client, vorgang, stichtag=STICHTAG):
    return _daten(client.get(vorgang + "/forderungsaufstellung", params={"stichtag": stichtag}))


def test_vollstreckungskosten_ab_entstehung_in_beiden_varianten_und_titelbuchung(client, stamm, db_session):
    _, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    hf = _posten(client, stufe, "Test-Hauptforderung", 500, forderung_ids=[fid])
    titel = _posten(client, stufe, "Gerichtskosten", 38, art="kosten", kostenart="gerichtskosten")
    kosten = _kosten(client, _massnahme(client, vorgang))
    erste = _daten(client.post(vorgang + "/zahlungen", json={"datum": "2026-06-01", "betrag": 100}), 201)
    zahlung = _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": FOLGEZAHLUNG, "betrag": 100, "status": "bezahlt", "zuordnungen": [],
    }), 201)
    zweite = _daten(client.post(vorgang + "/zahlungen", json={
        "datum": FOLGEZAHLUNG, "betrag": 100, "zahlung_id": zahlung["id"],
    }), 201)
    hf_konto = f"posten_{hf['id']}"
    titel_konto = f"posten_{titel['id']}"
    kosten_konto = f"vollstreckungskosten_{kosten['id']}"
    a = _aufstellung(client, vorgang)
    for variante in ("berichtigt", "laut_titel"):
        stand = a[variante]
        assert Decimal(stand["eroeffnung_gesamt"]) == 538
        assert Decimal(stand["stand_gesamt"]) == 388
        e1, e2, e3, abschluss = stand["ereignisse"]
        assert e1["zahlung_id"] == erste["id"]
        assert {k: Decimal(b) for k, b in e1["anrechnung"].items()} == {titel_konto: 38, hf_konto: 62}
        assert Decimal(e1["stand"][kosten_konto]) == Decimal(e1["stand"][titel_konto]) == 0
        assert Decimal(e1["stand"][hf_konto]) == 438
        assert e2["datum"] == "2026-06-10" and e2["bezeichnung"] == "Kosten entstanden: Vorschuss Vollstreckung"
        assert Decimal(e2["stand"][kosten_konto]) == 50 and e2["zinsen"] == {}
        assert e3["zahlung_id"] == zweite["id"]
        assert {k: Decimal(b) for k, b in e3["anrechnung"].items()} == {kosten_konto: 50, hf_konto: 50}
        assert Decimal(abschluss["stand"][kosten_konto]) == 0
    p = next(p for p in a["posten"] if p["vollstreckungskosten_id"] == kosten["id"])
    assert p["posten_id"] is None and p["schluessel"] == kosten_konto

    gebucht = _daten(client.post(_buchungspfad(zweite)))
    assert not gebucht["buchung_veraltet"]
    assert _aufteilung(_konto(client, vid), zahlung) == {"titelkosten": (50, "mahnwesen"), "kaltmiete": (50, "mahnwesen")}
    kostenpfad = f"/mahnwesen/vollstreckung/kosten/{kosten['id']}"
    _daten(client.put(kostenpfad, json={**KOSTEN, "betrag": 60}))
    assert _daten(client.get(vorgang))["zahlungen"][-1]["buchung_veraltet"]
    assert not _daten(client.post(_buchungspfad(zweite)))["buchung_veraltet"]
    assert _aufteilung(_konto(client, vid), zahlung) == {"titelkosten": (60, "mahnwesen"), "kaltmiete": (40, "mahnwesen")}


def test_teilverzicht_und_export_der_vollstreckungskosten(client, stamm):
    _, vid = stamm
    vorgang, _ = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    massnahme = _massnahme(client, vorgang)
    assert client.post(massnahme + "/kosten", json={**KOSTEN, "berechtigt_betrag": 0}).status_code == 422
    kosten = _kosten(client, massnahme, berechtigt_betrag=0, berechtigt_begruendung="nicht notwendig")
    a = _aufstellung(client, vorgang)
    p = next(p for p in a["posten"] if p["vollstreckungskosten_id"] == kosten["id"])
    assert Decimal(a["teilverzicht"]) == Decimal(p["teilverzicht"]) == Decimal(p["stand_laut_titel"]) == 50
    assert Decimal(p["stand_berichtigt"]) == 0
    assert p["berechtigt_begruendung"] == "nicht notwendig"
    vorher = _aufstellung(client, vorgang, "2026-06-09")
    assert Decimal(vorher["teilverzicht"]) == Decimal(vorher["laut_titel"]["stand_gesamt"]) == 0

    parameter = {"stichtag": STICHTAG, "variante": "laut_titel"}
    csv = client.get(vorgang + "/forderungsaufstellung.csv", params=parameter)
    text = csv.content.decode("utf-8-sig")
    assert csv.status_code == 200 and "Kosten der Zwangsvollstreckung (§ 788 ZPO)" in text
    assert "10.06.2026;Kosten entstanden: Vorschuss Vollstreckung;" in text
    pdf = client.get(vorgang + "/forderungsaufstellung.pdf", params=parameter)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_uebersehene_zahlung_tilgt_nur_schon_entstandene_vollstreckungskosten():
    titel = mahnwesen.Stufe(
        id=1, art="vollstreckungsbescheid", datum=date(2026, 5, 31), zinsen_berechnet_bis=date(2026, 6, 15),
        posten=[mahnwesen.Posten(1, "hauptforderung", "Testforderung", Decimal(500))],
        nachtraegliche_kosten=[
            mahnwesen.Posten(1, "kosten", "Früher Vorschuss", Decimal(50), entstanden_am=date(2026, 5, 20)),
            mahnwesen.Posten(2, "kosten", "Später Vorschuss", Decimal(60), entstanden_am=date(2026, 6, 5)),
            mahnwesen.Posten(3, "kosten", "Gebühr", Decimal(10), entstanden_am=date(2026, 6, 20)),
        ],
    )
    zahlungen = [
        mahnwesen.Zahlung(1, date(2026, 5, 21), Decimal(20), im_titel_beruecksichtigt=False),
        mahnwesen.Zahlung(2, date(2026, 6, 4), Decimal(50)),
        mahnwesen.Zahlung(3, date(2026, 6, 20), Decimal(70)),
    ]
    a = mahnwesen.forderungsaufstellung(titel, zahlungen, date(2026, 6, 30), "30/360", {})
    assert a.berichtigt.eroeffnung_gesamt == 540
    assert a.laut_titel.eroeffnung_gesamt == 610
    assert a.berichtigt.ereignisse[0].anrechnung == {"vollstreckungskosten_1": 20}
    assert a.berichtigt.ereignisse[1].anrechnung == {"vollstreckungskosten_1": 30, "posten_1": 20}
    assert a.laut_titel.ereignisse[0].anrechnung == {"vollstreckungskosten_1": 50}
    for variante in (a.berichtigt, a.laut_titel):
        assert variante.ereignisse[-3].bezeichnung == "Kosten entstanden: Gebühr"
        assert variante.ereignisse[-2].anrechnung == {"vollstreckungskosten_2": 60, "vollstreckungskosten_3": 10}


def test_vollstreckung_fristerinnerung_ausgabe_und_audit(client, stamm, db_session):
    _, vid = stamm
    vorgang, _ = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    dokument = _beleg(client, vid, "Test-Vollstreckung")
    massnahme = _massnahme(client, vorgang, dokument_id=dokument)
    kosten = _kosten(client, massnahme)
    kostenpfad = f"/mahnwesen/vollstreckung/kosten/{kosten['id']}"
    assert _daten(client.get(kostenpfad)) == kosten
    assert _daten(client.get(massnahme + "/kosten")) == [kosten]
    a = _daten(client.get(vorgang + "/vollstreckung"))[0]
    assert a["dokument_id"] == dokument and a["kosten"] == [kosten]

    hinweis = "Vollstreckungsauftrag vom 05.06.2026 ohne Rückmeldung"
    akte = db_session.get(Mahnvorgang, a["vorgang_id"])
    # Drei Kalendermonate, der erste Tag danach löst den Hinweis aus.
    assert mahnakte.vollstreckung_hinweise(akte, date(2026, 9, 5)) == []
    assert mahnakte.vollstreckung_hinweise(akte, date(2026, 9, 6)) == [hinweis]
    assert hinweis in _daten(client.get(vorgang))["vollstreckung_hinweise"]
    _daten(client.put(massnahme, json={**MASSNAHME, "dokument_id": dokument, "erledigt_am": "2026-06-27"}))
    assert _daten(client.get(vorgang))["vollstreckung_hinweise"] == []

    pfad = kostenpfad + "/ausgabe"
    bezahlt = {"bezahlt_am": "2026-06-13"}
    linked = _daten(client.post(pfad, json=bezahlt), 201)
    ausgabe = f"/ausgaben/{linked['ausgabe_id']}"
    a = _daten(client.get(ausgabe))
    assert (a["datum"], a["bezahlt_am"], a["dokument_id"]) == (KOSTEN["entstanden_am"], bezahlt["bezahlt_am"], dokument)
    assert a["beschreibung"].endswith(", Az. TEST 12/26") and a["summe"] == 50
    assert client.post(pfad, json=bezahlt).status_code == 409
    assert client.delete(pfad).status_code == 204
    assert _daten(client.get(kostenpfad))["ausgabe_id"] is None
    assert client.get(ausgabe).status_code == 200
    assert client.delete(massnahme).status_code == 204
    assert client.get(kostenpfad).status_code == 404
    assert client.get(ausgabe).status_code == 200
    audit = db_session.scalars(select(AuditEreignis.aktion).filter_by(
        quelle="vollstreckungskosten", quelle_id=kosten["id"],
    ).order_by(AuditEreignis.id)).all()
    assert audit == ["angelegt", "geaendert", "geaendert", "geloescht"]


@pytest.mark.parametrize(("zahlung", "offene_hauptforderung", "offene_kosten"), [(550, 38, 0), (50, 500, 38)])
def test_folgestufe_behaelt_offene_vollstreckungskosten_und_hauptforderung(
    client, stamm, zahlung, offene_hauptforderung, offene_kosten,
):
    _, vid = stamm
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "Test-Hauptforderung", 500)
    _posten(client, stufe, "Gerichtskosten", 38, art="kosten", kostenart="gerichtskosten")
    kosten = _kosten(client, _massnahme(client, vorgang))
    _daten(client.post(vorgang + "/zahlungen", json={
        "datum": FOLGEZAHLUNG, "betrag": zahlung, "im_titel_beruecksichtigt": True,
    }), 201)

    def saldo(stichtag):
        a = _aufstellung(client, vorgang, stichtag)
        p = next(p for p in a["posten"] if p["vollstreckungskosten_id"] == kosten["id"])
        return Decimal(a["berichtigt"]["stand_gesamt"]), Decimal(p["stand_berichtigt"]), Decimal(p["stand_laut_titel"])

    erwartet = (offene_hauptforderung + offene_kosten, offene_kosten, offene_kosten)
    assert saldo(STICHTAG) == erwartet
    neu = _daten(client.post(stufe + "/folgestufe", json={"datum": "2026-07-01", "art": "urteil"}), 201)
    assert [(p["art"], Decimal(p["betrag"])) for p in neu["posten"]] == [("hauptforderung", offene_hauptforderung)]
    assert saldo("2026-07-01") == erwartet

    weiter = _daten(client.post(
        f"/mahnwesen/stufen/{neu['id']}/folgestufe", json={"datum": "2026-07-02", "art": "vergleich"},
    ), 201)
    assert saldo("2026-07-02") == erwartet
    abgeglichen = _daten(client.put(f"/mahnwesen/stufen/{weiter['id']}", params={"abgeglichen": True}, json={
        "art": "vergleich", "datum": "2026-07-02", "zinsen_berechnet_bis": "2026-07-01",
    }))
    assert not abgeglichen["aus_vorstufe"]
    assert saldo("2026-07-02") == erwartet
