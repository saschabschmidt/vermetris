"""Synthetische Daten; feste Stichtage für Fachtests."""
from datetime import date, datetime
from decimal import Decimal

from app.models import (Ausgabe, AusgabePosition, Darlehen, Einheit, Forderung, Immobilie, Mieter, Mietvertrag, Tilgungsplan,
                        Zahlung, ZahlungZuordnung)
from app.models_extensions import Bewertung, DarlehensZahlung, Sondertilgung
from app.services.finanzierungsanalyse import berechnen


def objekt(db, name="Testobjekt"):
    i = Immobilie(name=name, adresse="Testweg")
    db.add(i)
    db.flush()
    return i


def wert(db, i, betrag, datum=date(2025, 1, 1), e=None):
    db.add(Bewertung(immobilie_id=i.id, einheit_id=e.id if e else None,
                     datum=datum, betrag=betrag, methode="gutachten"))
    db.flush()


def darlehen(db, i, **kw):
    d = Darlehen(immobilie_id=i.id, kreditgeber="Testbank", ursprungsbetrag=100000, **kw)
    db.add(d)
    db.flush()
    return d


def test_an03_an04_und_portfolio(db_session):
    db = db_session
    i, j = objekt(db), objekt(db, "Zweites Objekt")
    wert(db, i, 200000, date(2019, 1, 1))
    wert(db, j, 100000, date(2023, 6, 1))
    darlehen(db, i)
    darlehen(db, j, restschuld=50000)
    r = berechnen(db, heute=date(2026, 6, 1))
    assert r["gesamt"]["wert"] == 300000
    assert r["gesamt"]["restschuld"] is None and r["gesamt"]["ltv"] is None
    assert r["objekte"][0]["ltv"] is None
    assert r["objekte"][0]["hinweise"]
    assert r["objekte"][0]["veraltet"]
    assert r["objekte"][0]["bewertungsdatum"] == date(2019, 1, 1)
    assert not r["objekte"][1]["veraltet"]  # exakt drei Jahre
    assert r["objekte"][1]["ltv"] == Decimal(".5")


def test_ohne_plan_und_filter(client, db_session):
    db = db_session
    i, j = objekt(db), objekt(db, "Anderes Objekt")
    d = darlehen(db, i, restschuld=80000, end_zinsbindung=date(2030, 1, 1))
    darlehen(db, j, restschuld=20000)
    wert(db, i, 200000)
    db.commit()
    r = client.get("/analytics/finanzierung", params={"immobilie_id": i.id})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["gesamt"]["ltv"] == .4
    assert len(data["darlehen"]) == 1
    row = data["darlehen"][0]
    assert row["darlehen_id"] == d.id
    assert row["punkte"] == [{"datum": data["stichtag"], "restschuld": 80000, "art": "gepflegt"}]
    assert row["restschuld_bindungsende"] is None
    assert row["beginn_fachlich"] is None  # weder Laufzeitbeginn noch Valuta gepflegt
    assert any("Erfassungsdatum unbekannt" in h for h in row["hinweise"])
    assert client.get("/analytics/finanzierung", params={"immobilie_id": 999999}).status_code == 404


def test_zwei_zinsbindungen(db_session):
    db = db_session
    i = objekt(db)
    opts = dict(art="annuitaet", laufzeit_beginn=date(2024, 1, 1), laufzeitende=date(2035, 1, 1),
                zinssatz=2, rate=500)
    a = darlehen(db, i, end_zinsbindung=date(2031, 1, 1), **opts)
    b = darlehen(db, i, end_zinsbindung=date(2028, 1, 1), **opts)
    r = berechnen(db, heute=date(2026, 6, 15))
    assert [d["darlehen_id"] for d in r["darlehen"]] == [b.id, a.id]
    assert r["naechste_zinsbindung"] == date(2028, 1, 1)
    for d in r["darlehen"]:
        assert d["restschuld_bindungsende"] > 0
        assert d["punkte"][0]["art"] == "modell"
        assert d["punkte"][-1]["art"] == "prognose"
        assert any(p["datum"] == date(2026, 6, 15) for p in d["punkte"])


def test_bankplan_unbekannter_saldo(db_session):
    db = db_session
    i = objekt(db)
    d = darlehen(db, i)
    db.add(Tilgungsplan(darlehen_id=d.id, datum=date(2026, 6, 1), rate=500, restschuld=None))
    db.flush()
    r = berechnen(db, heute=date(2026, 6, 15))
    assert r["darlehen"][0]["punkte"][0]["restschuld"] is None
    assert r["gesamt"]["restschuld"] is None


