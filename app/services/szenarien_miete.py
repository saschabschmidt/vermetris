"""Mieten in den Szenarien: Verträge fortschreiben, Folgeverträge, Leerstand und Neuvermietung.

Vereinbarte Konditionen gelten wie erfasst. Danach steigen Indexmieten alle zwölf Monate mit der
Inflation, übrige Mieten alle drei Jahre um den angenommenen Satz, begrenzt durch die Kappungsgrenze.
Vor dem Prognosebeginn aufgelaufene, noch nicht verlangte Erhöhungen sind nicht enthalten.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.geld import auf_cent
from app.models import Einheit, Mietvertrag
from app.services import darlehensplan as dp

NULL = Decimal("0.00")
EINS = Decimal(1)


def monat_plus(m: date, n: int) -> date:
    return dp.plus_monate(m, n, 1)


def monatsdifferenz(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def monatsende(m: date) -> date:
    return monat_plus(m, 1) - timedelta(days=1)


def euro(betrag: Decimal) -> str:
    return f"{betrag:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


@dataclass
class Zeitleiste:
    """Monate vom Beginn der Fortschreibung bis zum Ende der Prognose."""
    start: date
    anzahl: int

    @property
    def monate(self) -> list[date]:
        return [monat_plus(self.start, i) for i in range(self.anzahl)]

    def index(self, tag: date) -> int:
        return monatsdifferenz(self.start, tag)


@dataclass
class Steigerung:
    """Annahmen eines Szenarios für Mieten."""
    inflation: dict[int, Decimal]  # Prozent je Kalenderjahr
    mietsteigerung: Decimal
    kappung: Decimal  # Prozent in drei Jahren
    indexbremse: bool
    leerstand: int

    def index_faktor(self, von: date, bis: date) -> Decimal:
        faktor = EINS
        m = von
        while m < bis:
            faktor *= (1 + self.inflation[m.year] / 100) ** (EINS / 12)
            m = monat_plus(m, 1)
        monate = monatsdifferenz(von, bis)
        schwelle = 1 + Decimal("0.03") * monate / 12
        if self.indexbremse and faktor > schwelle:
            faktor = schwelle + (faktor - schwelle) / 2
        return faktor

    def miet_faktor(self, von: date, bis: date) -> Decimal:
        monate = monatsdifferenz(von, bis)
        return min((1 + self.mietsteigerung / 100) ** (Decimal(monate) / 12), 1 + self.kappung / 100)


@dataclass
class Vertrag:
    """Von den Annahmen unabhängige Daten eines Vertrags auf der Zeitleiste."""
    vertrag: Mietvertrag
    ende: date | None  # Vertragsende oder Kündigungstermin
    kalt: list[Decimal]
    stellplatz: list[Decimal]
    belegt: list[Decimal]  # Anteil des Monats
    letzte_aenderung: date
    aenderungen: list[tuple[date, Decimal, Decimal]]  # künftig vereinbarte Mieten

    @property
    def index(self) -> bool:
        return self.vertrag.mietart == "index"


def vertragsende(v: Mietvertrag) -> date | None:
    enden = [d for d in (v.enddatum, v.kuendigung_zum) if d is not None]
    return min(enden) if enden else None


def einlesen(v: Mietvertrag, zeit: Zeitleiste) -> Vertrag | None:
    """None, wenn keine Kaltmiete erfasst ist. Lücken schließt die jeweils vorherige Kondition."""
    konditionen = [(k.gueltig_ab, auf_cent(k.kaltmiete or 0), auf_cent(k.stellplatzmiete or 0))
                   for k in sorted(v.konditionen, key=lambda k: k.gueltig_ab)
                   if k.kaltmiete is not None or k.stellplatzmiete is not None]
    if not konditionen:
        return None
    ende = vertragsende(v)
    kalt, stellplatz, belegt = [], [], []
    for m in zeit.monate:
        letzter = monatsende(m)
        von, bis = max(m, v.startdatum), min(letzter, ende) if ende else letzter
        k_monat, s_monat, tage = NULL, NULL, 0
        for i, (ab, k, s) in enumerate(konditionen):
            a = von if i == 0 else max(von, ab)
            b = min(bis, konditionen[i + 1][0] - timedelta(days=1)) if i + 1 < len(konditionen) else bis
            if a > b:
                continue
            anzahl = (b - a).days + 1
            tage += anzahl
            k_monat += k * anzahl / letzter.day
            s_monat += s * anzahl / letzter.day
        kalt.append(k_monat)
        stellplatz.append(s_monat)
        belegt.append(Decimal(tage) / letzter.day)
    aenderungen, letzte = [], konditionen[0][0]
    for (_, k0, s0), (ab, k1, s1) in zip(konditionen, konditionen[1:]):
        if (k0, s0) != (k1, s1):
            letzte = ab
            if ab >= zeit.start and (ende is None or ab <= ende):
                aenderungen.append((ab, k0 + s0, k1 + s1))
    return Vertrag(v, ende, kalt, stellplatz, belegt, letzte, aenderungen)


def _faktoren(zeit: Zeitleiste, letzte: date, schritt: int, faktor) -> list[Decimal]:
    """Faktor je Monat: Erhöhung alle `schritt` Monate nach der letzten Änderung."""
    von = letzte.replace(day=1)
    if monat_plus(von, schritt) < zeit.start:
        # Früher möglich gewesene Erhöhungen zählen nicht mit; der Rhythmus bleibt.
        naechste = monat_plus(von, schritt * (monatsdifferenz(von, zeit.start) // schritt + 1))
        von = zeit.start
    else:
        naechste = monat_plus(von, schritt)
    ergebnis, aktuell = [], EINS
    for m in zeit.monate:
        if m == naechste:
            aktuell *= faktor(von, m)
            von, naechste = m, monat_plus(m, schritt)
        ergebnis.append(aktuell)
    return ergebnis


@dataclass
class Strang:
    """Alle Verträge einer Haupteinheit und die angenommene Zeit danach."""
    einheit: Einheit
    name: str
    vertraege: list[Vertrag]
    # Miete für eine angenommene Neuvermietung heute (Kaltmiete, Stellplatz); None = keine Annahme möglich
    neu_miete: tuple[Decimal, Decimal] | None
    neu_quelle: str
    neu_einheiten: list[int]
    neu_inklusiv: bool = False
    besitz: list[bool] = field(default_factory=list)
    neu_vermieten: bool = True


@dataclass
class Mietverlauf:
    miete: list[Decimal]
    # je Einheit und Monat: Anteil, in dem der Mieter die umlagefähigen Kosten trägt
    umlage: dict[int, list[Decimal]]
    ereignisse: list[tuple[date, str, str]] = field(default_factory=list)


def fortschreiben(strang: Strang, zeit: Zeitleiste, s: Steigerung) -> Mietverlauf:
    n = zeit.anzahl
    miete = [NULL] * n
    umlage: dict[int, list[Decimal]] = defaultdict(lambda: [Decimal(0)] * n)
    verlauf = Mietverlauf(miete, umlage)

    def eintragen(i: int, betrag: Decimal, anteil: Decimal, einheiten: list[int], inklusiv: bool) -> None:
        if not strang.besitz[i]:
            return
        miete[i] += betrag
        if not inklusiv:
            for e in einheiten:
                umlage[e][i] = min(EINS, umlage[e][i] + anteil)

    monatsmieten: dict[int, list[Decimal]] = {}
    faktoren: dict[int, tuple[list[Decimal], list[Decimal]]] = {}
    for v in strang.vertraege:
        if v.index:
            f_kalt, f_stell = _faktoren(zeit, v.letzte_aenderung, 12, s.index_faktor), [EINS] * n
        else:
            f_kalt = f_stell = _faktoren(zeit, v.letzte_aenderung, 36, s.miet_faktor)
        faktoren[v.vertrag.id] = f_kalt, f_stell
        werte = [auf_cent(v.kalt[i] * f_kalt[i] + v.stellplatz[i] * f_stell[i]) for i in range(n)]
        monatsmieten[v.vertrag.id] = werte
        for i in range(n):
            if v.belegt[i]:
                eintragen(i, werte[i], v.belegt[i], v.vertrag.einheit_ids, v.vertrag.nebenkosten_art == "inklusiv")
        for ab, alt, neu in v.aenderungen:
            verlauf.ereignisse.append((ab.replace(day=1), "miete", f"Vereinbarte Miete {euro(alt)} → {euro(neu)}"))

    # Übergänge zu schon unterschriebenen Verträgen
    for alt_v, neu_v in zip(strang.vertraege, strang.vertraege[1:]):
        beginn = neu_v.vertrag.startdatum
        if beginn < zeit.start or alt_v.ende is None or zeit.index(beginn) >= n:
            continue
        k = next((k for k in sorted(neu_v.vertrag.konditionen, key=lambda k: k.gueltig_ab)), None)
        betrag = auf_cent((k.kaltmiete or 0) + (k.stellplatzmiete or 0)) if k else NULL
        verlauf.ereignisse.append((beginn.replace(day=1), "vermietung",
                                   f"Vertrag endet am {alt_v.ende:%d.%m.%Y}, neuer Vertrag ab {beginn:%d.%m.%Y} für {euro(betrag)}"))

    if any(v.ende is None for v in strang.vertraege):
        return verlauf
    enden = [v.ende for v in strang.vertraege if v.ende is not None]
    frei_ab = max(enden) + timedelta(days=1) if enden else zeit.start
    war_leer = frei_ab <= zeit.start and not strang.vertraege
    frei_ab = max(frei_ab, zeit.start)
    erster = next((i for i in range(zeit.index(frei_ab), n) if strang.besitz[i]), None)
    if erster is None:
        return verlauf
    frei_ab = max(frei_ab, monat_plus(zeit.start, erster))
    if war_leer and not strang.neu_vermieten:
        return verlauf
    if strang.neu_miete is None:
        if not war_leer:
            verlauf.ereignisse.append((frei_ab.replace(day=1), "vermietung", "Vertrag endet, danach keine Miete angenommen"))
        return verlauf
    neu_ab = monat_plus(frei_ab, s.leerstand + (1 if frei_ab.day > 1 else 0))
    jahre = Decimal(monatsdifferenz(zeit.start, neu_ab)) / 12
    entwicklung = (1 + s.mietsteigerung / 100) ** jahre if strang.neu_quelle == "markt" else EINS
    kalt, stellplatz = strang.neu_miete
    if strang.neu_quelle == "letzte" and strang.vertraege:
        # Letzte Miete einschließlich der bis dahin angenommenen Erhöhungen
        letzter = max(strang.vertraege, key=lambda v: v.ende or date.min)
        i = min(max(zeit.index(letzter.ende or zeit.start), 0), n - 1)
        f_kalt, f_stell = faktoren[letzter.vertrag.id]
        kalt, stellplatz = kalt * f_kalt[i], stellplatz * f_stell[i]
    betrag = auf_cent(kalt * entwicklung + stellplatz)
    quelle = "zur hinterlegten Marktmiete" if strang.neu_quelle == "markt" else "zur letzten Miete"
    dauer = f"{s.leerstand} {'Monat' if s.leerstand == 1 else 'Monate'} Leerstand, danach" if s.leerstand else "danach"
    verlauf.ereignisse.append((frei_ab.replace(day=1), "vermietung",
                               f"{'Steht leer' if war_leer else 'Vertrag endet'}, {dauer} Neuvermietung {quelle} für {euro(betrag)}"))
    f_neu = _faktoren(Zeitleiste(neu_ab, max(n - zeit.index(neu_ab), 0)), neu_ab, 36, s.miet_faktor)
    for j, f in enumerate(f_neu):
        eintragen(zeit.index(neu_ab) + j, auf_cent(betrag * f), EINS, strang.neu_einheiten, strang.neu_inklusiv)
    return verlauf
