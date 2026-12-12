"""Forderungsaufstellung aus erfassten Stufen, Posten und Zahlungen, ohne Datenbankzugriffe."""
from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from app.geld import CENT, auf_cent
from app.services.basiszins import Satz, basiszins_perioden, halbjahre, halbjahresbeginn
from app.services.darlehensplan import monatsletzter, tage_und_basis as darlehenstage
from app.services.mietkonto import fmt_euro

Zinsmethode = Literal["30/360", "30/360 US", "act/365", "act/act"]
Postenart = Literal["hauptforderung", "zinsen", "kosten", "sonstiges"]
Zinsart = Literal["keine", "basis_plus", "fest"]
Stufenart = Literal["mahnung", "mahnbescheid", "vollstreckungsbescheid", "urteil", "vergleich", "sonstiger_titel"]
Anrechnungsart = Literal["gesetzlich", "posten"]

TITELARTEN = {"vollstreckungsbescheid", "urteil", "vergleich", "sonstiger_titel"}
NULL = Decimal("0.00")
TAG = timedelta(days=1)
LAUFENDE_ZINSEN = "laufende_zinsen"
NEU_BERECHNETE_ZINSEN = "neu_berechnete_zinsen"


class MahnwesenFehler(ValueError):
    pass


@dataclass(frozen=True)
class Posten:
    id: int
    art: Postenart
    bezeichnung: str
    betrag: Decimal
    rang: int | None = None
    zins_art: Zinsart = "keine"
    zins_wert: Decimal | None = None
    zinsen_ab: date | None = None
    berechtigt_betrag: Decimal | None = None
    berechtigt_begruendung: str | None = None
    # Kosten: ab diesem Tag geschuldet (z. B. Gerichtskosten ab dem Mahnbescheid); leer = Datum der Stufe.
    entstanden_am: date | None = None


@dataclass(frozen=True)
class Stufe:
    id: int
    art: Stufenart
    datum: date
    zinsen_berechnet_bis: date | None = None
    posten: Sequence[Posten] = ()
    aus_vorstufe: bool = False


@dataclass(frozen=True)
class Zahlung:
    id: int
    datum: date
    betrag: Decimal
    anrechnung: Anrechnungsart = "gesetzlich"
    posten_id: int | None = None
    im_titel_beruecksichtigt: bool = True


@dataclass(frozen=True)
class Ereignis:
    datum: date
    zahlung_id: int | None
    zahlung: Decimal
    zinsen: dict[str, Decimal]
    anrechnung: dict[str, Decimal]
    stand: dict[str, Decimal]
    gesamtsaldo: Decimal
    ueberzahlung: Decimal


@dataclass(frozen=True)
class Variante:
    eroeffnung_gesamt: Decimal
    stand_gesamt: Decimal
    ueberzahlung: Decimal
    ereignisse: list[Ereignis]
    hinweise: list[str]


@dataclass(frozen=True)
class Postenvergleich:
    schluessel: str
    posten_id: int | None
    art: Postenart
    bezeichnung: str
    eroeffnung_laut_titel: Decimal
    eroeffnung_berichtigt: Decimal
    eroeffnung_differenz: Decimal
    stand_laut_titel: Decimal
    stand_berichtigt: Decimal
    stand_differenz: Decimal
    teilverzicht: Decimal
    berechtigt_begruendung: str | None
    mietkonto_abgeglichen: bool | None = None
    mietkonto_zum_bescheid: Decimal | None = None
    mietkonto_heute: Decimal | None = None
    mietkonto_differenz: Decimal | None = None


@dataclass(frozen=True)
class Aufstellung:
    stichtag: date
    stufe_id: int
    stufe_art: Stufenart
    stufe_datum: date
    eroeffnung_am: date
    zinsen_berechnet_bis: date | None
    zinsmethode: Zinsmethode
    basiszinssaetze: dict[date, Satz]
    posten: list[Postenvergleich]
    laut_titel: Variante
    berichtigt: Variante
    teilverzicht: Decimal
    hinweise: list[str]


def massgebliche_stufe(stufen: Sequence[Stufe]) -> Stufe:
    if not stufen:
        raise MahnwesenFehler("Bitte zuerst eine Mahnstufe erfassen.")
    return max(stufen, key=lambda s: (s.art in TITELARTEN, s.datum, s.id))


def tage_und_basis(von: date, bis: date, methode: Zinsmethode) -> tuple[int, int]:
    if methode != "30/360 US":
        tage, basis = darlehenstage(von, bis, methode)
        # Beim Darlehen zählt das Ende mit, hier der Beginn.
        if methode == "act/act":
            basis = 366 if calendar.isleap(von.year) else 365
        return tage, basis
    if bis <= von:
        return 0, 360
    starttag = 30 if von == monatsletzter(von) else von.day
    endtag = 30 if bis.day == 31 and starttag >= 30 else bis.day
    # Der 31. zählt bei einem Start vor dem 30. wie der 1. des Folgemonats.
    return (bis.year - von.year) * 360 + (bis.month - von.month) * 30 + endtag - starttag, 360


