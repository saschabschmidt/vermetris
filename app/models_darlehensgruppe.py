"""Darlehensgruppe: ein Bankdarlehen, das mehrere Objekte finanziert.

Jedes Objekt behält ein eigenes Teildarlehen (`Darlehen`, `immobilie_id` bleibt Pflicht). Plan,
Steuer, Berichte und Bestätigungen bleiben je Teildarlehen. Die Gruppe hält je Teildarlehen den
Betrag der Mittelverwendung; daraus rechnet Vermetris die Quoten, nach denen Raten,
Sondertilgungen, Ablösung und Bankabbuchungen auf die Teildarlehen verteilt werden.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, backref, mapped_column, relationship

from app import zeitbasis
from app.geld import Geld
from app.models import Base

if TYPE_CHECKING:
    from app.models import Darlehen


class Darlehensgruppe(Base):
    __tablename__ = "darlehensgruppen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bezeichnung: Mapped[str] = mapped_column(String(200), nullable=False)
    kreditgeber: Mapped[str] = mapped_column(String, nullable=False)
    notiz: Mapped[str | None] = mapped_column(Text)
    # Beleg der Aufteilung (z. B. Kreditvertrag mit Verwendungsnachweis); fehlt er, gilt die Aufteilung als unbelegt.
    dokument_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("dokumente.id", name="fk_darlehensgruppe_dokument", ondelete="SET NULL"), index=True)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())

    mitglieder: Mapped[list[DarlehensgruppeMitglied]] = relationship(
        "DarlehensgruppeMitglied", back_populates="gruppe", order_by="DarlehensgruppeMitglied.id",
        cascade="all, delete-orphan", passive_deletes=True,
    )


class DarlehensgruppeMitglied(Base):
    """Teildarlehen einer Gruppe mit dem Betrag der Mittelverwendung für sein Objekt."""
    __tablename__ = "darlehensgruppe_mitglieder"
    __table_args__ = (
        CheckConstraint("mittelverwendung > 0", name="ck_dgm_mittelverwendung_positiv"),
        UniqueConstraint("darlehen_id", name="uq_dgm_darlehen"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gruppe_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("darlehensgruppen.id", name="fk_dgm_gruppe", ondelete="CASCADE"), nullable=False, index=True)
    darlehen_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("darlehen.id", name="fk_dgm_darlehen", ondelete="CASCADE"), nullable=False)
    mittelverwendung: Mapped[Decimal] = mapped_column(Geld(), nullable=False)

    gruppe: Mapped[Darlehensgruppe] = relationship("Darlehensgruppe", back_populates="mitglieder")
    # Rückverweis nur für das Löschen eines Teildarlehens (Mitgliedschaft fällt mit weg).
    darlehen: Mapped[Darlehen] = relationship(
        "Darlehen",
        backref=backref("gruppenmitgliedschaft", uselist=False, cascade="all, delete-orphan", passive_deletes=True),
    )
