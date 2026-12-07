"""Unabhängige Sollwerte für § 11, Storno, Historie, Export."""
import csv
import io
from datetime import date
from decimal import Decimal

import pytest

from app.models import Forderung, Zahlung, ZahlungZuordnung
from app.models_q5 import SteuerJahresabschluss
from test_q5_stufe_2a import (
    _anlegen, _ausgabe, _auswertung, _bestaetigen, _kreis, _kreis_payload,
    _jahr, _miete, _stamm, P, JAHR,
)
from test_q5_stufe_2b import (
    _beleg, _bestaetigen_jahr, _jahresregeln, _mehrjahreskreis, _post, _sonder,
)


def _jan(db, e):
    z = _miete(db, e, 1000)
    z.datum = date(2026, 1, 5)
    f = _anlegen(db, Forderung, mietvertrag_id=z.mietvertrag_id, einheit_id=e.id,
                 monat=date(2025, 12, 1), typ="kaltmiete", betrag=1000,
                 faellig_am=date(2025, 12, 31), von=date(2025, 12, 1), bis=date(2025, 12, 31),
                 tage=31, tage_im_monat=31)
    _anlegen(db, ZahlungZuordnung, zahlung_id=z.id, forderung_id=f.id, betrag=1000, methode="manuell")
    db.commit()
    return z


def _jk(z, **extra):
    return {"zahlung_id": z.id, "zahlungsjahr": 2026, "zieljahr": 2025, "faellig_am": "2025-12-31",
            "regelmaessig_bestaetigt": True, "begruendung": "TEST-Nachweis", "bestaetigt": True, **extra}


def _get(client, kid, jahr):
    return client.get(P + "/aufstellung", params={"kreis_id": kid, "jahr": jahr}).json()


def test_jan_und_vorschlag(client, db_session):
    o, es, ps = _stamm(db_session)
    z = _jan(db_session, es[0])
    kid = _kreis(client, _mehrjahreskreis(es, ps))
    for jahr in (2025, 2026):
        _jahresregeln(client, kid, jahr)
        assert _get(client, kid, jahr)["ergebnis"] is None
    quellen = client.get(P + "/quellen", params={"kreis_id": kid, "jahr": 2025}).json()
    assert next(q for q in quellen if q["quellart"] == "zahlung" and q["quell_id"] == z.id)["vorschlag"] == {
        "faellig_am": "2025-12-31", "zieljahr": 2025, "bestaetigt": False}
    _post(client, "/jahreskorrekturen", _jk(z, faellig_am="2025-12-03"), 422)
    _post(client, "/jahreskorrekturen", _jk(z, zieljahr=2026), 422)
    z.datum = date(2026, 1, 12)
    db_session.commit()
    _post(client, "/jahreskorrekturen", _jk(z), 422)
    z.datum = date(2026, 1, 5)
    db_session.commit()
    _post(client, "/jahreskorrekturen", _jk(z))
    _post(client, "/jahreskorrekturen", _jk(z), 422)
    a = _bestaetigen_jahr(client, kid, 2025)
    b = _bestaetigen_jahr(client, kid, 2026)
    assert a["ergebnis"] == "1000.00" and b["ergebnis"] == "0.00"
    assert any(p["quelle"] == "jahreskorrektur_11" and p["original_id"] == z.id for p in a["pruefliste"])
    assert not b["pruefliste"]
    assert not any("Jahreswechsel" in h for h in a["hinweise"] + b["hinweise"])
    d = _beleg(db_session, o)
    sonder = {"kreis_id": kid, "eigentuemer_id": ps[0].id, "jahr": 2026, "zahlung_id": z.id,
              "betrag": "100", "rolle": "sondereinnahme", "begruendung": "TEST", "dokument_id": d, "bestaetigt": True}
    _post(client, "/sonderzuordnungen", sonder, 422)
    sonder["jahr"] = 2025
    _post(client, "/sonderzuordnungen", sonder)
    a = _bestaetigen_jahr(client, kid, 2025)
    assert a["ergebnis"] == "1000.00"
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["550.00", "450.00"]


