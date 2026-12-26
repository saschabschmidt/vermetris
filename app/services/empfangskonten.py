"""Vertraglich vorgesehenes Empfangskonto der Miete an einem Tag."""

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models_extensions import Bankkonto, MietvertragEmpfangskonto


def empfangskonto_am(db: Session, vertrag_id: int, tag: date) -> Bankkonto | None:
    z = db.scalar(select(MietvertragEmpfangskonto).where(
        MietvertragEmpfangskonto.mietvertrag_id == vertrag_id,
        MietvertragEmpfangskonto.gueltig_ab <= tag,
        or_(MietvertragEmpfangskonto.gueltig_bis.is_(None), MietvertragEmpfangskonto.gueltig_bis >= tag),
    ))
    return z.bankkonto if z is not None else None