@dataclass
class _Zinsen:
    methode: Zinsmethode
    saetze: Mapping[date, Satz]
    verwendete_saetze: dict[date, Satz] = field(default_factory=dict)

    def berechnen(self, posten: Posten, betrag: Decimal, von: date, bis: date) -> Decimal:
        if not betrag or posten.art == "zinsen" or posten.zins_art == "keine" or posten.zinsen_ab is None:
            return NULL
        von = max(von, posten.zinsen_ab)
        if von >= bis:
            return NULL

        zins_wert = posten.zins_wert or NULL
        if posten.zins_art == "basis_plus":
            werte = basiszins_perioden(von, bis, self.saetze)
            self.verwendete_saetze.update((halbjahresbeginn(p.von), p.basiszins) for p in werte)
            abschnitte = ((p.von, p.bis, p.basiszins.satz + zins_wert) for p in werte)
        else:
            abschnitte = ((a, e, zins_wert) for a, e, _ in halbjahre(von, bis))
        zinsen = NULL
        for anfang, ende, satz in abschnitte:
            tage, basis = tage_und_basis(anfang, ende, self.methode)
            zinsen += betrag * max(satz, NULL) * tage / (basis * 100)
        return auf_cent(zinsen)


def _schluessel(posten_id: int) -> str:
    return f"posten_{posten_id}"


@dataclass
class _Konten:
    posten: Sequence[Posten]
    stand: dict[str, Decimal]
    zinsen: _Zinsen
    von: date
    ereignisse: list[Ereignis] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)
    ueberzahlung: Decimal = NULL

    def verzinsen(self, bis: date, ziel: str, *, nur_hauptforderungen: bool = False) -> dict[str, Decimal]:
        neu = {}
        for p in self.posten:
            if nur_hauptforderungen and p.art != "hauptforderung":
                continue
            schluessel = _schluessel(p.id)
            betrag = self.zinsen.berechnen(p, self.stand[schluessel], self.von, bis)
            if betrag:
                neu[schluessel] = betrag
        self.von = max(self.von, bis)
        if neu:
            self.stand[ziel] += sum(neu.values(), NULL)
        return neu

    def gesetzliche_reihenfolge(self, *, ohne: frozenset[str] = frozenset()) -> list[str]:
        prioritaet = {"kosten": 0, "sonstiges": 0, "zinsen": 1, "hauptforderung": 2}
        sortiert = sorted(self.posten, key=lambda p: (
            prioritaet[p.art], p.rang is None, p.rang or 0, p.zinsen_ab or date.max, p.id,
        ))
        davor = [_schluessel(p.id) for p in sortiert if p.art != "hauptforderung"
                 and _schluessel(p.id) not in ohne]
        zinsen = [k for k in (NEU_BERECHNETE_ZINSEN, LAUFENDE_ZINSEN) if k in self.stand]
        danach = [_schluessel(p.id) for p in sortiert if p.art == "hauptforderung"]
        return davor + zinsen + danach

    def anwenden(self, zahlung: Zahlung, zinsen: dict[str, Decimal], historisches_zinsziel: str | None = None,
                 *, ohne: frozenset[str] = frozenset()) -> None:
        rest = zahlung.betrag
        anrechnung: dict[str, Decimal] = {}

        def tilgen(konto: str) -> None:
            nonlocal rest
            teil = min(rest, self.stand[konto])
            if teil:
                self.stand[konto] -= teil
                anrechnung[konto] = teil
                rest -= teil

        if zahlung.anrechnung == "posten" and zahlung.posten_id is not None:
            ziel = _schluessel(zahlung.posten_id)
            if historisches_zinsziel and any(p.id == zahlung.posten_id and p.art == "zinsen" for p in self.posten):
                ziel = historisches_zinsziel
            if ziel in self.stand:
                tilgen(ziel)
                if rest:
                    self.hinweise.append(
                        f"Zahlung vom {zahlung.datum:%d.%m.%Y}: Rest von {fmt_euro(rest)} wird gesetzlich angerechnet."
                    )
            else:
                self.hinweise.append(
                    f"Zahlung vom {zahlung.datum:%d.%m.%Y}: Der bestimmte Posten gehört zu einer anderen Stufe. "
                    "Die Zahlung wird gesetzlich angerechnet."
                )
        for konto in self.gesetzliche_reihenfolge(ohne=ohne):
            if not rest:
                break
            tilgen(konto)
        self.ueberzahlung += rest
        self.ereignis(zahlung.datum, zinsen, anrechnung, zahlung, rest)

    def ereignis(self, datum: date, zinsen: dict[str, Decimal], anrechnung: dict[str, Decimal],
                 zahlung: Zahlung | None = None, ueberzahlung: Decimal = NULL) -> None:
        self.ereignisse.append(Ereignis(
            datum, zahlung.id if zahlung else None, zahlung.betrag if zahlung else NULL, zinsen, anrechnung,
            self.stand.copy(), sum(self.stand.values(), NULL), ueberzahlung,
        ))

    def fortschreiben(self, zahlungen: Sequence[Zahlung], stichtag: date, eroeffnung: dict[str, Decimal]) -> Variante:
        for zahlung in zahlungen:
            neu = self.verzinsen(zahlung.datum, LAUFENDE_ZINSEN)
            self.anwenden(zahlung, neu)
        neu = self.verzinsen(stichtag + TAG, LAUFENDE_ZINSEN)
        self.ereignis(stichtag, neu, {})
        return Variante(sum(eroeffnung.values(), NULL), sum(self.stand.values(), NULL), self.ueberzahlung,
                        self.ereignisse, self.hinweise)