def test_einheitenbewertung_ohne_doppelzaehlung(db_session):
    db = db_session
    i = objekt(db)
    a, b = [Einheit(immobilie_id=i.id, typ="Wohnung") for _ in range(2)]
    db.add_all([a, b])
    db.flush()
    darlehen(db, i, restschuld=60000)
    wert(db, i, 90000, e=a)
    # Die Uebersicht nutzt ltv_wert(): Teilsumme der Einheitenwerte wie in beleihung().
    r = berechnen(db, heute=date(2026, 6, 1))
    assert r["gesamt"]["wert"] == 90000 and r["gesamt"]["ltv"] == Decimal(60000) / Decimal(90000)
    assert r["gesamt"]["ltv_quelle"] == "bewertung"
    wert(db, i, 110000, e=b)
    r = berechnen(db, heute=date(2026, 6, 1))
    assert r["gesamt"]["wert"] == 200000 and r["gesamt"]["ltv"] == Decimal(".3")
    wert(db, i, 300000)
    r = berechnen(db, heute=date(2026, 6, 1))
    assert r["gesamt"]["wert"] == 300000 and r["gesamt"]["ltv"] == Decimal(".2")
    assert len(r["gesamt"]["bewertungen"]) == 1


def test_dscr_ist_und_fehlende_rate(db_session):
    db = db_session
    i = objekt(db)
    e = Einheit(immobilie_id=i.id, typ="Wohnung")
    m = Mieter(vorname="Test", nachname="Mieter")
    db.add_all([e, m])
    db.flush()
    v = Mietvertrag(einheit_id=e.id, mieter_id=m.id, startdatum=date(2025, 1, 1))
    db.add(v)
    db.flush()
    db.add(Zahlung(mietvertrag_id=v.id, datum=date(2025, 1, 1), betrag=7200, art="miete"))
    a = Ausgabe(immobilie_id=i.id, datum=date(2025, 1, 1), bezahlt_am=date(2025, 1, 1))
    a.positionen = [AusgabePosition(kategorie="verwaltung", betrag=1200, umlagefaehig=False),
                    AusgabePosition(kategorie="schuldzinsen", betrag=1000, umlagefaehig=False)]
    db.add(a)
    d = darlehen(db, i, art="annuitaet", laufzeit_beginn=date(2024, 12, 1), zinssatz=2, rate=250)
    db.flush()
    def auswertung():
        return berechnen(db, heute=date(2026, 6, 1))
    assert next(r for r in auswertung()["dscr"] if r["jahr"] == 2025)["dscr_zahlungsfluss"] is None
    for monat in range(1, 13):
        db.add(DarlehensZahlung(darlehen_id=d.id, datum=date(2025, monat, 1), betrag=250,
                               quelle="manuell", erstellt_am=datetime(2025, monat, 1)))
    db.flush()
    r = auswertung()
    assert r["dscr_status"] == "abgestimmt"
    jahr = next(x for x in r["dscr"] if x["jahr"] == 2025)
    assert jahr["kapitaldienst"] == 3000
    assert jahr["dscr_zahlungsfluss"] == 2  # (7200 − 1200) / 3000; Schuldzinsen nicht doppelt
    # Nettokaltmiete: keine Zahlung ist einer Kaltmiet-Forderung zugeordnet → 0 Ertrag, mit Hinweis
    assert jahr["einnahmen_kaltmiete"] == 0 and jahr["dscr_kaltmiete"] == Decimal("-0.4")
    assert any("ohne Zuordnung" in h for h in jahr["hinweise"])
    assert r["dscr"][-1]["dscr_zahlungsfluss"] is None


def test_dscr_null_kapitaldienst(db_session):
    db = db_session
    objekt(db)
    r = berechnen(db, heute=date(2026, 6, 1))
    assert r["dscr"][0]["kapitaldienst"] == 0
    assert r["dscr"][0]["dscr_zahlungsfluss"] is None and r["dscr"][0]["dscr_kaltmiete"] is None
    assert r["dscr"][0]["hinweise"]


