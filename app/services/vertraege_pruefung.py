"""Taggenaue Prüfung der Belegung aller Einheiten eines Mietvertrags."""

from datetime import date

from sqlalchemy import Date, Integer, and_, literal, or_, select, union
from sqlalchemy.orm import Session

from app.db import sqlite_schreibsperre
from app.models import Einheit, Mietvertrag, mietvertrag_einheiten
from app.schemas import Vertragsueberschneidung


# UNION zählt auch bei einem alten, doppelt verknüpften Haupt-/Nebeneintrag nur einmal.
_belegungen = union(
    select(Mietvertrag.einheit_id, Mietvertrag.id.label("vertrag_id"), Mietvertrag.startdatum, Mietvertrag.enddatum),
    select(mietvertrag_einheiten.c.einheit_id, Mietvertrag.id, Mietvertrag.startdatum, Mietvertrag.enddatum)
    .join(Mietvertrag, Mietvertrag.id == mietvertrag_einheiten.c.mietvertrag_id),
).cte("vertragsbelegungen")


def belegung_sperren(db: Session, einheit_ids: set[int]) -> None:
    """Hält die Belegung der Zieleinheiten bis zum Speichern stabil."""
    if db.get_bind().dialect.name == "sqlite":
        sqlite_schreibsperre(db)
    else:
        db.scalars(
            select(Einheit.id).where(Einheit.id.in_(einheit_ids)).order_by(Einheit.id).with_for_update()
        ).all()


def _konflikte(db: Session, links, rechts, vertragsfilter) -> list[Vertragsueberschneidung]:
    a, b = links.c, rechts.c
    abfrage = (
        select(Einheit.id, Einheit.bezeichnung, Einheit.typ,
               a.vertrag_id, b.vertrag_id, a.startdatum, b.startdatum, a.enddatum, b.enddatum)
        .select_from(links)
        .join(rechts, a.einheit_id == b.einheit_id)
        .join(Einheit, Einheit.id == a.einheit_id)
        .where(
            vertragsfilter,
            or_(a.enddatum.is_(None), and_(a.startdatum <= a.enddatum, b.startdatum <= a.enddatum)),
            or_(b.enddatum.is_(None), and_(b.startdatum <= b.enddatum, a.startdatum <= b.enddatum)),
        )
        .order_by(Einheit.id, a.vertrag_id, b.vertrag_id)
    )
    return [
        Vertragsueberschneidung(
            einheit_id=einheit_id,
            einheit_bezeichnung=bezeichnung or f"{typ} #{einheit_id}",
            vertrag_ids=[v for v in (vertrag_a, vertrag_b) if v is not None],
            von=max(start_a, start_b),
            bis=min((d for d in (ende_a, ende_b) if d is not None), default=None),
        )
        for einheit_id, bezeichnung, typ, vertrag_a, vertrag_b, start_a, start_b, ende_a, ende_b in db.execute(abfrage)
    ]


def konflikte_finden(
    db: Session, einheit_ids: set[int], startdatum: date, enddatum: date | None, *, vertrag_id: int | None = None,
) -> list[Vertragsueberschneidung]:
    """Vergleicht die geplante Belegung mit allen anderen Verträgen."""
    geplant = select(
        Einheit.id.label("einheit_id"),
        literal(None, Integer).label("vertrag_id"),
        literal(startdatum, Date).label("startdatum"),
        literal(enddatum, Date).label("enddatum"),
    ).where(Einheit.id.in_(einheit_ids)).subquery()
    return _konflikte(db, geplant, _belegungen, _belegungen.c.vertrag_id != vertrag_id)


def bestandskonflikte(db: Session) -> list[Vertragsueberschneidung]:
    andere = _belegungen.alias("andere_belegung")
    return _konflikte(db, _belegungen, andere, _belegungen.c.vertrag_id < andere.c.vertrag_id)
