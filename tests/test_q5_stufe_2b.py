"""Individuelle AfA und Sonderposten: Referenzwerte unabhängig aus den freigegebenen Beispielen."""
from datetime import date
from decimal import Decimal

import pytest

from app.models import Erwerb, Zahlung, AusgabePosition
from app.models_extensions import Dokument
from app.services.q5.erhaltung import jahresbetrag, ALTHINWEIS
from test_q5_stufe_2a import (
    _anlegen, _stamm, _miete, _ausgabe, _kreis_payload, _kreis, _jahr,
    _auswertung, _bestaetigen, _schluessel, P, JAHR, TAG,
)


def _beleg(db, o):
    d = _anlegen(db, Dokument, objekt_typ="immobilie", objekt_id=o.id, kategorie="sonstiges",
                 dateiname="TEST.pdf", pfad="TEST")
    db.commit()
    return d.id


def _post(client, pfad, payload, erwartet=201):
    r = client.post(P + pfad, json=payload)
    assert r.status_code == erwartet, r.text
    return r.json()


def _sonder(kid, pid, dokument, betrag=2400, rolle="sonderwerbungskosten"):
    return {"kreis_id": kid, "eigentuemer_id": pid, "jahr": JAHR, "datum": str(TAG),
            "betrag": str(betrag), "rolle": rolle, "kategorie": "schuldzinsen" if rolle == "sonderwerbungskosten" else "sonstiges",
            "begruendung": "TEST-Nachweis", "dokument_id": dokument, "bestaetigt": True}


def _zuordnung(kid, pid, dokument, quelle, betrag=2400, rolle="sonderwerbungskosten"):
    return {"kreis_id": kid, "eigentuemer_id": pid, "jahr": JAHR, "ausgabe_position_id": quelle,
            "betrag": str(betrag), "rolle": rolle, "begruendung": "TEST-Nachweis", "dokument_id": dokument, "bestaetigt": True}


def _tranche(kid, pid, uid, dokument, basis, beginn="2025-01-01", **extra):
    return {"kreis_id": kid, "eigentuemer_id": pid, "einheit_id": uid, "basis": str(basis), "beginn": beginn,
            "art": "entgeltlich", "satz": "2", "begruendung": "TEST-Nachweis", "dokument_id": dokument,
            "bestaetigt": True, **extra}


def _bestaetigen_jahr(client, kid, jahr):
    r = client.get(P + "/aufstellung", params={"kreis_id": kid, "jahr": jahr})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["bestaetigbar"], a
    r = client.post(f"{P}/kreise/{kid}/bestaetigen", params={"jahr": jahr}, json={"version": a["version"]})
    assert r.status_code == 200, r.text
    return r.json()


def _jahresregeln(client, kid, jahr, kosten=None):
    r = client.put(f"{P}/kreise/{kid}/jahr", params={"jahr": jahr}, json={
        "verfahren": {"status": "feststellung"}, "regel": {"art": "beteiligungsquote", "bestaetigt": True},
        "kostenschluessel": kosten or []})
    assert r.status_code == 200, r.text


def _mehrjahreskreis(es, ps, **extra):
    p = _kreis_payload(es, ps, **extra)
    p["gueltig_bis"] = None
    for z in p["einheiten"] + p["beteiligte"]:
        z["gueltig_bis"] = None
    return p


@pytest.mark.parametrize("vorhanden", [False, True])
def test_q3_3_keine_doppelzaehlung(client, db_session, vorhanden):
    o, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 12000)
    kid = _kreis(client, _kreis_payload(es, ps, quoten=[(7, 10), (3, 10)]))
    _jahr(client, kid)
    d = _beleg(db_session, o)
    if vorhanden:
        a = _ausgabe(db_session, o, es[0], [("schuldzinsen", 2400)])
        _post(client, "/sonderzuordnungen", _zuordnung(kid, ps[0].id, d, a.positionen[0].id))
    else:
        _post(client, "/sonderposten", _sonder(kid, ps[0].id, d))
    a = _bestaetigen(client, kid)
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["6000.00", "3600.00"]
    assert a["ergebnis"] == "9600.00"
    assert a["gemeinsam"]["werbungskosten"] == "0.00"
    assert a["gemeinsam"]["sonderwerbungskosten"] == "2400.00"
    assert any("IX R 2/24" in h for h in a["hinweise"])
    assert sum(Decimal(p["betrag"]) for p in a["pruefliste"] if p["art"] in {"werbungskosten", "sonderwerbungskosten"}) == 2400


