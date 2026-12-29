"""Szenarien: Prognose mit erfundenen TEST-Daten und festem Stichtag."""
from datetime import date
from decimal import Decimal

import pytest

from app.models import Darlehen, Einheit, Immobilie, KostenVorlage, KostenVorlagePosition, Massnahme, MassnahmeAngebot, Mietvertrag
from app.models_extensions import Bewertung, DarlehenRatenaenderung, Eigentuemer, EigentumsAnteil, EinheitBankangaben, Mietkondition, Zinsperiode
from app.services import szenarien
from app.services.zinsszenario import anschlussrate

HEUTE = date(2026, 12, 29)
D = Decimal


def neutral(**abweichend):
    """Alle Annahmen auf null, damit jeder Test nur eine Regel prüft."""
    a = szenarien.vorgaben(HEUTE)
    for name in szenarien.SCHLUESSEL:
        s = getattr(a, name)
        s.inflation, s.inflation_danach, s.anschlusszins, s.tilgung = {}, 0, 4, 2
        s.mietsteigerung = s.kosten_ueber_inflation = s.mietausfall = s.wertentwicklung = 0
        s.leerstand_monate = 3
        for feld, wert in abweichend.items():
            if hasattr(s, feld):
                setattr(s, feld, wert)
    a.gemeinsam.instandhaltung_qm = a.gemeinsam.verwaltung_einheit = 0
    for feld, wert in abweichend.items():
        if hasattr(a.gemeinsam, feld):
            setattr(a.gemeinsam, feld, wert)
    return a


def rechnen(db, annahmen=None, **kw):
    e = szenarien.berechnen(db, annahmen=annahmen or neutral(), heute=HEUTE, **kw)
    basis = next(s for s in e["szenarien"] if s["schluessel"] == "basis")
    return e, {z["jahr"]: z for z in basis["jahre"]}, basis["ereignisse"]


@pytest.fixture
def haus(db_session):
    o = Immobilie(name="TEST-Haus", adresse="TEST-Weg 1")
    db_session.add(o)
    db_session.flush()
    return o


def einheit(db, o, name="TEST-WE1", flaeche=50.0, typ="Wohnung", **kw):
    e = Einheit(immobilie_id=o.id, typ=typ, bezeichnung=name, flaeche=flaeche, **kw)
    db.add(e)
    db.flush()
    return e


def vertrag(db, e, start, *stufen, ende=None, weitere=(), **kw):
    v = Mietvertrag(einheit_id=e.id, startdatum=start, enddatum=ende, weitere_einheiten=list(weitere), **kw)
    v.konditionen = [Mietkondition(gueltig_ab=ab, kaltmiete=miete, stellplatzmiete=stell, nk_vorauszahlung=200)
                     for ab, miete, stell in stufen]
    db.add(v)
    db.flush()
    return v


def serie(db, o, betrag, umlagefaehig, kategorie="hauswart", e=None, turnus="monatlich", ab=date(2026, 1, 1), bis=None):
    v = KostenVorlage(bezeichnung="TEST-Serie", immobilie_id=o.id, einheit_id=e.id if e else None, turnus=turnus, erster_termin=ab, letzter_termin=bis)
    v.positionen = [KostenVorlagePosition(kategorie=kategorie, betrag=betrag, umlagefaehig=umlagefaehig)]
    db.add(v)
    db.flush()
    return v


def darlehen(db, o, **kw):
    werte = dict(immobilie_id=o.id, kreditgeber="TEST-Bank", ursprungsbetrag=200_000, zinssatz=1.0, art="annuitaet", rate=500,
                 laufzeit_beginn=date(2020, 1, 1), end_zinsbindung=date(2029, 12, 31))
    werte.update(kw)
    d = Darlehen(**werte)
    db.add(d)
    db.flush()
    return d


def test_umlagefaehige_kosten_mindern_den_ueberschuss_nur_bei_leerstand(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2020, 1, 1), (date(2020, 1, 1), 1000, None), ende=date(2028, 12, 31))
    serie(db_session, haus, 200, True, e=e)
    serie(db_session, haus, 50, False, "verwaltung", e=e)
    _, j, _ = rechnen(db_session, neutral(kosten_ueber_inflation=2), jahre=3)
    assert j[2027]["miete"] == 12000 and j[2027]["kosten"] == D("612.00")  # nur Verwaltung, 2 % teurer
    assert j[2028]["ueberschuss"] == 12000 - D("624.24")
    # 2029: drei Monate Leerstand, Umlagen trägt der Eigentümer
    preis = D("1.02") ** 3
    assert j[2029]["miete"] == 9000
    assert j[2029]["kosten"] == round((600 + 3 * 200) * preis, 2)


