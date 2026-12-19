"""Erfasste Betriebskostenabrechnungen mit Fassungen, Ablösungen und Ausgleichen."""

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.geld import Geld
from app.models import Base

if TYPE_CHECKING:
    from app.models import Einheit, Forderung, Mietvertrag, Zahlung, ZahlungZuordnung


class BetriebskostenAbrechnung(Base):
    __tablename__ = "betriebskosten_abrechnungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietvertraege.id"), nullable=False, index=True)
    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey("einheiten.id"), nullable=False)
    forderung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("forderungen.id"), unique=True)
    von: Mapped[date] = mapped_column(Date, nullable=False)
    bis: Mapped[date] = mapped_column(Date, nullable=False)
    umfang: Mapped[str] = mapped_column(String(20), nullable=False)
    herkunft: Mapped[str] = mapped_column(String(10), nullable=False, default="extern")

    mietvertrag: Mapped["Mietvertrag"] = relationship("Mietvertrag")
    einheit: Mapped["Einheit"] = relationship("Einheit")
    forderung: Mapped["Forderung | None"] = relationship("Forderung")
    fassungen: Mapped[list["BetriebskostenFassung"]] = relationship("BetriebskostenFassung", order_by="BetriebskostenFassung.nummer")
    ausgleiche: Mapped[list["BetriebskostenAusgleich"]] = relationship("BetriebskostenAusgleich", back_populates="abrechnung", order_by="BetriebskostenAusgleich.id")


class BetriebskostenFassung(Base):
    __tablename__ = "betriebskosten_fassungen"
    __table_args__ = (UniqueConstraint("abrechnung_id", "nummer", name="uq_betriebskosten_fassung"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    abrechnung_id: Mapped[int] = mapped_column(Integer, ForeignKey("betriebskosten_abrechnungen.id"), nullable=False, index=True)
    nummer: Mapped[int] = mapped_column(Integer, nullable=False)
    einheiten_ids: Mapped[Any] = mapped_column(JSON, nullable=False)
    nutzung_von: Mapped[date] = mapped_column(Date, nullable=False)
    nutzung_bis: Mapped[date] = mapped_column(Date, nullable=False)
    saldo: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    kosten: Mapped[Decimal | None] = mapped_column(Geld())
    vorauszahlungen: Mapped[Decimal | None] = mapped_column(Geld())
    abrechnungsdatum: Mapped[date | None] = mapped_column(Date)
    versandt_am: Mapped[date | None] = mapped_column(Date)
    zugegangen_am: Mapped[date | None] = mapped_column(Date)
    faellig_am: Mapped[date | None] = mapped_column(Date)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    uebernommen_am: Mapped[datetime | None] = mapped_column(DateTime)
    anschreiben_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"))
    abrechnung_dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"))
    heizkosten_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"))
    zugangsnachweis_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"))
    glasfaser_beleg_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"))
    glasfaser: Mapped[Any | None] = mapped_column(JSON)
    berechnung: Mapped[Any | None] = mapped_column(JSON(none_as_null=True))
    vermieter_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("eigentuemer.id"))
    eigentumsuebergang: Mapped[date | None] = mapped_column(Date)
    eigentumsabschnitte: Mapped[Any | None] = mapped_column(JSON)
    fehlende_belege: Mapped[str | None] = mapped_column(Text)
    pruefvermerk: Mapped[str | None] = mapped_column(Text)
    verspaetungsgrund: Mapped[str | None] = mapped_column(Text)
    nur_zahlungshistorie: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    korrekturgrund: Mapped[str | None] = mapped_column(Text)
    vorschuss_neu: Mapped[Decimal | None] = mapped_column(Geld())
    vorschuss_ab: Mapped[date | None] = mapped_column(Date)
    vorschuss_grund: Mapped[str | None] = mapped_column(Text)
    kondition_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mietkonditionen.id"))
    abloesungen: Mapped[list["BetriebskostenAbloesung"]] = relationship("BetriebskostenAbloesung", back_populates="fassung")
    quellbelege: Mapped[list["BetriebskostenQuellbeleg"]] = relationship("BetriebskostenQuellbeleg", cascade="all, delete-orphan")


class BetriebskostenQuellbeleg(Base):
    __tablename__ = "betriebskosten_quellbelege"
    fassung_id: Mapped[int] = mapped_column(Integer, ForeignKey("betriebskosten_fassungen.id"), primary_key=True)
    dokument_id: Mapped[int] = mapped_column(Integer, ForeignKey("dokumente.id"), primary_key=True, index=True)


class BetriebskostenAbloesung(Base):
    __tablename__ = "betriebskosten_abloesungen"
    __table_args__ = (UniqueConstraint("fassung_id", "forderung_id", name="uq_betriebskosten_abloesung"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fassung_id: Mapped[int] = mapped_column(Integer, ForeignKey("betriebskosten_fassungen.id"), nullable=False)
    forderung_id: Mapped[int] = mapped_column(Integer, ForeignKey("forderungen.id"), nullable=False, index=True)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    wirksam_am: Mapped[date] = mapped_column(Date, nullable=False)
    aufgehoben_am: Mapped[date | None] = mapped_column(Date)

    fassung: Mapped["BetriebskostenFassung"] = relationship("BetriebskostenFassung", back_populates="abloesungen")
    forderung: Mapped["Forderung"] = relationship("Forderung", back_populates="betriebskosten_abloesungen")


class BetriebskostenAusgleich(Base):
    __tablename__ = "betriebskosten_ausgleiche"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    abrechnung_id: Mapped[int] = mapped_column(Integer, ForeignKey("betriebskosten_abrechnungen.id"), nullable=False, index=True)
    art: Mapped[str] = mapped_column(String(20), nullable=False)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # Betrag immer positiv, Richtung steht in art
    zahlung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("zahlungen.id", ondelete="SET NULL"), index=True)
    zuordnung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("zahlung_zuordnungen.id", ondelete="SET NULL"))
    gegen_zahlung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("zahlungen.id", ondelete="SET NULL"))
    gegen_forderung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("forderungen.id"))
    beleg_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"))
    aufrechnungslage_am: Mapped[date | None] = mapped_column(Date)
    notiz: Mapped[str | None] = mapped_column(Text)
    zahlung_erstellt: Mapped[bool] = mapped_column(Boolean, nullable=False)
    aus_bank_gebucht: Mapped[bool] = mapped_column(Boolean, nullable=False)
    urspruengliche_zahlungsart: Mapped[str | None] = mapped_column(String(30))
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    storniert_am: Mapped[datetime | None] = mapped_column(DateTime)
    storno_grund: Mapped[str | None] = mapped_column(Text)

    abrechnung: Mapped["BetriebskostenAbrechnung"] = relationship("BetriebskostenAbrechnung", back_populates="ausgleiche")
    zahlung: Mapped["Zahlung | None"] = relationship("Zahlung", back_populates="betriebskosten_ausgleiche", foreign_keys=[zahlung_id])
    zuordnung: Mapped["ZahlungZuordnung | None"] = relationship("ZahlungZuordnung")
