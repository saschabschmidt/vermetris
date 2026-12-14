"""Mietkonto: Sollstellung, Fälligkeit und Zuordnung von Zahlungen.

Beschlossen am 21.11.2026:
- 3.1 Teilmonate taggenau nach Kalendertagen des Monats, Rundung je Position
  auf den Cent; Konditionswechsel im Monat je Teilzeitraum.
- 3.2 Fällig am 3. Werktag (Samstag zählt nicht, Feiertage nach Bundesland des
  Objekts) oder am vertraglich abweichenden Kalendertag.
- 3.3 Forderungen werden gespeichert; Zahlungen werden ihnen zugeordnet. Vermetris
  schlägt eine Zuordnung vor (Verwendungszweck, sonst laufender Monat, sonst älteste
  offene Forderung, vgl. § 366 BGB), zugeordnet wird nur auf Bestätigung. Rest = Guthaben.
  Änderung 03.12.2026: Eine regelmäßige Zahlung in Höhe der Monatsmiete gilt nach
  verbreiteter Auffassung als stillschweigende Tilgungsbestimmung für den laufenden
  Monat (§ 366 Abs. 1 BGB); erst danach greift § 366 Abs. 2 BGB (älteste zuerst).
  Änderung 06.12.2026 (Mietguthaben): Beim Buchen wird eine Zahlung nur dem Zielmonat
  zugeordnet (gewählter Monat, sonst Monat im Verwendungszweck, sonst laufender Monat,
  sofern dort offen); ein Überschuss bleibt standardmäßig als offenes Guthaben. Mit
  offenen Rückständen wird nur verrechnet, wenn das ausdrücklich gewählt und nach einer
  Vorschau bestätigt wird (§ 366 Abs. 2 BGB: fällige vor nicht fälligen, älteste zuerst).

Ein Vertrag kann ab einem Stichtag geführt werden
(`konto_ab`), mit Saldo zu diesem Stichtag. Ein Rückstand wird eine Forderung
vom Typ „anfangssaldo“, ein Guthaben eine Zahlung der Art „anfangsguthaben“,
die Forderungen tilgt, aber keine Einnahme ist. Vorverlegen trägt Historie nach.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Mapping, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload, selectinload

from app import zeitbasis
from app.db import sqlite_schreibsperre
from app.geld import auf_cent
from app.models import Einheit, Forderung, Forderungserlass, Mietvertrag, Zahlung, ZahlungZuordnung
from app.services.audit import protokollieren
from app.services.feiertage import nter_werktag

NULL = Decimal("0.00")
POSITIONEN = (("kaltmiete", "Kaltmiete"), ("nk_vorauszahlung", "NK-Vorauszahlung"), ("stellplatzmiete", "Stellplatzmiete"))
BEZEICHNUNG = dict(POSITIONEN)
ANFANGSSALDO = "anfangssaldo"
ANFANGSGUTHABEN = "anfangsguthaben"
NK_NACHFORDERUNG = "nk_nachforderung"
NK_AUFRECHNUNG = "nk_aufrechnung"
NK_NACHZAHLUNG = "nk_nachzahlung"
TITELZINSEN = "titelzinsen"
TITELKOSTEN = "titelkosten"
TITELFORDERUNGEN = (TITELZINSEN, TITELKOSTEN)
KEINE_KONDITION = (ANFANGSSALDO, NK_NACHFORDERUNG, *TITELFORDERUNGEN)
BEZEICHNUNG[TITELZINSEN] = "Zinsen laut Titel"
BEZEICHNUNG[TITELKOSTEN] = "Kosten laut Titel"
BEZEICHNUNG[NK_NACHFORDERUNG] = "Betriebskostennachforderung"
BEZEICHNUNG[ANFANGSSALDO] = "Anfangssaldo (Rückstand zum Stichtag)"
# Zahlungsarten, die Forderungen des Mietkontos tilgen
MIETKONTO_ARTEN = ("miete", ANFANGSGUTHABEN, NK_AUFRECHNUNG, NK_NACHZAHLUNG)
STELLPLATZ_TYPEN = {"stellplatz", "garage", "tiefgarage", "carport"}
MONATSNAMEN = ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember"]


def monatserster(d: date) -> date:
    return d.replace(day=1)


def monatsletzter(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def naechster_monat(d: date) -> date:
    return (monatsletzter(d) + timedelta(days=1)).replace(day=1)


def fmt_datum(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def fmt_euro(d: Decimal) -> str:
    return f"{d:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def faelligkeit(vertrag: Mietvertrag, monat: date) -> date:
    """Fälligkeit der Miete eines Monats (3.2); im ersten Monat frühestens zum Vertragsbeginn."""
    if vertrag.faelligkeitstag:
        tag = date(monat.year, monat.month, min(vertrag.faelligkeitstag, calendar.monthrange(monat.year, monat.month)[1]))
    else:
        land = vertrag.einheit.immobilie.bundesland if vertrag.einheit and vertrag.einheit.immobilie else None
        tag = nter_werktag(monat.year, monat.month, 3, land)
    return max(tag, vertrag.startdatum)


def _einheit_fuer(vertrag: Mietvertrag, typ: str) -> Optional[int]:
    """Zurechnung (3.4): Stellplatzmiete zum Stellplatz, alles andere zur Haupteinheit."""
    if typ == "stellplatzmiete":
        for e in [vertrag.einheit, *vertrag.weitere_einheiten]:
            if e is not None and (e.typ or "").lower() in STELLPLATZ_TYPEN:
                return e.id
    return vertrag.einheit_id


@dataclass
class SollPosition:
    monat: date
    typ: str
    kondition_id: int
    einheit_id: Optional[int]
    betrag: Decimal
    faellig_am: date
    von: date
    bis: date
    tage: int
    tage_im_monat: int


def kontobeginn(vertrag: Mietvertrag) -> date:
    """Erster Monat, für den das Mietkonto Forderungen führt."""
    beginn = monatserster(vertrag.startdatum)
    return max(beginn, vertrag.konto_ab) if vertrag.konto_ab else beginn


def tilgt_forderungen(zahlung: Zahlung) -> bool:
    return (zahlung.art or "miete") in MIETKONTO_ARTEN


def soll_berechnen(vertrag: Mietvertrag, monat: date) -> tuple[list[SollPosition], list[str]]:
    """Soll eines Monats je Position und Kondition, dazu Hinweise (z. B. Lücken).
    Vor dem Stichtag `konto_ab` führt das Mietkonto kein Soll."""
    start, ende = monatserster(monat), monatsletzter(monat)
    v_von = max(start, vertrag.startdatum, vertrag.konto_ab or vertrag.startdatum)
    v_bis = min(ende, vertrag.enddatum) if vertrag.enddatum else ende
    if v_von > v_bis:
        return [], []
    tage_im_monat = ende.day
    faellig = faelligkeit(vertrag, start)
    positionen: list[SollPosition] = []
    abgedeckt = 0
    for k in sorted(vertrag.konditionen, key=lambda k: k.gueltig_ab):
        von = max(v_von, k.gueltig_ab)
        bis = min(v_bis, k.gueltig_bis) if k.gueltig_bis else v_bis
        if von > bis:
            continue
        tage = (bis - von).days + 1
        abgedeckt += tage
        for feld, _ in POSITIONEN:
            wert = getattr(k, feld)
            if wert is None:
                continue
            voll = auf_cent(wert)
            betrag = voll if tage == tage_im_monat else (voll * tage / tage_im_monat).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            positionen.append(SollPosition(start, feld, k.id, _einheit_fuer(vertrag, feld), betrag, faellig, von, bis, tage, tage_im_monat))
    hinweise: list[str] = []
    vertragstage = (v_bis - v_von).days + 1
    if abgedeckt < vertragstage:
        fehlen = vertragstage - abgedeckt
        hinweise.append(
            "Für diesen Monat ist keine Mietkondition hinterlegt." if abgedeckt == 0
            else f"Für {fehlen} {'Tag' if fehlen == 1 else 'Tage'} dieses Monats ist keine Mietkondition hinterlegt."
        )
    return positionen, hinweise


def summe_zugeordnet(forderung: Forderung) -> Decimal:
    return sum((auf_cent(z.betrag) for z in forderung.zuordnungen), NULL)


def summe_erlassen(forderung: Forderung, stichtag: date | None = None) -> Decimal:
    return sum((e.betrag for e in forderung.erlasse if stichtag is None or e.wirksam_am <= stichtag), NULL)


def ohne_anteil(zuordnung, ausnehmen: Mapping[int, Decimal] | None) -> Decimal:
    """Zuordnungsbetrag ohne den ausgenommenen Anteil seiner Zahlung (0 bis 1, je Zahlungs-ID)."""
    anteil = (ausnehmen or {}).get(zuordnung.zahlung_id, NULL)
    return auf_cent(zuordnung.betrag) - auf_cent(auf_cent(zuordnung.betrag) * anteil)


def abgeloest_wirksam(abloesung, stichtag: date | None = None, *,
                       ausnehmen: Mapping[int, Decimal] | None = None) -> Decimal:
    """Wirksamer Ablösungsbetrag (06.12.2026): Abgelöst wird nur, was bis zum Wirksamwerden
    der Abrechnung (Zugang, `wirksam_am`) tatsächlich nicht gezahlt war. Eine Zahlung mit
    Datum ≤ wirksam_am ist eine echte Vorauszahlung – egal wann sie in Vermetris erfasst
    wurde. Spätere Zuordnungen zählen nicht in die Ablösung hinein."""
    f = abloesung.forderung
    stichtag = stichtag or zeitbasis.heute()
    frueh = sum((ohne_anteil(z, ausnehmen) for z in f.zuordnungen if z.zahlung.datum <= abloesung.wirksam_am), NULL)
    basis = auf_cent(f.betrag) - summe_erlassen(f, stichtag) - frueh
    return max(NULL, min(auf_cent(abloesung.betrag), basis))


def summe_abgeloest(forderung: Forderung, stichtag: date | None = None, *,
                    ausnehmen: Mapping[int, Decimal] | None = None) -> Decimal:
    stichtag = stichtag or zeitbasis.heute()
    return sum((
        abgeloest_wirksam(a, stichtag, ausnehmen=ausnehmen) for a in forderung.betriebskosten_abloesungen
        if a.wirksam_am <= stichtag and (a.aufgehoben_am is None or a.aufgehoben_am > stichtag)
    ), NULL)


def offen(forderung: Forderung, stichtag: date | None = None) -> Decimal:
    return auf_cent(forderung.betrag) - summe_zugeordnet(forderung) - summe_erlassen(forderung, stichtag) - summe_abgeloest(forderung, stichtag)


def offen_fuer_zahlung(forderung: Forderung, zahlungs_datum: date | None, stichtag: date | None = None) -> Decimal:
    """Offener Betrag, den eine Zahlung mit dem gegebenen Datum noch aufnehmen kann.

    Eine Zahlung bis zum Wirksamwerden einer aktiven Ablösung (Zahlungsdatum ≤ wirksam_am)
    kann deren wirksamen Betrag zusätzlich aufnehmen; die Ablösung weicht dann in gleicher
    Höhe aus. Spätere Zahlungen treffen wie bisher auf „abgelöst“."""
    stichtag = stichtag or zeitbasis.heute()
    wert = offen(forderung, stichtag)
    if zahlungs_datum is not None:
        for a in forderung.betriebskosten_abloesungen:
            if a.wirksam_am <= stichtag and (a.aufgehoben_am is None or a.aufgehoben_am > stichtag) \
                    and zahlungs_datum <= a.wirksam_am:
                wert += abgeloest_wirksam(a, stichtag)
    return wert


def abloesung_fuer_zahlung(forderung: Forderung, stichtag: date | None = None) -> tuple[Decimal, date | None]:
    """Wirksam abgelöster Betrag, den eine Zahlung bis zum Wirksamwerden der Ablösung noch
    aufnehmen kann, und der späteste Zahlungstag dafür (09.12.2026, für den Betragsvorschlag
    der Mietübersicht). Gleiche Regel wie `offen_fuer_zahlung`."""
    stichtag = stichtag or zeitbasis.heute()
    aktive = [a for a in forderung.betriebskosten_abloesungen
              if a.wirksam_am <= stichtag and (a.aufgehoben_am is None or a.aufgehoben_am > stichtag)]
    if not aktive:
        return NULL, None
    return sum((abgeloest_wirksam(a, stichtag) for a in aktive), NULL), min(a.wirksam_am for a in aktive)


def rest_vor_rueckzahlung(zahlung: Zahlung) -> Decimal:
    return auf_cent(zahlung.betrag) - sum((auf_cent(z.betrag) for z in zahlung.zuordnungen), NULL)


def rest_der_zahlung(zahlung: Zahlung) -> Decimal:
    return rest_vor_rueckzahlung(zahlung) - sum((a.betrag for a in zahlung.rueckzahlungsanteile), NULL)


def zurueckgezahlter_titelrest(zahlung: Zahlung, mahnzahlung_id: int) -> Decimal:
    return sum((a.betrag for a in zahlung.rueckzahlungsanteile if a.mahnzahlung_id == mahnzahlung_id), NULL)


def offener_titelrest(mahnzahlung) -> Decimal:
    erstattet = zurueckgezahlter_titelrest(mahnzahlung.zahlung, mahnzahlung.id) if mahnzahlung.zahlung else NULL
    return max((mahnzahlung.gebucht_rest or NULL) - erstattet, NULL)


def titelrest(zahlung: Zahlung, ausgenommen: int | None = None, *, vor_rueckzahlung: bool = False) -> Decimal:
    return sum(((z.gebucht_rest or NULL) if vor_rueckzahlung else offener_titelrest(z)
                for z in zahlung.mahnzahlungen if z.id != ausgenommen), NULL)


def verfuegbarer_rest(zahlung: Zahlung, ausgenommen: int | None = None) -> Decimal:
    return rest_der_zahlung(zahlung) - titelrest(zahlung, ausgenommen)


def titelanteile(zahlung: Zahlung) -> dict[str, Decimal]:
    anteile = {typ: NULL for typ in TITELFORDERUNGEN}
    for zu in zahlung.zuordnungen:
        if zu.forderung.typ in anteile:
            anteile[zu.forderung.typ] += zu.betrag
    return anteile


def mietzufluss(zahlung: Zahlung) -> Decimal:
    """Eingang des Mietanteils nach Abzug der auf den Titel gebuchten Zinsen und Kosten.

    Der Titelrest ist Hauptforderung ohne freie verknüpfte Forderung und bleibt Mietzufluss."""
    return zahlung.betrag - sum(titelanteile(zahlung).values(), NULL)


def ist_belegt(f: Forderung) -> bool:
    """Forderung mit Zahlung, Erlass oder Ablösung – Betrag wird nicht mehr still geändert."""
    return bool(f.zuordnungen or f.erlasse or f.betriebskosten_abloesungen)


def _passende_verwaiste(kandidaten: list[Forderung], p: SollPosition) -> Optional[Forderung]:
    """Verwaiste Forderung desselben Monats und Typs, bevorzugt für dieselbe Einheit und mit dem
    größten überlappenden Zeitraum."""
    passend = [f for f in kandidaten if f.typ == p.typ]
    if not passend:
        return None

    def ueberlappung(f: Forderung) -> int:
        return max(0, (min(f.bis, p.bis) - max(f.von, p.von)).days + 1)

    return max(passend, key=lambda f: (f.einheit_id == p.einheit_id, ueberlappung(f), -f.id))


def sollstellung(db: Session, vertrag: Mietvertrag, bis_monat: date, *, ab_monat: date | None = None) -> list[str]:
    """Gleicht Forderungen bis einschließlich bis_monat mit den Konditionen ab.

    Bei Forderungen mit Zahlungen oder Erlassen meldet der Abgleich Abweichungen.
    Forderungen nach dem Vertragsende werden entfernt; Forderungen mit Zahlungen
    oder Erlassen nach dem Vertragsende bleiben als Hinweis bestehen.
    """
    hinweise: list[str] = []
    beginn = kontobeginn(vertrag)
    monat = max(beginn, monatserster(ab_monat)) if ab_monat is not None else beginn
    ende_monat = monatserster(vertrag.enddatum) if vertrag.enddatum else None
    letzter = monatserster(min(bis_monat, vertrag.enddatum) if vertrag.enddatum else bis_monat)
    vorhanden = {(f.monat, f.typ, f.kondition_id): f for f in vertrag.forderungen
                 if f.typ not in (NK_NACHFORDERUNG, *TITELFORDERUNGEN) and (ab_monat is None or f.monat >= monatserster(ab_monat))}
    gesehen: set = set()
    jetzt = zeitbasis.jetzt()
    while monat <= letzter:
        positionen, _ = soll_berechnen(vertrag, monat)
        erwartet = {(p.monat, p.typ, p.kondition_id) for p in positionen}
        # Belegte Forderungen dieses Monats, die zu keiner Kondition mehr passen (z. B. weil der Beginn
        # einer Kondition verschoben wurde). Sie werden der passenden Position zugeordnet, statt eine
        # zweite Forderung für denselben Monat anzulegen (12.12.2026).
        verwaist = [f for k, f in vorhanden.items() if k[0] == monat and k not in erwartet
                    and f.typ != ANFANGSSALDO and ist_belegt(f)]
        for p in positionen:
            schluessel = (p.monat, p.typ, p.kondition_id)
            gesehen.add(schluessel)
            f = vorhanden.get(schluessel)
            if f is None or not ist_belegt(f):
                alt = _passende_verwaiste(verwaist, p)
                if alt is not None:
                    verwaist.remove(alt)
                    if f is not None:  # unbelegtes Duplikat aus einem früheren Abgleich
                        vertrag.forderungen.remove(f)
                        db.delete(f)
                        db.flush()  # vor dem Umschlüsseln löschen, sonst verletzt das UPDATE den Unique-Schlüssel
                    vorhanden.pop((alt.monat, alt.typ, alt.kondition_id), None)
                    protokollieren(db, alt, "kondition_umgehaengt",
                                   f"{BEZEICHNUNG.get(alt.typ, alt.typ)} {alt.monat:%m/%Y}: gehört nach Änderung der "
                                   f"Konditionen zu Kondition {p.kondition_id} (vorher {alt.kondition_id}).")
                    alt.kondition_id = p.kondition_id
                    # Zeitraum und Fälligkeit folgen der Kondition; der Betrag bleibt, weil Zahlungen daran hängen
                    for feld in ("einheit_id", "faellig_am", "von", "bis", "tage", "tage_im_monat"):
                        setattr(alt, feld, getattr(p, feld))
                    vorhanden[schluessel] = alt
                    f = alt
            werte = dict(einheit_id=p.einheit_id, betrag=p.betrag, faellig_am=p.faellig_am, von=p.von, bis=p.bis, tage=p.tage, tage_im_monat=p.tage_im_monat)
            if f is None:
                f = Forderung(mietvertrag_id=vertrag.id, monat=p.monat, typ=p.typ, kondition_id=p.kondition_id, erstellt_am=jetzt, **werte)
                db.add(f)
                vertrag.forderungen.append(f)
            elif not (f.zuordnungen or f.erlasse or f.betriebskosten_abloesungen):
                for feld, wert in werte.items():
                    setattr(f, feld, wert)
            elif auf_cent(f.betrag) != p.betrag:
                hinweise.append(
                    f"{BEZEICHNUNG[p.typ]} {p.monat:%m/%Y}: Laut Kondition {fmt_euro(p.betrag)}, gespeichert sind "
                    f"{fmt_euro(auf_cent(f.betrag))} (bereits Zahlungen oder Erlasse erfasst, daher nicht geändert; "
                    f"im Mietkonto mit „An Kondition angleichen“ übernehmen)."
                )
        if monat == letzter:
            break
        monat = naechster_monat(monat)
    for schluessel, f in vorhanden.items():
        if schluessel in gesehen or f.typ == ANFANGSSALDO:
            continue
        nach_vertragsende = ende_monat is not None and schluessel[0] > ende_monat
        if schluessel[0] > letzter and not nach_vertragsende:
            continue
        if f.zuordnungen or f.erlasse or f.betriebskosten_abloesungen:
            if nach_vertragsende:
                hinweise.append(f"{BEZEICHNUNG.get(f.typ, f.typ)} {f.monat:%m/%Y}: liegt nach dem Vertragsende ({fmt_datum(vertrag.enddatum)}) und hat Zahlungen oder Erlasse.")
            else:
                hinweise.append(f"{BEZEICHNUNG.get(f.typ, f.typ)} {f.monat:%m/%Y}: Forderung passt nicht mehr zu den Konditionen und hat Zahlungen oder Erlasse.")
        else:
            vertrag.forderungen.remove(f)
            db.delete(f)
    db.flush()
    return hinweise


def laut_kondition(vertrag: Mietvertrag, forderung: Forderung, cache: dict | None = None) -> Optional[SollPosition]:
    """Soll-Position, zu der die Forderung laut aktuellen Konditionen gehört (12.12.2026)."""
    if forderung.typ in KEINE_KONDITION:
        return None
    cache = {} if cache is None else cache
    if forderung.monat not in cache:
        cache[forderung.monat] = soll_berechnen(vertrag, forderung.monat)[0]
    return next((p for p in cache[forderung.monat]
                 if (p.typ, p.kondition_id) == (forderung.typ, forderung.kondition_id)), None)


def belegt_summe(f: Forderung) -> Decimal:
    return summe_zugeordnet(f) + summe_erlassen(f) + summe_abgeloest(f)


def an_kondition_angleichen(db: Session, forderung_id: int) -> Forderung:
    """Betrag einer belegten Forderung auf den Betrag laut Kondition setzen (12.12.2026).
    Zahlungen, Erlasse und Ablösungen bleiben; der neue Betrag darf sie nicht unterschreiten."""
    sqlite_schreibsperre(db)
    f = forderungen_sperren(db, [forderung_id]).get(forderung_id)
    if f is None:
        raise HTTPException(404, "Forderung nicht gefunden.")
    p = laut_kondition(f.mietvertrag, f)
    if p is None:
        raise HTTPException(422, "Zu dieser Forderung gibt es keine passende Kondition mehr.")
    belegt = belegt_summe(f)
    if p.betrag < belegt:
        raise HTTPException(422, f"Laut Kondition {fmt_euro(p.betrag)}, es sind aber schon {fmt_euro(belegt)} gezahlt, "
                                 "erlassen oder abgelöst. Bitte zuerst Zuordnungen lösen oder in einen anderen Monat legen.")
    protokollieren(db, f, "an_kondition_angeglichen",
                   f"{BEZEICHNUNG.get(f.typ, f.typ)} {f.monat:%m/%Y}: {fmt_euro(auf_cent(f.betrag))} → {fmt_euro(p.betrag)}")
    for feld in ("einheit_id", "betrag", "faellig_am", "von", "bis", "tage", "tage_im_monat"):
        setattr(f, feld, getattr(p, feld))
    db.flush()
    return f


def abgleich_lesen(vertrag: Mietvertrag, monat: date) -> list[str]:
    """Reine Kontrolle gespeicherter Forderungen gegen Konditionen; keine Mutation."""
    positionen, hinweise = soll_berechnen(vertrag, monat)
    vorhanden = {(f.monat, f.typ, f.kondition_id): f for f in vertrag.forderungen if f.monat == monat and f.typ not in KEINE_KONDITION}
    erwartet = {(p.monat, p.typ, p.kondition_id) for p in positionen}
    for p in positionen:
        f = vorhanden.get((p.monat, p.typ, p.kondition_id))
        if f is None:
            hinweise.append(f"{BEZEICHNUNG.get(p.typ, p.typ)} {p.monat:%m/%Y}: Forderung noch nicht synchronisiert.")
        elif auf_cent(f.betrag) != p.betrag:
            hinweise.append(
                f"{BEZEICHNUNG.get(p.typ, p.typ)} {p.monat:%m/%Y}: Laut Kondition "
                f"{fmt_euro(p.betrag)}, gespeichert {fmt_euro(auf_cent(f.betrag))}."
            )
    ende_monat = monatserster(vertrag.enddatum) if vertrag.enddatum else None
    for schluessel, f in vorhanden.items():
        if schluessel in erwartet:
            continue
        if ende_monat is not None and monat > ende_monat and (f.zuordnungen or f.erlasse or f.betriebskosten_abloesungen):
            hinweise.append(f"{BEZEICHNUNG.get(f.typ, f.typ)} {f.monat:%m/%Y}: liegt nach dem Vertragsende ({fmt_datum(vertrag.enddatum)}) und hat Zahlungen oder Erlasse.")
        else:
            hinweise.append(f"{BEZEICHNUNG.get(f.typ, f.typ)} {f.monat:%m/%Y}: gespeicherte Forderung ohne aktuelle Kondition.")
    return hinweise


def alle_sollstellen(db: Session, bis_monat: date) -> None:
    """Sollstellung für alle Verträge. Läuft bei jedem Aufruf der Mietübersicht und der
    Mietanalysen; deshalb werden Forderungen samt Zuordnungen, Ablösungen, Konditionen und
    Einheiten gebündelt geladen statt je Forderung einzeln (06.12.2026: mehrere Sekunden bei
    einigen tausend Forderungen)."""
    forderungen = selectinload(Mietvertrag.forderungen)
    vertraege = (
        db.query(Mietvertrag)
        .filter(Mietvertrag.startdatum <= monatsletzter(bis_monat))
        .options(
            forderungen.selectinload(Forderung.zuordnungen),
            forderungen.selectinload(Forderung.betriebskosten_abloesungen),
            selectinload(Mietvertrag.konditionen),
            selectinload(Mietvertrag.weitere_einheiten),
            joinedload(Mietvertrag.einheit).joinedload(Einheit.immobilie),
        )
        .all()
    )
    for vertrag in vertraege:
        sollstellung(db, vertrag, bis_monat)
    db.commit()


# ---------------- Zuordnung ----------------

def _monate_aus_text(text: Optional[str], bezug: date) -> set[date]:
    """Erkennt Monatsangaben im Verwendungszweck: „Oktober“, „10/2026“, „10.2026“, „2026-10“."""
    if not text:
        return set()
    t = text.lower()
    monate: set[date] = set()
    for m, jahr in re.findall(r"\b(1[0-2]|0?[1-9])\s*[./]\s*(20\d{2})\b", t):
        monate.add(date(int(jahr), int(m), 1))
    for jahr, m in re.findall(r"\b(20\d{2})-(1[0-2]|0[1-9])\b", t):
        monate.add(date(int(jahr), int(m), 1))
    for i, name in enumerate(MONATSNAMEN, start=1):
        if re.search(rf"\b{name}\b", t) or (name == "märz" and re.search(r"\bmaerz\b", t)):
            jahr_treffer = re.search(rf"{name}\s+(20\d{{2}})", t)
            # Ohne Jahr: der zuletzt vergangene (oder nächste) Monat dieses Namens
            jahr = int(jahr_treffer.group(1)) if jahr_treffer else (bezug.year if i <= bezug.month + 1 else bezug.year - 1)
            monate.add(date(jahr, i, 1))
    return monate


def laufender_monat(vertrag: Mietvertrag, tag: date) -> Optional[date]:
    """Laufender Monat (§ 366 Abs. 1 BGB): unter ALLEN Forderungen
    vom Typ Miete (keine Anfangssalden, keine NK-Nachforderungen) die mit dem geringsten Abstand
    |faellig_am − tag|, höchstens 31 Tage; bei Gleichstand die frühere Fälligkeit. None, wenn dieser
    Monat nichts mehr offen hat – dann greift sofort § 366 Abs. 2 BGB (älteste offene zuerst)."""
    beste: Optional[tuple[tuple[int, int], date]] = None
    for f in vertrag.forderungen:
        if f.typ in KEINE_KONDITION:
            continue
        delta = abs((f.faellig_am - tag).days)
        if delta > 31:
            continue
        schluessel = (delta, f.faellig_am.toordinal())
        if beste is None or schluessel < beste[0]:
            beste = (schluessel, f.monat)
    if beste is None:
        return None
    monat = beste[1]
    if not any(f.monat == monat and offen(f) > 0 for f in vertrag.forderungen):
        return None
    return monat


def zielmonat_fuer(vertrag: Mietvertrag, tag: date, mietmonat: Optional[date] = None,
                   verwendungszweck: Optional[str] = None) -> Optional[date]:
    """Zielmonat einer Mietzahlung (06.12.2026): 1. der gewählte Mietmonat, 2. ein im
    Verwendungszweck genannter Monat, 3. der laufende Monat, sofern dort etwas offen ist,
    4. None – dann bleibt der ganze Betrag Guthaben."""
    if mietmonat is not None:
        return mietmonat
    genannt = _monate_aus_text(verwendungszweck, tag)
    if genannt:
        return min(genannt)
    return laufender_monat(vertrag, tag)


def deckung_zielmonat(vertrag: Mietvertrag, betrag: Decimal, tag: date,
                      monat: date) -> tuple[list[tuple[Forderung, Decimal]], Decimal]:
    """Deckung des Zielmonats je offener Forderung; Rest = Überschuss (Guthaben).
    Hat der Monat nichts offen (z. B. zweite Zahlung), ist die Deckung leer."""
    kandidaten = sorted((f for f in vertrag.forderungen
                         if f.monat == monat and f.typ not in KEINE_KONDITION
                         and offen_fuer_zahlung(f, tag) > 0),
                        key=lambda f: (f.faellig_am, f.id))
    deckung = _verteilen(((f, offen_fuer_zahlung(f, tag)) for f in kandidaten), auf_cent(betrag))
    return deckung, auf_cent(betrag) - sum((b for _, b in deckung), NULL)


def verrechnung_faelliger(vertrag: Mietvertrag, rest: Decimal, tag: date, zielmonat: Optional[date] = None,
                          stichtag: Optional[date] = None, nur_faellige: bool = False) -> list[tuple[Forderung, Decimal]]:
    """Verrechnungsvorschlag für einen Überschuss nach § 366 Abs. 2 BGB: fällige vor nicht
    fälligen Forderungen anderer Monate, jeweils älteste zuerst. Mit `nur_faellige` (Vorschau und
    Buchung, 06.12.2026) nur bereits fällige Forderungen – ein Rest bleibt Guthaben."""
    stichtag = stichtag or zeitbasis.heute()
    kandidaten = [f for f in vertrag.forderungen
                  if f.typ not in (NK_NACHFORDERUNG, *TITELFORDERUNGEN) and f.monat != zielmonat and offen_fuer_zahlung(f, tag, stichtag) > 0
                  and (not nur_faellige or f.faellig_am <= tag)]
    kandidaten.sort(key=lambda f: (f.faellig_am > tag, f.faellig_am, f.monat, f.id))
    return _verteilen(((f, offen_fuer_zahlung(f, tag, stichtag)) for f in kandidaten), rest)


def vorschlag(db: Session, zahlung: Zahlung) -> list[tuple[Forderung, Decimal]]:
    """Vorschlag für den noch nicht zugeordneten Teil einer Zahlung (nur Vorschlag, nichts wird gespeichert).

    Zielmonat zuerst (genannter Monat im Verwendungszweck, sonst laufender Monat, § 366 Abs. 1 BGB),
    dann der Rest nach § 366 Abs. 2 BGB (fällige vor nicht fälligen, älteste zuerst). Wird nur noch
    zur Anzeige und ausdrücklichen Bestätigung genutzt; gebucht wird nur der Zielmonat (06.12.2026).
    """
    if not tilgt_forderungen(zahlung):
        return []
    rest = verfuegbarer_rest(zahlung)
    if rest <= 0:
        return []
    vertrag = zahlung.mietvertrag
    # Vorschläge dürfen die Datenbank niemals verändern.
    monat = zielmonat_fuer(vertrag, zahlung.datum, None, zahlung.kommentar)
    if monat is not None:
        deckung, ueberschuss = deckung_zielmonat(vertrag, rest, zahlung.datum, monat)
    else:
        deckung, ueberschuss = [], rest
    return deckung + verrechnung_faelliger(vertrag, ueberschuss, zahlung.datum, zielmonat=monat)


def mietzahlung_vorschau(db: Session, vertrag: Mietvertrag, betrag: Decimal, buchungstag: date,
                         mietmonat: Optional[date] = None, verwendungszweck: Optional[str] = None) -> dict:
    """Rein lesende Vorschau einer Mietzahlung (06.12.2026): Zielmonat, Deckung des Zielmonats je
    Forderung, Überschuss und Verrechnungsvorschlag nach § 366 Abs. 2 BGB. Schreibt nichts."""
    betrag = auf_cent(betrag)
    monat = zielmonat_fuer(vertrag, buchungstag, mietmonat, verwendungszweck)
    deckung: list[dict] = []
    ueberschuss = betrag
    if monat is not None:
        forderungen = sorted((f for f in vertrag.forderungen
                             if f.monat == monat and f.typ not in KEINE_KONDITION),
                            key=lambda f: (f.faellig_am, f.id))
        if forderungen:
            for f in forderungen:
                if ueberschuss <= 0:
                    break
                offen_f = offen_fuer_zahlung(f, buchungstag)
                if offen_f <= 0:
                    continue
                teil = min(ueberschuss, offen_f)
                deckung.append({"forderung_id": f.id, "monat": f.monat, "typ": f.typ,
                                "soll": float(auf_cent(f.betrag)), "offen": float(offen_f),
                                "vorgesehen": float(teil)})
                ueberschuss -= teil
        else:
            # Forderungen des Monats noch nicht synchronisiert: Soll laut Kondition (ohne zu speichern)
            positionen, _ = soll_berechnen(vertrag, monat)
            for p in sorted(positionen, key=lambda p: p.typ):
                if ueberschuss <= 0:
                    break
                teil = min(ueberschuss, p.betrag)
                if teil > 0:
                    deckung.append({"forderung_id": None, "monat": p.monat, "typ": p.typ,
                                    "soll": float(p.betrag), "offen": float(p.betrag),
                                    "vorgesehen": float(teil)})
                    ueberschuss -= teil
    verrechnung = verrechnung_faelliger(vertrag, ueberschuss, buchungstag, zielmonat=monat, nur_faellige=True)
    return {
        "zielmonat": monat,
        "deckung": deckung,
        "ueberschuss": float(ueberschuss),
        "verrechnung": [{"forderung_id": f.id, "monat": f.monat, "typ": f.typ, "betrag": float(b)}
                       for f, b in verrechnung],
        "guthaben_nach_verrechnung": float(ueberschuss - sum((b for _, b in verrechnung), NULL)),
    }


def _verteilen(kandidaten: Iterable[tuple[Forderung, Decimal]], rest: Decimal) -> list[tuple[Forderung, Decimal]]:
    ergebnis = []
    for f, frei in kandidaten:
        if rest <= 0:
            break
        if frei > 0:
            teil = min(rest, frei)
            ergebnis.append((f, teil))
            rest -= teil
    return ergebnis


def zahlung_sperren(db: Session, zahlung: Zahlung) -> None:
    sqlite_schreibsperre(db)
    db.flush()
    if db.query(Zahlung.id).filter_by(id=zahlung.id).with_for_update().scalar() is None:
        raise HTTPException(status_code=404, detail="Zahlung nicht gefunden.")
    db.expire(zahlung, ["zuordnungen", "mahnzahlungen", "rueckzahlungsanteile", "art", "status",
                        "betrag", "datum", "mietvertrag_id"])


def forderungen_sperren(db: Session, ids: Iterable[int]) -> dict[int, Forderung]:
    sqlite_schreibsperre(db)
    db.flush()
    forderungen = (db.query(Forderung).filter(Forderung.id.in_(sorted(set(ids))))
                   .order_by(Forderung.id).with_for_update().populate_existing().all())
    return {f.id: f for f in forderungen}


def zuordnen(db: Session, zahlung: Zahlung, positionen: Iterable[tuple[int, Decimal]], methode: str, *,
             mahnzahlung_id: int | None = None) -> list[ZahlungZuordnung]:
    """Speichert Zuordnungen; prüft Beträge gegen Rest der Zahlung und offene Forderungen."""
    positionen = list(positionen)
    zahlung_sperren(db, zahlung)
    if not tilgt_forderungen(zahlung):
        raise HTTPException(status_code=422, detail="Nur Mietzahlungen werden Forderungen zugeordnet; Kautionszahlungen gehören auf das Kautionskonto.")
    forderungen = forderungen_sperren(db, (fid for fid, _ in positionen))
    rest = verfuegbarer_rest(zahlung, ausgenommen=mahnzahlung_id)
    neu: list[ZahlungZuordnung] = []
    jetzt = zeitbasis.jetzt()
    for forderung_id, betrag in positionen:
        betrag = auf_cent(betrag)
        f = forderungen.get(forderung_id)
        if f is None:
            raise HTTPException(status_code=422, detail=f"Forderung {forderung_id} gibt es nicht.")
        if (f.typ == NK_NACHFORDERUNG or zahlung.art in {NK_AUFRECHNUNG, NK_NACHZAHLUNG}) and methode not in {"betriebskosten", "mahnwesen"}:
            raise HTTPException(422, "Bitte den Ausgleich bei der Betriebskostenabrechnung buchen.")
        if f.typ in TITELFORDERUNGEN and (mahnzahlung_id is None or mahnzahlung_id != f.mahnzahlung_id):
            raise HTTPException(409, "Titelbeträge werden im Mahnvorgang gebucht.")
        if betrag <= 0:
            raise HTTPException(status_code=422, detail="Zugeordnete Beträge müssen größer als 0 sein.")
        verfuegbar = offen_fuer_zahlung(f, zahlung.datum)
        if betrag > verfuegbar:
            raise HTTPException(status_code=422, detail=f"{BEZEICHNUNG.get(f.typ, f.typ)} {f.monat:%m/%Y}: Es sind nur noch {fmt_euro(verfuegbar)} offen.")
        if betrag > rest:
            raise HTTPException(status_code=422, detail=f"Von der Zahlung sind nur noch {fmt_euro(rest)} nicht zugeordnet.")
        z = ZahlungZuordnung(zahlung_id=zahlung.id, forderung_id=f.id, betrag=betrag, methode=methode, erstellt_am=jetzt, mahnzahlung_id=mahnzahlung_id)
        db.add(z)
        zahlung.zuordnungen.append(z)
        f.zuordnungen.append(z)
        rest -= betrag
        neu.append(z)
    return neu


def monat_zuordnen(db: Session, zahlung: Zahlung, monat: date, *, ersetzen: bool = False) -> None:
    """Ordnet ausschließlich Mietforderungen des gewählten Monats zu."""
    if monat.day != 1:
        raise HTTPException(status_code=422, detail="Bitte den Mietmonat als Monatsersten angeben.")
    zahlung_sperren(db, zahlung)
    if ersetzen and any(z.gebucht_am is not None for z in zahlung.mahnzahlungen):
        raise HTTPException(409, "Die Zahlung ist auf einen Titel gebucht. Bitte die Buchung im Mahnvorgang ändern.")
    vertrag = zahlung.mietvertrag
    if monat < kontobeginn(vertrag) or (vertrag.enddatum and monat > vertrag.enddatum):
        raise HTTPException(status_code=422, detail=f"Das Mietkonto wird für {monat:%m/%Y} nicht geführt.")

    kandidaten = [f for f in vertrag.forderungen if f.monat == monat and f.typ not in KEINE_KONDITION]
    if not kandidaten:
        db.query(Mietvertrag.id).filter_by(id=vertrag.id).with_for_update().scalar()
        db.expire(vertrag, ["forderungen"])
        sollstellung(db, vertrag, monat, ab_monat=monat)
        kandidaten = [f for f in vertrag.forderungen if f.monat == monat and f.typ not in KEINE_KONDITION]

    bisher = [z for z in zahlung.zuordnungen if ersetzen and z.forderung.mietvertrag_id == vertrag.id and z.methode != "betriebskosten"]
    forderungen = forderungen_sperren(db, [f.id for f in kandidaten] + [z.forderung_id for z in bisher])
    eigene: dict[int, Decimal] = {}
    for z in bisher:
        eigene[z.forderung_id] = eigene.get(z.forderung_id, NULL) + z.betrag
    ziel = sorted((forderungen[f.id] for f in kandidaten if f.id in forderungen),
                  key=lambda f: (f.faellig_am, f.id))
    rest = verfuegbarer_rest(zahlung) + sum(eigene.values(), NULL)
    neu = _verteilen(((f, offen_fuer_zahlung(f, zahlung.datum) + eigene.get(f.id, NULL)) for f in ziel), rest)
    if not neu:
        raise HTTPException(status_code=422, detail=f"Für {monat:%m/%Y} gibt es keine offene Mietforderung für diese Zahlung.")
    positionen = [(f.id, betrag) for f, betrag in neu]
    if ersetzen:
        if dict(positionen) == eigene:
            return
        protokollieren(db, zahlung, "korrigiert", f"Mietmonat auf {monat:%m/%Y} geändert.",
                       {"mietmonat": monat, "zuordnungen": [
                           {"forderung_id": fid, "betrag": betrag} for fid, betrag in positionen
                       ]})
        for z in bisher:
            zahlung.zuordnungen.remove(z)
            db.delete(z)
    zuordnen(db, zahlung, positionen, "mietmonat")


def zielmonat_zuordnen(db: Session, zahlung: Zahlung, monat: date) -> list[ZahlungZuordnung]:
    """Ordnet die Zahlung ausschließlich dem Zielmonat zu (06.12.2026); ein Überschuss bleibt als
    offenes Guthaben. Hat der Zielmonat keine offene Forderung (z. B. zweite Zahlung für einen
    schon bezahlten Monat), bleibt der ganze Betrag Guthaben – kein Fehler."""
    if monat.day != 1:
        raise HTTPException(status_code=422, detail="Bitte den Mietmonat als Monatsersten angeben.")
    zahlung_sperren(db, zahlung)
    vertrag = zahlung.mietvertrag
    if monat < kontobeginn(vertrag) or (vertrag.enddatum and monat > monatserster(vertrag.enddatum)):
        raise HTTPException(status_code=422, detail=f"Das Mietkonto wird für {monat:%m/%Y} nicht geführt.")
    kandidaten = [f for f in vertrag.forderungen if f.monat == monat and f.typ not in KEINE_KONDITION]
    if not kandidaten:
        db.query(Mietvertrag.id).filter_by(id=vertrag.id).with_for_update().scalar()
        db.expire(vertrag, ["forderungen"])
        sollstellung(db, vertrag, monat, ab_monat=monat)
        kandidaten = [f for f in vertrag.forderungen if f.monat == monat and f.typ not in KEINE_KONDITION]
    forderungen = forderungen_sperren(db, [f.id for f in kandidaten])
    ziel = sorted((forderungen[f.id] for f in kandidaten if f.id in forderungen),
                  key=lambda f: (f.faellig_am, f.id))
    neu = _verteilen(((f, offen_fuer_zahlung(f, zahlung.datum)) for f in ziel), verfuegbarer_rest(zahlung))
    if not neu:
        return []
    return zuordnen(db, zahlung, [(f.id, betrag) for f, betrag in neu], "mietmonat")


def verrechnung_buchen(db: Session, zahlung: Zahlung, positionen: Iterable[tuple[int, Decimal]]) -> list[ZahlungZuordnung]:
    """Explizite Verrechnung des Überschusses auf offene Forderungen anderer Monate – nur auf
    ausdrückliche Wahl nach Vorschau (06.12.2026). Prüft unter Sperre: Jede Forderung muss zum
    Vertrag gehören, noch offen sein, und die Summe darf den Überschuss nicht übersteigen; sonst
    409 (z. B. Forderung inzwischen anderweitig bezahlt) und nichts wird gespeichert."""
    positionen = [(fid, auf_cent(betrag)) for fid, betrag in positionen]
    if not positionen:
        return []
    zahlung_sperren(db, zahlung)
    rest = verfuegbarer_rest(zahlung)
    forderungen = forderungen_sperren(db, (fid for fid, _ in positionen))
    gesamt = NULL
    for forderung_id, betrag in positionen:
        f = forderungen.get(forderung_id)
        if f is None or f.mietvertrag_id != zahlung.mietvertrag_id:
            raise HTTPException(status_code=409, detail=(
                f"Forderung {forderung_id} gehört nicht zu diesem Mietvertrag oder existiert nicht mehr. "
                "Bitte die Vorschau neu laden."))
        if betrag <= 0:
            raise HTTPException(status_code=409, detail=f"Forderung {forderung_id}: Der Verrechnungsbetrag muss größer als 0 sein.")
        verfuegbar = offen_fuer_zahlung(f, zahlung.datum)
        if betrag > verfuegbar:
            raise HTTPException(status_code=409, detail=(
                f"{BEZEICHNUNG.get(f.typ, f.typ)} {f.monat:%m/%Y}: inzwischen anderweitig getilgt – offen sind nur noch "
                f"{fmt_euro(verfuegbar)}. Bitte die Vorschau neu laden."))
        gesamt += betrag
    if gesamt > rest:
        raise HTTPException(status_code=409, detail=(
            f"Die Verrechnung ({fmt_euro(gesamt)}) übersteigt den Überschuss der Zahlung ({fmt_euro(rest)}). "
            "Bitte die Vorschau neu laden."))
    return zuordnen(db, zahlung, positionen, "verrechnung")


def erlass_erfassen(db: Session, forderung_id: int, betrag: Decimal, wirksam_am: date | None,
                    grund: str | None) -> Forderungserlass:
    forderung = forderungen_sperren(db, [forderung_id]).get(forderung_id)
    if forderung is None:
        raise HTTPException(status_code=404, detail="Forderung nicht gefunden.")
    if forderung.typ in TITELFORDERUNGEN:
        raise HTTPException(409, "Titelbeträge werden im Mahnvorgang geändert.")
    if forderung.typ == NK_NACHFORDERUNG:
        raise HTTPException(422, "Bitte die Nachforderung über eine berichtigte Abrechnungsfassung ändern.")
    verfuegbar = offen(forderung)
    betrag = auf_cent(betrag)
    wirksam_am = wirksam_am or zeitbasis.heute()
    if wirksam_am > zeitbasis.heute():
        raise HTTPException(status_code=422, detail="Der Erlass kann frühestens am angegebenen Tag erfasst werden.")
    if not 0 < betrag <= verfuegbar:
        raise HTTPException(status_code=422, detail=f"Der Erlass muss positiv sein. Offen sind {fmt_euro(verfuegbar)}.")
    erlass = Forderungserlass(forderung=forderung, betrag=betrag, wirksam_am=wirksam_am,
                             grund=(grund or "").strip() or None, erstellt_am=zeitbasis.jetzt())
    db.add(erlass)
    return erlass


def erlass_stornieren(db: Session, erlass_id: int, grund: str) -> None:
    grund = grund.strip()
    if len(grund) < 5:
        raise HTTPException(status_code=422, detail="Der Stornogrund muss mindestens 5 Zeichen lang sein.")
    sqlite_schreibsperre(db)
    erlass = db.get(Forderungserlass, erlass_id)
    if erlass is None:
        raise HTTPException(status_code=404, detail="Erlass nicht gefunden.")
    forderung = forderungen_sperren(db, [erlass.forderung_id]).get(erlass.forderung_id)
    if forderung is None or erlass not in forderung.erlasse:
        raise HTTPException(status_code=404, detail="Erlass nicht gefunden.")
    protokollieren(db, erlass, "storniert", grund)
    db.delete(erlass)


def guthaben(vertrag: Mietvertrag) -> Decimal:
    """Nicht zugeordnete Mietzahlungen des Vertrags."""
    return sum((rest_der_zahlung(z) for z in vertrag.zahlungen if tilgt_forderungen(z)), NULL)


# ---------------- Stichtag und Anfangssaldo ----------------

def kontostart_pruefen(startdatum: date, enddatum: Optional[date], konto_ab: Optional[date],
                       saldo: Optional[float | Decimal]) -> tuple[Optional[date], Decimal]:
    """Normalisiert Stichtag und Saldo. Ein Stichtag im Monat des Vertragsbeginns
    oder davor bedeutet volle Historie; dann ist kein Anfangssaldo möglich."""
    beginn = monatserster(startdatum)
    if konto_ab is not None:
        konto_ab = monatserster(konto_ab)
        if konto_ab <= beginn:
            konto_ab = None
    betrag = auf_cent(saldo) if saldo is not None else NULL
    if konto_ab is None and betrag != 0:
        raise HTTPException(status_code=422, detail="Ein Anfangssaldo braucht einen Stichtag nach dem ersten Vertragsmonat.")
    if konto_ab is not None and enddatum is not None and konto_ab > monatserster(enddatum):
        raise HTTPException(status_code=422, detail="Der Stichtag liegt nach dem Vertragsende.")
    return konto_ab, betrag


def _anfangsposten_konflikt() -> HTTPException:
    return HTTPException(status_code=409, detail=(
        "Der bisherige Anfangssaldo ist bereits Zahlungen oder Forderungen zugeordnet. "
        "Bitte zuerst diese Zuordnung im Mietkonto lösen."))


def kontostart_setzen(db: Session, vertrag: Mietvertrag, konto_ab: Optional[date], saldo: Optional[float | Decimal],
                      kommentar: Optional[str]) -> None:
    """Setzt Stichtag und Anfangssaldo und gleicht die Anfangsposten ab.

    Rückstand → Forderung „anfangssaldo“, fällig am Tag vor dem Stichtag.
    Guthaben → Zahlung „anfangsguthaben“ vom Tag vor dem Stichtag; sie tilgt
    Forderungen, zählt aber nicht als Einnahme (in einem früheren Jahr zugeflossen).
    Zugeordnete Anfangsposten werden nie still geändert (409).
    Danach ist die Sollstellung neu zu rechnen (Aufrufer)."""
    konto_ab, betrag = kontostart_pruefen(vertrag.startdatum, vertrag.enddatum, konto_ab, saldo)
    stichtag = konto_ab - timedelta(days=1) if konto_ab else None
    kommentar = (kommentar or "").strip() or None

    forderung = next((f for f in vertrag.forderungen if f.typ == ANFANGSSALDO), None)
    rueckstand = betrag if betrag > 0 else NULL
    if (forderung is not None and (forderung.zuordnungen or forderung.erlasse)
            and (auf_cent(forderung.betrag) != rueckstand or forderung.faellig_am != stichtag)):
        raise _anfangsposten_konflikt()
    guthaben_z = next((z for z in vertrag.zahlungen if z.art == ANFANGSGUTHABEN), None)
    guthaben_betrag = -betrag if betrag < 0 else NULL
    if guthaben_z is not None and guthaben_z.zuordnungen and (auf_cent(guthaben_z.betrag) != guthaben_betrag or guthaben_z.datum != stichtag):
        raise _anfangsposten_konflikt()

    vertrag.konto_ab = konto_ab
    vertrag.anfangssaldo = betrag if konto_ab else None
    vertrag.anfangssaldo_kommentar = kommentar if konto_ab else None

    if rueckstand > 0:
        werte = dict(monat=monatserster(stichtag), betrag=rueckstand, faellig_am=stichtag, von=stichtag, bis=stichtag,
                     tage=1, tage_im_monat=1, einheit_id=vertrag.einheit_id)
        if forderung is None:
            forderung = Forderung(mietvertrag_id=vertrag.id, typ=ANFANGSSALDO, kondition_id=None, erstellt_am=zeitbasis.jetzt(), **werte)
            db.add(forderung)
            vertrag.forderungen.append(forderung)
        else:
            for feld, wert in werte.items():
                setattr(forderung, feld, wert)
    elif forderung is not None:
        vertrag.forderungen.remove(forderung)
        db.delete(forderung)

    if guthaben_betrag > 0:
        text = "Anfangsguthaben zum Stichtag" + (f": {kommentar}" if kommentar else "")
        if guthaben_z is None:
            guthaben_z = Zahlung(mietvertrag_id=vertrag.id, datum=stichtag, betrag=guthaben_betrag, art=ANFANGSGUTHABEN,
                                 status="bezahlt", kommentar=text)
            db.add(guthaben_z)
            vertrag.zahlungen.append(guthaben_z)
        else:
            guthaben_z.datum, guthaben_z.betrag, guthaben_z.kommentar = stichtag, guthaben_betrag, text
    elif guthaben_z is not None:
        vertrag.zahlungen.remove(guthaben_z)
        db.delete(guthaben_z)
    db.flush()