def test_gbr_und_sondereinnahme(client, db_session):
    o, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 10000)
    _ausgabe(db_session, o, es[0], [("verwaltung", 2000)])
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps, form="vv_gbr"))
    _jahr(client, kid, regel={"art": "vereinbart", "vereinbart_am": "2024-12-01", "dokument_id": d,
                             "begruendung": "TEST-Regel", "bestaetigt": True,
                             "quoten": [{"eigentuemer_id": p.id, "zaehler": z, "nenner": 5} for p, z in zip(ps, (3, 2))]})
    _post(client, "/sonderposten", _sonder(kid, ps[0].id, d, 500))
    a = _bestaetigen(client, kid)
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["4300.00", "3200.00"]
    assert a["ergebnis"] == "7500.00"


def test_sonder_e(client, db_session):
    o, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 1000)
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps))
    _jahr(client, kid)
    _post(client, "/sonderposten", _sonder(kid, ps[0].id, d, 120, "sondereinnahme"))
    a = _bestaetigen(client, kid)
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["620.00", "500.00"]
    assert a["ergebnis"] == "1120.00"


def test_sondereinnahme_aus_zahlung(client, db_session):
    o, es, ps = _stamm(db_session)
    z = _miete(db_session, es[0], 1000)
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps))
    _jahr(client, kid)
    p = _zuordnung(kid, ps[0].id, d, None, 120, "sondereinnahme")
    p["zahlung_id"] = z.id
    _post(client, "/sonderzuordnungen", p)
    a = _bestaetigen(client, kid)
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["560.00", "440.00"]
    assert a["ergebnis"] == "1000.00"


def test_q3_4_individuell(client, db_session):
    o, es, ps = _stamm(db_session)
    d = _beleg(db_session, o)
    kid = _kreis(client, _mehrjahreskreis(es, ps, afa="ungeklaert"))
    for p, basis, beginn in zip(ps, (100000, 160000), ("2024-01-01", "2025-04-01")):
        _post(client, "/afa-tranchen", _tranche(kid, p.id, es[0].id, d, basis, beginn))
    for jahr, erwartet in [(2025, ["2000.00", "2400.00"]), (2026, ["2000.00", "3200.00"])]:
        _jahresregeln(client, kid, jahr)
        a = _bestaetigen_jahr(client, kid, jahr)
        assert [p["afa_individuell"] for p in a["beteiligte"]] == erwartet
        assert a["gemeinsam"]["afa"] == "0.00"
        assert Decimal(a["gemeinsam"]["afa_individuell"]) == sum(map(Decimal, erwartet))


def test_erbe_und_restwert(client, db_session):
    o, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 8000)
    _ausgabe(db_session, o, es[0], [("verwaltung", 2000)])
    d = _beleg(db_session, o)
    kid = _kreis(client, _mehrjahreskreis(es, ps, form="erbengemeinschaft", afa="ungeklaert"))
    for p in ps:
        _post(client, "/afa-tranchen", _tranche(kid, p.id, es[0].id, d, 40000, art="fortgefuehrt", bisherige_afa="38000"))
    for jahr, afa, rest in [(2025, "800.00", "1200.00"), (2026, "800.00", "400.00"), (2027, "400.00", "0.00"), (2028, "0.00", "0.00")]:
        _jahresregeln(client, kid, jahr)
        a = _bestaetigen_jahr(client, kid, jahr)
        assert [p["afa_individuell"] for p in a["beteiligte"]] == [afa, afa]
        assert [p["restwert"] for p in a["pruefliste"] if p["art"] == "afa_individuell"] == [rest, rest]
        if jahr == 2025:
            assert a["ergebnis"] == "4400.00"
            assert [p["ergebnis"] for p in a["beteiligte"]] == ["2200.00", "2200.00"]


