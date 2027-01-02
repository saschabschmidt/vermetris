"""Checkliste der Unterlagen für die Bank und Angaben des Energieausweises."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class Energieausweis(Base):
    """Angaben des geltenden Energieausweises eines Hauses; die Datei liegt in den Dokumenten des Objekts."""
    __tablename__ = "energieausweise"
    immobilie_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("immobilien.id", name="fk_energieausweise_immobilie", ondelete="CASCADE"), primary_key=True)
    art: Mapped[str | None] = mapped_column(String(10))  # bedarf | verbrauch
    kennwert: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))  # Endenergie in kWh je m² Gebäudenutzfläche und Jahr
    klasse: Mapped[str | None] = mapped_column(String(2))  # A+ bis H bei Wohngebäuden, A bis G bei Nichtwohngebäuden
    energietraeger: Mapped[str | None] = mapped_column(String(100))
    ausgestellt_am: Mapped[date | None] = mapped_column(Date)
    gueltig_bis: Mapped[date | None] = mapped_column(Date)


class UnterlageAbwahl(Base):
    """Unterlage, die für ein Haus, einen Erwerb oder eine Einheit nicht gebraucht wird."""
    __tablename__ = "bankunterlagen_abwahl"
    __table_args__ = (
        CheckConstraint("(immobilie_id IS NOT NULL) + (erwerb_id IS NOT NULL) + (einheit_id IS NOT NULL) = 1", name="ck_bankunterlagen_abwahl_ziel"),
        UniqueConstraint("art", "immobilie_id", name="uq_bankunterlagen_abwahl_immobilie"),
        UniqueConstraint("art", "erwerb_id", name="uq_bankunterlagen_abwahl_erwerb"),
        UniqueConstraint("art", "einheit_id", name="uq_bankunterlagen_abwahl_einheit"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    art: Mapped[str] = mapped_column(String(30), nullable=False)
    immobilie_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("immobilien.id", name="fk_bankunterlagen_abwahl_immobilie", ondelete="CASCADE"), index=True)
    erwerb_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("erwerbe.id", name="fk_bankunterlagen_abwahl_erwerb", ondelete="CASCADE"), index=True)
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_bankunterlagen_abwahl_einheit", ondelete="CASCADE"), index=True)


class UnterlageFrist(Base):
    """Eigene Frist einer Unterlage; ohne Eintrag gilt die Vorgabe der Checkliste."""
    __tablename__ = "bankunterlagen_fristen"
    art: Mapped[str] = mapped_column(String(30), primary_key=True)
    monate: Mapped[int] = mapped_column(Integer, nullable=False)
