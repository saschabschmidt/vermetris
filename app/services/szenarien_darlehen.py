"""Darlehen in den Szenarien: heutiger Plan bis zur Zinsbindung, danach Anschlussfinanzierung.

Anschlussrate wie in den Zinsszenarien: Restschuld × (Zins + Tilgung) / 12. Schon erfasste
Anschlusskonditionen (Zinsperioden, Ratenänderungen, Sondertilgungen) haben Vorrang. Endet die
Laufzeit mit Restschuld, gilt dieselbe Annahme.

Tilgungsersatz: Die vereinbarten Beiträge stehen je Jahr neben Zins und Tilgung. Die erwartete Auszahlung
trägt zuerst geplante Sondertilgungen, danach mindert sie die Restschuld am Ende der Zinsbindung oder
Laufzeit, in der Anschlussfinanzierung sofort. Was sie trägt, zählt nicht als eigene Tilgung.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from app.geld import auf_cent
from app.models import Darlehen
from app.services import darlehensplan as dp, tilgungsersatz
from app.services.zinsszenario import anschlussrate

NULL = Decimal("0.00")
ABLOESUNG = "Die Auszahlung aus dem Tilgungsersatz mindert die Restschuld um {}"


def _euro(betrag: Decimal) -> str:
    return f"{betrag:,.0f} €".replace(",", ".")


@dataclass
class Auszahlung:
    """Erwartete Auszahlung eines Tilgungsersatzes, soweit sie noch nicht verwendet ist."""
    am: date
    rest: Decimal


@dataclass
class Verlauf:
    """Zins, eigene Tilgung und Beiträge zum Tilgungsersatz je Jahr, Restschuld am Jahresende."""
    zins: dict[int, Decimal] = field(default_factory=lambda: defaultdict(lambda: NULL))
    tilgung: dict[int, Decimal] = field(default_factory=lambda: defaultdict(lambda: NULL))
    ersatz: dict[int, Decimal] = field(default_factory=lambda: defaultdict(lambda: NULL))
    restschuld: dict[int, Decimal] = field(default_factory=dict)
    ereignisse: list[tuple[date, str]] = field(default_factory=list)


@dataclass
class Grundlage:
    """Von den Annahmen unabhängiger Teil eines Darlehens bis zum Anschluss."""
    darlehen: Darlehen
    verlauf: Verlauf
    # Anschlussfinanzierung ab diesem Monat; None = bis zum Ende wie heute
    anschluss_ab: date | None = None
    anschluss_grund: str = ""
    rest: Decimal = NULL
    rate: Decimal | None = None
    auszahlungen: list[Auszahlung] = field(default_factory=list)  # noch nicht verwendete Auszahlungen des Tilgungsersatzes
    hinweise: list[str] = field(default_factory=list)


def _monat(d: date) -> date:
    return d.replace(day=1)


def _naechster(d: date) -> date:
    return dp.plus_monate(d, 1, 1)


def _entnehmen(auszahlungen: list[Auszahlung], bis: date, bedarf: Decimal) -> Decimal:
    """Verwendet bis zu diesem Tag erwartete Auszahlungen für einen Betrag und gibt den gedeckten Teil zurück."""
    gedeckt = NULL
    for a in auszahlungen:
        teil = min(a.rest, bedarf - gedeckt) if a.am <= bis else NULL
        a.rest -= teil
        gedeckt += teil
    return gedeckt


def _einen_monat_spaeter(d: date) -> date:
    """Darlehensende und Auszahlung liegen oft wenige Tage auseinander, etwa 30.11. und 1.12."""
    return dp.plus_monate(d, 1)


def _bindungsende(d: Darlehen, heute: date) -> date | None:
    """Ende der letzten erfassten Kondition: Zinsbindung oder eine spätere Zinsperiode."""
    perioden = [p.ende for p in d.zinsperioden]
    if d.end_zinsbindung is None and not any(ende >= heute for ende in perioden):
        return None
    return max([*perioden, *([d.end_zinsbindung] if d.end_zinsbindung else [])])


def _annuitaet(v: Verlauf, d: Darlehen, saldo: Decimal, zinssatz: Decimal, rate: Decimal, ab: date, ende: date,
               gueltig_ab: date, auszahlungen: list[Auszahlung], abloesbar: bool) -> Decimal:
    """Schreibt Monatsraten von `ab` bis `ende` fort und gibt die Restschuld zurück.

    `gueltig_ab`: Ratenänderungen und Sondertilgungen ab diesem Tag gelten weiter.
    `abloesbar`: Auszahlungen des Tilgungsersatzes mindern die Restschuld sofort, sonst tragen sie nur Sondertilgungen.
    """
    raten = sorted((a.ab, auf_cent(a.rate)) for a in d.ratenaenderungen if a.art == "rate" and a.rate is not None and a.ab >= gueltig_ab)
    sonder: dict[date, Decimal] = defaultdict(lambda: NULL)
    for s in d.sondertilgungen:
        if s.datum >= gueltig_ab:
            sonder[_monat(s.datum)] += auf_cent(s.betrag)
    m = ab
    while m <= ende:
        if saldo > 0:
            while raten and _monat(raten[0][0]) <= m:
                rate = raten.pop(0)[1]
            zins = auf_cent(saldo * zinssatz / 1200)
            tilgung = min(max(rate - zins, NULL), saldo)
            geplant = min(sonder[m], saldo - tilgung)
            monatsende = _naechster(m) - timedelta(days=1)
            gedeckt = _entnehmen(auszahlungen, _einen_monat_spaeter(monatsende), geplant)
            zusatz = _entnehmen(auszahlungen, monatsende, saldo - tilgung - geplant) if abloesbar else NULL
            saldo -= tilgung + geplant + zusatz
            v.zins[m.year] += zins
            v.tilgung[m.year] += tilgung + geplant - gedeckt
            if gedeckt + zusatz:
                v.ereignisse.append((m, ABLOESUNG.format(_euro(gedeckt + zusatz))))
            if saldo == 0:
                v.ereignisse.append((_naechster(m), f"Getilgt, die Rate von {_euro(rate)} entfällt"))
        if m.month == 12:
            v.restschuld[m.year] = saldo
        m = _naechster(m)
    return saldo


def _ohne_plan(d: Darlehen, heute: date, ende: date, fehlt: list[str], name: str, auszahlungen: list[Auszahlung]) -> Grundlage | str:
    """Ersatz für unvollständige Darlehen: heutige Restschuld mit Zins und Rate fortschreiben."""
    start = _naechster(heute)
    saldo = dp.stichtagssaldo(d, heute)
    if saldo is None and d.restschuld is not None:
        saldo = auf_cent(d.restschuld)
    if saldo is not None and saldo <= 0:
        return Grundlage(d, Verlauf(restschuld={j: NULL for j in range(start.year, ende.year + 1)}))
    bank = [t for t in sorted(d.tilgungsplan, key=lambda t: t.datum) if t.datum <= heute]
    rate = auf_cent(d.rate) if d.rate is not None else auf_cent(bank[-1].rate) if bank else None
    zinssatz = Decimal(str(d.zinssatz)) if d.zinssatz is not None else None
    if rate is None and zinssatz is not None and saldo is not None and d.anfaengliche_tilgung is not None:
        rate = anschlussrate(auf_cent(d.ursprungsbetrag or saldo), zinssatz, Decimal(str(d.anfaengliche_tilgung)))
    offen = [text for text, wert in (("Restschuld", saldo), ("Zinssatz", zinssatz), ("Rate", rate)) if wert is None]
    if saldo is None or zinssatz is None or rate is None:
        return f"{name}: Es fehlen {', '.join(dict.fromkeys(offen))}."
    v = Verlauf()
    g = Grundlage(d, v, rate=rate, auszahlungen=auszahlungen, hinweise=[
        f"{name}: Es fehlen {', '.join(fehlt)}. Gerechnet wird mit der heutigen Restschuld, dem Zinssatz und der Rate."])
    bis = _bindungsende(d, heute)
    if d.laufzeitende is not None and d.laufzeitende > heute:
        bis = min(bis, d.laufzeitende) if bis is not None else d.laufzeitende
    if bis is None:
        g.hinweise.append(f"{name}: Kein Ende der Zinsbindung erfasst. Zins und Rate bleiben unverändert.")
        g.rest = _annuitaet(v, d, saldo, zinssatz, rate, start, ende, start, auszahlungen, abloesbar=False)
        return g
    letzter = max(_monat(bis), _monat(heute))
    g.rest = _annuitaet(v, d, saldo, zinssatz, rate, start, min(letzter, ende), start, auszahlungen, abloesbar=False)
    if letzter < ende:
        _abloesen(g, _naechster(letzter) - timedelta(days=1), ende)
    if g.rest > 0 and letzter < ende:
        g.anschluss_ab = _naechster(letzter)
        g.anschluss_grund = "Laufzeit endet" if bis == d.laufzeitende else "Zinsbindung endet"
    return g


def grundlage(d: Darlehen, heute: date, ende: date, name: str) -> Grundlage | str | None:
    """Verlauf bis zum Anschluss; Text, wenn das Darlehen nicht rechenbar ist; None, wenn es erledigt ist.

    `ende`: letzter Tag der Prognose.
    """
    if d.abgeloest_am is not None and d.abgeloest_am <= heute:
        return None
    erwartet = [tilgungsersatz.erwartete_auszahlung(t, _naechster(heute)) for t in d.tilgungsersatz]
    auszahlungen = sorted((Auszahlung(*a) for a in erwartet if a is not None), key=lambda a: a.am)
    fehlt = dp.fehlende_angaben(d)
    g = _ohne_plan(d, heute, ende, fehlt, name, auszahlungen) if fehlt else _mit_plan(d, heute, ende, name, auszahlungen)
    if isinstance(g, Grundlage):
        _beitraege(g, heute, ende, name)
    return g


def _beitraege(g: Grundlage, heute: date, ende: date, name: str) -> None:
    """Vereinbarte Beiträge aller Verträge und Hinweise auf fehlende Angaben zur Auszahlung."""
    for t in g.darlehen.tilgungsersatz:
        termine = tilgungsersatz.beitragstermine(t, _naechster(heute), ende)
        for termin in termine:
            g.verlauf.ersatz[termin.year] += auf_cent(t.beitrag)
        schluss = tilgungsersatz.letzter_beitrag(t)
        if termine and schluss is not None and schluss < ende:
            g.verlauf.ereignisse.append((_naechster(termine[-1]), f"Beitrag zum Tilgungsersatz {t.anbieter} von "
                                         f"{_euro(auf_cent(t.beitrag))} {tilgungsersatz.TURNUS_TEXT[t.turnus]} entfällt"))
        if (t.auszahlung_am is None or t.erwartete_auszahlung is None) and not any(z.art == "auszahlung" for z in t.zahlungen):
            g.hinweise.append(f"{name}: Zum Tilgungsersatz {t.anbieter} fehlt die erwartete Auszahlung mit Datum. "
                              "Eingerechnet sind nur die Beiträge.")
    if any(a.rest and a.am <= ende for a in g.auszahlungen) and _bindungsende(g.darlehen, heute) is None and g.darlehen.laufzeitende is None:
        g.hinweise.append(f"{name}: Ohne Ende der Zinsbindung oder Laufzeit ist die Auszahlung des Tilgungsersatzes nicht verrechnet.")


def _abloesen(g: Grundlage, tag: date, ende: date) -> None:
    """Restschuld am Ende der Zinsbindung oder Laufzeit mit den Auszahlungen des Tilgungsersatzes mindern."""
    betrag = _entnehmen(g.auszahlungen, _einen_monat_spaeter(tag), g.rest)
    if not betrag:
        return
    g.rest -= betrag
    g.verlauf.ereignisse.append((_monat(tag), ABLOESUNG.format(_euro(betrag)) + ("" if g.rest else ", das Darlehen ist abgelöst")))
    if tag.year in g.verlauf.restschuld:
        g.verlauf.restschuld[tag.year] = g.rest
    if g.rest <= 0:
        for jahr in range(tag.year, ende.year + 1):
            g.verlauf.restschuld[jahr] = NULL


def _mit_plan(d: Darlehen, heute: date, ende: date, name: str, auszahlungen: list[Auszahlung]) -> Grundlage | str:
    hinweise: list[str] = []
    bindung = _bindungsende(d, heute)
    grund = "Zinsbindung endet"
    bis = bindung
    if bindung is not None and bindung < heute:
        bis = heute
        hinweise.append(f"{name}: Die Zinsbindung endete am {bindung:%d.%m.%Y}, eine neue Kondition ist nicht erfasst. "
                        "Die Anschlussfinanzierung beginnt sofort.")
    elif bindung is None:
        hinweise.append(f"{name}: Kein Ende der Zinsbindung erfasst. Zins und Rate bleiben unverändert.")
    if d.laufzeitende is not None and (bis is None or d.laufzeitende < bis):
        bis, grund = max(d.laufzeitende, heute), "Laufzeit endet"
    plan = dp.berechnen(d, bis=ende if bis is None else min(bis, ende))
    if plan.zinssatz_fehlt_am is not None:
        return f"{name}: Für den {plan.zinssatz_fehlt_am:%d.%m.%Y} ist kein Zinssatz erfasst."
    v = Verlauf()
    letzte_rate = None
    for z in plan.zeilen:
        if z.art not in ("rate", "sondertilgung"):
            continue  # Auszahlungen, Belastungen und zugeschlagene Zinsen fließen nicht aus der Miete ab
        if z.art == "rate":
            letzte_rate = z
        if z.datum > heute:
            v.zins[z.datum.year] += z.zinsen
            v.tilgung[z.datum.year] += z.tilgung
            gedeckt = _entnehmen(auszahlungen, _einen_monat_spaeter(z.datum), z.tilgung) if z.art == "sondertilgung" else NULL
            if gedeckt:
                v.tilgung[z.datum.year] -= gedeckt
                v.ereignisse.append((_monat(z.datum), ABLOESUNG.format(_euro(gedeckt))))
    for jahr in range(heute.year, ende.year + 1):
        stichtag = date(jahr, 12, 31)
        if bis is None or stichtag <= bis:
            v.restschuld[jahr] = dp.stichtagssaldo(d, stichtag, plan) or NULL
    rate = auf_cent(plan.rate) if plan.rate is not None else letzte_rate.zahlung if letzte_rate is not None else None
    g = Grundlage(d, v, rate=rate, auszahlungen=auszahlungen, hinweise=hinweise)
    if any("deckt die Rate die Zinsen nicht" in h for h in plan.hinweise):
        hinweise.append(f"{name}: Die Rate deckt die Zinsen zeitweise nicht; bis zum Ende der Zinsbindung ist dort keine Tilgung eingerechnet.")
    getilgt = dp.getilgt_am(d, plan)
    if getilgt is not None and getilgt > heute:
        v.ereignisse.append((_naechster(getilgt), f"Getilgt{f', die Rate von {_euro(rate)} entfällt' if rate else ''}"))
    if bis is None or bis >= ende and not (bis == ende and auszahlungen):
        return g
    g.rest = dp.stichtagssaldo(d, bis, plan) or NULL
    _abloesen(g, bis, ende)
    if bis == ende:
        return g
    if g.rest > 0 and rate is not None and grund == "Laufzeit endet" and g.rest <= rate:
        v.tilgung[bis.year] += g.rest  # Rundungsrest einer Volltilgung: Schlussrate statt Anschlussfinanzierung
        g.rest = NULL
    if g.rest <= 0:
        for jahr in range(bis.year, ende.year + 1):
            v.restschuld.setdefault(jahr, NULL)
        return g
    # Im Monat des Bindungsendes ist die Rate schon enthalten, wenn ihr Termin davor liegt.
    bezahlt = letzte_rate is not None and _monat(letzte_rate.datum) == _monat(bis)
    g.anschluss_ab = _naechster(bis) if bezahlt or bis == heute else _monat(bis)
    g.anschluss_grund = grund
    v.restschuld.setdefault(g.anschluss_ab.year - 1, g.rest)
    return g


def fortschreiben(g: Grundlage, zins: Decimal, tilgung: Decimal, ende: date) -> Verlauf:
    """Vollständiger Verlauf mit der angenommenen Anschlussfinanzierung."""
    basis = g.verlauf
    v = Verlauf(defaultdict(lambda: NULL, basis.zins), defaultdict(lambda: NULL, basis.tilgung), basis.ersatz,
                dict(basis.restschuld), list(basis.ereignisse))
    if g.anschluss_ab is None:
        return v
    neu = anschlussrate(g.rest, zins, tilgung)
    alt = f"{_euro(g.rate)} → " if g.rate is not None else ""
    v.ereignisse.append((g.anschluss_ab, f"{g.anschluss_grund}, Restschuld {_euro(g.rest)}, Rate {alt}{_euro(neu)}"))
    _annuitaet(v, g.darlehen, g.rest, zins, neu, g.anschluss_ab, ende, g.anschluss_ab, [replace(a) for a in g.auszahlungen], abloesbar=True)
    return v