def test_inklusivmiete_traegt_umlagefaehige_kosten(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2020, 1, 1), (date(2020, 1, 1), 1000, None), nebenkosten_art="inklusiv")
    serie(db_session, haus, 1200, True, e=e, turnus="jaehrlich")
    _, j, _ = rechnen(db_session, jahre=2)
    assert j[2027]["kosten"] == j[2028]["kosten"] == 1200


def test_unterschriebener_folgevertrag_zaehlt(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2020, 1, 1), (date(2020, 1, 1), 900, None), ende=date(2027, 6, 30))
    vertrag(db_session, e, date(2027, 7, 1), (date(2027, 7, 1), 1000, None))
    _, j, ereignisse = rechnen(db_session, jahre=2)
    assert j[2027]["miete"] == 6 * 900 + 6 * 1000
    assert j[2028]["miete"] == 12000
    [x] = ereignisse
    assert x["monat"] == date(2027, 7, 1) and "neuer Vertrag ab 01.07.2027 für 1.000,00 €" in x["text"]


def test_kuendigung_leerstand_und_neuvermietung(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2020, 1, 1), (date(2020, 1, 1), 900, 50), kuendigung_zum=date(2027, 3, 31))
    _, j, ereignisse = rechnen(db_session, jahre=1)
    assert j[2027]["miete"] == 9 * 950
    assert ereignisse[0]["text"] == "Vertrag endet, 3 Monate Leerstand, danach Neuvermietung zur letzten Miete für 950,00 €"


def test_leerstehende_einheiten(db_session, haus):
    frueher = einheit(db_session, haus, "TEST-WE1")
    vertrag(db_session, frueher, date(2020, 1, 1), (date(2020, 1, 1), 800, None), ende=date(2025, 12, 31))
    einheit(db_session, haus, "TEST-WE2")
    e, j, _ = rechnen(db_session, jahre=1)
    assert j[2027]["miete"] == 9 * 800
    assert any("TEST-WE1: Steht leer und wird" in x["text"] for x in e["angenommen"])
    assert any("TEST-WE2: Miete unbekannt" in x["text"] for x in e["nicht_enthalten"])
    e, j, _ = rechnen(db_session, neutral(freie_einheiten_vermieten=False), jahre=1)
    assert j[2027]["miete"] == 0 and any("bleibt leer" in x["text"] for x in e["angenommen"])


def test_neuvermietung_zur_marktmiete(db_session, haus):
    e = einheit(db_session, haus)
    db_session.add(EinheitBankangaben(einheit_id=e.id, marktmiete_qm=12))
    vertrag(db_session, e, date(2020, 1, 1), (date(2020, 1, 1), 500, None), ende=date(2026, 12, 31))
    _, j, ereignisse = rechnen(db_session, neutral(leerstand_monate=0), jahre=1)
    assert j[2027]["miete"] == 12 * 600
    assert "zur hinterlegten Marktmiete für 600,00 €" in ereignisse[0]["text"]


def test_indexmiete_steigt_fruehestens_nach_zwoelf_monaten(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2026, 7, 1), (date(2026, 7, 1), 1000, None), mietart="index")
    _, j, _ = rechnen(db_session, neutral(inflation_danach=2), jahre=2)
    assert j[2027]["miete"] == 6 * 1000 + 6 * 1020
    assert j[2028]["miete"] == 6 * 1020 + 6 * D("1040.40")


def test_aufgelaufene_indexsteigerung_zaehlt_nicht_mit(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2020, 1, 1), (date(2020, 1, 1), 1000, None), mietart="index")
    _, j, _ = rechnen(db_session, neutral(inflation_danach=2), jahre=2)
    assert j[2027]["miete"] == 12000 and j[2028]["miete"] == 12 * 1020


def test_indexbremse_halbiert_den_teil_ueber_drei_prozent(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2027, 1, 1), (date(2027, 1, 1), 1000, None), mietart="index")
    assert rechnen(db_session, neutral(inflation_danach=5), jahre=2)[1][2028]["miete"] == 12 * 1050
    assert rechnen(db_session, neutral(inflation_danach=5, indexbremse=True), jahre=2)[1][2028]["miete"] == 12 * 1040


