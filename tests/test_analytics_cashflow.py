"""Synthetische Referenzfälle und konservative Abgrenzung des Kapitaldienstes."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.models import Ausgabe, AusgabePosition, Darlehen, Einheit, Immobilie, KostenVorlage, KostenVorlagePosition, Mieter, Mietvertrag, Tilgungsplan, Zahlung
from app.models_extensions import DarlehensZahlung, Mietkondition, Sondertilgung
from app.services import cashflow, darlehensplan

D = Decimal


@pytest.fixture
def bestand(db_session):
    db = db_session
    o = Immobilie(name="Testhaus", adresse="Testweg")
    db.add(o)
    db.flush()
    e = Einheit(immobilie_id=o.id, typ="Wohnung")
    e2 = Einheit(immobilie_id=o.id, typ="Wohnung")
    m = Mieter(vorname="Test", nachname="Mieter")
    db.add_all([e, e2, m])
    db.flush()
    v = Mietvertrag(einheit_id=e.id, mieter_id=m.id, startdatum=date(2026, 1, 1))
    db.add(v)
    db.flush()
    db.add(Mietkondition(mietvertrag_id=v.id, gueltig_ab=date(2026, 1, 1), kaltmiete=D("1200")))
    db.commit()
    return o, e, e2, v


def rate(db, d, tag, betrag, zins=None, tilgung=None):
    db.add(DarlehensZahlung(darlehen_id=d.id, datum=tag, betrag=D(str(betrag)), zinsen=zins, tilgung=tilgung,
                           quelle="manuell", erstellt_am=datetime(2026, 3, 31)))


def ausgabe(db, o, e, tag, betrag, kategorie="instandhaltung", darlehen=None, **kwargs):
    a = Ausgabe(immobilie_id=o.id, einheit_id=e.id if e else None, datum=tag, bezahlt_am=tag,
                darlehen_id=darlehen.id if darlehen else None, **kwargs)
    a.positionen = [AusgabePosition(kategorie=kategorie, betrag=D(str(betrag)))]
    db.add(a)


def darlehen(db, o, *einheiten, **kwargs):
    d = Darlehen(immobilie_id=o.id, kreditgeber="Testbank", ursprungsbetrag=D("100000"), **kwargs)
    d.einheiten = list(einheiten)
    db.add(d)
    db.flush()
    return d


def analyse(db, **kwargs):
    return cashflow.berechnen(db, date(2026, 1, 1), heute=date(2026, 3, 31), **kwargs)


def test_an01_an10_an11_zahlungsprinzip_und_steuertrennung(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = darlehen(db, o, e)
    for monat, miete, kosten, zins, tilgung in [(1, 1200, 300, 200, 350), (2, 800, 700, 200, 350), (3, 1600, 400, 190, 360)]:
        tag = date(2026, monat, 15)
        db.add(Zahlung(mietvertrag_id=v.id, datum=tag, art="miete", betrag=miete, status="bezahlt"))
        ausgabe(db, o, e, tag, kosten)
        rate(db, d, tag, zins + tilgung, D(zins), D(tilgung))
    db.add(Zahlung(mietvertrag_id=v.id, datum=date(2026, 1, 10), art="kaution", betrag=5000))
    db.commit()
    p = analyse(db)["punkte"]
    assert [x["einnahmen"] for x in p] == [1200, 800, 1600]
    assert [x["netto"] for x in p] == [350, -450, 650]
    assert p[-1]["kumuliert"] == D("550")
    # Referenz-Steuerfall (AfA 450; kein Zahlungsabfluss) ergibt 1760, nicht 550.
    assert p[-1]["kumuliert"] != D("1760")
    assert isinstance(p[-1]["netto"], Decimal)


def test_an05_und_doppelzaehlung(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = darlehen(db, o, e, art="annuitaet", laufzeit_beginn=date(2025, 12, 15), zinssatz=3, rate=900)
    rate(db, d, date(2026, 1, 15), 900)
    ausgabe(db, o, e, date(2026, 1, 15), 250, "schuldzinsen", d,
            beschreibung="Schuldzinsen laut Darlehensplan", leistung_von=date(2025, 12, 16), leistung_bis=date(2026, 1, 15))
    db.commit()
    p = analyse(db)["punkte"][0]
    assert p["netto"] == -900 and p["kapitaldienst_unaufgeteilt"] == 900
    assert p["zins"] is None and p["tilgung"] is None and p["ausgaben"] == 0
    assert p["kapitaldienst_gesamt"] == 900
    # A manually linked amount with no reliable matching split is ambiguous.
    ausgabe(db, o, e, date(2026, 1, 20), 10, "schuldzinsen", d)
    db.commit()
    p = analyse(db)["punkte"][0]
    assert p["netto"] is None and p["ausgaben"] is None


def test_an12_luecken_und_keine_erfundene_null(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = darlehen(db, o, e)
    for monat in (2, 3):
        tag = date(2026, monat, 15)
        db.add(Zahlung(mietvertrag_id=v.id, datum=tag, art="miete", betrag=100))
        ausgabe(db, o, e, tag, 100)
        # No recorded capital service: cannot infer zero.
    db.commit()
    r = analyse(db, prognose_jahre=1)
    assert all(p["netto"] is None for p in r["punkte"])
    assert all(p["zins"] is None for p in r["punkte"])
    assert any("Planangaben fehlen" in h for h in r["hinweise"])
    db.delete(d)
    db.commit()
    p = analyse(db)["punkte"]
    assert [x["netto"] for x in p] == [None, 0, 0]
    assert all(x["kumuliert"] is None for x in p)


def test_staffel_turnus_und_anschlusszins(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    v.mietart = "staffel"
    v.konditionen[0].gueltig_bis = date(2026, 6, 30)
    db.add(Mietkondition(mietvertrag_id=v.id, gueltig_ab=date(2026, 7, 1), kaltmiete=1400))
    vorlage = KostenVorlage(immobilie_id=o.id, einheit_id=e.id, bezeichnung="Test", turnus="vierteljaehrlich",
                           erster_termin=date(2026, 2, 15), letzter_termin=date(2026, 11, 15))
    vorlage.positionen = [KostenVorlagePosition(kategorie="grundsteuer", betrag=100)]
    db.add(vorlage)
    d = darlehen(db, o, e, art="annuitaet", laufzeit_beginn=date(2026, 1, 1), zinssatz=2, rate=800,
                 end_zinsbindung=date(2026, 6, 15))
    db.commit()
    r = analyse(db, prognose_jahre=1, anschlusszins=D("5"))
    p = [x for x in r["punkte"] if x["art"] == "prognose"]
    assert p[0]["einnahmen"] == 1200 * 3 + 1400 * 6
    assert p[0]["ausgaben"] == 300 and p[1]["ausgaben"] == 0
    assert p[1]["einnahmen"] == 1400 * 3
    assert p[0]["zins"] > [x for x in analyse(db, prognose_jahre=1)["punkte"] if x["art"] == "prognose"][0]["zins"]
    plan = darlehensplan.berechnen(d, bis=date(2026, 7, 1), prognose=True, anschlusszins=D("5"))
    assert plan.zeilen[-1].zinssatz == 5
    assert plan.zeilen[-2].zinssatz == 2


def test_einheit_und_objektebene(db_session, bestand):
    db = db_session
    o, e, e2, v = bestand
    d = darlehen(db, o, e, e2)
    rate(db, d, date(2026, 1, 15), 900)
    ausgabe(db, o, None, date(2026, 1, 15), 100)
    ausgabe(db, o, e2, date(2026, 1, 15), 500)
    db.add(Zahlung(mietvertrag_id=v.id, datum=date(2026, 1, 15), art="miete", betrag=1200))
    db.commit()
    p = analyse(db, ebene="einheit", einheit_id=e.id)["punkte"][0]
    assert p["netto"] == 1200
    assert p["objektebene"]["netto"] == -1000
    assert p["objektebene"]["kapitaldienst_unaufgeteilt"] == 900
    assert analyse(db, ebene="objekt", immobilie_id=o.id)["punkte"][0]["netto"] == -300


def test_indexannahme_und_kostensteigerung(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    v.mietart = "index"
    v.konditionen[0].nk_vorauszahlung = 100
    k = KostenVorlage(immobilie_id=o.id, einheit_id=e.id, bezeichnung="Test", turnus="monatlich", erster_termin=date(2026, 4, 1))
    k.positionen = [KostenVorlagePosition(kategorie="verwaltung", betrag=100)]
    db.add(k)
    db.commit()
    p = [x for x in analyse(db, prognose_jahre=2, inflation=D("10"), kostensteigerung=D("10"))["punkte"] if x["art"] == "prognose"]
    assert p[0]["einnahmen"] == 9 * 1300
    assert p[1]["einnahmen"] == 3 * 1300 + 9 * 1420
    assert p[1]["ausgaben"] == 3 * 100 + 9 * 110
    assert p[0]["kumuliert"] is None and p[0]["kumuliert_prognose"] == 9 * 1200
    assert p[1]["kumuliert_prognose"] == p[0]["netto"] + p[1]["netto"]


def test_api_parameter(client):
    monat = date.today().replace(day=1).isoformat()
    assert client.get("/analytics/cashflow", params={"von": monat}).status_code == 200
    for params in ({"ebene": "einheit"}, {"ebene": "objekt", "immobilie_id": 9999}, {"ebene": "portfolio", "einheit_id": 1},
                   {"prognose_jahre": 31}, {"prognose_jahre": -1}, {"inflation": "NaN"}, {"anschlusszins": -1},
                   {"von": "2099-01-01"}, {"von": "2026-01-02"}):
        assert client.get("/analytics/cashflow", params={"von": monat, **params}).status_code == 422


def test_zinskopie_ohne_rate_und_teilweise_abgedeckter_zeitraum(db_session, bestand):
    db = db_session
    o, e, _, _ = bestand
    d = darlehen(db, o, e, art="annuitaet", laufzeit_beginn=date(2025, 12, 15), zinssatz=3, rate=900)
    rate(db, d, date(2026, 1, 15), 900, D("250"), D("650"))
    ausgabe(db, o, e, date(2026, 2, 15), 498.38, "schuldzinsen", d,
            beschreibung="Schuldzinsen laut Darlehensplan (2 Raten)",
            leistung_von=date(2025, 12, 16), leistung_bis=date(2026, 2, 15))
    db.commit()
    p = analyse(db)["punkte"]
    assert p[0]["netto"] == -900
    assert p[1]["netto"] is None
    assert p[1]["ausgaben"] is None
    rate(db, d, date(2026, 2, 15), 900, D("248.38"), D("651.62"))
    db.commit()
    p = analyse(db)["punkte"]
    assert p[1]["netto"] == -900
    assert p[1]["ausgaben"] == 0


def test_vertrag_ueber_mehrere_einheiten_nur_auf_objektebene(db_session, bestand):
    """Wohnung mit Stellplatz in einem Vertrag: ohne Verteilungsschlüssel weder ganz der Haupteinheit noch der
    weiteren Einheit zurechnen, sondern auf der Objektebene ausweisen; Objektsumme unverändert."""
    db = db_session
    o, e, e2, v = bestand
    v.weitere_einheiten = [e2]
    db.add(Zahlung(mietvertrag_id=v.id, datum=date(2026, 1, 15), art="miete", betrag=1200))
    db.commit()
    for einheit in (e, e2):
        erg = analyse(db, ebene="einheit", einheit_id=einheit.id, prognose_jahre=1)
        ist = erg["punkte"][0]
        assert ist["einnahmen"] is None and ist["netto"] is None  # keine Bewegung in der Einheit selbst
        assert ist["objektebene"]["einnahmen"] == 1200
        prognose = [p for p in erg["punkte"] if p["art"] == "prognose"]
        assert prognose and all(p["einnahmen"] == 0 for p in prognose)
        assert all(p["objektebene"]["einnahmen"] > 0 for p in prognose)
        assert any("mehrere Einheiten" in h for h in erg["hinweise"])
    assert analyse(db, ebene="objekt", immobilie_id=o.id)["punkte"][0]["einnahmen"] == 1200


# Planersatz ist ausschließlich ein opt-in Anzeige-/Rechenmodus.
def _ersatzdarlehen(db, o, *einheiten):
    return darlehen(db, o, *einheiten, art="annuitaet", laufzeit_beginn=date(2025, 12, 15), zinssatz=3, rate=900)


def _miete_monat(db, v, monat, betrag=1200):
    db.add(Zahlung(mietvertrag_id=v.id, datum=date(2026, monat, 15), art="miete", betrag=betrag))


def test_planersatz_aus_unveraendert(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = _ersatzdarlehen(db, o, e)
    _miete_monat(db, v, 1)
    rate(db, d, date(2026, 1, 15), 900, D("250"), D("650"))
    _miete_monat(db, v, 2)
    ausgabe(db, o, e, date(2026, 2, 15), 248.38, "schuldzinsen", d,
            beschreibung="Schuldzinsen laut Darlehensplan")
    db.commit()
    standard = analyse(db)
    assert standard == analyse(db, planersatz=False)
    p = standard["punkte"]
    # Erwartungswerte aus der Fassung vor der Erweiterung (alle Beträge/Nullwerte).
    felder = ("einnahmen", "ausgaben", "zins", "tilgung", "kapitaldienst_unaufgeteilt", "kapitaldienst_gesamt", "netto", "kumuliert", "kumuliert_prognose")
    assert [tuple(x[f] for f in felder) for x in p] == [
        (1200, 0, 250, 650, 0, 900, 300, 300, None),
        (1200, None, None, None, None, None, None, None, None),
        (None,) * len(felder),
    ]
    assert all(x["quelle"] == "ist" and not x["planersatz"] for x in p)
    assert standard["annahmen"]["planersatz"] is False


def test_planersatz_ohne_ist_und_sondertilgung(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = _ersatzdarlehen(db, o, e)
    db.add(Sondertilgung(darlehen_id=d.id, datum=date(2026, 2, 15), betrag=100))
    for monat in (1, 2, 3):
        _miete_monat(db, v, monat)
    db.commit()
    erg = analyse(db, planersatz=True, prognose_jahre=1)
    jan, feb, maerz = erg["punkte"][:3]
    assert (jan["zins"], jan["tilgung"], jan["netto"], jan["kumuliert"]) == (250, 650, 300, 300)
    assert feb["kapitaldienst_gesamt"] == 1000 and feb["netto"] == 200
    assert maerz["kumuliert"] == 800
    assert all(x["planersatz"] and x["quelle"] == "ist_mit_planwerten" for x in (jan, feb, maerz))
    assert all(not x["planersatz"] and x["quelle"] == "prognose" for x in erg["punkte"][3:])
    assert erg["annahmen"]["planersatz"] is True
    assert any("keine bestätigten Zahlungen" in h for h in erg["hinweise"])
    assert db.query(DarlehensZahlung).count() == 0


@pytest.mark.parametrize("plankopie", [True, False])
def test_planersatz_neutralisiert_zinsausgabe(db_session, bestand, plankopie):
    db = db_session
    o, e, _, v = bestand
    d = _ersatzdarlehen(db, o, e)
    _miete_monat(db, v, 1)
    ausgabe(db, o, e, date(2026, 1, 15), 250, "schuldzinsen", d,
            beschreibung="Schuldzinsen laut Darlehensplan" if plankopie else "Manuell erfasst")
    db.commit()
    erg = analyse(db, planersatz=True)
    p = erg["punkte"][0]
    assert p["ausgaben"] == 0 and p["netto"] == 300
    assert any("durch Planersatz abgedeckt" in h for h in erg["hinweise"])


@pytest.mark.parametrize("plankopie", [True, False])
def test_planersatz_gemischter_zeitraum(db_session, bestand, plankopie):
    db = db_session
    o, e, _, v = bestand
    d = _ersatzdarlehen(db, o, e)
    _miete_monat(db, v, 1)
    _miete_monat(db, v, 2)
    rate(db, d, date(2026, 1, 15), 910, D("260"), D("650"))
    ausgabe(db, o, e, date(2026, 2, 15), D("508.38"), "schuldzinsen", d,
            beschreibung="Schuldzinsen laut Darlehensplan" if plankopie else "Manuell",
            leistung_von=date(2026, 1, 1), leistung_bis=date(2026, 2, 15))
    db.commit()
    erg = analyse(db, planersatz=True)
    jan, feb = erg["punkte"][:2]
    assert (jan["netto"], jan["quelle"], jan["kapitaldienst_gesamt"]) == (290, "ist", 910)
    assert (feb["netto"], feb["quelle"], feb["ausgaben"]) == (300, "ist_mit_planwerten", 0)
    assert feb["kumuliert"] == 590
    if not plankopie:
        db.query(AusgabePosition).one().betrag = D("600")
        db.commit()
        assert analyse(db, planersatz=True)["punkte"][1]["netto"] is None


def test_planersatz_ohne_plan_und_ohne_zuordnung(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = darlehen(db, o, e)
    _miete_monat(db, v, 1)
    db.commit()
    p = analyse(db, planersatz=True)["punkte"][0]
    assert p["netto"] is None and not p["planersatz"]
    db.delete(d)
    db.commit()
    _ersatzdarlehen(db, o, e)
    ausgabe(db, o, e, date(2026, 1, 15), 250, "schuldzinsen")
    db.commit()
    p = analyse(db, planersatz=True)["punkte"][0]
    assert p["netto"] is None and p["planersatz"] and p["ausgaben"] is None


def test_planersatz_bankplan_ohne_aufteilung(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = darlehen(db, o, e)
    db.add(Tilgungsplan(darlehen_id=d.id, datum=date(2026, 1, 15), rate=900, zinsanteil=None, tilgungsanteil=None))
    db.add(Tilgungsplan(darlehen_id=d.id, datum=date(2026, 2, 15), rate=900, zinsanteil=0, tilgungsanteil=900))
    _miete_monat(db, v, 1)
    _miete_monat(db, v, 2)
    _miete_monat(db, v, 3)
    db.commit()
    jan, feb, maerz = analyse(db, planersatz=True)["punkte"]
    assert (jan["zins"], jan["tilgung"], jan["kapitaldienst_unaufgeteilt"], jan["netto"]) == (None, None, 900, 300)
    assert (feb["zins"], feb["tilgung"], feb["kapitaldienst_unaufgeteilt"], feb["netto"]) == (0, 900, 0, 300)
    assert maerz["netto"] is None and not maerz["planersatz"]


def test_planersatz_einheit_und_objektebene(db_session, bestand):
    db = db_session
    o, e, e2, v = bestand
    _ersatzdarlehen(db, o, e)
    _ersatzdarlehen(db, o, e, e2)
    _miete_monat(db, v, 1)
    db.commit()
    p = analyse(db, planersatz=True, ebene="einheit", einheit_id=e.id)["punkte"][0]
    assert p["netto"] == 300 and p["quelle"] == "ist_mit_planwerten"
    assert p["objektebene"]["netto"] == -900 and p["objektebene"]["planersatz"]
    assert p["objektebene"]["quelle"] == "ist_mit_planwerten"
    assert analyse(db, planersatz=True, ebene="objekt", immobilie_id=o.id)["punkte"][0]["netto"] == -600
    p2 = analyse(db, planersatz=True, ebene="einheit", einheit_id=e2.id)["punkte"][0]
    assert p2["netto"] is None and not p2["planersatz"] and p2["objektebene"]["planersatz"]


def test_planersatz_api(client):
    monat = date.today().replace(day=1).isoformat()
    standard = client.get("/analytics/cashflow", params={"von": monat}).json()
    assert standard == client.get("/analytics/cashflow", params={"von": monat, "planersatz": "false"}).json()
    aktiv = client.get("/analytics/cashflow", params={"von": monat, "planersatz": "true"})
    assert aktiv.status_code == 200 and aktiv.json()["annahmen"]["planersatz"] is True
    assert client.get("/analytics/cashflow", params={"von": monat, "planersatz": "unbekannt"}).status_code == 422


def test_planersatz_tatsaechliche_unaufgeteilte_rate_hat_vorrang(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = _ersatzdarlehen(db, o, e)
    _miete_monat(db, v, 1)
    rate(db, d, date(2026, 1, 15), 800)
    db.commit()
    jan, feb, _ = analyse(db, planersatz=True)["punkte"]
    assert (jan["netto"], jan["zins"], jan["tilgung"], jan["kapitaldienst_unaufgeteilt"]) == (400, None, None, 800)
    assert not jan["planersatz"] and jan["quelle"] == "ist"
    assert feb["planersatz"] and feb["netto"] == -900


def test_planersatz_andere_darlehensluecke_bleibt(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    _ersatzdarlehen(db, o, e)
    darlehen(db, o, e)
    _miete_monat(db, v, 1)
    db.commit()
    p = analyse(db, planersatz=True)["punkte"][0]
    assert p["planersatz"] and p["netto"] is None and p["kapitaldienst_gesamt"] is None


def test_planersatz_neutralisiert_keinen_unabgedeckten_zeitraum(db_session, bestand):
    db = db_session
    o, e, _, v = bestand
    d = _ersatzdarlehen(db, o, e)
    _miete_monat(db, v, 2)
    ausgabe(db, o, e, date(2026, 2, 15), 498.38, "schuldzinsen", d,
            beschreibung="Schuldzinsen laut Darlehensplan", leistung_von=date(2026, 1, 1),
            leistung_bis=date(2026, 2, 15))
    db.commit()
    p = cashflow.berechnen(db, date(2026, 2, 1), planersatz=True, heute=date(2026, 3, 31))["punkte"][0]
    assert p["planersatz"] and p["netto"] is None and p["ausgaben"] is None


def test_bestaetigte_abloesung_ohne_plan_beendet_ratenprognose(db_session, bestand):
    from app.services import finanzierungsanalyse

    db = db_session
    o, e, _, _ = bestand
    abloesetag = date(2026, 2, 1)
    d = darlehen(db, o, e, restschuld=42000, laufzeit_beginn=date(2026, 1, 1),
                 abgeloest_am=abloesetag, end_zinsbindung=date(2030, 1, 1))
    rate(db, d, date(2026, 1, 15), 600, D("350"), D("250"))
    db.commit()

    assert darlehensplan.restschuld_zum(d, date(2026, 1, 31)) == D("42000")
    assert darlehensplan.restschuld_zum(d, abloesetag) == 0
    analyse_darlehen = finanzierungsanalyse.berechnen(db, immobilie_id=o.id, heute=date(2026, 3, 31))
    assert analyse_darlehen["darlehen"][0]["punkte"] == [
        {"datum": abloesetag, "restschuld": D("0"), "art": "bestaetigt"},
    ]
    assert analyse_darlehen["gesamt"]["restschuld"] == 0 and analyse_darlehen["naechste_zinsbindung"] is None
    punkte = analyse(db, immobilie_id=o.id, ebene="objekt", prognose_jahre=1)["punkte"]
    assert punkte[0]["kapitaldienst_gesamt"] == 600
    prognose = [p for p in punkte if p["art"] == "prognose"]
    assert prognose and all(p["kapitaldienst_gesamt"] == 0 for p in prognose)


def test_belastung_am_darlehenskonto_weder_tilgung_noch_ausgabe_im_cashflow(db_session, bestand):
    """Belastung: erhöht die Restschuld, ist aber kein Kapitaldienst und kein Kontoabfluss."""
    from app.models_extensions import DarlehensBelastung

    db = db_session
    o, e, _, _ = bestand
    darlehen(db, o, e, art="annuitaet", laufzeit_beginn=date(2026, 1, 1), zinssatz=2, rate=800)
    db.commit()
    ohne = [x for x in analyse(db, prognose_jahre=1)["punkte"] if x["art"] == "prognose"]
    d = db.query(Darlehen).filter(Darlehen.immobilie_id == o.id).one()
    a = Ausgabe(immobilie_id=o.id, datum=date(2026, 3, 15), bezahlt_am=date(2026, 3, 15), darlehen_id=d.id)
    a.positionen = [AusgabePosition(kategorie="geldbeschaffung", betrag=D("5000"))]
    db.add(a)
    db.flush()
    db.add_all([DarlehensBelastung(darlehen_id=d.id, datum=date(2026, 3, 15), betrag=D("5000"), art="gebuehr", ausgabe_id=a.id),
                DarlehensBelastung(darlehen_id=d.id, datum=date(2026, 5, 15), betrag=D("5000"), art="gebuehr")])
    db.commit()
    db.expire_all()
    r = analyse(db, prognose_jahre=1)
    ist = [x for x in r["punkte"] if x["art"] != "prognose"]
    assert all((x["ausgaben"] or 0) < 5000 for x in ist)  # nicht als bezahlte Ausgabe gezählt
    mit = [x for x in r["punkte"] if x["art"] == "prognose"]
    assert all(x["tilgung"] >= 0 for x in mit)
    # Nur die höheren Zinsen mindern die Tilgung; die Belastung selbst zählt nicht als negative Tilgung.
    assert 0 < sum(x["tilgung"] for x in ohne) - sum(x["tilgung"] for x in mit) < 1000


def test_ausgaben_je_gruppe_ergeben_die_ausgaben(db_session, bestand):
    db = db_session
    o, e, _, _ = bestand
    ausgabe(db, o, e, date(2026, 2, 5), 300)
    ausgabe(db, o, e, date(2026, 2, 6), 120, "versicherung")
    ausgabe(db, o, e, date(2026, 2, 7), 30, "versicherung")
    db.commit()
    feb = analyse(db)["punkte"][1]
    assert feb["ausgaben"] == 450 and sum(feb["ausgaben_je_gruppe"].values()) == 450
    assert sorted(feb["ausgaben_je_gruppe"].values()) == [150, 300]


def test_darlehen_ohne_rate_wird_genannt(db_session, bestand):
    """Ein Darlehen ohne Rate und Plan nennt die offenen Monate, der Rest der Zahlen bleibt lesbar."""
    db = db_session
    o, e, _, v = bestand
    d = darlehen(db, o, e, laufzeit_beginn=date(2026, 1, 1))
    _miete_monat(db, v, 1)
    rate(db, d, date(2026, 1, 15), 500)
    db.commit()
    erg = analyse(db, planersatz=True)
    (offen,) = erg["darlehen_ohne_rate"]
    assert offen["darlehen_id"] == d.id and "Testbank" in offen["bezeichnung"]
    assert offen["monate"] == [date(2026, 2, 1), date(2026, 3, 1)]
    assert erg["punkte"][0]["einnahmen"] == 1200


@pytest.mark.parametrize("zahlungen, tilgung", [
    ([900], 5000),            # Rate erfasst, Sondertilgung nicht: aus dem Darlehen ergänzt
    ([900, 5000], 0),         # beide erfasst
    ([5900], 0),              # gemeinsam abgebucht
])
def test_planersatz_sondertilgung_neben_erfasster_rate(db_session, bestand, zahlungen, tilgung):
    db = db_session
    o, e, _, _ = bestand
    d = _ersatzdarlehen(db, o, e)
    db.add(Sondertilgung(darlehen_id=d.id, datum=date(2026, 2, 20), betrag=5000))
    for i, betrag in enumerate(zahlungen):
        rate(db, d, date(2026, 2, 15 + i), betrag)
    db.commit()
    feb = analyse(db, planersatz=True)["punkte"][1]
    assert feb["kapitaldienst_gesamt"] == 5900
    assert feb["kapitaldienst_gesamt"] - feb["kapitaldienst_unaufgeteilt"] == tilgung
    assert feb["planersatz"] is bool(tilgung)
    assert analyse(db)["punkte"][1]["kapitaldienst_gesamt"] == sum(zahlungen)