def _titelzinsen_pruefen(stufe: Stufe, zinsen: _Zinsen, bis: date) -> list[str]:
    tituliert = sum((p.betrag for p in stufe.posten if p.art == "zinsen"), NULL)
    vergleich = sum((zinsen.berechnen(p, p.betrag, date.min, bis) for p in stufe.posten
                     if p.art == "hauptforderung"), NULL)
    differenz = abs(tituliert - vergleich)
    return [f"Gerichtszinsen weichen um {fmt_euro(differenz)} ab – Zinsmethode prüfen."] if differenz > CENT else []


def _berichtigen(stufe: Stufe, zinsen: _Zinsen, eroeffnung_am: date, zahlungen: Sequence[Zahlung],
                 neu_berechnen: bool, seit_zinsbeginn: bool) -> tuple[_Konten, list[Zahlung]]:
    stand = {_schluessel(p.id): p.berechtigt_betrag if p.berechtigt_betrag is not None else p.betrag
             for p in stufe.posten}
    stand[LAUFENDE_ZINSEN] = NULL
    konten = _Konten(stufe.posten, stand, zinsen, date.min if neu_berechnen or seit_zinsbeginn else eroeffnung_am)
    zinsziel = NEU_BERECHNETE_ZINSEN
    if neu_berechnen:
        zinskonten = [_schluessel(p.id) for p in stufe.posten if p.art == "zinsen"]
        for konto in zinskonten:
            stand[konto] = NULL
        if len(zinskonten) == 1:
            zinsziel = zinskonten[0]
        else:
            stand[zinsziel] = NULL
        if len(zinskonten) > 1:
            konten.hinweise.append("Die neu berechneten Zinsen werden als Summe ausgewiesen, da sie sich "
                                   "den Zinspositionen des Bescheids nicht eindeutig zuordnen lassen.")

    spaeter = []
    for zahlung in zahlungen:
        if zahlung.datum < stufe.datum and zahlung.im_titel_beruecksichtigt:
            continue
        if zahlung.datum >= eroeffnung_am:
            spaeter.append(zahlung)
        else:
            bis = min(zahlung.datum, eroeffnung_am)
            if neu_berechnen:
                neu = konten.verzinsen(bis, zinsziel, nur_hauptforderungen=True)
            else:
                neu = konten.verzinsen(bis, LAUFENDE_ZINSEN) if seit_zinsbeginn else {}
            # Eine Zahlung tilgt nur Kosten, die an ihrem Tag schon entstanden waren.
            spaetere = frozenset(
                _schluessel(p.id) for p in stufe.posten
                if p.art in ("kosten", "sonstiges") and (p.entstanden_am or stufe.datum) > zahlung.datum
            )
            konten.anwenden(zahlung, neu, zinsziel if neu_berechnen else None, ohne=spaetere)
            if spaetere and zahlung.anrechnung == "gesetzlich":
                namen = ", ".join(p.bezeichnung for p in stufe.posten if _schluessel(p.id) in spaetere)
                konten.hinweise.append(
                    f"Zahlung vom {zahlung.datum:%d.%m.%Y} tilgt keine Kosten, die erst danach entstanden sind ({namen})."
                )
    if neu_berechnen:
        neu = konten.verzinsen(eroeffnung_am, zinsziel, nur_hauptforderungen=True)
        if neu:
            konten.ereignis(eroeffnung_am - TAG, neu, {})
    return konten, spaeter


