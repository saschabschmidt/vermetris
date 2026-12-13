"""Synthetische Beträge für Zinsberechnung, Berichtigung und Anrechnung."""
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from app.services.basiszins import BasiszinsFehler, Satz
from app.services.mahnwesen import Posten, Stufe, Zahlung, forderungsaufstellung, massgebliche_stufe, tage_und_basis


def tag(monat, nummer):
    return date(2026, monat, nummer)


def aufstellung(posten, zahlungen=(), *, stufe=None, stichtag=tag(7, 31), methode="30/360", saetze=None):
    if stufe is None:
        stufe = Stufe(1, "vollstreckungsbescheid", tag(5, 31), posten=posten)
    return forderungsaufstellung(stufe, zahlungen, stichtag, methode, saetze or {})


def test_halbjahreswechsel_wird_vor_rundung_summiert():
    posten = Posten(1, "hauptforderung", "Forderung", D(1000), 1, "basis_plus", D(5), tag(6, 1))
    saetze = {tag(1, 1): Satz(D(1)), tag(7, 1): Satz(D(2))}
    a = aufstellung([posten], saetze=saetze)
    assert a.posten[-1].stand_laut_titel == D("10.83")
    assert a.posten[-1].stand_berichtigt == D("10.83")
    assert a.basiszinssaetze == saetze


@pytest.fixture
def posten():
    return [Posten(1, "kosten", "Kosten", D(50)), Posten(2, "zinsen", "Titelzinsen", D(20)),
            Posten(3, "hauptforderung", "Forderung A", D(300), 1),
            Posten(4, "hauptforderung", "Forderung B", D(200), 2)]


def test_gesetzliche_anrechnung_kosten_zinsen_hauptforderungen(posten):
    zahlungen = [Zahlung(2, tag(6, 1), D(300)), Zahlung(1, tag(6, 1), D(100))]
    a = aufstellung(posten, zahlungen)
    eins, zwei, _ = a.laut_titel.ereignisse
    assert eins.zahlung_id == 1
    assert [eins.stand[f"posten_{i}"] for i in range(1, 5)] == [0, 0, 270, 200]
    assert zwei.zahlung_id == 2
    assert [zwei.stand[f"posten_{i}"] for i in range(1, 5)] == [0, 0, 0, 170]


def test_bestimmte_anrechnung(posten):
    a = aufstellung(posten, [Zahlung(1, tag(6, 1), D(100), "posten", 4)])
    assert [p.stand_laut_titel for p in a.posten[:4]] == [50, 20, 300, 100]


def test_rest_wird_gesetzlich_angerechnet_und_ueberzahlung_ausgewiesen(posten):
    a = aufstellung(posten, [Zahlung(1, tag(6, 1), D(600), "posten", 4)])
    assert a.laut_titel.stand_gesamt == 0
    assert a.laut_titel.ueberzahlung == 30
    assert "gesetzlich angerechnet" in a.laut_titel.hinweise[0]
    assert a.laut_titel.ereignisse[0].anrechnung == {"posten_4": 200, "posten_1": 50, "posten_2": 20, "posten_3": 300}


@pytest.fixture
def bescheid():
    return Stufe(1, "vollstreckungsbescheid", tag(5, 1), tag(4, 30), [
        Posten(1, "hauptforderung", "Forderung", D(800), 1, "fest", D(5), tag(3, 1)),
        Posten(2, "zinsen", "Titelzinsen", D("6.67")),
    ])


def test_berichtigter_betrag_und_teilverzicht(bescheid):
    p, z = bescheid.posten
    bescheid = replace(bescheid, posten=[replace(p, berechtigt_betrag=D(500), berechtigt_begruendung="Testgrund"), z])
    a = aufstellung([], stufe=bescheid, stichtag=tag(5, 1))
    assert a.posten[0].eroeffnung_berichtigt == 500
    assert a.posten[1].eroeffnung_laut_titel == D("6.67")
    assert a.posten[1].eroeffnung_berichtigt == D("4.17")
    assert a.teilverzicht == a.posten[0].teilverzicht == 300
    assert not a.hinweise


