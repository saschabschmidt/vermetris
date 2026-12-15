"""Synthetische Referenzwerte und API-Sperren."""
from datetime import date
from decimal import Decimal
from pathlib import Path
import runpy

import pytest

from app.models import Ausgabe, AusgabePosition, Darlehen, Einheit, Erwerb, Immobilie, Mieter, Mietvertrag, Zahlung
from app.models_extensions import Dokument, Eigentuemer, EigentumsAnteil
from app.services import steuer

JAHR = 2025
AB = date(JAHR, 1, 1)
TAG = date(JAHR, 6, 15)
BIS = date(JAHR, 12, 31)
P = "/steuer/q5"


def _anlegen(db, modell, **daten):
    x = modell(**daten)
    db.add(x)
    db.flush()
    return x


def _stamm(db, anzahl=2, einheiten=1):
    o = _anlegen(db, Immobilie, name="TEST-OBJEKT", adresse="TEST")
    es = [_anlegen(db, Einheit, immobilie_id=o.id, typ="Wohnung", bezeichnung=f"TEST-EINHEIT-{i}", flaeche=50)
          for i in range(einheiten)]
    ps = [_anlegen(db, Eigentuemer, name=f"TEST-PERSON-{i}", typ="natuerliche_person") for i in range(anzahl)]
    db.commit()
    return o, es, ps


def _miete(db, e, betrag, art="miete"):
    m = _anlegen(db, Mieter, vorname="TEST", nachname="TEST")
    v = _anlegen(db, Mietvertrag, einheit_id=e.id, mieter_id=m.id, startdatum=AB, anfangssaldo=Decimal("500"))
    z = _anlegen(db, Zahlung, mietvertrag_id=v.id, datum=TAG, betrag=Decimal(str(betrag)), art=art)
    db.commit()
    return z


def _ausgabe(db, o, e, positionen, **extra):
    a = _anlegen(db, Ausgabe, immobilie_id=o.id, einheit_id=e.id if e else None, datum=TAG, bezahlt_am=TAG,
                 positionen=[AusgabePosition(kategorie=k, betrag=Decimal(str(b)), umlagefaehig=False) for k, b in positionen], **extra)
    db.commit()
    return a


def _kreis_payload(es, ps, form="bruchteil", quoten=None, afa="keine", **extra):
    return {"name": "TEST-KREIS", "rechtsform": form, "auswertbar": True,
            "gueltig_ab": str(AB), "gueltig_bis": str(BIS),
            "einheiten": [{"einheit_id": e.id, "gueltig_ab": str(AB), "gueltig_bis": str(BIS), "afa_status": afa} for e in es],
            "beteiligte": [{"eigentuemer_id": p.id, "gueltig_ab": str(AB), "gueltig_bis": str(BIS),
                            "zaehler": q[0], "nenner": q[1], "rolle": "miteigentuemer"}
                           for p, q in zip(ps, quoten or [(1, len(ps))] * len(ps))], **extra}