def test_teilentgeltlich(client, db_session):
    o, es, ps = _stamm(db_session, anzahl=1)
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps, form="alleineigentum", afa="ungeklaert"))
    _post(client, "/afa-tranchen", _tranche(kid, ps[0].id, es[0].id, d, 40000, gruppe="TEST-TEIL"))
    _post(client, "/afa-tranchen", _tranche(kid, ps[0].id, es[0].id, d, 30000, gruppe="TEST-TEIL", art="fortgefuehrt", bisherige_afa="12000"))
    _jahr(client, kid, verfahren="einzel")
    a = _bestaetigen(client, kid)
    assert a["gemeinsam"]["afa_individuell"] == "1400.00"
    assert sum(Decimal(p["restwert"]) for p in a["pruefliste"] if p["art"] == "afa_individuell") == 56600


def test_ergaenzung(client, db_session):
    o, es, ps = _stamm(db_session)
    er = _anlegen(db_session, Erwerb, datum=date(2024, 1, 1), kaufpreis=100000, gebaeudeanteil=100, afa_satz=2)
    es[0].erwerb_id = er.id
    db_session.commit()
    _miete(db_session, es[0], 6000)
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps, form="vv_gbr", afa="gemeinsam"))
    _jahr(client, kid)
    _post(client, "/afa-tranchen", _tranche(kid, ps[0].id, es[0].id, d, 75000, ergaenzung=True))
    a = _bestaetigen(client, kid)
    assert a["gemeinsam"]["afa"] == "2000.00"
    assert a["beteiligte"][0]["ergaenzung"] == "500.00"  # Abzugsgröße +500, Ergebniseffekt -500.
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["1500.00", "2000.00"]
    assert a["ergebnis"] == "3500.00"


def _verteilung(pos, jahre=5, **extra):
    return {"ausgabe_position_id": pos, "jahre": jahre, "erstes_jahr": JAHR,
            "wohnzwecke_bestaetigt": True, "bestaetigt": True, "begruendung": "TEST-Nachweis", **extra}


def test_82b_1_und_altweg(client, db_session):
    o, es, ps = _stamm(db_session)
    z = _miete(db_session, es[0], 12000)
    for jahr in range(2026, 2030):
        _anlegen(db_session, Zahlung, mietvertrag_id=z.mietvertrag_id, datum=date(jahr, 6, 15), betrag=12000, art="miete")
    db_session.commit()
    aus = _ausgabe(db_session, o, es[0], [("instandhaltung", 10000)])
    kid = _kreis(client, _mehrjahreskreis(es, ps))
    _jahr(client, kid)
    vorher = _bestaetigen(client, kid)
    assert vorher["ergebnis"] == "2000.00"
    alt = client.get("/steuer/aufstellung", params={"immobilie_id": o.id, "jahr": JAHR}).json()
    _post(client, "/erhaltungsverteilungen", _verteilung(aus.positionen[0].id))
    summe = 0
    for jahr in range(2025, 2030):
        _jahresregeln(client, kid, jahr)
        a = _bestaetigen_jahr(client, kid, jahr)
        assert a["ergebnis"] == "10000.00"
        assert [p["ergebnis"] for p in a["beteiligte"]] == ["5000.00", "5000.00"]
        summe += Decimal(a["gemeinsam"]["werbungskosten"])
        assert any(p["quelle"] == "verteilung_82b" for p in a["pruefliste"])
    assert summe == 10000
    neu = client.get("/steuer/aufstellung", params={"immobilie_id": o.id, "jahr": JAHR}).json()
    assert ALTHINWEIS in neu["hinweise"]
    neu["hinweise"].remove(ALTHINWEIS)
    assert neu == alt


