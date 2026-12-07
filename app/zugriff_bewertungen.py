"""Bewertungswerte am Stichtag, ohne Angaben zu Quelle und Gutachter."""

from datetime import date
from typing import get_args

from sqlalchemy import Select, and_, case, or_, select
from sqlalchemy.orm import Session

from app.models import Einheit, Immobilie
from app.models_extensions import Bewertung
from app.schemas import BewertungMethode
from app.zugriff_zeit import eigene_einheitsfenster, eigene_objektfenster, fenster_umfasst


def sichtbare_bewertungen(
    db: Session, benutzer_id: int | None, aktuelle_objekt_ids: Select[tuple[int]] | None, von: date, bis: date,
):
    b = Bewertung
    name, bezeichnung = Immobilie.name, Einheit.bezeichnung
    if aktuelle_objekt_ids is not None:
        heute_sichtbar = b.immobilie_id.in_(aktuelle_objekt_ids)
        name = case((heute_sichtbar, name))
        bezeichnung = case((heute_sichtbar, bezeichnung))
    q = (
        select(
            b.id, b.immobilie_id, b.einheit_id, b.datum, b.betrag,
            case((b.methode.in_(get_args(BewertungMethode)), b.methode)).label("methode"),
            name.label("objekt"), bezeichnung.label("einheit"),
        )
        .join(Immobilie, Immobilie.id == b.immobilie_id)
        .outerjoin(Einheit, and_(Einheit.id == b.einheit_id, Einheit.immobilie_id == b.immobilie_id))
        .where(b.datum.between(von, bis), or_(b.einheit_id.is_(None), Einheit.id.is_not(None)))
    )
    if benutzer_id is None:
        return q

    objektfenster = eigene_objektfenster(db, benutzer_id)
    objekt_sichtbar = select(1).select_from(objektfenster).where(
        objektfenster.c.immobilie_id == b.immobilie_id,
        objektfenster.c.von <= b.datum, objektfenster.c.bis >= b.datum,
    ).correlate(b).exists()
    einheit_sichtbar = fenster_umfasst(eigene_einheitsfenster(db, benutzer_id), b.einheit_id, b.datum, b.datum)
    return q.where(or_(and_(b.einheit_id.is_(None), objekt_sichtbar), einheit_sichtbar))
