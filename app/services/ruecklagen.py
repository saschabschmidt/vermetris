"""Rechnerische Rücklagen.

Bestand zum Stichtag = Anfangsbestand + geplante Zuführungen der Monate ab
Beginn (je angefangenem Monat, einschließlich des Stichtagsmonats) + Einlagen
− Entnahmen ± Korrekturen. Werden die Zuführungen gebucht (zufuehrung_gebucht),
zählen statt der geplanten nur die gebuchten Einlagen. Eine geänderte Zuführung gilt ab ihrem Monat. Bei „% der Miete“ ist die Basis die Soll-Kaltmiete
des Objekts im jeweiligen Monat (aus den Mietkonditionen, ohne Umlagen), bei
„€ je m² und Jahr“ die Wohnfläche der Einheiten des Objekts, die im jeweiligen
Monat zum Bestand gehören (ab dem Erwerbsmonat; ohne Erwerb immer).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from typing import Callable

from sqlalchemy.orm import Session, selectinload

from app.geld import auf_cent
from app.models import Einheit, Erwerb, Mietvertrag, Ruecklage, RuecklageBewegung
from app.services.mietkonto import NULL, fmt_euro, monatserster, monatsletzter, naechster_monat, soll_berechnen

ZWECKE = {
    "instandhaltung": "Instandhaltung",
    "mietausfall": "Mietausfall",
    "steuern": "Steuern",
    "grundsteuer": "Grundsteuer",
    "sonstiges": "Sonstiges",
}


def kaltmiete_funktion(db: Session, immobilie_id: int, einheit_id: int | None = None,
                       vertraege: list | None = None) -> Callable[[date], Decimal]:
    """Soll-Kaltmiete eines Objekts je Monat (zwischengespeichert je Aufruf); mit
    einheit_id nur die Soll-Kaltmiete dieser Einheit. `vertraege` erlaubt vorgeladenes
    Vertragsbestand (z. B. gebündelt für das ganze Portfolio)."""
    einheiten = {e.id for e in db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id)}
    if einheit_id is not None:
        einheiten = {e for e in (einheit_id,) if e in einheiten}
    if vertraege is None:
        vertraege = db.query(Mietvertrag).options(selectinload(Mietvertrag.konditionen)).all()
    vertraege = [v for v in vertraege if einheiten.intersection(v.einheit_ids)]

    @lru_cache(maxsize=None)
    def kaltmiete(monat: date) -> Decimal:
        summe = NULL
        for v in vertraege:
            positionen, _ = soll_berechnen(v, monat)
            for p in positionen:
                einheit = p.einheit_id if p.einheit_id is not None else v.einheit_id
                if p.typ == "kaltmiete" and einheit in einheiten:
                    summe += p.betrag
        return summe

    return kaltmiete


def _einheiten_mit_erwerb(db: Session, immobilie_id: int, einheit_id: int | None = None,
                          einheiten_liste: list | None = None) -> tuple[list[Einheit], dict[int, date]]:
    if einheiten_liste is not None:
        einheiten = [e for e in einheiten_liste if e.immobilie_id == immobilie_id and (einheit_id is None or e.id == einheit_id)]
        einheiten.sort(key=lambda e: e.id)
    else:
        q = db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id)
        if einheit_id is not None:
            q = q.filter(Einheit.id == einheit_id)
        einheiten = q.order_by(Einheit.id).all()
    erwerb_ab: dict[int, date] = {}
    for e in einheiten:
        if e.erwerb_id is not None:
            erw = db.get(Erwerb, e.erwerb_id)
            if erw is not None:
                erwerb_ab[e.id] = erw.datum
    return einheiten, erwerb_ab


# Stellplätze und Garagen haben keine Wohn-/Nutzfläche im Sinne der Rücklage (€ je m²).
OHNE_FLAECHE = {"stellplatz", "garage"}


def _im_bestand(einheiten: list[Einheit], erwerb_ab: dict[int, date], monat: date) -> list[Einheit]:
    """Einheiten des Objekts mit Wohn-/Nutzfläche, die im Monat zum Bestand gehören: ohne
    Erwerb immer, sonst ab dem Monat des Erwerbs. Stellplätze und Garagen zählen nicht."""
    ende = monatsletzter(monat)
    return [e for e in einheiten
            if (e.typ or "").strip().lower() not in OHNE_FLAECHE
            and (erwerb_ab.get(e.id) is None or erwerb_ab[e.id] <= ende)]


def flaeche_funktion(db: Session, immobilie_id: int, einheit_id: int | None = None,
                     einheiten_liste: list | None = None) -> Callable[[date], Decimal]:
    """Summe der Wohnflächen (m²) der Einheiten des Objekts je Monat, die in diesem Monat
    zum Bestand gehören (zwischengespeichert je Aufruf); mit einheit_id nur diese Einheit.
    Einheiten ohne Fläche zählen 0."""
    einheiten, erwerb_ab = _einheiten_mit_erwerb(db, immobilie_id, einheit_id, einheiten_liste)

    @lru_cache(maxsize=None)
    def flaeche(monat: date) -> Decimal:
        return sum((Decimal(str(e.flaeche)) for e in _im_bestand(einheiten, erwerb_ab, monat) if e.flaeche), NULL)

    return flaeche


def flaeche_hinweise(db: Session, immobilie_id: int, monat: date, einheit_id: int | None = None,
                     einheiten_liste: list | None = None) -> list[str]:
    """Hinweise zu fehlenden Wohnflächen im Bestand des Monats (Art „€ je m² und Jahr“);
    mit einheit_id nur für diese Einheit."""
    einheiten, erwerb_ab = _einheiten_mit_erwerb(db, immobilie_id, einheit_id, einheiten_liste)
    bestand = _im_bestand(einheiten, erwerb_ab, monat)
    summe = sum((Decimal(str(e.flaeche)) for e in bestand if e.flaeche), NULL)
    if summe == 0:
        return ["Keine Wohnfläche erfasst – Zuführung 0"]
    ohne = [e for e in bestand if not e.flaeche]
    if ohne:
        return [f"{len(ohne)} Einheiten ohne Wohnfläche – bitte erfassen"]
    return []


def satz_im_monat(r: Ruecklage, monat: date) -> tuple[str, Decimal]:
    """Art und Wert der Zuführung, die im Monat gelten: die letzte Änderung bis dahin, sonst die ab Beginn."""
    gueltig = [s for s in r.stufen if s.gueltig_ab <= monatserster(monat)]
    if gueltig:
        s = max(gueltig, key=lambda x: x.gueltig_ab)
        return s.zufuehrung_art, auf_cent(s.zufuehrung_wert)
    return r.zufuehrung_art, auf_cent(r.zufuehrung_wert)


def zufuehrung_im_monat(r: Ruecklage, monat: date, kaltmiete: Callable[[date], Decimal],
                        flaeche: Callable[[date], Decimal] | None = None) -> Decimal:
    if monat < monatserster(r.beginn) or (r.ende and monat > monatserster(r.ende)):
        return NULL
    art, wert = satz_im_monat(r, monat)
    if art == "prozent":
        return (kaltmiete(monat) * wert / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if art == "flaeche":
        if flaeche is None:
            return NULL
        return (flaeche(monat) * wert / 12).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return wert


def zufuehrung(r: Ruecklage, von: date, bis: date, kaltmiete: Callable[[date], Decimal],
               flaeche: Callable[[date], Decimal] | None = None) -> Decimal:
    """Summe der geplanten Zuführungen der Monate von..bis (je einschließlich)."""
    summe, m = NULL, monatserster(max(von, r.beginn))
    while m <= bis:
        summe += zufuehrung_im_monat(r, m, kaltmiete, flaeche)
        m = naechster_monat(m)
    return summe


def bewegung_wirkung(b: RuecklageBewegung) -> Decimal:
    betrag = auf_cent(b.betrag)
    return -betrag if b.typ == "entnahme" else betrag


def bewegungen_im_zeitraum(r: Ruecklage, von: date, bis: date) -> tuple[Decimal, Decimal]:
    """Summe der Entnahmen und der Einlagen von..bis (je einschließlich). Korrekturen
    berichtigen nur den Bestand und zählen deshalb nicht als Geldfluss."""
    summen = {"entnahme": NULL, "einlage": NULL}
    for b in r.bewegungen:
        if b.typ in summen and von <= b.datum <= bis:
            summen[b.typ] += auf_cent(b.betrag)
    return summen["entnahme"], summen["einlage"]


def zufuehrung_im_bestand(r: Ruecklage, von: date, bis: date, kaltmiete: Callable[[date], Decimal],
                          flaeche: Callable[[date], Decimal] | None = None) -> Decimal:
    """Geplante Zuführungen, die den Bestand erhöhen: keine, wenn nur gebuchte Einlagen zählen."""
    return NULL if r.zufuehrung_gebucht else zufuehrung(r, von, bis, kaltmiete, flaeche)


def bestand(r: Ruecklage, stichtag: date, kaltmiete: Callable[[date], Decimal],
            flaeche: Callable[[date], Decimal] | None = None) -> Decimal:
    bewegt = sum((bewegung_wirkung(b) for b in r.bewegungen if b.datum <= stichtag), NULL)
    return auf_cent(r.anfangsbestand) + zufuehrung_im_bestand(r, r.beginn, stichtag, kaltmiete, flaeche) + bewegt


def hinweise(r: Ruecklage, wert: Decimal) -> list[str]:
    h = []
    if wert < 0:
        h.append(f"Die Entnahmen übersteigen den rechnerischen Bestand um {fmt_euro(-wert)}.")
    elif r.zielbestand is not None and wert < auf_cent(r.zielbestand):
        h.append(f"Unterdeckung: Zum Zielbestand fehlen {fmt_euro(auf_cent(r.zielbestand) - wert)}.")
    return h