def test_uebersehene_zahlung_vermindert_zinsbasis_ab_zahlungstag(bescheid):
    zahlungen = [Zahlung(1, tag(3, 16), D(600), "posten", 1, False)]
    a = aufstellung([], zahlungen, stufe=bescheid, stichtag=tag(5, 1))
    assert a.posten[0].eroeffnung_laut_titel == 800
    assert a.posten[0].eroeffnung_berichtigt == 200
    assert a.posten[1].eroeffnung_laut_titel == D("6.67")
    assert a.berichtigt.ereignisse[0].zinsen == {"posten_1": D("1.67")}
    assert a.berichtigt.ereignisse[1].zinsen == {"posten_1": D("1.25")}
    assert a.posten[1].eroeffnung_berichtigt == D("2.92")


@pytest.mark.parametrize(("von", "bis", "deutsch", "amerikanisch"), [
    (tag(6, 20), tag(7, 31), 40, 41),
    (tag(2, 28), tag(3, 31), 30, 30),
    (tag(1, 31), tag(2, 28), 30, 28),
])
def test_zinstage(von, bis, deutsch, amerikanisch):
    assert tage_und_basis(von, bis, "30/360") == (deutsch, 360)
    assert tage_und_basis(von, bis, "30/360 US") == (amerikanisch, 360)


def test_act_act_beruecksichtigt_schaltjahr_und_stichtag():
    p = Posten(1, "hauptforderung", "Forderung", D(1000), 1, "fest", D(10), date(2027, 12, 31))
    s = Stufe(1, "urteil", date(2027, 12, 31), posten=[p])
    a = aufstellung([], stufe=s, stichtag=date(2028, 1, 2), methode="act/act")
    assert a.posten[-1].stand_laut_titel == D("0.82")


def test_nur_hauptforderungen_und_kosten_tragen_laufende_zinsen():
    p = [Posten(1, "hauptforderung", "Forderung", D(1000), 1, "fest", D(5), tag(1, 1)),
         Posten(2, "kosten", "Kosten", D(100), None, "fest", D(10), tag(1, 1)),
         Posten(3, "zinsen", "Zinsen", D(20), None, "fest", D(10), tag(1, 1))]
    a = aufstellung([], stufe=Stufe(1, "urteil", tag(1, 1), posten=p), stichtag=tag(12, 31))
    assert a.posten[2].stand_laut_titel == 20
    assert a.posten[-1].stand_laut_titel == 60


def test_zahlung_am_stichtag_stoppt_zinsen_auf_getilgten_betrag():
    p = Posten(1, "hauptforderung", "Forderung", D(1000), 1, "fest", D(5), tag(6, 1))
    a = aufstellung([p], [Zahlung(1, tag(6, 2), D(1000), "posten", 1)], stichtag=tag(6, 2))
    assert a.laut_titel.ereignisse[0].zinsen == {"posten_1": D("0.14")}
    assert a.laut_titel.ereignisse[-1].zinsen == {}
    assert a.laut_titel.stand_gesamt == D("0.14")


def test_fehlender_satz_und_negative_gesamtzinsen():
    p = Posten(1, "hauptforderung", "Forderung", D(1000), 1, "basis_plus", D(5), tag(6, 1))
    with pytest.raises(BasiszinsFehler, match=r"2\. Halbjahr 2026"):
        aufstellung([p], saetze={tag(1, 1): Satz(D(1))})
    assert aufstellung([p], saetze={tag(1, 1): Satz(D(-6)), tag(7, 1): Satz(D(-5))}).laut_titel.stand_gesamt == 1000


def test_gegenprobe_und_unbekannter_anteil(bescheid):
    p, z = bescheid.posten
    stufe = replace(bescheid, posten=[p, replace(z, betrag=D(7))])
    assert "Gerichtszinsen weichen um 0,33 € ab" in aufstellung([], stufe=stufe).hinweise[0]
    stufe = replace(bescheid, posten=[p, z, Posten(3, "hauptforderung", "B", D(30), 2)])
    a = aufstellung([], stufe=stufe)
    assert a.posten[1].eroeffnung_berichtigt == D("6.67")
    assert "keine Zinsregel" in a.hinweise[0]


