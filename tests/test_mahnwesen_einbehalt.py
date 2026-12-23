"""Vom Gerichtsvollzieher einbehaltene Kosten und Hinweise zur Verjährung, mit erfundenen Werten."""
from datetime import date
from decimal import Decimal

from app.models import Ausgabe, Zahlung
from app.models_mahnwesen import Mahnvorgang
from app.services import mahnakte
from test_betriebskosten import _daten, stamm  # noqa: F401
from test_mahnwesen_abgleich import _akte, _posten
from test_mahnwesen_titelbuchung import _aufteilung, _jan_kaltmiete, _konto
from test_mahnwesen_vollstreckung import TITELDATUM, _aufstellung, _kosten, _massnahme

TAG = "2026-06-20"


def _vorgang_mit_einzug(client, vid, db_session):
    """Titel über 500 €, Vollstreckungskosten 50 €; der Gerichtsvollzieher zieht 300 € ein und zahlt 250 € aus."""
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "TEST-Hauptforderung", 500, forderung_ids=[fid])
    kosten = _kosten(client, _massnahme(client, vorgang))
    auszahlung = _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vid, "datum": TAG, "betrag": 250, "status": "bezahlt", "zuordnungen": [],
    }), 201)
    _daten(client.post(vorgang + "/zahlungen", json={"datum": TAG, "betrag": 250, "zahlung_id": auszahlung["id"]}), 201)
    return vorgang, f"/mahnwesen/vollstreckung/kosten/{kosten['id']}", kosten


def test_einbehalt_in_einem_schritt_erfassen_und_entfernen(client, stamm, db_session):
    _, vid = stamm
    vorgang, kostenpfad, kosten = _vorgang_mit_einzug(client, vid, db_session)
    assert client.post(kostenpfad + "/einbehalt", json={"datum": TAG, "betrag": "50.01"}).status_code == 422
    assert client.post(kostenpfad + "/einbehalt", json={"datum": "2026-06-09", "betrag": 50}).status_code == 422

    ergebnis = _daten(client.post(kostenpfad + "/einbehalt", json={"datum": TAG, "betrag": 50}), 201)
    e = ergebnis["einbehalt"]
    assert Decimal(e["betrag"]) == 50 and e["datum"] == TAG and e["ausgabe_angelegt"]
    assert ergebnis["ausgabe"]["bezahlt_am"] == TAG and Decimal(ergebnis["ausgabe"]["betrag"]) == 50

    # Der Mieter hat 300 € gezahlt: Kosten 50 € und Hauptforderung 250 € sind getilgt.
    a = _aufstellung(client, vorgang)
    assert Decimal(a["berichtigt"]["stand_gesamt"]) == 250
    akte = _daten(client.get(vorgang))
    einbehalt = next(z for z in akte["zahlungen"] if z["id"] == e["mahnzahlung_id"])
    assert einbehalt["gebucht_am"] is not None and not einbehalt["buchung_veraltet"]
    zahlung = db_session.get(Zahlung, e["zahlung_id"])
    assert zahlung.betrag == 50 and "Gerichtsvollzieher" in zahlung.kommentar
    assert sum(Decimal(str(b)) for b, _ in _aufteilung(_konto(client, vid), {"id": zahlung.id}).values()) == 50

    assert client.post(kostenpfad + "/einbehalt", json={"datum": TAG, "betrag": 10}).status_code == 409
    assert client.delete(kostenpfad).status_code == 409
    assert client.put(kostenpfad, json={"bezeichnung": "Vorschuss", "betrag": 40, "entstanden_am": "2026-06-10"}).status_code == 422
    assert client.delete(f"/mahnwesen/zahlungen/{e['mahnzahlung_id']}").status_code == 409

    ausgabe_id = ergebnis["ausgabe"]["id"]
    assert client.delete(kostenpfad + "/einbehalt").status_code == 204
    db_session.expire_all()
    assert db_session.get(Zahlung, e["zahlung_id"]) is None
    assert db_session.get(Ausgabe, ausgabe_id) is None
    nachher = _daten(client.get(kostenpfad))
    assert nachher["einbehalt"] is None and nachher["ausgabe_id"] is None
    assert Decimal(_aufstellung(client, vorgang)["berichtigt"]["stand_gesamt"]) == 300


def test_einbehalt_nur_fuer_unbezahlte_kosten_und_beim_loeschen_des_vorgangs(client, stamm, db_session):
    _, vid = stamm
    vorgang, kostenpfad, kosten = _vorgang_mit_einzug(client, vid, db_session)
    _daten(client.post(kostenpfad + "/ausgabe", json={"bezahlt_am": "2026-06-10"}), 201)
    assert client.post(kostenpfad + "/einbehalt", json={"datum": TAG, "betrag": 50}).status_code == 409
    assert client.delete(kostenpfad + "/ausgabe").status_code == 204
    e = _daten(client.post(kostenpfad + "/einbehalt", json={"datum": TAG, "betrag": 30}), 201)["einbehalt"]
    assert client.delete(vorgang).status_code == 204
    db_session.expire_all()
    assert db_session.get(Zahlung, e["zahlung_id"]) is None


def test_verjaehrungshinweise_nach_titel_und_vollstreckungsantrag(client, stamm, db_session):
    _, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, art="vollstreckungsbescheid", tag=TITELDATUM)
    _posten(client, stufe, "TEST-Hauptforderung", 500, forderung_ids=[fid],
            zins_art="basis_plus", zins_wert=5, zinsen_ab="2026-02-01")
    akte = db_session.get(Mahnvorgang, int(vorgang.rsplit("/", 1)[1]))
    titel, zinsen = mahnakte.verjaehrung_hinweise(akte, date(2027, 1, 1))
    assert "31.05.2056" in titel
    assert "31.12.2029" in zinsen and not zinsen.startswith("Achtung")
    assert mahnakte.verjaehrung_hinweise(akte, date(2029, 8, 1))[1].startswith("Achtung")

    _massnahme(client, vorgang, beantragt_am="2027-03-15")
    db_session.expire_all()
    _, neu = mahnakte.verjaehrung_hinweise(akte, date(2027, 4, 1))
    assert "15.03.2030" in neu and "neu begonnen" in neu
    assert "abgelaufen" in mahnakte.verjaehrung_hinweise(akte, date(2030, 4, 1))[1]
    assert _daten(client.get(vorgang))["verjaehrung_hinweise"]


def test_verjaehrungshinweis_ohne_titel(client, stamm, db_session):
    _, vid = stamm
    fid = _jan_kaltmiete(client, vid, db_session)
    vorgang, stufe = _akte(client, vid, art="mahnung", tag="2026-03-01")
    _posten(client, stufe, "TEST-Hauptforderung", 500, forderung_ids=[fid])
    akte = db_session.get(Mahnvorgang, int(vorgang.rsplit("/", 1)[1]))
    (hinweis,) = mahnakte.verjaehrung_hinweise(akte, date(2026, 6, 1))
    assert "aus 2026" in hinweis and "31.12.2029" in hinweis and "Mahnung" in hinweis
