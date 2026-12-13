"""Forderungsaufstellung aus erfassten Stufen, Posten und Zahlungen, ohne Datenbankzugriffe."""
from __future__ import annotations

import calendar
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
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
VOLLSTRECKUNGSKOSTEN = "Kosten der Zwangsvollstreckung (§ 788 ZPO)"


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
    vollstreckung: bool = False
    vorab_getilgt: Decimal = NULL
    # Später zurückerhaltener Teil der Kosten. Er mindert die Kosten von Anfang an (z. B. Überschuss eines Vorschusses).
    erstattet: Decimal = NULL
    erstattet_am: date | None = None


@dataclass(frozen=True)
class Stufe:
    id: int
    art: Stufenart
    datum: date
    zinsen_berechnet_bis: date | None = None
    posten: Sequence[Posten] = ()
    aus_vorstufe: bool = False
    nachtraegliche_kosten: Sequence[Posten] = ()


@dataclass(frozen=True)
class Zahlung:
    id: int
    datum: date
    betrag: Decimal
    anrechnung: Anrechnungsart = "gesetzlich"
    posten_id: int | None = None
    im_titel_beruecksichtigt: bool = True


@dataclass(frozen=True)
class Rueckzahlung:
    id: int
    datum: date
    betrag: Decimal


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
    bezeichnung: str | None = None
    rueckzahlung_id: int | None = None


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
    vollstreckungskosten_id: int | None = None
    erstattet: Decimal = NULL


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
        if not betrag or posten.vollstreckung or posten.art == "zinsen" or posten.zins_art == "keine" or posten.zinsen_ab is None:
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


def _schluessel(posten_id: int, vollstreckung: bool = False) -> str:
    return f"{'vollstreckungskosten' if vollstreckung else 'posten'}_{posten_id}"


def _kosten_bis(stufe: Stufe) -> deque[tuple[date, Posten]]:
    return deque(sorted(
        ((p.entstanden_am or stufe.datum, p) for p in stufe.nachtraegliche_kosten),
        key=lambda eintrag: (eintrag[0], eintrag[1].id),
    ))


def _wirksamer_betrag(posten: Posten) -> Decimal:
    """Kosten nach Erstattungen: ein Vorschuss ist nur in Höhe der tatsächlichen Kosten geschuldet."""
    return max(posten.betrag - posten.erstattet, NULL)


def _berechtigter_betrag(posten: Posten) -> Decimal:
    betrag = posten.betrag if posten.berechtigt_betrag is None else posten.berechtigt_betrag
    return min(betrag, _wirksamer_betrag(posten))


def _offene_vollstreckungskosten(posten: Posten, *, berichtigt: bool) -> Decimal:
    # Vollstreckungskosten stehen in keinem Titel; auch „laut Titel“ zählen nur die tatsächlichen Kosten.
    betrag = _berechtigter_betrag(posten) if berichtigt else _wirksamer_betrag(posten)
    return max(betrag - posten.vorab_getilgt, NULL)


def _erstattungshinweise(stufe: Stufe) -> list[str]:
    hinweise = []
    for p in [*stufe.posten, *stufe.nachtraegliche_kosten]:
        if not p.erstattet:
            continue
        tag = f" am {p.erstattet_am:%d.%m.%Y}" if p.erstattet_am else ""
        wo = "angesetzt" if p.vollstreckung else "in der berichtigten Fassung angesetzt"
        hinweise.append(f"{p.bezeichnung}: {fmt_euro(p.erstattet)} erstattet{tag}, "
                        f"{wo} sind {fmt_euro(_wirksamer_betrag(p))} ab Entstehung.")
        if p.vollstreckung and p.vorab_getilgt > _berechtigter_betrag(p):
            hinweise.append(f"{p.bezeichnung}: Vor der Stufe wurde mehr getilgt als nach der Erstattung geschuldet ist. "
                            "Der Überschuss wird zu Beginn der Stufe nach § 367 BGB auf die übrigen Posten angerechnet. "
                            "Zinsen seit der damaligen Zahlung sind dabei nicht neu berechnet; dafür die Folgestufe "
                            "neu aus der Vorstufe ableiten.")
    return hinweise


