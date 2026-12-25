"""Frühwarnung bei Zahlungsverzug im Mietkonto, ohne Datenbankänderungen.

- Kündigungsschwelle: Vermetris prüft an jedem Fälligkeitstermin, ob der Mietrückstand eine Höhe erreicht, die
  eine fristlose Kündigung nach § 543 Abs. 2 Satz 1 Nr. 3 BGB tragen kann, und ob er danach vollständig
  ausgeglichen wurde (§ 543 Abs. 2 Satz 2 BGB). Nicht zugeordnete Zahlungen zählen dabei ab dem Zahlungstag mit. Es bleibt ein Hinweis; über eine Kündigung entscheidet der Vermieter.
- Verzugszinsen: Zinsen nach § 288 BGB auf Forderungen des Mietkontos, die in keinem Mahnvorgang erfasst sind,
  getrennt nach offenen und verspätet ausgeglichenen Forderungen.
  Vermetris rechnet nur nach und bucht nichts.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from app.geld import auf_cent
from app.models import Forderung, Mietvertrag
from app.services import mietkonto
from app.services.basiszins import BasiszinsFehler, Satz
from app.services.feiertage import naechster_werktag
from app.services.mahnwesen import Posten, _Zinsen

NULL = mietkonto.NULL
TAG = timedelta(days=1)
# Miete im Sinne von § 543 Abs. 2 Satz 1 Nr. 3 BGB: laufende Miete samt Vorauszahlungen, ohne Nachforderungen
# aus Betriebskostenabrechnungen.
MIETE = ("kaltmiete", "nk_vorauszahlung", "stellplatzmiete")
KEINE_VERZUGSZINSEN = (mietkonto.ANFANGSSALDO, *mietkonto.TITELFORDERUNGEN)
AUFSCHLAG_WOHNRAUM = Decimal(5)
AUFSCHLAG_GEWERBE = Decimal(9)
# So lange nach einem vollständigen Ausgleich erscheint er noch als Hinweis im Mietkonto.
AUSGLEICH_ANZEIGEN = 90
OHNE_GEWAEHR = "Hinweis ohne Gewähr; Vermetris ersetzt keine rechtliche Beratung."


@dataclass(frozen=True)
class Kuendigungsschwelle:
    stand: str  # keiner | vorwarnung | erreicht | unterschritten | ausgeglichen
    stichtag: date
    rueckstand: Decimal
    monatsmiete: Decimal
    erreicht_am: date | None = None
    tatbestand: str | None = None  # zwei_termine | mehrere_termine
    rueckstand_bei_erreichen: Decimal | None = None
    ausgeglichen_am: date | None = None
    # Nicht zugeordnete Zahlungen, die auf offene Mieten angerechnet sind.
    guthaben_angerechnet: Decimal = NULL
    hinweise: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Verzugszinszeile:
    forderung_id: int
    bezeichnung: str
    faellig_am: date
    betrag: Decimal
    offen: Decimal
    zinsen: Decimal
    zinstage: int


@dataclass(frozen=True)
class Verzugszinsen:
    stichtag: date
    aufschlag: Decimal
    zinsmethode: str
    zeilen: list[Verzugszinszeile]
    summe: Decimal
    # Verspätet, aber bis zum Stichtag vollständig ausgeglichen.
    frueher: list[Verzugszinszeile]
    # Nicht zugeordnete Zahlungen, die für die Zinsen auf offene Forderungen angerechnet sind.
    guthaben_angerechnet: Decimal
    # Gesetzt, wenn sich die Zinsen offener Forderungen nicht berechnen lassen.
    fehler: str | None = None
    hinweise: list[str] = field(default_factory=list)
    hinweise_frueher: list[str] = field(default_factory=list)


def _minderungen(f: Forderung, stichtag: date) -> list[tuple[date, Decimal]]:
    """Was die Forderung bis zum Stichtag mindert, mit dem Tag der Wirkung."""
    werte = [(zu.zahlung.datum, auf_cent(zu.betrag)) for zu in f.zuordnungen]
    werte += [(e.wirksam_am, e.betrag) for e in f.erlasse if e.wirksam_am <= stichtag]
    werte += [(a.wirksam_am, mietkonto.abgeloest_wirksam(a, stichtag)) for a in f.betriebskosten_abloesungen
              if a.wirksam_am <= stichtag and (a.aufgehoben_am is None or a.aufgehoben_am > stichtag)]
    return sorted(w for w in werte if w[1])


def _offen_am(f: Forderung, tag: date, minderungen: Mapping[int, list[tuple[date, Decimal]]]) -> Decimal:
    return max(auf_cent(f.betrag) - sum((b for d, b in minderungen[f.id] if d <= tag), NULL), NULL)


def _volle_monatsmiete(f: Forderung) -> Decimal:
    if f.tage and f.tage_im_monat and f.tage != f.tage_im_monat:
        return auf_cent(f.betrag * f.tage_im_monat / f.tage)
    return auf_cent(f.betrag)


def _guthaben_anrechnen(vertrag: Mietvertrag, forderungen: list[Forderung], stichtag: date,
                        minderungen: Mapping[int, list[tuple[date, Decimal]]]) -> Decimal:
    """Rechnet nicht zugeordnete Zahlungen auf die ältesten der übergebenen offenen Forderungen an, mit dem Tag der
    Zahlung. Die Forderungen müssen nach Fälligkeit sortiert sein. Das ergänzt nur `minderungen`; gebucht oder zugeordnet wird nichts. Rückgabe: angerechneter Betrag."""
    offen = {f.id: _offen_am(f, stichtag, minderungen) for f in forderungen}
    angerechnet = NULL
    if not any(offen.values()):
        return angerechnet
    for zahlung in sorted(vertrag.zahlungen, key=lambda z: (z.datum, z.id)):
        if zahlung.datum > stichtag or not mietkonto.tilgt_forderungen(zahlung):
            continue
        rest = mietkonto.verfuegbarer_rest(zahlung)
        for f in forderungen:
            if rest <= 0:
                break
            teil = min(rest, offen[f.id])
            if teil > 0:
                minderungen[f.id].append((zahlung.datum, teil))
                minderungen[f.id].sort()
                offen[f.id] -= teil
                rest -= teil
                angerechnet += teil
    return angerechnet


def kuendigungsschwelle(vertrag: Mietvertrag, stichtag: date) -> Kuendigungsschwelle:
    forderungen = sorted((f for f in vertrag.forderungen if f.typ in MIETE and f.faellig_am <= stichtag),
                         key=lambda f: (f.faellig_am, f.id))
    hinweise: list[str] = []
    anfangssaldo = [f for f in vertrag.forderungen if f.typ == mietkonto.ANFANGSSALDO and mietkonto.offen(f, stichtag) > 0]
    if anfangssaldo:
        hinweise.append("Ein offener Anfangssaldo zählt hier nicht mit, weil sich nicht erkennen lässt, welche "
                        "Mietmonate er enthält.")
    if not forderungen:
        return Kuendigungsschwelle("keiner", stichtag, NULL, NULL, hinweise=hinweise)
    minderungen = {f.id: _minderungen(f, stichtag) for f in forderungen}
    angerechnet = _guthaben_anrechnen(vertrag, forderungen, stichtag, minderungen)
    termine = sorted({f.faellig_am for f in forderungen})
    je_termin: dict[date, list[Forderung]] = {t: [] for t in termine}
    for f in forderungen:
        je_termin[f.faellig_am].append(f)
    monatsmiete = {t: sum((_volle_monatsmiete(f) for f in fs), NULL) for t, fs in je_termin.items()}

    def rueckstand(tag: date) -> Decimal:
        return sum((_offen_am(f, tag, minderungen) for f in forderungen if f.faellig_am <= tag), NULL)

    # Stichtage: jeder Termin und jeder Tag, an dem sich der Rückstand mindert.
    tage = sorted({*termine, *(d for werte in minderungen.values() for d, _ in werte if d <= stichtag)})
    erreicht_am = tatbestand = ausgeglichen_am = None
    bei_erreichen = None
    vorheriger = None
    for tag in tage:
        if erreicht_am is not None and ausgeglichen_am is None:
            if rueckstand(tag) == 0:
                ausgeglichen_am = tag
        elif tag in je_termin:
            m = monatsmiete[tag]
            gesamt = rueckstand(tag)
            zwei = NULL
            if vorheriger is not None:
                offen_vorher = sum((_offen_am(f, tag, minderungen) for f in je_termin[vorheriger]), NULL)
                offen_jetzt = sum((_offen_am(f, tag, minderungen) for f in je_termin[tag]), NULL)
                if offen_vorher > 0 and offen_jetzt > 0:
                    zwei = offen_vorher + offen_jetzt
            treffer = None
            if m > 0 and zwei > m:
                treffer = "zwei_termine"
            elif m > 0 and gesamt >= 2 * m:
                treffer = "mehrere_termine"
            if treffer:
                erreicht_am, tatbestand, bei_erreichen, ausgeglichen_am = tag, treffer, gesamt, None
        if tag in je_termin:
            vorheriger = tag

    aktuell = rueckstand(stichtag)
    m_aktuell = monatsmiete[termine[-1]]
    # Gewarnt wird nur, solange der Rückstand die Schwelle heute noch erreicht: zwei Monatsmieten insgesamt oder
    # mehr als eine Monatsmiete aus den letzten beiden Terminen. Eine frühere, inzwischen unterschrittene oder
    # länger zurückliegend ausgeglichene Überschreitung bleibt ein Hinweis ohne Warnung.
    bisher = [t for t in termine if t <= stichtag][-2:]
    aus_letzten = sum((_offen_am(f, stichtag, minderungen) for t in bisher for f in je_termin[t]), NULL)
    heute_erfuellt = m_aktuell > 0 and (aktuell >= 2 * m_aktuell or (len(bisher) == 2 and aus_letzten > m_aktuell))
    if erreicht_am is not None and ausgeglichen_am is None and heute_erfuellt:
        stand = "erreicht"
        hinweise.insert(0, (
            f"Der Mietrückstand hat am {erreicht_am:%d.%m.%Y} eine Höhe erreicht, die eine fristlose Kündigung "
            f"tragen kann (§ 543 Abs. 2 Satz 1 Nr. 3 {'Buchst. a' if tatbestand == 'zwei_termine' else 'Buchst. b'} BGB). "
            f"Nur die vollständige Zahlung des Rückstands von derzeit {mietkonto.fmt_euro(aktuell)} vor Zugang einer "
            "Kündigung schließt sie aus (§ 543 Abs. 2 Satz 2 BGB). Bei Wohnraum wird eine fristlose Kündigung auch "
            "unwirksam, wenn der Rückstand spätestens zwei Monate nach Zustellung der Räumungsklage beglichen wird "
            "(§ 569 Abs. 3 Nr. 2 BGB)."))
    elif m_aktuell > 0 and aktuell >= m_aktuell:
        stand = "vorwarnung"
        hinweise.insert(0, (
            f"Der Mietrückstand von {mietkonto.fmt_euro(aktuell)} erreicht eine Monatsmiete. Bleibt auch die nächste "
            "Miete ganz oder teilweise aus, kann eine fristlose Kündigung nach § 543 Abs. 2 Satz 1 Nr. 3 BGB in "
            "Betracht kommen."))
    elif erreicht_am is not None and ausgeglichen_am is None:
        stand = "unterschritten"
        hinweise.insert(0, (
            f"Die Kündigungsschwelle war am {erreicht_am:%d.%m.%Y} erreicht. Der Rückstand ist inzwischen auf "
            f"{mietkonto.fmt_euro(aktuell)} gesunken und erreicht die Schwelle nicht mehr. Ganz ausgeglichen ist er "
            "erst mit vollständiger Zahlung (§ 543 Abs. 2 Satz 2 BGB)."))
    elif erreicht_am is not None and ausgeglichen_am is not None and (stichtag - ausgeglichen_am).days <= AUSGLEICH_ANZEIGEN:
        stand = "ausgeglichen"
        hinweise.insert(0, (
            f"Die Kündigungsschwelle war am {erreicht_am:%d.%m.%Y} erreicht. Am {ausgeglichen_am:%d.%m.%Y} war der "
            "Mietrückstand vollständig ausgeglichen (§ 543 Abs. 2 Satz 2 BGB)."))
    else:
        stand = "keiner"
    if stand != "keiner":
        hinweise.append("Gezählt werden Kaltmiete, Vorauszahlungen und Stellplatzmiete, nicht aber Nachforderungen "
                        "aus Betriebskostenabrechnungen. Für Gewerberaum gilt die Monatsgrenze nur als Richtwert. "
                        + OHNE_GEWAEHR)
    return Kuendigungsschwelle(stand, stichtag, aktuell, m_aktuell, erreicht_am, tatbestand, bei_erreichen,
                               ausgeglichen_am, angerechnet, hinweise)


def standard_aufschlag(vertrag: Mietvertrag) -> Decimal:
    typ = (vertrag.einheit.typ or "").lower() if vertrag.einheit else ""
    return AUFSCHLAG_GEWERBE if typ == "gewerbe" else AUFSCHLAG_WOHNRAUM


def _zinszeile(f: Forderung, beginn: date, stichtag: date, minderungen: list[tuple[date, Decimal]],
               rechner: _Zinsen, aufschlag: Decimal) -> Verzugszinszeile:
    from app.services.kontoauszug import forderung_text

    posten = Posten(f.id, "hauptforderung", forderung_text(f), auf_cent(f.betrag), rang=0, zins_art="basis_plus",
                    zins_wert=aufschlag, zinsen_ab=beginn)
    offen = auf_cent(f.betrag)
    von = beginn
    zinsen = NULL
    zinstage = 0
    for tag, minderung in minderungen:
        if tag > stichtag:
            break
        if tag > von and offen > 0:
            zinsen += rechner.berechnen(posten, offen, von, tag)
            zinstage += (tag - von).days
            von = tag
        offen = max(offen - minderung, NULL)
    if offen > 0 and stichtag + TAG > von:
        zinsen += rechner.berechnen(posten, offen, von, stichtag + TAG)
        zinstage += (stichtag + TAG - von).days
    return Verzugszinszeile(f.id, forderung_text(f), f.faellig_am, auf_cent(f.betrag), offen, zinsen, zinstage)


def verzugszinsen(vertrag: Mietvertrag, stichtag: date, saetze: Mapping[date, Satz], aufschlag: Decimal,
                  ausgenommen: Iterable[int] = ()) -> Verzugszinsen:
    """Zinsen ab dem Tag nach der Fälligkeit bis zum Zahlungstag ausschließlich bzw. bis zum Stichtag
    einschließlich, taggenau (act/365), ohne Zinseszins (§ 289 BGB). Fällt die Fälligkeit auf ein Wochenende
    oder einen Feiertag, beginnen sie erst nach dem nächsten Werktag (§ 193 BGB).

    `zeilen` und `summe` enthalten nur Forderungen, die am Stichtag noch offen sind. Verspätet, aber vollständig
    ausgeglichene Forderungen stehen in `frueher`."""
    ausgenommen = set(ausgenommen)
    land = vertrag.einheit.immobilie.bundesland if vertrag.einheit and vertrag.einheit.immobilie else None
    rechner = _Zinsen("act/365", saetze)
    faellig = sorted((f for f in vertrag.forderungen if f.typ not in KEINE_VERZUGSZINSEN and f.faellig_am < stichtag),
                     key=lambda f: (f.faellig_am, f.id))
    forderungen = [f for f in faellig if f.id not in ausgenommen]
    im_vorgang = len(faellig) - len(forderungen)
    minderungen = {f.id: _minderungen(f, stichtag) for f in forderungen}
    angerechnet = _guthaben_anrechnen(vertrag, forderungen, stichtag, minderungen)

    zeilen: list[Verzugszinszeile] = []
    frueher: list[Verzugszinszeile] = []
    fehler: str | None = None
    fehler_frueher: str | None = None
    for f in forderungen:
        beginn = naechster_werktag(f.faellig_am, land) + TAG
        try:
            zeile = _zinszeile(f, beginn, stichtag, minderungen[f.id], rechner, aufschlag)
        except BasiszinsFehler as exc:
            text = f"{exc} Bitte die Basiszinssätze in den Einstellungen abrufen oder ergänzen."
            if _offen_am(f, stichtag, minderungen) > 0:
                fehler = fehler or text
            else:
                fehler_frueher = fehler_frueher or text
            continue
        if zeile.zinsen > 0:
            (zeilen if zeile.offen > 0 else frueher).append(zeile)
    if fehler:
        # Eine Summe ohne die nicht berechenbaren Forderungen wäre zu niedrig.
        zeilen = []

    grundlage = (f"Basiszinssatz + {format(aufschlag.normalize(), 'f').replace('.', ',')} Prozentpunkte (§ 288 BGB), "
                 "ab dem Tag nach der Fälligkeit bis zum Zahlungstag, taggenau. Vermetris rechnet nur nach und bucht "
                 "nichts. " + OHNE_GEWAEHR)
    nachforderungen = {f.id for f in forderungen if f.typ == mietkonto.NK_NACHFORDERUNG}

    def hinweise_zu(liste: list[Verzugszinszeile]) -> list[str]:
        if any(z.forderung_id in nachforderungen for z in liste):
            return ["Bei Nachforderungen aus der Betriebskostenabrechnung setzt Verzug meist eine Mahnung oder den "
                    "Ablauf von 30 Tagen nach Zugang voraus (§ 286 Abs. 3 BGB). Prüfe den Zinsbeginn.", grundlage]
        return [grundlage]

    hinweise: list[str] = []
    if im_vorgang:
        hinweise.append(f"{im_vorgang} {'Forderung ist' if im_vorgang == 1 else 'Forderungen sind'} in einem "
                        "Mahnvorgang erfasst; ihre Zinsen rechnet die Forderungsaufstellung des Vorgangs.")
    hinweise += hinweise_zu(zeilen)
    hinweise_frueher = [fehler_frueher] if fehler_frueher else []
    hinweise_frueher += hinweise_zu(frueher)
    return Verzugszinsen(stichtag, aufschlag, "act/365", zeilen, sum((z.zinsen for z in zeilen), NULL), frueher,
                         angerechnet, fehler, hinweise, hinweise_frueher)


@dataclass(frozen=True)
class Zahlungsverzug:
    kuendigungsschwelle: Kuendigungsschwelle
    verzugszinsen: Verzugszinsen
    standard_aufschlag: Decimal


@dataclass(frozen=True)
class Rueckstandswarnung:
    mietvertrag_id: int
    stand: str
    rueckstand: Decimal
    monatsmiete: Decimal
    erreicht_am: date | None