def test_massgeblich_ist_letzter_titel_vor_stufen_anderer_art():
    stufen = [Stufe(1, "urteil", tag(2, 1)), Stufe(2, "mahnung", tag(4, 1)),
              Stufe(3, "vollstreckungsbescheid", tag(2, 1))]
    assert massgebliche_stufe(stufen).id == 3
    assert massgebliche_stufe(stufen[1:2]).id == 2


def test_titelzinsen_ohne_erfasste_hauptforderung_bleiben_erhalten(bescheid):
    stufe = replace(bescheid, posten=bescheid.posten[1:])
    a = aufstellung([], stufe=stufe)
    assert a.posten[0].eroeffnung_berichtigt == D("6.67")
    assert "keine Hauptforderungen" in a.hinweise[0]


def test_ohne_ausgerechnete_zinsen_laufen_zinsen_ab_zinsbeginn():
    saetze = {tag(1, 1): Satz(D(1)), tag(7, 1): Satz(D(2))}
    posten = Posten(1, "hauptforderung", "Forderung", D(1000), 1, "basis_plus", D(5), tag(6, 1))
    a = aufstellung([posten], stufe=Stufe(1, "mahnbescheid", tag(7, 1), posten=[posten]), saetze=saetze)
    assert a.posten[-1].stand_laut_titel == D("10.83")
    assert a.posten[-1].stand_berichtigt == D("10.83")


def test_uebersehene_zahlung_ohne_ausgerechnete_zinsen():
    saetze = {tag(1, 1): Satz(D(1)), tag(7, 1): Satz(D(2))}
    posten = Posten(1, "hauptforderung", "Forderung", D(1000), 1, "basis_plus", D(5), tag(6, 1))
    zahlung = Zahlung(1, tag(6, 16), D(600), "posten", 1, im_titel_beruecksichtigt=False)
    stufe = Stufe(1, "vollstreckungsbescheid", tag(7, 1), posten=[posten])
    a = aufstellung([posten], [zahlung], stufe=stufe, saetze=saetze)
    # 2,50 bis zur Zahlung, danach 1,00 + 2,3333 aus 400,00
    assert a.berichtigt.stand_gesamt == D("405.83")
    assert a.laut_titel.stand_gesamt == D("1010.83")


def test_hauptforderung_ohne_rang_wird_zuletzt_getilgt():
    posten = [Posten(1, "hauptforderung", "Ohne Rang", D(100)), Posten(2, "hauptforderung", "Rang 1", D(100), 1)]
    a = aufstellung(posten, [Zahlung(1, tag(6, 10), D(50))])
    assert [p.stand_laut_titel for p in a.posten[:2]] == [D(100), D(50)]


def test_zahlung_vor_dem_titel_tilgt_keine_verfahrenskosten():
    posten = [Posten(1, "kosten", "Gerichtskosten", D(38)), Posten(2, "hauptforderung", "Forderung", D(500), 1)]
    stufe = Stufe(1, "vollstreckungsbescheid", tag(5, 31), posten=posten)
    a = aufstellung(posten, [Zahlung(1, tag(3, 1), D(100), im_titel_beruecksichtigt=False)], stufe=stufe)
    assert [p.eroeffnung_berichtigt for p in a.posten[:2]] == [D(38), D(400)]
    assert any("tilgt keine Kosten" in h for h in a.hinweise + list(a.berichtigt.hinweise))
    # Nach dem Titel gilt wieder die volle Reihenfolge nach § 367 BGB.
    a = aufstellung(posten, [Zahlung(1, tag(6, 10), D(100))], stufe=stufe)
    assert [p.stand_berichtigt for p in a.posten[:2]] == [D(0), D(438)]


def test_vorschlagsstufe_meldet_nicht_angerechnete_zahlung():
    posten = [Posten(1, "hauptforderung", "Forderung", D(500), 1)]
    stufe = Stufe(1, "vollstreckungsbescheid", tag(5, 31), posten=posten, aus_vorstufe=True)
    a = aufstellung(posten, [Zahlung(1, tag(3, 1), D(100), im_titel_beruecksichtigt=False)], stufe=stufe)
    assert a.posten[0].eroeffnung_berichtigt == D(500)
    assert any("Vorschlag aus der vorigen Stufe" in h for h in a.hinweise)