def _vorab_ueberschuss(stufe: Stufe, *, berichtigt: bool) -> Decimal:
    """Vor der Stufe auf Vollstreckungskosten getilgt, aber nach Erstattung oder Berichtigung nicht mehr geschuldet."""
    return sum((max(p.vorab_getilgt - (_berechtigter_betrag(p) if berichtigt else _wirksamer_betrag(p)), NULL)
                for p in stufe.nachtraegliche_kosten), NULL)


@dataclass
class _Konten:
    posten: Sequence[Posten]
    stand: dict[str, Decimal]
    zinsen: _Zinsen
    von: date
    ereignisse: list[Ereignis] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)
    ueberzahlung: Decimal = NULL
    kosten_ausstehend: deque[tuple[date, Posten]] = field(default_factory=deque)
    berichtigt: bool = False

    def kosten_eroeffnen(self, bis: date, eroeffnung_am: date) -> None:
        while self.kosten_ausstehend and self.kosten_ausstehend[0][0] <= bis:
            datum, posten = self.kosten_ausstehend.popleft()
            self.stand[_schluessel(posten.id, vollstreckung=True)] = _offene_vollstreckungskosten(
                posten, berichtigt=self.berichtigt,
            )
            if datum > eroeffnung_am:
                self.ereignis(datum, {}, {}, bezeichnung=f"Kosten entstanden: {posten.bezeichnung}")

    def verzinsen(self, bis: date, ziel: str, *, nur_hauptforderungen: bool = False) -> dict[str, Decimal]:
        neu = {}
        for p in self.posten:
            if nur_hauptforderungen and p.art != "hauptforderung":
                continue
            schluessel = _schluessel(p.id, p.vollstreckung)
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
            prioritaet[p.art], p.rang is None, p.rang or 0, p.zinsen_ab or date.max,
            p.vollstreckung, p.entstanden_am if p.vollstreckung and p.entstanden_am else date.min, p.id,
        ))
        davor = [_schluessel(p.id, p.vollstreckung) for p in sortiert if p.art != "hauptforderung"
                 and _schluessel(p.id, p.vollstreckung) not in ohne]
        zinsen = [k for k in (NEU_BERECHNETE_ZINSEN, LAUFENDE_ZINSEN) if k in self.stand]
        danach = [_schluessel(p.id, p.vollstreckung) for p in sortiert if p.art == "hauptforderung"]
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
                 zahlung: Zahlung | None = None, ueberzahlung: Decimal = NULL, *,
                 bezeichnung: str | None = None) -> None:
        self.ereignisse.append(Ereignis(
            datum, zahlung.id if zahlung else None, zahlung.betrag if zahlung else NULL, zinsen, anrechnung,
            self.stand.copy(), sum(self.stand.values(), NULL), ueberzahlung, bezeichnung,
        ))

    def fortschreiben(self, zahlungen: Sequence[Zahlung], stichtag: date, eroeffnung_am: date,
                      eroeffnung: dict[str, Decimal], *, vortrag: Decimal = NULL, vortrag_am: date | None = None) -> Variante:
        if vortrag > 0 and vortrag_am is not None:
            # Überschuss früherer Tilgungen geht vor allen Zahlungen der Stufe auf die übrigen Posten.
            self.kosten_eroeffnen(vortrag_am, eroeffnung_am)
            neu = self.verzinsen(vortrag_am, LAUFENDE_ZINSEN)
            self.anwenden(Zahlung(0, vortrag_am, vortrag), neu)
            self.ereignisse[-1] = replace(
                self.ereignisse[-1], zahlung_id=None,
                bezeichnung=f"Überschuss vorab getilgter Vollstreckungskosten angerechnet: {fmt_euro(vortrag)}",
            )
        for zahlung in zahlungen:
            self.kosten_eroeffnen(zahlung.datum, eroeffnung_am)
            neu = self.verzinsen(zahlung.datum, LAUFENDE_ZINSEN)
            self.anwenden(zahlung, neu)
        self.kosten_eroeffnen(stichtag, eroeffnung_am)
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
                 neu_berechnen: bool, seit_zinsbeginn: bool, stichtag: date) -> tuple[_Konten, list[Zahlung]]:
    stand = {_schluessel(p.id): _berechtigter_betrag(p) for p in stufe.posten}
    stand.update((_schluessel(p.id, vollstreckung=True), NULL) for p in stufe.nachtraegliche_kosten)
    stand[LAUFENDE_ZINSEN] = NULL
    konten = _Konten(
        [*stufe.posten, *stufe.nachtraegliche_kosten], stand, zinsen,
        date.min if neu_berechnen or seit_zinsbeginn else eroeffnung_am,
        kosten_ausstehend=_kosten_bis(stufe), berichtigt=True,
    )
    zinsziel = NEU_BERECHNETE_ZINSEN
    if neu_berechnen:
        zinskonten = [_schluessel(p.id, p.vollstreckung) for p in stufe.posten if p.art == "zinsen"]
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
            bis = zahlung.datum
            konten.kosten_eroeffnen(bis, eroeffnung_am)
            if neu_berechnen:
                neu = konten.verzinsen(bis, zinsziel, nur_hauptforderungen=True)
            else:
                neu = konten.verzinsen(bis, LAUFENDE_ZINSEN) if seit_zinsbeginn else {}
            # Eine Zahlung tilgt nur Kosten, die an ihrem Tag schon entstanden waren.
            spaetere = frozenset(
                _schluessel(p.id, p.vollstreckung) for p in stufe.posten
                if p.art in ("kosten", "sonstiges") and (p.entstanden_am or stufe.datum) > zahlung.datum
            )
            konten.anwenden(zahlung, neu, zinsziel if neu_berechnen else None, ohne=spaetere)
            if spaetere and zahlung.anrechnung == "gesetzlich":
                namen = ", ".join(p.bezeichnung for p in stufe.posten if _schluessel(p.id, p.vollstreckung) in spaetere)
                konten.hinweise.append(
                    f"Zahlung vom {zahlung.datum:%d.%m.%Y} tilgt keine Kosten, die erst danach entstanden sind ({namen})."
                )
    if neu_berechnen:
        neu = konten.verzinsen(eroeffnung_am, zinsziel, nur_hauptforderungen=True)
        if neu:
            konten.ereignis(eroeffnung_am - TAG, neu, {})
    konten.kosten_eroeffnen(min(eroeffnung_am, stichtag), eroeffnung_am)
    return konten, spaeter