def _dscr_bestand(db):
    """Ein Vertrag 2025: 12 × (800 kalt + 200 NK) gezahlt und zugeordnet; Ausgaben 600 umlagefähig, 1200 nicht."""
    i = objekt(db)
    e = Einheit(immobilie_id=i.id, typ="Wohnung")
    m = Mieter(vorname="Test", nachname="Mieter")
    db.add_all([e, m])
    db.flush()
    v = Mietvertrag(einheit_id=e.id, mieter_id=m.id, startdatum=date(2025, 1, 1))
    db.add(v)
    db.flush()
    for monat in range(1, 13):
        z = Zahlung(mietvertrag_id=v.id, datum=date(2025, monat, 3), betrag=1000, art="miete")
        db.add(z)
        db.flush()
        for typ, betrag in (("kaltmiete", 800), ("nk_vorauszahlung", 200)):
            f = Forderung(mietvertrag_id=v.id, monat=date(2025, monat, 1), typ=typ, betrag=betrag,
                          faellig_am=date(2025, monat, 3), von=date(2025, monat, 1), bis=date(2025, monat, 28), tage=28, tage_im_monat=28)
            db.add(f)
            db.flush()
            db.add(ZahlungZuordnung(zahlung_id=z.id, forderung_id=f.id, betrag=betrag, methode="manuell"))
    a = Ausgabe(immobilie_id=i.id, datum=date(2025, 6, 1), bezahlt_am=date(2025, 6, 1))
    a.positionen = [AusgabePosition(kategorie="verwaltung", betrag=1200, umlagefaehig=False),
                    AusgabePosition(kategorie="versicherung", betrag=600, umlagefaehig=True)]
    db.add(a)
    d = darlehen(db, i, art="annuitaet", laufzeit_beginn=date(2024, 12, 1), zinssatz=2, rate=500)
    for monat in range(1, 13):
        db.add(DarlehensZahlung(darlehen_id=d.id, datum=date(2025, monat, 1), betrag=500,
                               quelle="manuell", erstellt_am=datetime(2025, monat, 1)))
    db.flush()
    return i, d


def test_dscr_zwei_sichten(db_session):
    """Zahlungsfluss: (12000 − 1800) / 6000 = 1,7; Nettokaltmiete: (9600 − 1200) / 6000 = 1,4.
    Umlagefähige Kosten mindern nur den Zahlungsfluss, NK-Vorauszahlungen zählen nur dort."""
    db = db_session
    _dscr_bestand(db)
    jahr = next(x for x in berechnen(db, heute=date(2026, 6, 1))["dscr"] if x["jahr"] == 2025)
    assert jahr["einnahmen_zahlungsfluss"] == 12000 and jahr["ausgaben_zahlungsfluss"] == 1800
    assert jahr["einnahmen_kaltmiete"] == 9600 and jahr["ausgaben_kaltmiete"] == 1200
    assert jahr["dscr_zahlungsfluss"] == Decimal("1.7") and jahr["dscr_kaltmiete"] == Decimal("1.4")
    assert not any("ohne Zuordnung" in h for h in jahr["hinweise"])


def test_dscr_mit_planraten_fuer_nicht_erfasste_monate(db_session):
    """Fehlt eine Rate, bleibt der Ist-Wert leer; mit der Rate aus dem Plan ergibt sich dieselbe Deckung."""
    db = db_session
    _, d = _dscr_bestand(db)
    db.query(DarlehensZahlung).filter_by(darlehen_id=d.id, datum=date(2025, 8, 1)).delete()
    db.flush()
    def jahr():
        return next(x for x in berechnen(db, heute=date(2026, 6, 1))["dscr"] if x["jahr"] == 2025)
    assert jahr()["kapitaldienst"] is None and jahr()["dscr_zahlungsfluss"] is None
    assert jahr()["kapitaldienst_mit_plan"] == 6000
    assert jahr()["dscr_zahlungsfluss_mit_plan"] == Decimal("1.7") and jahr()["dscr_kaltmiete_mit_plan"] == Decimal("1.4")
    # Kennt auch der Plan die Rate nicht, bleibt die Deckung unbekannt.
    d.art = d.rate = d.zinssatz = None
    db.flush()
    db.expire_all()
    assert jahr()["kapitaldienst_mit_plan"] is None and jahr()["dscr_zahlungsfluss_mit_plan"] is None


def test_dscr_sondertilgung_herausgerechnet(db_session):
    """Eine erfasste Sondertilgung (gleiches Datum und gleicher Betrag) zählt nicht zum Kapitaldienst."""
    db = db_session
    _, d = _dscr_bestand(db)
    db.add(Sondertilgung(darlehen_id=d.id, datum=date(2025, 7, 15), betrag=5000))
    db.add(DarlehensZahlung(darlehen_id=d.id, datum=date(2025, 7, 15), betrag=5000,
                           quelle="manuell", erstellt_am=datetime(2025, 7, 15)))
    db.flush()
    jahr = next(x for x in berechnen(db, heute=date(2026, 6, 1))["dscr"] if x["jahr"] == 2025)
    assert jahr["kapitaldienst"] == 6000 and jahr["sondertilgungen"] == 5000
    assert jahr["dscr_zahlungsfluss"] == Decimal("1.7")
    assert any("Sondertilgungen herausgerechnet" in h for h in jahr["hinweise"])