def test_zahlung_zwischen_mahnbescheid_und_titel_tilgt_zuerst_kosten():
    # Gerichtskosten seit dem Mahnbescheid vom 01.04.; Zahlung am 15.04., Vollstreckungsbescheid am 31.05.
    posten = [Posten(1, "kosten", "Gerichtskosten", D(38), entstanden_am=tag(4, 1)),
              Posten(2, "hauptforderung", "Forderung", D(500), 1)]
    stufe = Stufe(1, "vollstreckungsbescheid", tag(5, 31), posten=posten)
    a = aufstellung(posten, [Zahlung(1, tag(4, 15), D(100), im_titel_beruecksichtigt=False)], stufe=stufe)
    assert [p.eroeffnung_berichtigt for p in a.posten[:2]] == [D(0), D(438)]


def test_erstatteter_vorschuss_mindert_vollstreckungskosten_ab_entstehung():
    # Vorschuss 100 am 05.06., davon 60 am 01.07. zurück; Zahlung von 100 am 20.06. dazwischen.
    vorschuss = Posten(7, "kosten", "Vorschuss Gerichtsvollzieher", D(100), entstanden_am=tag(6, 5),
                       erstattet=D(60), erstattet_am=tag(7, 1))
    stufe = Stufe(1, "vollstreckungsbescheid", tag(5, 31), posten=[Posten(1, "hauptforderung", "Forderung", D(500), 1)],
                  nachtraegliche_kosten=[vorschuss])
    a = aufstellung([], [Zahlung(1, tag(6, 20), D(100))], stufe=stufe)
    for variante in (a.berichtigt, a.laut_titel):
        # Nur die tatsächlichen Kosten von 40 werden getilgt, der Rest geht auf die Forderung.
        assert variante.ereignisse[-2].anrechnung == {"vollstreckungskosten_7": D(40), "posten_1": D(60)}
        assert variante.stand_gesamt == D(440)
    kosten = next(p for p in a.posten if p.vollstreckungskosten_id == 7)
    assert (kosten.erstattet, kosten.teilverzicht) == (D(60), D(0))
    assert any("60,00 € erstattet am 01.07.2026" in h for h in a.hinweise)


def test_erstattung_und_berichtigung_mindern_titelkosten_nicht_doppelt():
    kosten = Posten(1, "kosten", "Gerichtskosten", D("62.75"), berechtigt_betrag=D(38),
                    berechtigt_begruendung="Streitwert", erstattet=D("24.75"))
    a = aufstellung([kosten, Posten(2, "hauptforderung", "Forderung", D(500), 1)])
    assert [p.eroeffnung_laut_titel for p in a.posten[:2]] == [D("62.75"), D(500)]
    assert [p.eroeffnung_berichtigt for p in a.posten[:2]] == [D(38), D(500)]
    assert a.posten[0].teilverzicht == D("24.75")
    # Ohne Berichtigung gilt der Betrag nach Erstattung.
    a = aufstellung([replace(kosten, berechtigt_betrag=None, berechtigt_begruendung=None, erstattet=D(10)),
                     Posten(2, "hauptforderung", "Forderung", D(500), 1)])
    assert a.posten[0].eroeffnung_berichtigt == D("52.75")


def test_vorab_getilgter_vorschuss_ueber_der_erstattung_wird_gemeldet():
    vorschuss = Posten(7, "kosten", "Vorschuss", D(100), entstanden_am=tag(5, 1), erstattet=D(80),
                       vorab_getilgt=D(50))
    stufe = Stufe(1, "vollstreckungsbescheid", tag(5, 31), posten=[Posten(1, "hauptforderung", "Forderung", D(500), 1)],
                  nachtraegliche_kosten=[vorschuss])
    a = aufstellung([], stufe=stufe)
    assert next(p for p in a.posten if p.vollstreckungskosten_id == 7).eroeffnung_berichtigt == D(0)
    assert any("mehr getilgt" in h for h in a.hinweise)
    # Der Überschuss von 30 geht nach § 367 BGB auf die Forderung, in beiden Varianten.
    for variante in (a.berichtigt, a.laut_titel):
        vortrag = variante.ereignisse[0]
        assert (vortrag.datum, vortrag.zahlung_id, vortrag.anrechnung) == (tag(5, 31), None, {"posten_1": D(30)})
        assert variante.stand_gesamt == D(470)