def test_82b_2_restcent():
    assert [jahresbetrag(100000, 3, i) for i in range(3)] == [33334, 33333, 33333]


def test_82b_3_objektkosten(client, db_session):
    o, es, ps = _stamm(db_session, einheiten=2)
    a = _ausgabe(db_session, o, None, [("instandhaltung", 3000)])
    k1 = _kreis(client, _mehrjahreskreis(es[:1], ps[:1], form="bruchteil"))
    k2 = _kreis(client, _mehrjahreskreis(es[1:], ps[1:], form="bruchteil"))
    _jahresregeln(client, k1, 2025, [_schluessel(o, 1, 3)])
    _jahresregeln(client, k2, 2025, [_schluessel(o, 2, 3)])
    _post(client, "/erhaltungsverteilungen", _verteilung(a.positionen[0].id, 2))
    for jahr in (2025, 2026):
        _jahresregeln(client, k1, jahr, [_schluessel(o, 1, 3)])
        _jahresregeln(client, k2, jahr, [_schluessel(o, 2, 3)])
        assert _bestaetigen_jahr(client, k1, jahr)["gemeinsam"]["werbungskosten"] == "500.00"
        assert _bestaetigen_jahr(client, k2, jahr)["gemeinsam"]["werbungskosten"] == "1000.00"


def test_82b_4_ende_kreis(client, db_session):
    o, es, ps = _stamm(db_session)
    a = _ausgabe(db_session, o, es[0], [("instandhaltung", 1000)])
    payload = _mehrjahreskreis(es, ps)
    payload["gueltig_bis"] = "2027-06-30"
    for z in payload["einheiten"] + payload["beteiligte"]:
        z["gueltig_bis"] = "2027-06-30"
    kid = _kreis(client, payload)
    _jahr(client, kid)
    _post(client, "/erhaltungsverteilungen", _verteilung(a.positionen[0].id))
    for jahr in (2027, 2028):
        a = client.get(P + "/aufstellung", params={"kreis_id": kid, "jahr": jahr}).json()
        assert a["status"] == "unvollstaendig" and a["ergebnis"] is None
        assert any("Restabzug" in h for h in a["hinweise"])


def test_422_und_invalidierung(client, db_session):
    o, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 1000)
    a = _ausgabe(db_session, o, es[0], [("weg_ruecklage", 300), ("tilgung", 200), ("schuldzinsen", 50)])
    d = _beleg(db_session, o)
    payload = _kreis_payload(es, ps)
    kid = _kreis(client, payload)
    _jahr(client, kid)
    p = a.positionen
    for pos in p[:2]:
        _post(client, "/sonderzuordnungen", _zuordnung(kid, ps[0].id, d, pos.id, 10), 422)
    _post(client, "/sonderzuordnungen", _zuordnung(kid, ps[0].id, d, p[2].id, 60), 422)
    _post(client, "/sonderzuordnungen", _zuordnung(kid, 99999, d, p[2].id, 10), 422)
    _post(client, "/erhaltungsverteilungen", _verteilung(p[2].id, 2), 422)
    for n in (1, 6):
        _post(client, "/erhaltungsverteilungen", _verteilung(p[2].id, n), 422)
    _post(client, "/afa-tranchen", _tranche(kid, ps[0].id, es[0].id, d, 10000), 422)
    _post(client, "/afa-tranchen", _tranche(kid, ps[0].id, es[0].id, d, 10000, satz="4"), 422)
    z = _post(client, "/sonderzuordnungen", _zuordnung(kid, ps[0].id, d, p[2].id, 50))
    alt = _bestaetigen(client, kid)
    assert alt["ergebnis"] == "950.00"
    pos = db_session.get(AusgabePosition, p[2].id)
    pos.kategorie = "weg_ruecklage"
    db_session.commit()
    neu = _auswertung(client, kid)
    assert neu["ergebnis"] is None and any("Quelle geändert" in h for h in neu["hinweise"])
    assert client.post(f"{P}/kreise/{kid}/bestaetigen", params={"jahr": JAHR}, json={"version": alt["version"]}).status_code == 409
    payload["beteiligte"] = [payload["beteiligte"][1]]
    payload["beteiligte"][0]["nenner"] = 1
    assert client.put(f"{P}/kreise/{kid}", json=payload).status_code == 200
    zs = client.get(P + "/sonderzuordnungen", params={"kreis_id": kid, "jahr": JAHR}).json()
    assert zs[0]["id"] == z["id"] and not zs[0]["aktiv"] and not zs[0]["bestaetigt"]
    payload["rechtsform"], payload["auswertbar"] = "gmbh", False
    payload["einheiten"][0]["afa_status"] = "ungeklaert"
    assert client.put(f"{P}/kreise/{kid}", json=payload).status_code == 200
    assert _auswertung(client, kid)["status"] == "nicht_unterstuetzt"