def test_jan_zinsen(client, db_session):
    o, es, ps = _stamm(db_session)
    a = _ausgabe(db_session, o, es[0], [("schuldzinsen", 300)], vorlage_termin=date(2025, 12, 30))
    a.bezahlt_am = date(2026, 1, 2)
    db_session.commit()
    kid = _kreis(client, _mehrjahreskreis(es, ps))
    for jahr in (2025, 2026):
        _jahresregeln(client, kid, jahr)
    _post(client, "/jahreskorrekturen", {"ausgabe_position_id": a.positionen[0].id, "zahlungsjahr": 2026,
          "zieljahr": 2025, "faellig_am": "2025-12-30", "regelmaessig_bestaetigt": True, "begruendung": "TEST", "bestaetigt": True})
    assert _bestaetigen_jahr(client, kid, 2025)["ergebnis"] == "-300.00"
    assert _bestaetigen_jahr(client, kid, 2026)["ergebnis"] == "0.00"


def test_jan_leistungszeitraum_passt_nicht(client, db_session):
    o, es, ps = _stamm(db_session)
    a = _ausgabe(db_session, o, es[0], [("schuldzinsen", 300)], vorlage_termin=date(2025, 12, 30),
                 leistung_von=date(2026, 1, 1), leistung_bis=date(2026, 3, 31))
    a.bezahlt_am = date(2026, 1, 2)
    db_session.commit()
    kid = _kreis(client, _mehrjahreskreis(es, ps))
    for jahr in (2025, 2026):
        _jahresregeln(client, kid, jahr)
    _post(client, "/jahreskorrekturen", {"ausgabe_position_id": a.positionen[0].id, "zahlungsjahr": 2026,
          "zieljahr": 2025, "faellig_am": "2025-12-30", "regelmaessig_bestaetigt": True, "begruendung": "TEST", "bestaetigt": True}, 422)


@pytest.mark.parametrize(("betrag", "soll"), [(-100, ["-33.34", "-33.33", "-33.33"]), (-50, ["-16.67", "-16.67", "-16.66"])])
def test_storno_spiegelt_original(client, db_session, betrag, soll):
    _, es, ps = _stamm(db_session, anzahl=3)
    z = _miete(db_session, es[0], 100)
    p = _mehrjahreskreis(es, ps)
    kid = _kreis(client, p)
    _jahr(client, kid)
    _bestaetigen(client, kid)
    alt = db_session.query(SteuerJahresabschluss).filter_by(kreis_id=kid, jahr=2025).one()
    snapshot = alt.daten
    # Neue Jahresquoten, kein unterjähriger Wechsel (2c-2 bleibt gesperrt).
    for b in p["beteiligte"]:
        b["gueltig_bis"] = "2025-12-31"
    p["beteiligte"] += [dict(b, gueltig_ab="2026-01-01", gueltig_bis=None, zaehler=n, nenner=4)
                         for b, n in zip(p["beteiligte"][:], (2, 1, 1))]
    assert client.put(f"{P}/kreise/{kid}", json=p).status_code == 200
    _jahresregeln(client, kid, 2026)
    neu = _anlegen(db_session, Zahlung, mietvertrag_id=z.mietvertrag_id, datum=date(2026, 6, 15), betrag=betrag, art="miete")
    db_session.commit()
    assert _get(client, kid, 2026)["ergebnis"] is None
    payload = {"kreis_id": kid, "jahr": 2026, "zahlung_id": neu.id, "original_abschluss_id": alt.id,
               "original_quelle": "zahlung", "original_quelle_id": z.id, "verteilung": "spiegeln",
               "begruendung": "TEST-Rückbuchung", "bestaetigt": True}
    _post(client, "/korrekturbezuege", payload)
    a = _bestaetigen_jahr(client, kid, 2026)
    assert [p["ergebnis"] for p in a["beteiligte"]] == soll
    assert Decimal(a["ergebnis"]) == betrag
    db_session.refresh(alt)
    assert alt.daten == snapshot
    mehr = _anlegen(db_session, Zahlung, mietvertrag_id=z.mietvertrag_id, datum=date(2026, 7, 1), betrag=-100, art="miete")
    db_session.commit()
    _post(client, "/korrekturbezuege", dict(payload, zahlung_id=mehr.id), 422)