def _rueckzahlungen_anrechnen(variante: Variante, rueckzahlungen: Sequence[Rueckzahlung],
                             eroeffnung: dict[str, Decimal]) -> Variante:
    if not rueckzahlungen:
        return variante
    ueberzahlung = NULL
    stand = eroeffnung
    ereignisse = []
    # Am selben Tag kommt die Auszahlung nach den Zahlungseingängen und vor dem Schlussstand.
    for e in sorted([*variante.ereignisse[:-1], *rueckzahlungen], key=lambda e: e.datum):
        if isinstance(e, Ereignis):
            ueberzahlung += e.ueberzahlung
            stand = e.stand
            ereignisse.append(e)
        else:
            ueberzahlung = max(ueberzahlung - e.betrag, NULL)
            ereignisse.append(Ereignis(e.datum, None, -e.betrag, {}, {}, stand, sum(stand.values(), NULL), NULL,
                                      "Rückzahlung an Mieter", rueckzahlung_id=e.id))
    ereignisse.append(variante.ereignisse[-1])
    return replace(variante, ueberzahlung=ueberzahlung, ereignisse=ereignisse)


def forderungsaufstellung(stufe: Stufe, zahlungen: Sequence[Zahlung], stichtag: date,
                          methode: Zinsmethode, saetze: Mapping[date, Satz], *,
                          rueckzahlungen: Sequence[Rueckzahlung] = ()) -> Aufstellung:
    stufe = replace(stufe, nachtraegliche_kosten=tuple(
        replace(p, vollstreckung=True) for p in stufe.nachtraegliche_kosten
    ))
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
    titel_stand = {_schluessel(p.id): p.betrag for p in stufe.posten}
    titel_stand.update((_schluessel(p.id, vollstreckung=True), NULL) for p in stufe.nachtraegliche_kosten)
    titel_stand[LAUFENDE_ZINSEN] = NULL
    titel = _Konten(
        [*stufe.posten, *stufe.nachtraegliche_kosten], titel_stand, zinsen,
        date.min if seit_zinsbeginn else eroeffnung_am, kosten_ausstehend=_kosten_bis(stufe),
    )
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

    hinweise.extend(_erstattungshinweise(stufe))
    berichtigt, spaeter = _berichtigen(
        stufe, zinsen, eroeffnung_am, zahlungen, neu_berechnen, seit_zinsbeginn, stichtag,
    )
    titel_start, berichtigt_start = titel.stand.copy(), berichtigt.stand.copy()
    # Zahlungen zwischen Bescheiddatum und Zinsberechnungsende dürfen nur schon entstandene Kosten tilgen.
    titel_start.update(
        (_schluessel(p.id, vollstreckung=True), _offene_vollstreckungskosten(p, berichtigt=False))
        for tag, p in titel.kosten_ausstehend if tag <= min(eroeffnung_am, stichtag)
    )
    variante_titel = titel.fortschreiben(
        [z for z in zahlungen if z.datum >= stufe.datum], stichtag, eroeffnung_am, titel_start,
        vortrag=_vorab_ueberschuss(stufe, berichtigt=False), vortrag_am=stufe.datum,
    )
    variante_berichtigt = berichtigt.fortschreiben(
        spaeter, stichtag, eroeffnung_am, berichtigt_start,
        vortrag=_vorab_ueberschuss(stufe, berichtigt=True), vortrag_am=stufe.datum,
    )
    auszahlungen = sorted((r for r in rueckzahlungen if r.datum <= stichtag), key=lambda r: (r.datum, r.id))
    variante_titel = _rueckzahlungen_anrechnen(variante_titel, auszahlungen, titel_start)
    variante_berichtigt = _rueckzahlungen_anrechnen(variante_berichtigt, auszahlungen, berichtigt_start)

    def vergleichen(schluessel: str, p: Posten | None, bezeichnung: str) -> Postenvergleich:
        a, b = titel_start.get(schluessel, NULL), berichtigt_start.get(schluessel, NULL)
        c, d = titel.stand.get(schluessel, NULL), berichtigt.stand.get(schluessel, NULL)
        vollstreckung = p is not None and p.vollstreckung
        entstanden = not vollstreckung or (p.entstanden_am or stufe.datum) <= stichtag
        grundlage = (_wirksamer_betrag(p) if vollstreckung else p.betrag) if p else NULL
        verzicht = grundlage - _berechtigter_betrag(p) if p and entstanden else NULL
        return Postenvergleich(
            schluessel, p.id if p and not vollstreckung else None, p.art if p else "zinsen", bezeichnung,
            a, b, a - b, c, d, c - d, verzicht, p.berechtigt_begruendung if p else None,
            vollstreckungskosten_id=p.id if vollstreckung else None,
            erstattet=p.erstattet if p and entstanden else NULL,
        )

    posten = [vergleichen(_schluessel(p.id, p.vollstreckung), p, p.bezeichnung) for p in stufe.posten]
    if NEU_BERECHNETE_ZINSEN in berichtigt.stand:
        posten.append(vergleichen(NEU_BERECHNETE_ZINSEN, None, "Neu berechnete Zinsen bis zum Bescheidstand"))
    posten.append(vergleichen(LAUFENDE_ZINSEN, None, "Laufende Zinsen"))
    posten.extend(vergleichen(_schluessel(p.id, vollstreckung=True), p, p.bezeichnung)
                  for p in stufe.nachtraegliche_kosten)
    return Aufstellung(stichtag, stufe.id, stufe.art, stufe.datum, eroeffnung_am, zinsende, methode,
                       dict(sorted(zinsen.verwendete_saetze.items())), posten, variante_titel,
                       variante_berichtigt, sum((p.teilverzicht for p in posten), NULL), hinweise)