def test_afa_ueberlappung_und_abgang(client, db_session):
    o, es, ps = _stamm(db_session, anzahl=1)
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps, form="alleineigentum", afa="ungeklaert"))
    p = _tranche(kid, ps[0].id, es[0].id, d, 10000, ende="2025-06-30")
    _post(client, "/afa-tranchen", p)
    _post(client, "/afa-tranchen", p, 422)
    a = _jahr(client, kid, verfahren="einzel")
    assert a["ergebnis"] is None and any("Abgangsmonat" in h for h in a["hinweise"])


def test_dublette_braucht_bestaetigung(client, db_session):
    o, es, ps = _stamm(db_session)
    _ausgabe(db_session, o, es[0], [("verwaltung", 500)])
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps))
    _jahr(client, kid)
    p = _sonder(kid, ps[0].id, d, 500)
    z = _post(client, "/sonderposten", p)
    assert any("Dublette" in h for h in _auswertung(client, kid)["hinweise"])
    p["keine_dublette"] = True
    assert client.put(f"{P}/sonderposten/{z['id']}", json=p).status_code == 200
    assert _bestaetigen(client, kid)["ergebnis"] == "-1000.00"


def test_sonderposten_nur_positiv(client, db_session):
    o, es, ps = _stamm(db_session)
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps))
    _jahr(client, kid)
    for betrag in (-100, 0):
        _post(client, "/sonderposten", _sonder(kid, ps[0].id, d, betrag), 422)
        _post(client, "/sonderposten", _sonder(kid, ps[0].id, d, betrag, "sondereinnahme"), 422)


def test_quelle_geloescht_bleibt_pruefpflichtig(client, db_session):
    o, es, ps = _stamm(db_session)
    a = _ausgabe(db_session, o, es[0], [("schuldzinsen", 50)])
    d = _beleg(db_session, o)
    kid = _kreis(client, _kreis_payload(es, ps))
    _jahr(client, kid)
    pos = a.positionen[0]
    z = _post(client, "/sonderzuordnungen", _zuordnung(kid, ps[0].id, d, pos.id, 50))
    _bestaetigen(client, kid)
    db_session.delete(a)
    db_session.commit()
    neu = _auswertung(client, kid)
    assert neu["ergebnis"] is None
    assert any("Quelle geändert" in h for h in neu["hinweise"])
    zs = client.get(P + "/sonderzuordnungen", params={"kreis_id": kid, "jahr": JAHR}).json()
    assert zs[0]["id"] == z["id"] and zs[0]["ausgabe_position_id"] is None and zs[0]["aktiv"]


def test_82b_geaenderte_quelle(client, db_session):
    o, es, ps = _stamm(db_session)
    a = _ausgabe(db_session, o, es[0], [("instandhaltung", 1000)])
    kid = _kreis(client, _mehrjahreskreis(es, ps))
    _jahr(client, kid)
    _post(client, "/erhaltungsverteilungen", _verteilung(a.positionen[0].id))
    _bestaetigen(client, kid)
    a.positionen[0].betrag = Decimal("1200")
    db_session.commit()
    neu = _auswertung(client, kid)
    assert neu["ergebnis"] is None
    assert any("Quelle geändert" in h for h in neu["hinweise"])