def test_abschluss_abweichung_und_export(client, db_session):
    o, es, ps = _stamm(db_session)
    z = _miete(db_session, es[0], 1000)
    _ausgabe(db_session, o, es[0], [("=SUMME(1)", 100)])
    kid = _kreis(client, _kreis_payload(es, ps))
    _jahr(client, kid)
    a = _bestaetigen(client, kid)
    _bestaetigen(client, kid)
    hist = client.get(P + "/jahresabschluesse", params={"kreis_id": kid, "jahr": JAHR}).json()
    assert len(hist) == 2 and hist[1]["ersetzt_am"] is not None and hist[0]["ersetzt_am"] is None
    assert hist[0]["daten"]["ergebnis"] == a["ergebnis"]
    params = {"kreis_id": kid, "jahr": JAHR}
    csv_result = client.get(P + "/aufstellung/csv", params=params)
    assert csv_result.status_code == 200
    assert csv_result.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(csv_result.content.decode("utf-8-sig")), delimiter=";"))
    assert rows[0] == ["Bereich", "Person", "Quelle", "Quelle-ID", "Datum ISO", "Art", "Kategorie", "Betrag"]
    assert any(row[0] == "Ergebnis" and row[1] == "Gemeinschaft gesamt" and row[7] == a["ergebnis"].replace(".", ",") for row in rows)
    assert "'=SUMME(1)" in csv_result.text
    assert client.get(P + "/aufstellung/pdf", params=params).content.startswith(b"%PDF")
    persoenlich = client.get(P + "/aufstellung/csv", params=params | {"eigentuemer_id": ps[0].id})
    assert ps[1].name not in persoenlich.text
    assert client.post(f"/miete/zahlungen/{z.id}/stornieren", json={"grund": "TEST-Storno"}).status_code == 204
    neu = _auswertung(client, kid)
    assert neu["ergebnis"] is None and neu["status"] == "unvollstaendig"
    assert sum(Decimal(p["differenz"]) for p in neu["abweichungen"] if p["art"] == "einnahmen") == -1000
    csv_result = client.get(P + "/aufstellung/csv", params=params)
    assert "keine fertige steuerliche Ergebnissumme" in csv_result.text
    assert not any(row[0] == "Ergebnis" for row in csv.reader(io.StringIO(csv_result.content.decode("utf-8-sig")), delimiter=";"))
    assert client.get(P + "/jahresabschluesse", params=params).json()[0]["daten"] == hist[0]["daten"]


def test_null_und_gesperrter_export(client, db_session):
    _, es, ps = _stamm(db_session)
    payload = _kreis_payload(es, ps)
    kid = _kreis(client, payload)
    _jahr(client, kid)
    assert _auswertung(client, kid)["ergebnis"] is None
    assert _bestaetigen(client, kid)["ergebnis"] == "0.00"
    payload["rechtsform"], payload["auswertbar"] = "gmbh", False
    payload["einheiten"][0]["afa_status"] = "ungeklaert"
    assert client.put(f"{P}/kreise/{kid}", json=payload).status_code == 200
    for typ in ("csv", "pdf"):
        assert client.get(P + "/aufstellung/" + typ, params={"kreis_id": kid, "jahr": JAHR}).status_code == 422


def test_negative_sonderposten_mit_original(client, db_session):
    o, es, ps = _stamm(db_session)
    kid = _kreis(client, _mehrjahreskreis(es, ps))
    d = _beleg(db_session, o)
    _jahr(client, kid)
    z = _post(client, "/sonderposten", _sonder(kid, ps[0].id, d, 100))
    _bestaetigen(client, kid)
    alt = db_session.query(SteuerJahresabschluss).filter_by(kreis_id=kid, jahr=2025).one()
    _jahresregeln(client, kid, 2026)
    neg = dict(_sonder(kid, ps[0].id, d, -50), jahr=2026, datum="2026-07-01")
    _post(client, "/sonderposten", neg, 422)
    _post(client, "/sonderposten/korrektur", {"posten": neg, "original_abschluss_id": alt.id, "original_quelle_id": z["id"]})
    a = _bestaetigen_jahr(client, kid, 2026)
    assert a["gemeinsam"]["sonderwerbungskosten"] == "-50.00" and a["ergebnis"] == "50.00"