def test_normale_miete_alle_drei_jahre_mit_kappungsgrenze(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2026, 1, 1), (date(2026, 1, 1), 1000, None))
    _, j, _ = rechnen(db_session, neutral(mietsteigerung=2), jahre=3)
    assert j[2028]["miete"] == 12000 and j[2029]["miete"] == 12 * D("1061.21")
    assert rechnen(db_session, neutral(mietsteigerung=10), jahre=3)[1][2029]["miete"] == 12 * 1200
    assert rechnen(db_session, neutral(mietsteigerung=10, angespannter_markt=True), jahre=3)[1][2029]["miete"] == 12 * 1150


def test_staffel_wie_vereinbart_danach_wie_normale_miete(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2026, 1, 1), (date(2026, 1, 1), 1000, None), (date(2027, 7, 1), 1100, None), mietart="staffel")
    _, j, ereignisse = rechnen(db_session, neutral(mietsteigerung=2), jahre=4)
    assert j[2027]["miete"] == 6 * 1000 + 6 * 1100
    assert j[2029]["miete"] == 12 * 1100 and j[2030]["miete"] == 6 * 1100 + 6 * D("1167.33")
    assert ereignisse[0]["text"] == "Vereinbarte Miete 1.000,00 € → 1.100,00 €"


def test_neue_rate_nach_der_zinsbindung_wie_im_zinsszenario(db_session, haus):
    darlehen(db_session, haus)
    _, j, ereignisse = rechnen(db_session, jahre=5)
    assert j[2029]["zins"] + j[2029]["tilgung"] == 6000
    rate = anschlussrate(j[2029]["restschuld"], D(4), D(2))
    assert rate > 500 and j[2030]["zins"] + j[2030]["tilgung"] == 12 * rate
    assert j[2030]["restschuld"] == j[2029]["restschuld"] - j[2030]["tilgung"]
    assert ereignisse[0]["monat"] == date(2030, 1, 1) and "Rate 500 €" in ereignisse[0]["text"]


def test_erfasste_anschlusskondition_hat_vorrang(db_session, haus):
    d = darlehen(db_session, haus)
    db_session.add(Zinsperiode(darlehen_id=d.id, beginn=date(2030, 1, 1), ende=date(2039, 12, 31), zinssatz=3, rate=700))
    db_session.commit()
    _, j, ereignisse = rechnen(db_session, jahre=5)
    assert j[2030]["zins"] + j[2030]["tilgung"] == 8400 and not ereignisse


def test_ratenaenderung_nach_der_zinsbindung_gilt(db_session, haus):
    d = darlehen(db_session, haus)
    db_session.add(DarlehenRatenaenderung(darlehen_id=d.id, art="rate", ab=date(2030, 1, 1), rate=900))
    db_session.commit()
    _, j, _ = rechnen(db_session, jahre=5)
    assert j[2030]["zins"] + j[2030]["tilgung"] == 10800


def test_laufzeitende_mit_restschuld_wird_anschlussfinanziert(db_session, haus):
    darlehen(db_session, haus, art="endfaellig", rate=None, zinssatz=3.0, end_zinsbindung=None, laufzeitende=date(2028, 12, 31))
    _, j, ereignisse = rechnen(db_session, jahre=3)
    assert j[2028]["zins"] == 6000 and j[2028]["tilgung"] == 0 and j[2028]["restschuld"] == 200_000
    assert j[2029]["zins"] + j[2029]["tilgung"] == 12000
    assert ereignisse[0]["text"].startswith("Laufzeit endet")


def test_getilgtes_darlehen_belastet_nicht_weiter(db_session, haus):
    darlehen(db_session, haus, ursprungsbetrag=100_000, rate=1100, end_zinsbindung=date(2035, 12, 31))
    _, j, ereignisse = rechnen(db_session, jahre=5)
    assert j[2030]["restschuld"] == 0 and j[2030]["zins"] == j[2030]["tilgung"] == 0
    assert any(x["text"].startswith("Getilgt") for x in ereignisse)


def test_bindungsende_im_laufenden_monat_laesst_keine_luecke(db_session, haus):
    darlehen(db_session, haus, end_zinsbindung=date(2029, 12, 15))
    _, j, _ = rechnen(db_session, jahre=4)
    assert j[2029]["zins"] + j[2029]["tilgung"] == 6000 and j[2029]["restschuld"] > 150_000


