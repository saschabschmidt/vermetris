"""Tilgungsersatz: Vertrag, aus dem ein Darlehen am Ende abgelöst wird (z. B. eine Rentenversicherung).

Die Beiträge tilgen nicht: Restschuld und Beleihung des Darlehens bleiben unverändert, der Vertragswert
steht daneben. Beiträge und Auszahlung sind Geldfluss, aber weder Ausgabe noch Einnahme der Anlage V.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.geld import Geld
from app.models import Base

if TYPE_CHECKING:
    from app.models import Darlehen


class Tilgungsersatz(Base):
    __tablename__ = "tilgungsersatz"
    __table_args__ = (CheckConstraint("beitrag > 0", name="ck_tilgungsersatz_beitrag_positiv"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    darlehen_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("darlehen.id", name="fk_tilgungsersatz_darlehen", ondelete="CASCADE"), nullable=False, index=True)
    art: Mapped[str] = mapped_column(String(30), nullable=False)  # rentenversicherung | lebensversicherung | sonstiges
    anbieter: Mapped[str] = mapped_column(String(200), nullable=False)
    vertragsnummer: Mapped[str | None] = mapped_column(String(100))
    # Vereinbarter Beitrag: nur für Vorschläge, das Nachtragen und die Szenarien. Im Ist zählen die Zahlungen.
    beitrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    turnus: Mapped[str] = mapped_column(String(20), nullable=False)  # monatlich | vierteljaehrlich | halbjaehrlich | jaehrlich
    beitrag_ab: Mapped[date] = mapped_column(Date, nullable=False)  # erster Beitrag
    beitrag_bis: Mapped[date | None] = mapped_column(Date)  # letzter Beitrag; leer = bis zur Auszahlung
    eingezahlt_vorher: Mapped[Decimal] = mapped_column(Geld(), nullable=False, default=Decimal("0.00"))  # Summe vor den erfassten Beiträgen
    auszahlung_am: Mapped[date | None] = mapped_column(Date)
    erwartete_auszahlung: Mapped[Decimal | None] = mapped_column(Geld())
    notiz: Mapped[str | None] = mapped_column(Text)

    darlehen: Mapped[Darlehen] = relationship("Darlehen", back_populates="tilgungsersatz")
    zahlungen: Mapped[list[TilgungsersatzZahlung]] = relationship(
        "TilgungsersatzZahlung", back_populates="vertrag", cascade="all, delete-orphan", passive_deletes=True,
        order_by="TilgungsersatzZahlung.datum, TilgungsersatzZahlung.id")
    werte: Mapped[list[TilgungsersatzWert]] = relationship(
        "TilgungsersatzWert", back_populates="vertrag", cascade="all, delete-orphan", passive_deletes=True,
        order_by="TilgungsersatzWert.datum")


class TilgungsersatzZahlung(Base):
    """Gezahlter Beitrag, erstatteter Beitrag (z. B. Lastschriftrückgabe) oder Auszahlung; Betrag immer positiv."""
    __tablename__ = "tilgungsersatz_zahlungen"
    __table_args__ = (CheckConstraint("betrag > 0", name="ck_tilgungsersatz_zahlung_positiv"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tilgungsersatz_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tilgungsersatz.id", name="fk_tilgungsersatz_zahlung", ondelete="CASCADE"), nullable=False, index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    art: Mapped[str] = mapped_column(String(20), nullable=False)  # beitrag | erstattung | auszahlung
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    notiz: Mapped[str | None] = mapped_column(Text)

    vertrag: Mapped[Tilgungsersatz] = relationship("Tilgungsersatz", back_populates="zahlungen")


class TilgungsersatzWert(Base):
    """Vertragswert laut Standmitteilung."""
    __tablename__ = "tilgungsersatz_werte"
    __table_args__ = (UniqueConstraint("tilgungsersatz_id", "datum", name="uq_tilgungsersatz_wert_datum"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tilgungsersatz_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tilgungsersatz.id", name="fk_tilgungsersatz_wert", ondelete="CASCADE"), nullable=False, index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    wert: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    notiz: Mapped[str | None] = mapped_column(Text)

    vertrag: Mapped[Tilgungsersatz] = relationship("Tilgungsersatz", back_populates="werte")