def forderungsaufstellung(stufe: Stufe, zahlungen: Sequence[Zahlung], stichtag: date,
                          methode: Zinsmethode, saetze: Mapping[date, Satz]) -> Aufstellung:
    zinsende = stufe.zinsen_berechnet_bis
    if stichtag == date.max or zinsende == date.max:
        raise MahnwesenFehler("Das Datum ist zu groß für die taggenaue Zinsberechnung.")
    if stichtag < max(stufe.datum, zinsende or stufe.datum):
        raise MahnwesenFehler("Der Stichtag darf nicht vor der maßgeblichen Stufe oder ihrem Zinsberechnungsende liegen.")
    eroeffnung_am = zinsende + TAG if zinsende is not None else stufe.datum
    zahlungen = sorted((z for z in zahlungen if z.datum <= stichtag), key=lambda z: (z.datum, z.id))
    zinsen = _Zinsen(methode, saetze)
    # Ohne ausgerechnete Titelzinsen laufen die Zinsen ab dem Zinsbeginn jedes Postens, nicht erst ab der Stufe.
    seit_zinsbeginn = zinsende is None and not any(p.art == "zinsen" for p in stufe.posten)
    titel = _Konten(stufe.posten, {_schluessel(p.id): p.betrag for p in stufe.posten}, zinsen,
                    date.min if seit_zinsbeginn else eroeffnung_am)
    titel.stand[LAUFENDE_ZINSEN] = NULL
    hinweise = []
    hauptforderungen = [p for p in stufe.posten if p.art == "hauptforderung"]
    if stufe.aus_vorstufe:
        # Der Vorschlag enthält den berichtigten Stand einschließlich aller Zahlungen bis zum Vortag.
        for z in zahlungen:
            if z.datum < stufe.datum and not z.im_titel_beruecksichtigt:
                hinweise.append(
                    f"Zahlung vom {z.datum:%d.%m.%Y} wird nicht angerechnet, weil die Stufe noch als Vorschlag aus "
                    "der vorigen Stufe markiert ist. Beträge mit dem Bescheid abgleichen und „Alle Posten "
                    "entsprechen jetzt dem Bescheid“ anhaken."
                )
        zahlungen = [z for z in zahlungen if z.datum >= stufe.datum]
    vollstaendig = all(p.zins_art != "keine" and p.zinsen_ab is not None for p in hauptforderungen)
    neu_berechnen = not stufe.aus_vorstufe and zinsende is not None and bool(hauptforderungen) and vollstaendig
    if neu_berechnen:
        hinweise.extend(_titelzinsen_pruefen(stufe, zinsen, eroeffnung_am))
    elif not vollstaendig:
        hinweise.append("Mindestens eine Hauptforderung hat keine Zinsregel. Die erfassten Titelzinsen "
                        "bleiben die Grundlage. Eine Gegenprobe ist damit nicht möglich.")
    elif not stufe.aus_vorstufe and any(p.art == "zinsen" for p in stufe.posten):
        grund = ("Das Ende der Zinsberechnung im Bescheid fehlt." if zinsende is None
                 else "Es sind keine Hauptforderungen für die Zinsberechnung erfasst.")
        hinweise.append(f"{grund} Die erfassten Titelzinsen bleiben die Grundlage.")

    berichtigt, spaeter = _berichtigen(stufe, zinsen, eroeffnung_am, zahlungen, neu_berechnen, seit_zinsbeginn)
    titel_start, berichtigt_start = titel.stand.copy(), berichtigt.stand.copy()
    variante_titel = titel.fortschreiben([z for z in zahlungen if z.datum >= stufe.datum], stichtag, titel_start)
    variante_berichtigt = berichtigt.fortschreiben(spaeter, stichtag, berichtigt_start)

    def vergleichen(schluessel: str, p: Posten | None, bezeichnung: str) -> Postenvergleich:
        a, b = titel_start.get(schluessel, NULL), berichtigt_start.get(schluessel, NULL)
        c, d = titel.stand.get(schluessel, NULL), berichtigt.stand.get(schluessel, NULL)
        verzicht = p.betrag - p.berechtigt_betrag if p and p.berechtigt_betrag is not None else NULL
        return Postenvergleich(schluessel, p.id if p else None, p.art if p else "zinsen", bezeichnung,
                               a, b, a - b, c, d, c - d, verzicht, p.berechtigt_begruendung if p else None)

    posten = [vergleichen(_schluessel(p.id), p, p.bezeichnung) for p in stufe.posten]
    if NEU_BERECHNETE_ZINSEN in berichtigt.stand:
        posten.append(vergleichen(NEU_BERECHNETE_ZINSEN, None, "Neu berechnete Zinsen bis zum Bescheidstand"))
    posten.append(vergleichen(LAUFENDE_ZINSEN, None, "Laufende Zinsen"))
    return Aufstellung(stichtag, stufe.id, stufe.art, stufe.datum, eroeffnung_am, zinsende, methode,
                       dict(sorted(zinsen.verwendete_saetze.items())), posten, variante_titel,
                       variante_berichtigt, sum((p.teilverzicht for p in posten), NULL), hinweise)