def _kreis(client, payload):
    r = client.post(P + "/kreise", json=payload)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _jahr(client, kid, verfahren="feststellung", regel=None, kosten=None, kg=False, **extra):
    r = client.put(f"{P}/kreise/{kid}/jahr", params={"jahr": JAHR},
                   json={"verfahren": {"status": verfahren, "begruendung": "TEST-Grund" if verfahren == "entbehrlich_bestaetigt" else None,
                                      "kg_verlustbeschraenkung_nicht_relevant": kg},
                         "regel": regel or {"art": "beteiligungsquote", "bestaetigt": True},
                         "kostenschluessel": kosten or [], **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _auswertung(client, kid):
    r = client.get(P + "/aufstellung", params={"kreis_id": kid, "jahr": JAHR})
    assert r.status_code == 200, r.text
    return r.json()


def _bestaetigen(client, kid):
    a = _auswertung(client, kid)
    assert a["bestaetigbar"], a
    r = client.post(f"{P}/kreise/{kid}/bestaetigen", params={"jahr": JAHR}, json={"version": a["version"]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "vollstaendig_zur_pruefung", r.text
    return r.json()


def _schluessel(o, z, n):
    return {"immobilie_id": o.id, "grundlage": "manuell", "zaehler": z, "nenner": n, "bestaetigt": True,
            "begruendung": "TEST-geprüfter Schlüssel"}


def test_q3_5_unbestimmt(client, db_session):
    o, es, ps = _stamm(db_session, anzahl=1)
    _miete(db_session, es[0], 1000)
    kid = _kreis(client, _kreis_payload(es, ps, quoten=[(4, 5)]))
    a = _jahr(client, kid)
    assert a["status"] == "unvollstaendig" and a["ergebnis"] is None
    assert a["gemeinsam"] is None and a["beteiligte"] == []
    teile = a["pruefliste"][0]["zuordnungen"]
    assert {t["eigentuemer_id"]: t["betrag"] for t in teile} == {ps[0].id: "800.00", None: "200.00"}


def test_q3_6_drittel_api(client, db_session):
    _, es, ps = _stamm(db_session, anzahl=3)
    _miete(db_session, es[0], 100)
    kid = _kreis(client, _kreis_payload(es, ps))
    _jahr(client, kid)
    a = _bestaetigen(client, kid)
    assert a["ergebnis"] == "100.00"
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["33.34", "33.33", "33.33"]


def test_ehegatten_bruchteil(client, db_session):
    o, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 8000)
    _ausgabe(db_session, o, es[0], [("verwaltung", 2000)])
    kid = _kreis(client, _kreis_payload(es, ps, form="ehegatten_bruchteil"))
    _jahr(client, kid, verfahren="entbehrlich_bestaetigt")
    a = _bestaetigen(client, kid)
    assert a["ergebnis"] == "6000.00"
    assert [(p["ergebnis"], p["orientierung"]) for p in a["beteiligte"]] == [("3000.00", "Anlage V")] * 2


@pytest.mark.parametrize("form", ["vv_gbr", "vv_egbr"])
def test_gbr_abweichende_verteilung(client, db_session, form):
    o, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 10000)
    _ausgabe(db_session, o, es[0], [("verwaltung", 2000)])
    d = _anlegen(db_session, Dokument, objekt_typ="immobilie", objekt_id=o.id,
                 kategorie="sonstiges", dateiname="TEST.pdf", pfad="TEST")
    db_session.commit()
    kid = _kreis(client, _kreis_payload(es, ps, form=form))
    regel = {"art": "vereinbart", "vereinbart_am": "2024-12-01", "dokument_id": d.id,
             "begruendung": "TEST-Vertrag", "bestaetigt": True,
             "quoten": [{"eigentuemer_id": p.id, "zaehler": z, "nenner": 5} for p, z in zip(ps, (3, 2))]}
    _jahr(client, kid, regel=regel)
    a = _bestaetigen(client, kid)
    assert a["ergebnis"] == "8000.00"
    assert [(p["ergebnis"], p["orientierung"]) for p in a["beteiligte"]] == [
        ("4800.00", "Anteil für Anlage V-Sonstige"), ("3200.00", "Anteil für Anlage V-Sonstige")]


def test_kg_nur_mit_bestaetigung(client, db_session):
    _, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 1000)
    kid = _kreis(client, _kreis_payload(es, ps, form="vv_kg", quoten=[(7, 10), (3, 10)]))
    a = _jahr(client, kid)
    assert a["status"] == "nicht_unterstuetzt" and a["ergebnis"] is None and a["pruefliste"] == []
    _jahr(client, kid, kg=True)
    a = _bestaetigen(client, kid)
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["700.00", "300.00"]


@pytest.mark.parametrize("form", ["gmbh", "ug", "ag", "genossenschaft", "stiftung", "gewerbliche_personengesellschaft", "unbekannt"])
def test_sperre_inkl_altansichten(client, db_session, form):
    o, es, ps = _stamm(db_session, anzahl=1)
    _miete(db_session, es[0], 1000)
    _anlegen(db_session, EigentumsAnteil, einheit_id=es[0].id, eigentuemer_id=ps[0].id, zaehler=1, nenner=1, gueltig_ab=AB)
    db_session.commit()
    payload = _kreis_payload(es, ps, form=form, afa="ungeklaert", auswertbar=False)
    kid = _kreis(client, payload)
    a = _auswertung(client, kid)
    assert a["status"] == "nicht_unterstuetzt" and a["ergebnis"] is None and a["gemeinsam"] is None
    assert a["pruefliste"] == a["beteiligte"] == []
    for endung in ("", "/csv", "/pdf"):
        r = client.get("/steuer/aufstellung" + endung, params={"immobilie_id": o.id, "jahr": JAHR})
        assert r.status_code == 422
        assert "keine steuerliche Auswertung" in r.json()["detail"]
    alt = client.get("/eigentum/eigentuemer-auswertung", params={"jahr": JAHR}).json()["eigentuemer"][0]
    assert alt["steuer_ergebnis"] is None and alt["objekte"][0]["steuer_ergebnis"] is None


def test_niessbrauch_sperrt(client, db_session):
    _, es, ps = _stamm(db_session, anzahl=1)
    _miete(db_session, es[0], 4000)
    kid = _kreis(client, _kreis_payload(es, ps, form="alleineigentum", niessbrauch_ab=str(AB), niessbrauch_notiz="TEST"))
    a = _auswertung(client, kid)
    assert a["status"] == "nicht_unterstuetzt" and a["ergebnis"] is None and a["pruefliste"] == []


def test_mehrere_kreise_objektkosten_einmal(client, db_session):
    o, es, ps = _stamm(db_session, einheiten=2)
    _ausgabe(db_session, o, None, [("verwaltung", 300)])
    k1 = _kreis(client, _kreis_payload(es[:1], ps[:1], form="alleineigentum"))
    k2 = _kreis(client, _kreis_payload(es[1:], ps[1:], form="alleineigentum"))
    a = _jahr(client, k1, verfahren="einzel", kosten=[_schluessel(o, 1, 3)])
    assert a["ergebnis"] is None
    assert [x["betrag"] for x in a["pruefliste"] if x["objektweiter_rest"]] == ["200.00"]
    _jahr(client, k2, verfahren="einzel", kosten=[_schluessel(o, 2, 3)])
    a1, a2 = _bestaetigen(client, k1), _bestaetigen(client, k2)
    assert (a1["ergebnis"], a2["ergebnis"]) == ("-100.00", "-200.00")


def test_null_und_ungueltige_jahresversion(client, db_session):
    _, es, ps = _stamm(db_session, anzahl=1)
    kid = _kreis(client, _kreis_payload(es, ps, form="alleineigentum"))
    a = _jahr(client, kid, verfahren="einzel")
    assert a["ergebnis"] is None and a["status"] == "unvollstaendig"
    a = _bestaetigen(client, kid)
    assert a["ergebnis"] == "0.00"
    _miete(db_session, es[0], 100)
    neu = _auswertung(client, kid)
    assert neu["ergebnis"] is None and neu["version"] != a["version"]
    r = client.post(f"{P}/kreise/{kid}/bestaetigen", params={"jahr": JAHR}, json={"version": a["version"]})
    assert r.status_code == 409
    assert _bestaetigen(client, kid)["ergebnis"] == "100.00"


def test_nicht_abziehbar_und_kaution(client, db_session):
    o, es, ps = _stamm(db_session, anzahl=1)
    _miete(db_session, es[0], 1000)
    _miete(db_session, es[0], 1000, art="kaution")
    _ausgabe(db_session, o, es[0], [("weg_ruecklage", 300), ("tilgung", 200), ("schuldzinsen", 50)])
    kid = _kreis(client, _kreis_payload(es, ps, form="alleineigentum"))
    _jahr(client, kid, verfahren="einzel")
    a = _bestaetigen(client, kid)
    assert a["gemeinsam"] == {"einnahmen": "1000.00", "werbungskosten": "50.00", "nicht_abziehbar": "500.00", "afa": "0.00", "ergebnis": "950.00",
                              "sondereinnahmen": "0.00", "sonderwerbungskosten": "0.00",
                              "afa_individuell": "0.00", "ergaenzung": "0.00"}


def test_plan_zinsen_nicht_als_ist(client, db_session):
    o, es, ps = _stamm(db_session, anzahl=1)
    d = _anlegen(db_session, Darlehen, immobilie_id=o.id, kreditgeber="TEST", ursprungsbetrag=10000)
    db_session.commit()
    _ausgabe(db_session, o, es[0], [("schuldzinsen", 50)], darlehen_id=d.id, beschreibung="Schuldzinsen laut Darlehensplan")
    kid = _kreis(client, _kreis_payload(es, ps, form="alleineigentum"))
    a = _jahr(client, kid, verfahren="einzel")
    assert a["status"] == "unvollstaendig" and a["ergebnis"] is None
    assert any("Zinsnachweis" in h for h in a["hinweise"])


def test_schnellweg_und_gesellschaft_unbekannt(client, db_session):
    o, es, ps = _stamm(db_session, anzahl=1)
    _miete(db_session, es[0], 1000)
    _anlegen(db_session, EigentumsAnteil, einheit_id=es[0].id, eigentuemer_id=ps[0].id, zaehler=1, nenner=1, gueltig_ab=AB)
    o2, es2, ps2 = _stamm(db_session, anzahl=1)
    ps2[0].typ = "gesellschaft"
    _anlegen(db_session, EigentumsAnteil, einheit_id=es2[0].id, eigentuemer_id=ps2[0].id, zaehler=1, nenner=1, gueltig_ab=AB)
    db_session.commit()
    v = client.get(P + "/vorschlaege", params={"jahr": JAHR}).json()
    je = {x["immobilie_id"]: x for x in v}
    assert je[o.id]["rechtsform"] == "alleineigentum" and je[o.id]["bestaetigbar"]
    assert je[o2.id]["rechtsform"] == "unbekannt" and not je[o2.id]["bestaetigbar"]
    r = client.post(f"{P}/vorschlaege/{o.id}/bestaetigen", params={"jahr": JAHR},
                    json={"verfahren": {"status": "einzel"}, "afa_status": "keine", "jahr_bestaetigen": True})
    assert r.status_code == 201, r.text
    assert r.json()["ergebnis"] == "1000.00"
    r2 = client.post(f"{P}/vorschlaege/{o2.id}/bestaetigen", params={"jahr": JAHR},
                     json={"verfahren": {"status": "einzel"}, "afa_status": "keine", "jahr_bestaetigen": True})
    assert r2.status_code == 422


def test_wechsel_im_jahr(client, db_session):
    _, es, ps = _stamm(db_session)
    _miete(db_session, es[0], 1000)
    p = _kreis_payload(es, ps, quoten=[(1, 1), (1, 1)])
    p["beteiligte"][0]["gueltig_bis"] = "2025-06-30"
    p["beteiligte"][1]["gueltig_ab"] = "2025-07-01"
    kid = _kreis(client, p)
    a = _jahr(client, kid)
    assert a["status"] == "unvollstaendig" and a["ergebnis"] is None
    assert any("Wechsel im Jahr" in h for h in a["hinweise"])
    assert any("einzeln zuordnen" in h for h in a["hinweise"])


def test_selbstnutzung_unbestimmt(client, db_session):
    o, es, ps = _stamm(db_session, anzahl=1)
    _ausgabe(db_session, o, es[0], [("verwaltung", 100)])
    p = _kreis_payload(es, ps, form="alleineigentum", afa="ungeklaert")
    p["einheiten"][0]["selbstgenutzt"] = True
    kid = _kreis(client, p)
    a = _jahr(client, kid, verfahren="einzel")
    assert a["ergebnis"] is None
    assert a["pruefliste"][0]["zuordnungen"] == [{"eigentuemer_id": None, "betrag": "100.00"}]


def test_gemeinsame_afa(client, db_session):
    o, es, ps = _stamm(db_session)
    er = _anlegen(db_session, Erwerb, datum=date(2024, 1, 1), kaufpreis=100000, gebaeudeanteil=100, afa_satz=2, baujahr=1990)
    es[0].erwerb_id = er.id
    for p in ps:
        _anlegen(db_session, EigentumsAnteil, einheit_id=es[0].id, eigentuemer_id=p.id, zaehler=1, nenner=2,
                 gueltig_ab=date(2024, 1, 1), erwerb_id=er.id)
    db_session.commit()
    _miete(db_session, es[0], 8000)
    kid = _kreis(client, _kreis_payload(es, ps, afa="gemeinsam"))
    _jahr(client, kid)
    a = _bestaetigen(client, kid)
    assert a["gemeinsam"]["afa"] == "2000.00"
    assert [p["ergebnis"] for p in a["beteiligte"]] == ["3000.00", "3000.00"]
    assert o.id


@pytest.mark.parametrize(("baujahr", "satz"), [(1924, "2.5"), (1925, "2"), (2023, "3")])
def test_afa_vorschlag_nur_explizite_speicherung(client, db_session, baujahr, satz):
    _, es, _ = _stamm(db_session, anzahl=1)
    er = _anlegen(db_session, Erwerb, datum=date(2024, 1, 1), kaufpreis=100000, gebaeudeanteil=100, baujahr=baujahr)
    es[0].erwerb_id = er.id
    db_session.commit()
    v = client.get(P + "/afa-vorschlaege").json()
    assert v[0]["satz"] == satz
    db_session.refresh(er)
    assert er.afa_satz is None
    r = client.post(f"{P}/afa-vorschlaege/{er.id}/bestaetigen", json={"wohngebaeude": True, "satz": satz})
    assert r.status_code == 200, r.text
    db_session.refresh(er)
    assert er.afa_satz == Decimal(satz)


def _ohne_vordruck(a: dict) -> dict:
    """Ohne die spätere Zuordnung zur Anlage V (15.12.2026); die Beträge und Zeilen bleiben unverändert."""
    weg = ("vordruck", "art", "kategorie")
    a = {k: v for k, v in a.items() if k not in ("allgemein", "formularjahr")}
    a["einnahmen"] = [{k: v for k, v in x.items() if k not in weg} for x in a["einnahmen"]]
    a["werbungskosten"] = [{**g, "posten": [{k: v for k, v in p.items() if k not in weg} for p in g["posten"]]}
                           for g in a["werbungskosten"]]
    a["afa"] = [{k: v for k, v in z.items() if k not in weg} for z in a["afa"]]
    return a


def test_bestand_aufstellung_identisch_vorher_nachher(client, db_session):
    """Baseline ist die unveränderte Datei vor der Zuordnung je Beteiligtem, keine zweite Produktionsrechnung."""
    vorher = runpy.run_path(str(Path(__file__).parent / "fixtures" / "q5_steuer_vorher.py"))["aufstellung"]
    o, es, ps = _stamm(db_session, einheiten=2)
    es[0].grundsteuer_aktenzeichen, es[1].grundsteuer_aktenzeichen = "TEST-A", "TEST-B"
    er = _anlegen(db_session, Erwerb, datum=date(2024, 4, 1), kaufpreis=100000, gebaeudeanteil=80, afa_satz=2)
    for e in es:
        e.erwerb_id = er.id
        e.kaufpreisanteil = 50000
    db_session.commit()
    _miete(db_session, es[0], 1200)
    _miete(db_session, es[1], 300, art="sonstiges")
    _ausgabe(db_session, o, None, [("verwaltung", 101.01), ("weg_ruecklage", 30)])
    _ausgabe(db_session, o, es[0], [("grundsteuer", 50)])
    for az in (None, "TEST-A", "TEST-B"):
        for schluessel in ("flaeche", "kaufpreis"):
            assert vorher(db_session, o, JAHR, az, schluessel) == _ohne_vordruck(steuer.aufstellung(db_session, o, JAHR, az, schluessel))
    _kreis(client, _kreis_payload(es, ps, afa="gemeinsam"))
    assert vorher(db_session, o, JAHR) == _ohne_vordruck(steuer.aufstellung(db_session, o, JAHR))


def test_api_verbotene_kombinationen(client, db_session):
    o, es, ps = _stamm(db_session)
    p = _kreis_payload(es, ps, quoten=[(2, 3), (2, 3)])
    assert client.post(P + "/kreise", json=p).status_code == 422
    p = _kreis_payload(es, ps)
    p["beteiligte"][0]["nenner"] = 0
    assert client.post(P + "/kreise", json=p).status_code == 422
    p = _kreis_payload(es, ps)
    p["beteiligte"][0]["eigentuemer_id"] = 999999
    assert client.post(P + "/kreise", json=p).status_code == 422
    p = _kreis_payload(es, ps)
    kid = _kreis(client, p)
    assert client.post(P + "/kreise", json=p).status_code == 422
    p["rechtsform"] = "gmbh"
    assert client.put(f"{P}/kreise/{kid}", json=p).status_code == 422
    bad = {"verfahren": {"status": "einzel"}, "regel": {"art": "beteiligungsquote", "bestaetigt": True}}
    assert client.put(f"{P}/kreise/{kid}/jahr", params={"jahr": JAHR}, json=bad).status_code == 422
    bad["verfahren"]["status"] = "feststellung"
    bad["regel"]["quoten"] = [{"eigentuemer_id": ps[0].id, "zaehler": 1, "nenner": 1}]
    assert client.put(f"{P}/kreise/{kid}/jahr", params={"jahr": JAHR}, json=bad).status_code == 422
    bad["regel"]["quoten"] = []
    assert client.put(f"{P}/kreise/{kid}/jahr", params={"jahr": JAHR + 1}, json=bad).status_code == 422
    _jahr(client, kid, kosten=[_schluessel(o, 1, 1)])
    assert _bestaetigen(client, kid)["ergebnis"] == "0.00"
    p["auswertbar"] = False
    p["einheiten"][0]["afa_status"] = "ungeklaert"
    assert client.put(f"{P}/kreise/{kid}", json=p).status_code == 200
    assert _auswertung(client, kid)["status"] == "nicht_unterstuetzt"
