"""Restschuld, Zinsbindungen und Kapitaldienstdeckung je Objekt, Einheit und Erwerb; erfundene Daten."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.models import (Ausgabe, AusgabePosition, Darlehen, Einheit, Erwerb, Forderung, Immobilie, Mieter, Mietvertrag,
                        Zahlung, ZahlungZuordnung)
from app.models_extensions import DarlehensZahlung
from app.services import finanzierung_auswahl
from app.services.finanzierungsanalyse import KOSTEN_UNBEKANNT, berechnen

HEUTE = date(2026, 6, 1)


class Bestand:
    """Haus mit zwei Wohnungen (60 und 40 m²) und einem Stellplatz auf eigenem Flurstück.

    Kauf 1: Wohnung A (90.000 €) und Stellplatz (10.000 €) mit einem Darlehen. Kauf 2: Wohnung B ohne Darlehen."""

    def __init__(self, db):
        self.db = db
        self.haus, self.platz = Immobilie(name="TEST-Haus", adresse="A"), Immobilie(name="TEST-Stellplätze", adresse="B")
        self.kauf = Erwerb(datum=date(2024, 1, 1), kaufpreis=100000)
        self.kauf2 = Erwerb(datum=date(2025, 1, 1), kaufpreis=50000)
        db.add_all([self.haus, self.platz, self.kauf, self.kauf2])
        db.flush()
        self.a = Einheit(immobilie_id=self.haus.id, typ="Wohnung", bezeichnung="TEST A", flaeche=60, kaufpreisanteil=90000, erwerb_id=self.kauf.id)
        self.b = Einheit(immobilie_id=self.haus.id, typ="Wohnung", bezeichnung="TEST B", flaeche=40, erwerb_id=self.kauf2.id)
        self.sp = Einheit(immobilie_id=self.platz.id, typ="Stellplatz", bezeichnung="TEST SP", kaufpreisanteil=10000, erwerb_id=self.kauf.id)
        db.add_all([self.a, self.b, self.sp])
        db.flush()
        self.d = Darlehen(immobilie_id=self.haus.id, erwerb_id=self.kauf.id, kreditgeber="TEST-Bank", ursprungsbetrag=100000, art="annuitaet",
                          laufzeit_beginn=date(2024, 12, 1), zinssatz=2, rate=500, end_zinsbindung=date(2030, 12, 1), einheiten=[self.a, self.sp])
        db.add(self.d)
        db.flush()
        for monat in range(1, 13):
            db.add(DarlehensZahlung(darlehen_id=self.d.id, datum=date(2025, monat, 1), betrag=500, quelle="manuell", erstellt_am=datetime(2025, monat, 1)))
        self.vertrag = self.mietvertrag(self.a, [self.sp])
        self.mietvertrag_b = self.mietvertrag(self.b)
        # Wohnung A mit Stellplatz in einem Vertrag: eine Zahlung, je Einheit eigene Forderungen
        self.zahlung(self.vertrag, 12000, [("kaltmiete", self.a, 9000), ("nk_vorauszahlung", self.a, 2000), ("stellplatzmiete", self.sp, 1000)])
        self.zahlung(self.mietvertrag_b, 6000, [("kaltmiete", self.b, 5000)])  # 1.000 € ohne Zuordnung
        self.ausgabe(1000)  # ganzes Haus, nicht umlagefähig
        self.ausgabe(600, einheit=self.a)
        db.flush()

    def mietvertrag(self, einheit, weitere=()):
        m = Mieter(vorname="TEST", nachname="Mieter")
        self.db.add(m)
        self.db.flush()
        v = Mietvertrag(einheit_id=einheit.id, mieter_id=m.id, startdatum=date(2025, 1, 1), weitere_einheiten=list(weitere))
        self.db.add(v)
        self.db.flush()
        return v

    def zahlung(self, vertrag, betrag, teile):
        z = Zahlung(mietvertrag_id=vertrag.id, datum=date(2025, 3, 3), betrag=betrag, art="miete")
        self.db.add(z)
        self.db.flush()
        for typ, einheit, teil in teile:
            f = Forderung(mietvertrag_id=vertrag.id, einheit_id=einheit.id, monat=date(2025, 3, 1), typ=typ, betrag=teil, faellig_am=date(2025, 3, 3),
                          von=date(2025, 3, 1), bis=date(2025, 3, 31), tage=31, tage_im_monat=31)
            self.db.add(f)
            self.db.flush()
            self.db.add(ZahlungZuordnung(zahlung_id=z.id, forderung_id=f.id, betrag=teil, methode="manuell"))

    def ausgabe(self, betrag, einheit=None, tag=date(2025, 6, 1), **daten):
        a = Ausgabe(immobilie_id=self.haus.id, einheit_id=einheit.id if einheit else None, datum=tag, bezahlt_am=tag, **daten)
        a.positionen = [AusgabePosition(kategorie="verwaltung", betrag=betrag, umlagefaehig=False)]
        self.db.add(a)
        self.db.flush()

    def einheit(self, *einheiten, erwerb=None):
        return finanzierung_auswahl.je_auswahl(self.db, list(einheiten), erwerb, heute=HEUTE)


@pytest.fixture
def bestand(db_session):
    return Bestand(db_session)


def jahr(ergebnis, j=2025):
    return next(x for x in ergebnis["dscr"] if x["jahr"] == j)


def test_einheit_mit_anteil_am_darlehen(bestand):
    """Wohnung A: 90 % des Darlehens, 60 % der Hauskosten, eigene Miete ohne Stellplatz."""
    ganz = berechnen(bestand.db, heute=HEUTE)["darlehen"][0]
    r = bestand.einheit(bestand.a)
    [d] = r["darlehen"]
    assert d["anteil"] == Decimal("0.9") and d["anteil_text"] == "90 % des Darlehens, nach Kaufpreisanteil"
    assert d["restschuld"] == pytest.approx(ganz["restschuld"] * Decimal("0.9"), abs=Decimal("0.01"))
    assert d["restschuld_bindungsende"] == pytest.approx(ganz["restschuld_bindungsende"] * Decimal("0.9"), abs=Decimal("0.01"))
    assert [p["datum"] for p in d["punkte"]] == [p["datum"] for p in ganz["punkte"]]
    assert d["punkte"][0]["restschuld"] == pytest.approx(ganz["punkte"][0]["restschuld"] * Decimal("0.9"), abs=Decimal("0.01"))
    j = jahr(r)
    assert j["kapitaldienst"] == 5400
    assert (j["einnahmen_zahlungsfluss"], j["ausgaben_zahlungsfluss"]) == (11000, 1200)  # 600 € eigen + 60 % von 1.000 €
    assert (j["einnahmen_kaltmiete"], j["ausgaben_kaltmiete"]) == (9000, 1200)
    assert j["dscr_zahlungsfluss"] == Decimal(9800) / 5400 and j["dscr_kaltmiete"] == Decimal(7800) / 5400


def test_erwerb_ueber_zwei_objekte_zaehlt_das_ganze_darlehen(bestand):
    r = bestand.einheit(*bestand.kauf.einheiten, erwerb=bestand.kauf)
    [d] = r["darlehen"]
    assert d["anteil"] == 1 and d["anteil_text"] is None
    assert d["restschuld"] == berechnen(bestand.db, heute=HEUTE)["darlehen"][0]["restschuld"]
    j = jahr(r)
    assert j["kapitaldienst"] == 6000 and j["einnahmen_zahlungsfluss"] == 12000 and j["einnahmen_kaltmiete"] == 10000
    assert j["dscr_zahlungsfluss"] == Decimal("1.8")  # (12.000 − 1.200) / 6.000


def test_teile_ergeben_zusammen_den_bestand(bestand):
    """Einheiten und Erwerbe zerlegen Miete, Kosten und Kapitaldienst des Bestands ohne Rest."""
    gesamt = jahr(berechnen(bestand.db, heute=HEUTE))
    felder = ("kapitaldienst", "kapitaldienst_mit_plan", "einnahmen_zahlungsfluss", "ausgaben_zahlungsfluss", "einnahmen_kaltmiete", "ausgaben_kaltmiete")
    je_einheit = [jahr(bestand.einheit(e)) for e in (bestand.a, bestand.b, bestand.sp)]
    je_erwerb = [jahr(bestand.einheit(*k.einheiten, erwerb=k)) for k in (bestand.kauf, bestand.kauf2)]
    for teile in (je_einheit, je_erwerb):
        for f in felder:
            assert sum(t[f] or 0 for t in teile) == gesamt[f], f


def test_ohne_darlehen_und_nicht_zugeordnete_miete(bestand):
    r = bestand.einheit(bestand.b)
    assert r["darlehen"] == [] and jahr(r)["dscr_zahlungsfluss"] is None
    assert jahr(r)["einnahmen_zahlungsfluss"] == 6000 and jahr(r)["einnahmen_kaltmiete"] == 5000
    assert any(h.startswith("Nettokaltmiete: 1.000,00") for h in jahr(r)["hinweise"])


def test_hauskosten_ohne_wohnflaeche_bleiben_unbekannt(bestand):
    bestand.b.flaeche = None
    bestand.db.flush()
    j = jahr(bestand.einheit(bestand.a))
    assert j["ausgaben_zahlungsfluss"] is None and j["dscr_zahlungsfluss"] is None and KOSTEN_UNBEKANNT in j["hinweise"]
    assert j["einnahmen_zahlungsfluss"] == 11000 and j["kapitaldienst"] == 5400
    # Das ganze Haus braucht keine Aufteilung.
    assert jahr(finanzierung_auswahl.je_objekt(bestand.db, bestand.haus, heute=HEUTE))["ausgaben_zahlungsfluss"] == 1600


def test_hauskosten_erst_ab_dem_erwerb(bestand):
    bestand.ausgabe(500, tag=date(2024, 6, 1))
    assert [x["jahr"] for x in bestand.einheit(bestand.b)["dscr"]] == [2025, 2026]
    assert jahr(bestand.einheit(bestand.a), 2024)["ausgaben_zahlungsfluss"] == 300


def test_kosten_eines_erwerbs(bestand):
    bestand.ausgabe(200, erwerb_id=bestand.kauf2.id)
    assert jahr(bestand.einheit(bestand.b))["ausgaben_zahlungsfluss"] == 600 and jahr(bestand.einheit(bestand.a))["ausgaben_zahlungsfluss"] == 1200


def test_objekt_mit_anteil_und_erwerb_ohne_einheiten(client, bestand):
    leer = Erwerb(datum=date(2026, 1, 1), kaufpreis=1000)
    bestand.db.add(leer)
    bestand.db.flush()
    bestand.db.add(Darlehen(immobilie_id=bestand.haus.id, erwerb_id=leer.id, kreditgeber="TEST-Bank neu", ursprungsbetrag=1000, restschuld=900))
    bestand.db.commit()

    def lesen(**auswahl):
        r = client.get("/analytics/finanzierung-verlauf", params=auswahl)
        assert r.status_code == 200, r.text
        return r.json()
    [d] = lesen(immobilie_id=bestand.platz.id)["darlehen"]
    assert d["anteil"] == .1 and d["anteil_text"] == "10 % des Darlehens, nach Kaufpreisanteil"
    assert [(x["kreditgeber"], x["restschuld"], x["anteil"]) for x in lesen(erwerb_id=leer.id)["darlehen"]] == [("TEST-Bank neu", 900, 1)]
    assert [x["kreditgeber"] for x in lesen(einheit_id=bestand.a.id)["darlehen"]].count("TEST-Bank") == 1


def test_auswahl_wird_geprueft(client):
    assert client.get("/analytics/finanzierung-verlauf").status_code == 422
    assert client.get("/analytics/finanzierung-verlauf", params={"einheit_id": 1, "erwerb_id": 1}).status_code == 422
    for feld in ("immobilie_id", "einheit_id", "erwerb_id"):
        assert client.get("/analytics/finanzierung-verlauf", params={feld: 999}).status_code == 404
