"""Belegte Grundlagen und Kostenpositionen für die Prüfung nach § 6 Abs. 1 Nr. 1a EStG."""

from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.geld import Geld
from app.models import Base


class Anschaffungspruefung(Base):
    __tablename__ = "anschaffungspruefungen"
    __table_args__ = (UniqueConstraint("erwerb_id", "einheit_id", name="uq_anschaffungspruefung_erwerb_einheit"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    erwerb_id: Mapped[int] = mapped_column(Integer, ForeignKey("erwerbe.id"), nullable=False, index=True)
    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey("einheiten.id"), nullable=False, index=True)
    gebaeudeanschaffung: Mapped[Decimal | None] = mapped_column(Geld())
    stichtag: Mapped[date | None] = mapped_column(Date)
    beginnart: Mapped[str | None] = mapped_column(String(14))
    beleg_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"))
    grundlage: Mapped[str | None] = mapped_column(Text())

    positionen: Mapped[list["AnschaffungspruefungPosition"]] = relationship("AnschaffungspruefungPosition", order_by="AnschaffungspruefungPosition.id")


class AnschaffungspruefungPosition(Base):
    __tablename__ = "anschaffungspruefung_positionen"
    __table_args__ = (
        UniqueConstraint("pruefung_id", "beleg_id", "belegstellen_schluessel", name="uq_anschaffungspruefung_belegstelle"),
        UniqueConstraint("pruefung_id", "ausgabe_position_id", name="uq_anschaffungspruefung_ausgabe"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pruefung_id: Mapped[int] = mapped_column(Integer, ForeignKey("anschaffungspruefungen.id"), nullable=False, index=True)
    bezeichnung: Mapped[str] = mapped_column(String(240), nullable=False)
    quelle: Mapped[str] = mapped_column(String(12), nullable=False)
    einstufung: Mapped[str] = mapped_column(String(30), nullable=False)
    begruendung: Mapped[str | None] = mapped_column(Text())
    beleg_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"))
    belegstelle: Mapped[str | None] = mapped_column(String(160))
    belegstellen_schluessel: Mapped[str | None] = mapped_column(String(64))
    ausgabe_position_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgabe_positionen.id", ondelete="SET NULL"))
    leistung_von: Mapped[date | None] = mapped_column(Date)
    leistung_bis: Mapped[date | None] = mapped_column(Date)
    nettoanteil: Mapped[Decimal | None] = mapped_column(Geld())
    umsatzsteueranteil: Mapped[Decimal | None] = mapped_column(Geld())
    erstattung_netto: Mapped[Decimal | None] = mapped_column(Geld())
    teilleistung_netto: Mapped[Decimal | None] = mapped_column(Geld())
    teilerstattung_netto: Mapped[Decimal | None] = mapped_column(Geld())
    abgrenzung: Mapped[str | None] = mapped_column(Text())
    mittelherkunft: Mapped[str | None] = mapped_column(String(20))
    verausgabt_am: Mapped[date | None] = mapped_column(Date)