def test_lange_laufzeit_ohne_ende_bleibt_schnell(db_session):
    """Endfälliges Darlehen ohne Laufzeitende: der Plan läuft bis zur Obergrenze von 600 Raten; die Auswertung
    darf dabei nicht quadratisch werden (Raspberry Pi)."""
    import time
    db = db_session
    i = objekt(db)
    for _ in range(5):
        darlehen(db, i, art="endfaellig", laufzeit_beginn=date(2010, 1, 1), zinssatz=2)
    start = time.perf_counter()
    r = berechnen(db, heute=date(2026, 6, 1))
    assert time.perf_counter() - start < 20
    assert all(len(d["punkte"]) > 100 for d in r["darlehen"])


def _synthetischer_bestand(db, name, reihenfolge):
    """Derselbe Darlehensbestand in der gegebenen Anlegereihenfolge: Bankplanluecke, gestaffelte
    Auszahlungen, bestaetigte Abloesung und gegenlaeufige Reihenfolgen von Beginn und Zinsbindungsende."""
    from app.models_extensions import Auszahlung

    i = objekt(db, name)
    wert(db, i, 500000, date(2020, 1, 1))
    daten = {
        "a": dict(kreditgeber="Annuität früh", art="annuitaet", laufzeit_beginn=date(2022, 1, 1),
                  laufzeitende=date(2040, 1, 1), zinssatz=2, rate=800, end_zinsbindung=date(2030, 1, 1)),
        "b": dict(kreditgeber="Bankplan mit Lücke", laufzeit_beginn=date(2024, 6, 1),
                  end_zinsbindung=date(2031, 1, 1)),
        "c": dict(kreditgeber="Tranchen spät", art="annuitaet", zinssatz=1.5, rate=600,
                  end_zinsbindung=date(2028, 6, 1)),
        "e": dict(kreditgeber="Abgelöst", art="annuitaet", laufzeit_beginn=date(2023, 1, 1),
                  zinssatz=3, rate=700, end_zinsbindung=date(2029, 1, 1), abgeloest_am=date(2026, 3, 1)),
    }
    bestand = {}
    for k in reihenfolge:
        d = darlehen(db, i, **{kk: vv for kk, vv in daten[k].items() if kk != "kreditgeber"})
        d.kreditgeber = daten[k]["kreditgeber"]
        bestand[k] = d
    db.add(Tilgungsplan(darlehen_id=bestand["b"].id, datum=date(2026, 1, 31), rate=500, restschuld=90000))
    db.add(Tilgungsplan(darlehen_id=bestand["b"].id, datum=date(2026, 3, 31), rate=500, restschuld=89500))  # Februar fehlt
    db.add(Auszahlung(darlehen_id=bestand["c"].id, datum=date(2025, 3, 1), betrag=60000))
    db.add(Auszahlung(darlehen_id=bestand["c"].id, datum=date(2026, 3, 1), betrag=40000))
    db.flush()
    return i, bestand


def _punkte_signatur(r):
    return {d["kreditgeber"]: [(str(p["datum"]), str(p["restschuld"]), p["art"]) for p in d["punkte"]]
            for d in r["darlehen"]}