def test_abgelaufene_zinsbindung_beginnt_sofort_neu(db_session, haus):
    darlehen(db_session, haus, end_zinsbindung=date(2026, 6, 30))
    e, j, _ = rechnen(db_session, jahre=1)
    assert j[2027]["zins"] + j[2027]["tilgung"] > 6000
    assert any("Zinsbindung endete am 30.06.2026" in x["text"] for x in e["angenommen"])


def test_darlehen_mit_luecken(db_session, haus):
    darlehen(db_session, haus, art=None, restschuld=150_000, laufzeit_beginn=None, end_zinsbindung=None)
    darlehen(db_session, haus, kreditgeber="TEST-Kasse", rate=None, restschuld=10_000)
    e, j, _ = rechnen(db_session, jahre=1)
    assert j[2027]["zins"] + j[2027]["tilgung"] == 6000
    assert j[2027]["restschuld"] == 150_000 - j[2027]["tilgung"]
    assert any("Es fehlen Darlehensart" in x["text"] for x in e["angenommen"])
    assert any("TEST-Kasse" in x["text"] and "Rate" in x["text"] for x in e["nicht_enthalten"])


def test_richtwerte_nur_wenn_kosten_fehlen(db_session, haus):
    a = neutral(instandhaltung_qm=14.4, verwaltung_einheit=439)
    e1 = einheit(db_session, haus, mea_zaehler=100, mea_nenner=1000)
    einheit(db_session, haus, "TEST-TG1", None, "Stellplatz", mea_zaehler=1, mea_nenner=1000)
    e, j, _ = rechnen(db_session, a, jahre=1)
    assert j[2027]["kosten"] == D("720.00") + 439
    assert sum("Richtwert" in x["text"] for x in e["angenommen"]) == 2
    serie(db_session, haus, 30, False, "hausgeld_nicht_umlagefaehig", e=e1)
    serie(db_session, haus, 40, False, "weg_ruecklage", e=e1)
    _, j, _ = rechnen(db_session, a, jahre=1)
    assert j[2027]["kosten"] == 360 + 480 + (720 - 480)


def test_massnahmen_mit_budget_und_angebot(db_session, haus):
    m1 = Massnahme(titel="TEST-Dach", immobilie_id=haus.id, status="gemeldet", gemeldet_am=HEUTE, budget=10_000)
    m2 = Massnahme(titel="TEST-Bad", immobilie_id=haus.id, status="beauftragt", gemeldet_am=HEUTE, budget=9_000)
    m2.angebote = [MassnahmeAngebot(anbieter="TEST-Bau", betrag=8_000, angenommen=True), MassnahmeAngebot(anbieter="TEST-Bau 2", betrag=7_000)]
    db_session.add_all([m1, m2, Massnahme(titel="TEST-Tür", immobilie_id=haus.id, status="gemeldet", gemeldet_am=HEUTE),
                        Massnahme(titel="TEST-Alt", immobilie_id=haus.id, status="erledigt", gemeldet_am=HEUTE, budget=5_000)])
    db_session.flush()
    e, j, _ = rechnen(db_session, neutral(massnahmen_jahr=2028), jahre=2)
    assert j[2027]["massnahmen"] == 0 and j[2028]["massnahmen"] == 18_000
    assert [x["text"] for x in e["nicht_enthalten"] if "TEST-Tür" in x["text"]]
    e, j, _ = rechnen(db_session, neutral(massnahmen_jahr=None), jahre=2)
    assert j[2028]["massnahmen"] == 0 and sum("Maßnahme" in x["text"] for x in e["nicht_enthalten"]) == 3


def test_auswahl_objekt_und_einheit_mit_anteilen(db_session, haus):
    gross, klein = einheit(db_session, haus, "TEST-WE1", 75.0), einheit(db_session, haus, "TEST-WE2", 25.0)
    vertrag(db_session, gross, date(2026, 12, 1), (date(2026, 12, 1), 900, None))
    vertrag(db_session, klein, date(2026, 12, 1), (date(2026, 12, 1), 300, None))
    serie(db_session, haus, 100, False, "versicherung")
    darlehen(db_session, haus)
    zweites = Immobilie(name="TEST-Zweites", adresse="TEST-Weg 3")
    db_session.add(zweites)
    db_session.flush()
    vertrag(db_session, einheit(db_session, zweites), date(2026, 12, 1), (date(2026, 12, 1), 500, None))
    alles = rechnen(db_session, jahre=1)[1][2027]
    objekt = rechnen(db_session, jahre=1, immobilie_id=haus.id)[1][2027]
    a = rechnen(db_session, jahre=1, einheit_id=gross.id)[1][2027]
    b = rechnen(db_session, jahre=1, einheit_id=klein.id)[1][2027]
    assert alles["miete"] == 20400 and objekt["miete"] == 14400
    assert a["miete"] == 10800 and a["kosten"] == 900 and b["kosten"] == 300
    for feld in ("zins", "tilgung", "restschuld", "kosten"):
        assert abs(a[feld] + b[feld] - objekt[feld]) <= D("0.02")


