"""Datierte Rücklagenbewegungen mit belegtem Bezug: objektweit oder je Einheit.

Bewegungen mit ursprungseinheit_id gelten im belegten Eigentumsfenster dieser Einheit
am Bewegungsdatum; objektweite Altbewegungen (leer) folgen der bisherigen Objektprüfung.
"""

from datetime import date

from sqlalchemy import Select, and_, case, or_, select
from sqlalchemy.orm import Session

from app.models import Einheit, Immobilie, RuecklageBewegung
from app.zugriff_zeit import eigene_einheitsfenster, eigene_objektfenster


def sichtbare_ruecklagenbewegungen(
    db: Session, benutzer_id: int | None, aktuelle_objekt_ids: Select[tuple[int]] | None,
    aktuelle_einheit_ids: Select[tuple[int]] | None, von: date, bis: date,
):
    b = RuecklageBewegung
    name = Immobilie.name
    bezeichnung = Einheit.bezeichnung
    if aktuelle_objekt_ids is not None:
        name = case((b.ursprungsobjekt_id.in_(aktuelle_objekt_ids), name))
    if aktuelle_einheit_ids is not None:
        bezeichnung = case((b.ursprungseinheit_id.in_(aktuelle_einheit_ids), bezeichnung))
    q = (
        select(b.id, b.ruecklage_id, b.ursprungsobjekt_id.label("immobilie_id"), name.label("objekt"),
               b.ursprungseinheit_id.label("einheit_id"), bezeichnung.label("einheit"),
               b.datum, b.typ, b.betrag)
        .join(Immobilie, Immobilie.id == b.ursprungsobjekt_id)
        .outerjoin(Einheit, Einheit.id == b.ursprungseinheit_id)
        .where(
            b.datum.between(von, bis), b.ursprungsausgabe_id.is_(None), b.ausgabe_id.is_(None),
            or_(and_(b.typ.in_(("einlage", "entnahme")), b.betrag > 0), and_(b.typ == "korrektur", b.betrag != 0)),
        )
    )
    if benutzer_id is None:
        return q

    objektfenster = eigene_objektfenster(db, benutzer_id)
    berechtigt_objekt = select(1).select_from(objektfenster).where(
        objektfenster.c.immobilie_id == b.ursprungsobjekt_id, objektfenster.c.von <= b.datum, objektfenster.c.bis >= b.datum,
    ).correlate(b).exists()
    einheitsfenster = eigene_einheitsfenster(db, benutzer_id)
    berechtigt_einheit = select(1).select_from(einheitsfenster).where(
        einheitsfenster.c.einheit_id == b.ursprungseinheit_id, einheitsfenster.c.von <= b.datum, einheitsfenster.c.bis >= b.datum,
    ).correlate(b).exists()
    return q.where(or_(
        and_(b.ursprungseinheit_id.is_(None), berechtigt_objekt),
        and_(b.ursprungseinheit_id.isnot(None), berechtigt_einheit),
    ))
