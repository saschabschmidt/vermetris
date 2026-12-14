"""Anmietung zur Untervermietung.

Eine Anmietung ist ein Hauptmietvertrag über eine oder mehrere Einheiten, die der Nutzer
nicht besitzt und weitervermietet. Rechnerisch endet die Anmietung einer Einheit am frühesten von:
eigenem Ende der Einheit, Ende der Anmietung, Tag vor dem Mietübergang eines späteren Erwerbs.
Das gilt auch dann, wenn die Einheit nie gekauft wird (Normalfall).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.geld import auf_cent
from app.models import Anmietung, AnmietungEinheit, Einheit


@dataclass
class Zeitraum:
    anmietung: Anmietung
    einheit: Einheit
    von: date
    bis: Optional[date]  # None = läuft
    durch_erwerb: bool  # True: endet wegen eines späteren Erwerbs


def erwerb_ab(e: Einheit) -> Optional[date]:
    """Ab wann die Einheit dem Nutzer gehört (Mietübergang des Erwerbs), sonst None."""
    if e.erwerb is None:
        return None
    return e.erwerb.mieten_ab or e.erwerb.datum


def zeitraum(ae: AnmietungEinheit) -> Optional[Zeitraum]:
    a, e = ae.anmietung, ae.einheit
    enden = [d for d in (ae.ende, a.ende) if d is not None]
    durch_erwerb = False
    ab = erwerb_ab(e)
    if ab is not None and ab > a.beginn:
        if not enden or ab - timedelta(days=1) < min(enden):
            durch_erwerb = True
        enden.append(ab - timedelta(days=1))
    elif ab is not None:
        return None  # schon vor Beginn erworben – keine Anmietung (wird beim Speichern abgelehnt)
    return Zeitraum(a, e, a.beginn, min(enden) if enden else None, durch_erwerb)


def zeitraeume(db: Session, einheit_ids: Optional[Iterable[int]] = None) -> list[Zeitraum]:
    q = db.query(AnmietungEinheit).options(selectinload(AnmietungEinheit.anmietung),
                                           selectinload(AnmietungEinheit.einheit).selectinload(Einheit.erwerb))
    if einheit_ids is not None:
        q = q.filter(AnmietungEinheit.einheit_id.in_(list(einheit_ids)))
    return [z for z in (zeitraum(ae) for ae in q.order_by(AnmietungEinheit.id)) if z is not None]


def angemietet(db: Session, einheit_id: int, von: date, bis: date) -> bool:
    """Ist die Einheit irgendwann im Zeitraum angemietet?"""
    return any(z.von <= bis and (z.bis is None or z.bis >= von) for z in zeitraeume(db, [einheit_id]))


def pruefen(db: Session, a: Anmietung, einheiten: list[tuple[int, Optional[date]]]) -> list[Einheit]:
    if not a.hauptvermieter or not a.hauptvermieter.strip():
        raise HTTPException(422, "Bitte den Hauptvermieter angeben.")
    if a.ende is not None and a.ende < a.beginn:
        raise HTTPException(422, "Das Ende liegt vor dem Beginn.")
    if not einheiten:
        raise HTTPException(422, "Bitte mindestens eine Einheit wählen.")
    ids = [eid for eid, _ in einheiten]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Jede Einheit nur einmal wählen.")
    gefunden = {e.id: e for e in db.query(Einheit).filter(Einheit.id.in_(ids))}
    for eid, ende in einheiten:
        e = gefunden.get(eid)
        if e is None:
            raise HTTPException(422, "Einheit nicht gefunden.")
        if ende is not None and ende < a.beginn:
            raise HTTPException(422, f"{e.bezeichnung or e.typ}: Das Ende liegt vor dem Beginn der Anmietung.")
        ab = erwerb_ab(e)
        if ab is not None and ab <= a.beginn:
            raise HTTPException(422, f"{e.bezeichnung or e.typ} gehört dir laut Erwerb schon ab {ab:%d.%m.%Y}; "
                                     "eine Anmietung ist erst davor möglich.")
        # Keine zwei Anmietungen derselben Einheit gleichzeitig
        bis = min([d for d in (ende, a.ende) if d is not None], default=None)
        for z in zeitraeume(db, [eid]):
            if z.anmietung.id == a.id:
                continue
            if z.von <= (bis or date.max) and (z.bis is None or z.bis >= a.beginn):
                raise HTTPException(409, f"{e.bezeichnung or e.typ} ist in diesem Zeitraum schon angemietet "
                                         f"(bei {z.anmietung.hauptvermieter}).")
    return [gefunden[i] for i in ids]


def speichern(db: Session, a: Anmietung, daten: dict, einheiten: list[tuple[int, Optional[date]]]) -> Anmietung:
    for feld in ("hauptvermieter", "beginn", "ende", "ortsuebliche_miete", "kaution", "notiz"):
        if feld in daten:
            setattr(a, feld, daten[feld])
    a.hauptvermieter = (a.hauptvermieter or "").strip()
    a.notiz = (a.notiz or "").strip() or None
    for feld in ("ortsuebliche_miete", "kaution"):
        if getattr(a, feld) is not None:
            setattr(a, feld, auf_cent(getattr(a, feld)))
    if a.erstellt_am is None:
        a.erstellt_am = zeitbasis.jetzt()
    pruefen(db, a, einheiten)
    bisher = {ae.einheit_id: ae for ae in a.einheiten}
    neu = []
    for eid, ende in einheiten:
        ae = bisher.get(eid) or AnmietungEinheit(einheit_id=eid)
        ae.ende = ende
        neu.append(ae)
    a.einheiten = neu
    db.add(a)
    db.flush()
    return a


def lesen(a: Anmietung) -> dict:
    einheiten, hinweise = [], []
    for ae in a.einheiten:
        z = zeitraum(ae)
        e = ae.einheit
        name = e.bezeichnung or e.typ
        einheiten.append({"einheit_id": e.id, "immobilie_id": e.immobilie_id,
                          "objekt": e.immobilie.name if e.immobilie else None, "bezeichnung": name,
                          "ende": ae.ende, "bis": z.bis if z else None,
                          "durch_erwerb": bool(z and z.durch_erwerb)})
        if z and z.durch_erwerb:
            hinweise.append(f"{name} ist ab {z.bis + timedelta(days=1):%d.%m.%Y} erworben; die Anmietung endet dort. "
                            "Ob der Hauptmietvertrag für übrige Einheiten fortbesteht, regelt der Vertrag.")
    return {"id": a.id, "hauptvermieter": a.hauptvermieter, "beginn": a.beginn, "ende": a.ende,
            "ortsuebliche_miete": float(a.ortsuebliche_miete) if a.ortsuebliche_miete is not None else None,
            "kaution": float(a.kaution) if a.kaution is not None else None, "notiz": a.notiz,
            "einheiten": einheiten, "hinweise": hinweise}


# --- Steuer und Kennzahlen (Punkt 11, Teil 2, 07.12.2026) ---
def _monatsende(m: date) -> date:
    return (date(m.year + (m.month == 12), m.month % 12 + 1, 1) - timedelta(days=1))


class Phasen:
    """Rechnerische Anmietungszeiträume je Einheit, einmal geladen.

    `anteil(einheit_id, leistung, monatlich)` liefert den Anteil (0..1) einer Leistung, der in die
    Anmietungsphase fällt: bei Monatsleistungen taggenau über den Monat, sonst für den Tag.
    Anlage V und Aufstellung Untervermietung nutzen dieselbe Funktion, damit jede Zahlung
    genau einmal erscheint."""

    def __init__(self, db: Session, einheit_ids: Optional[Iterable[int]] = None):
        self.je_einheit: dict[int, list[Zeitraum]] = {}
        for z in zeitraeume(db, einheit_ids):
            self.je_einheit.setdefault(z.einheit.id, []).append(z)

    def zeitraum_am(self, einheit_id: Optional[int], tag: date) -> Optional[Zeitraum]:
        for z in self.je_einheit.get(einheit_id, []) if einheit_id is not None else []:
            if z.von <= tag and (z.bis is None or tag <= z.bis):
                return z
        return None

    def anteil(self, einheit_id: Optional[int], leistung: date, monatlich: bool) -> tuple[Decimal, Optional[Zeitraum]]:
        zr = self.je_einheit.get(einheit_id, []) if einheit_id is not None else []
        if not zr:
            return Decimal(0), None
        if not monatlich:
            z = self.zeitraum_am(einheit_id, leistung)
            return (Decimal(1), z) if z else (Decimal(0), None)
        anfang = leistung.replace(day=1)
        ende = _monatsende(anfang)
        tage = (ende - anfang).days + 1
        bester, summe = None, 0
        for z in zr:
            von, bis = max(z.von, anfang), min(z.bis or ende, ende)
            if von <= bis:
                summe += (bis - von).days + 1
                bester = bester or z
        return (Decimal(summe) / Decimal(tage) if summe < tage else Decimal(1)), bester

    def ganz_angemietet(self, einheit_ids: Iterable[int], tag: date) -> Optional[Zeitraum]:
        """Alle Einheiten am Tag angemietet (z. B. Objekt nur zur Untervermietung)? Dann die erste Anmietung."""
        ids = list(einheit_ids)
        treffer = [self.zeitraum_am(i, tag) for i in ids]
        return treffer[0] if ids and all(treffer) else None


def nur_angemietet(db: Session, immobilie_id: int, stichtag: date) -> bool:
    """Objekt ohne eigene Einheit am Stichtag, aber mit mindestens einer angemieteten Einheit."""
    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id).all()
    if any(erwerb_ab(e) is not None and erwerb_ab(e) <= stichtag for e in einheiten):
        return False
    phasen = Phasen(db, [e.id for e in einheiten])
    return any(phasen.zeitraum_am(e.id, stichtag) for e in einheiten)
