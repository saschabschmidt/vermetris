"""K1-Integrationsfälle: Zusammenspiel bestehender Regeln, keine neue Fachlogik."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy.orm import sessionmaker

from app.db import get_db
from app.main import app
from app.models import Erwerb, Zahlung, ZahlungZuordnung
from app.models_q5 import SteuerBeteiligung, SteuerJahresabschluss, SteuerSonderzuordnung
from q5_konsolidierung_faelle import erbfall
from test_q5_stufe_2a import (
    _anlegen, _ausgabe, _auswertung, _bestaetigen, _jahr, _kreis, _miete, _stamm, P,
)
from test_q5_stufe_2b import (
    _beleg, _bestaetigen_jahr, _jahresregeln, _mehrjahreskreis, _post, _sonder, _tranche, _zuordnung,
)
from test_q5_stufe_2c1 import _get, _jan, _jk


@pytest.mark.parametrize("wahl", ["bfh", "fortfuehrung"])
def test_erbfall_alle_kreise_und_jahre(client, db_session, wahl):
    erbfall(client, db_session, wahl)


def test_jan_mit_beteiligtenwechsel(client, db_session):
    o, es, ps = _stamm(db_session)
    z = _jan(db_session, es[0])
    p = _mehrjahreskreis(es, ps, quoten=[(1, 1), (1, 1)])
    p["beteiligte"][0]["gueltig_bis"] = "2025-12-31"
    p["beteiligte"][1]["gueltig_ab"] = "2026-01-01"
    kid = _kreis(client, p)
    for j in (2025, 2026):
        _jahresregeln(client, kid, j)
    assert _get(client, kid, 2025)["ergebnis"] is None
    _post(client, "/jahreskorrekturen", _jk(z))
    a = _get(client, kid, 2025)
    # § 11 bestimmt nur das Steuerjahr: die Person ist separat zu klären.
    assert a["status"] == "unvollstaendig" and a["ergebnis"] is None
    assert not a["bestaetigbar"]
    u = db_session.query(ZahlungZuordnung).filter_by(zahlung_id=z.id).one()
    kandidaten = a["abschnittspruefung"]["posten"]
    assert any(x["quellart"] == "zahlung_zuordnung" and x["quell_id"] == u.id for x in kandidaten)
    _post(client, "/postenzurechnungen", {
        "kreis_id": kid, "jahr": 2025, "quellart": "zahlung_zuordnung", "quell_id": u.id,
        "art": "person", "eigentuemer_id": ps[0].id, "begruendung": "TEST-Zufluss an Altberechtigten",
        "dokument_id": _beleg(db_session, o), "bestaetigt": True,
    })
    alt = _bestaetigen_jahr(client, kid, 2025)
    neu = _bestaetigen_jahr(client, kid, 2026)
    # 1.000 in 2025 bei A; kein zweiter Ansatz im Zahlungsjahr bei B.
    assert alt["ergebnis"] == "1000.00" and neu["ergebnis"] == "0.00"
    assert {x["eigentuemer_id"]: x["ergebnis"] for x in alt["beteiligte"]} == {ps[0].id: "1000.00"}
    assert {x["eigentuemer_id"]: x["ergebnis"] for x in neu["beteiligte"]} == {ps[1].id: "0.00"}
    assert any(x["quelle"] == "jahreskorrektur_11" and x["original_id"] == z.id for x in alt["pruefliste"])


@pytest.mark.parametrize("historie", [True, False])
def test_spiegelkorrektur_ausgeschiedener_beteiligter(client, db_session, historie):
    _, es, ps = _stamm(db_session)
    z = _miete(db_session, es[0], 100)
    p = _mehrjahreskreis(es, ps)
    for x in p["beteiligte"]:
        x["gueltig_bis"] = "2025-12-31"
    p["beteiligte"].append(dict(p["beteiligte"][0], gueltig_ab="2026-01-01",
                                gueltig_bis=None, zaehler=1, nenner=1))
    kid = _kreis(client, p)
    _jahr(client, kid)
    alt = _bestaetigen(client, kid)
    abschluss = db_session.query(SteuerJahresabschluss).filter_by(kreis_id=kid, jahr=2025).one()
    snapshot = abschluss.daten
    assert [x["ergebnis"] for x in alt["beteiligte"]] == ["50.00", "50.00"]
    _jahresregeln(client, kid, 2026)
    neu = _anlegen(db_session, Zahlung, mietvertrag_id=z.mietvertrag_id,
                   datum=date(2026, 6, 15), betrag=-100, art="miete")
    db_session.commit()
    _post(client, "/korrekturbezuege", {
        "kreis_id": kid, "jahr": 2026, "zahlung_id": neu.id, "original_abschluss_id": abschluss.id,
        "original_quelle": "zahlung", "original_quelle_id": z.id, "verteilung": "spiegeln",
        "begruendung": "TEST-Rückbuchung", "bestaetigt": True,
    })
    if historie:
        a = _bestaetigen_jahr(client, kid, 2026)
        # Original 50/50 vollständig spiegeln, NICHT die aktuelle 100/0-Quote.
        assert [x["ergebnis"] for x in a["beteiligte"]] == ["-50.00", "-50.00"]
        assert a["ergebnis"] == "-100.00"
    else:
        # Simulierte fehlende historische Stammdaten, ohne die unveränderliche
        # Originalabrechnung oder den vorhandenen Korrekturbezug zu verändern.
        b = db_session.query(SteuerBeteiligung).filter_by(kreis_id=kid, eigentuemer_id=ps[1].id).one()
        db_session.delete(b)
        db_session.commit()
        a = _get(client, kid, 2026)
        assert a["status"] == "unvollstaendig" and a["ergebnis"] is None
        assert any("historische Zugehörigkeit" in h for h in a["hinweise"])
    db_session.refresh(abschluss)
    assert abschluss.daten == snapshot


def test_jahrespool_sonderposten_ergaenzung_und_rundung(client, db_session):
    o, es, ps = _stamm(db_session, anzahl=3)
    er = _anlegen(db_session, Erwerb, datum=date(2024, 1, 1), kaufpreis=150000, gebaeudeanteil=100, afa_satz=2)
    es[0].erwerb_id = er.id
    db_session.commit()
    z = _miete(db_session, es[0], Decimal("12000.01"))
    _anlegen(db_session, Zahlung, mietvertrag_id=z.mietvertrag_id,
             datum=date(2025, 7, 15), betrag=Decimal("0.01"), art="miete")
    db_session.commit()
    d = _beleg(db_session, o)
    kid = _kreis(client, _mehrjahreskreis(es, ps, form="vv_gbr", afa="gemeinsam"))
    _jahr(client, kid, regel={
        "art": "jahrespool", "vereinbart_am": "2024-12-01", "dokument_id": d,
        "begruendung": "TEST-Jahrespool", "bestaetigt": True,
        "quoten": [{"eigentuemer_id": p.id, "zaehler": 1, "nenner": 3} for p in ps],
    })
    _post(client, "/sonderposten", _sonder(kid, ps[0].id, d, 500))
    _post(client, "/afa-tranchen", _tranche(kid, ps[0].id, es[0].id, d, 75000, ergaenzung=True))
    a = _bestaetigen(client, kid)
    # Gemeinsam 12.000,02 - 3.000 = 9.000,02, nach dem größten Rest zu Dritteln:
    # 3.000,01 / 3.000,01 / 3.000,00. A zusätzlich 500 Sonder-WK
    # und (1.500 individuelle AfA - 1.000 gemeinsame AfA) = 500 Ergänzung.
    # Einzelposten-Rechenbild: 3.000,02 / 3.000 / 3.000, also Delta -1/+1/0 Cent.
    assert a["jahrespool"]
    assert [x["pool_rundung"] for x in a["beteiligte"]] == ["-0.01", "0.01", "0.00"]
    assert [x["ergebnis"] for x in a["beteiligte"]] == ["2000.01", "3000.01", "3000.00"]
    assert a["gemeinsam"]["afa"] == "3000.00"
    assert a["gemeinsam"]["sonderwerbungskosten"] == "500.00"
    assert a["gemeinsam"]["ergaenzung"] == "500.00"
    assert a["ergebnis"] == "8000.02"
    assert sum(Decimal(x["ergebnis"]) for x in a["beteiligte"]) == Decimal(a["ergebnis"])


def test_invalidierung_abweichung_und_neuer_abschluss(client, db_session):
    _, es, ps = _stamm(db_session)
    z = _miete(db_session, es[0], 1000)
    kid = _kreis(client, _mehrjahreskreis(es, ps))
    _jahr(client, kid)
    vorher = _bestaetigen(client, kid)
    alt = db_session.query(SteuerJahresabschluss).filter_by(kreis_id=kid, jahr=2025).one()
    original = alt.daten
    z.betrag = Decimal("1200")
    db_session.commit()
    offen = _auswertung(client, kid)
    assert offen["status"] == "unvollstaendig" and offen["ergebnis"] is None
    assert offen["version"] != vorher["version"] and offen["bestaetigbar"]
    # Differenz 200, zu gleichen Teilen +100 je Person.
    diff = offen["abweichungen"]
    assert {x["eigentuemer_id"]: x["differenz"] for x in diff if x["art"] == "einnahmen"} == {
        ps[0].id: "100.00", ps[1].id: "100.00",
    }
    r = client.post(f"{P}/kreise/{kid}/bestaetigen", params={"jahr": 2025}, json={"version": vorher["version"]})
    assert r.status_code == 409
    neu = _bestaetigen(client, kid)
    assert neu["ergebnis"] == "1200.00" and neu["abweichungen"] == []
    db_session.expire_all()
    abschluesse = db_session.query(SteuerJahresabschluss).filter_by(kreis_id=kid, jahr=2025).order_by(SteuerJahresabschluss.id).all()
    assert len(abschluesse) == 2
    assert abschluesse[0].daten == original and abschluesse[0].ersetzt_am is not None
    assert abschluesse[1].ersetzt_am is None and abschluesse[1].version == neu["version"]


def test_gleichzeitige_sonderzuordnung_kein_ueberbetrag(client, db_session):
    o, es, ps = _stamm(db_session)
    aus = _ausgabe(db_session, o, es[0], [("verwaltung", 100)])
    kid = _kreis(client, _mehrjahreskreis(es, ps))
    _jahr(client, kid)
    d = _beleg(db_session, o)
    quelle_id = aus.positionen[0].id
    payloads = [_zuordnung(kid, p.id, d, quelle_id, 60) for p in ps]
    db_session.commit()

    # Anders als die normale Client-Fixture: echte separate SQLite-Sessions
    # auf derselben temporären Testdatei, eine pro konkurrierender Anfrage.
    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False)
    alt_override = app.dependency_overrides[get_db]

    def eigene_session():
        with factory() as session:
            yield session

    barrier = Barrier(2)
    def schreiben(payload):
        barrier.wait(timeout=10)
        return client.post(P + "/sonderzuordnungen", json=payload)

    app.dependency_overrides[get_db] = eigene_session
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(schreiben, p) for p in payloads]
            antworten = [f.result(timeout=30) for f in futures]
    finally:
        app.dependency_overrides[get_db] = alt_override

    # 60 + 60 > 100: genau eine darf aktiv sein; die zweite wird abgewiesen.
    assert sorted(r.status_code for r in antworten) == [201, 422]
    db_session.expire_all()
    zeilen = db_session.query(SteuerSonderzuordnung).filter_by(ausgabe_position_id=quelle_id, aktiv=True).all()
    assert len(zeilen) == 1
    assert sum(Decimal(z.betrag) for z in zeilen) == Decimal("60.00")