def test_mitvermieteter_stellplatz_zaehlt_einmal(db_session, haus):
    e, tg = einheit(db_session, haus), einheit(db_session, haus, "TEST-TG1", None, "Stellplatz")
    vertrag(db_session, e, date(2026, 1, 1), (date(2026, 1, 1), 900, 60), weitere=[tg])
    ergebnis, j, _ = rechnen(db_session, jahre=1)
    assert j[2027]["miete"] == 12 * 960 and not ergebnis["nicht_enthalten"][:-1]
    ergebnis, j, _ = rechnen(db_session, jahre=1, einheit_id=tg.id)
    assert j[2027]["miete"] == 0 and any("mitvermietet" in x["text"] for x in ergebnis["nicht_enthalten"])


def test_verkaufte_einheit_zaehlt_nur_bis_zum_verkauf(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2026, 1, 1), (date(2026, 1, 1), 1000, None))
    x = Eigentuemer(name="TEST-Eigentümer")
    db_session.add(x)
    db_session.flush()
    db_session.add(EigentumsAnteil(einheit_id=e.id, eigentuemer_id=x.id, zaehler=1, nenner=1, gueltig_ab=date(2020, 1, 1), gueltig_bis=date(2027, 6, 30)))
    db_session.flush()
    _, j, _ = rechnen(db_session, jahre=2)
    assert j[2027]["miete"] == 6000 and j[2028]["miete"] == 0


def test_wert_mietausfall_und_summen(db_session, haus):
    e = einheit(db_session, haus)
    vertrag(db_session, e, date(2026, 12, 1), (date(2026, 12, 1), 1000, None))
    db_session.add(Bewertung(immobilie_id=haus.id, datum=date(2026, 1, 1), methode="schaetzung", betrag=300_000))
    db_session.flush()
    e, j, _ = rechnen(db_session, neutral(wertentwicklung=1, mietausfall=2), jahre=2)
    assert j[2027]["miete"] == 11760 and j[2027]["wert"] == 303_000 and j[2028]["wert"] == 306_030
    basis = e["szenarien"][1]
    assert basis["summe"] == 23520 and basis["schwaechstes_jahr"] == 2027


def test_vorgaben_ueber_die_schnittstelle(client):
    vorgaben = client.get("/szenarien/vorgaben")
    assert vorgaben.status_code == 200
    a = vorgaben.json()
    assert a["basis"]["anschlusszins"] == 4.1 and a["vorsichtig"]["mietausfall"] == 4 and a["guenstig"]["leerstand_monate"] == 1
    leer = client.post("/szenarien/berechnen", json={})
    assert leer.status_code == 200 and leer.json()["leer"] is True and leer.json()["annahmen"] == a
    a["basis"]["anschlusszins"] = 5
    r = client.post("/szenarien/berechnen", json={"jahre": 5, "annahmen": a})
    assert r.status_code == 200, r.text
    assert [s["schluessel"] for s in r.json()["szenarien"]] == ["vorsichtig", "basis", "guenstig"]
    assert len(r.json()["szenarien"][0]["jahre"]) == 5 and r.json()["annahmen"]["basis"]["anschlusszins"] == 5
    a["basis"]["anschlusszins"] = 99
    assert client.post("/szenarien/berechnen", json={"annahmen": a}).status_code == 422
    assert client.post("/szenarien/berechnen", json={"einheit_id": 999}).status_code == 404
    assert client.post("/szenarien/berechnen", json={"jahre": 31}).status_code == 422


def test_beendete_inflationsprognose_faellt_aus_den_vorgaben():
    assert szenarien.vorgaben(date(2028, 5, 1)).basis.inflation == {2029: 2.1}
    assert szenarien.vorgaben(date(2031, 5, 1)).basis.inflation == {}