def test_anlegereihenfolge_ohne_einfluss_auf_analyse(db_session):
    """Reproduzierbarer synthetischer Fall: derselbe Bestand in beiden Anlegereihenfolgen liefert dieselbe
    Chronologie, dieselben Monatswerte und dieselben Gesamtsalden; die Analyse bleibt nach Zinsbindungsende sortiert."""
    db = db_session
    i1, _ = _synthetischer_bestand(db, "Synthetik vorwärts", ["a", "b", "c", "e"])
    i2, _ = _synthetischer_bestand(db, "Synthetik rückwärts", ["e", "c", "b", "a"])
    heute = date(2026, 6, 15)
    r1 = berechnen(db, immobilie_id=i1.id, heute=heute)
    r2 = berechnen(db, immobilie_id=i2.id, heute=heute)
    assert _punkte_signatur(r1) == _punkte_signatur(r2)
    assert r1["gesamt"]["restschuld"] == r2["gesamt"]["restschuld"]
    assert r1["naechste_zinsbindung"] == r2["naechste_zinsbindung"] == date(2028, 6, 1)
    assert [d["end_zinsbindung"] for d in r1["darlehen"]] == sorted(d["end_zinsbindung"] for d in r1["darlehen"])
    beginn = {d["kreditgeber"]: d["beginn_fachlich"] for d in r1["darlehen"]}
    assert beginn["Annuität früh"] == date(2022, 1, 1)
    assert beginn["Tranchen spät"] == date(2025, 3, 1)  # früheste Valuta, kein Laufzeitbeginn gepflegt
    # Alle Szenarien vertreten: Bankplanlücke (None im Februar), Tranchen, Ablösung (bestätigt), Annuität.
    signatur = _punkte_signatur(r1)
    assert any(p[1] == "None" and p[0] == "2026-02-28" for p in signatur["Bankplan mit Lücke"])
    assert any(p[2] == "bestaetigt" and p[0] == "2026-03-01" for p in signatur["Abgelöst"])
    assert signatur["Tranchen spät"][0][0] == "2025-03-31"  # erste Valuta 2025-03-01, Monatswert am Monatsende


def test_bankplanluecke_unbekannter_saldo_von_null_unterschieden(db_session):
    """Fehlender Monatssaldo im Bankplan: Restschuld None (unbekannt), ein belegter Nullstand bleibt 0."""
    db = db_session
    i = objekt(db)
    d = darlehen(db, i, laufzeit_beginn=date(2024, 6, 1))
    d.kreditgeber = "Bank mit Lücke"
    db.add(Tilgungsplan(darlehen_id=d.id, datum=date(2026, 1, 31), rate=500, restschuld=90000))
    db.add(Tilgungsplan(darlehen_id=d.id, datum=date(2026, 3, 31), rate=500, restschuld=0))
    db.flush()
    r = berechnen(db, heute=date(2026, 6, 15))
    punkte = {p["datum"]: p["restschuld"] for p in r["darlehen"][0]["punkte"]}
    assert punkte[date(2026, 1, 31)] == 90000
    assert punkte[date(2026, 2, 28)] is None  # Lücke sichtbar, nicht 0
    assert punkte[date(2026, 3, 31)] == 0      # bekannter Nullsaldo


def test_bezeichnung_mit_finanziertem_erwerb(db_session):
    """„Kreditgeber · Zweck“ statt laufender Nummer; Gleichstände mit Betrag, dann Nummer."""
    from app.models import Erwerb
    db = db_session
    i = objekt(db, "Haus Ost")
    e3 = Einheit(immobilie_id=i.id, typ="Wohnung", bezeichnung="ETW3")
    e4 = Einheit(immobilie_id=i.id, typ="Wohnung", bezeichnung="ETW4")
    db.add_all([e3, e4])
    db.flush()
    benannt = Erwerb(datum=date(2020, 1, 1), kaufpreis=100000, bezeichnung="Kauf ETW3")
    unbenannt = Erwerb(datum=date(2021, 3, 1), kaufpreis=90000)
    db.add_all([benannt, unbenannt])
    db.flush()
    e3.erwerb_id, e4.erwerb_id = benannt.id, unbenannt.id
    db.flush()
    a = darlehen(db, i, erwerb_id=benannt.id)
    b = darlehen(db, i)
    b.einheiten = [e4]
    c = darlehen(db, i)
    d1 = Darlehen(immobilie_id=i.id, kreditgeber="Doppelbank", ursprungsbetrag=100000)
    d2 = Darlehen(immobilie_id=i.id, kreditgeber="Doppelbank", ursprungsbetrag=50000)
    d3 = Darlehen(immobilie_id=i.id, kreditgeber="Doppelbank", ursprungsbetrag=50000)
    db.add_all([d1, d2, d3])
    db.flush()
    namen = {d["darlehen_id"]: d["bezeichnung"] for d in berechnen(db, heute=date(2026, 6, 1))["darlehen"]}
    assert namen[a.id] == "Testbank · Kauf ETW3"
    assert namen[b.id] == "Testbank · Kauf ETW4"   # über die ausdrücklich zugeordnete Einheit
    assert namen[c.id] == "Testbank · Haus Ost"
    assert namen[d1.id] == "Doppelbank · Haus Ost · 100.000,00 €"
    assert namen[d2.id] == f"Doppelbank · Haus Ost · 50.000,00 € · Nr. {d2.id}"
    assert namen[d3.id] == f"Doppelbank · Haus Ost · 50.000,00 € · Nr. {d3.id}"
    assert all("#" not in n for n in namen.values())
