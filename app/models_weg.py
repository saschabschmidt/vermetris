"""WEG-Jahresabrechnung: Einzelabrechnung einer Einheit je Wirtschaftsjahr.

Die Positionen tragen die Gesamtkosten der WEG mit Schlüssel und den Anteil der Einheit. Betriebskosten-
abrechnungen der Mieter übernehmen die umlagefähigen Positionen als Kopie; der Wirtschaftsplan wird daraus
vorbelegt.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import zeitbasis
from app.geld import Geld
from app.models import Base

if TYPE_CHECKING:
    from app.models import Einheit


class WegAbrechnung(Base):
    __tablename__ = "weg_abrechnungen"
    __table_args__ = (
        UniqueConstraint("einheit_id", "von", name="uq_weg_abrechnung_einheit_von"),
        CheckConstraint("bis >= von", name="ck_weg_abrechnung_zeitraum"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey("einheiten.id"), nullable=False, index=True)
    von: Mapped[date] = mapped_column(Date, nullable=False)
    bis: Mapped[date] = mapped_column(Date, nullable=False)
    beschluss_am: Mapped[date | None] = mapped_column(Date)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"), index=True)
    # Hausgeld-Vorschüsse laut Wirtschaftsplan für den Zeitraum (Soll) einschließlich Rücklagenanteil, Grundlage der Abrechnungsspitze
    vorschuesse_soll: Mapped[Decimal | None] = mapped_column(Geld())
    ruecklage_zufuehrung: Mapped[Decimal | None] = mapped_column(Geld())
    # Entnahme aus der Erhaltungsrücklage für Erhaltung, Anteil der Einheit
    ruecklage_entnahme_erhaltung: Mapped[Decimal | None] = mapped_column(Geld())
    # Die aus der Rücklage finanzierten Kosten stehen in den Positionen; dann gleicht die Entnahme sie in der Spitze aus.
    # Sonst ist sie verteilungsneutral und wirkt nicht auf die Spitze.
    entnahme_in_positionen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    ruecklage_anteil_ende: Mapped[Decimal | None] = mapped_column(Geld())
    bemerkung: Mapped[str | None] = mapped_column(Text)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())
    # Als Ausgabe gebuchte Abrechnungsspitze (Nachzahlung oder Erstattung an die WEG)
    spitze_ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", name="fk_weg_abrechnung_spitze_ausgabe", ondelete="SET NULL"), index=True)

    einheit: Mapped["Einheit"] = relationship("Einheit")
    positionen: Mapped[list["WegAbrechnungPosition"]] = relationship("WegAbrechnungPosition", back_populates="abrechnung", cascade="all, delete-orphan",
                              order_by="WegAbrechnungPosition.nummer")


class WegAbrechnungPosition(Base):
    __tablename__ = "weg_abrechnung_positionen"
    __table_args__ = (UniqueConstraint("abrechnung_id", "nummer", name="uq_weg_abrechnung_position_nummer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    abrechnung_id: Mapped[int] = mapped_column(Integer, ForeignKey("weg_abrechnungen.id", ondelete="CASCADE"), nullable=False, index=True)
    nummer: Mapped[int] = mapped_column(Integer, nullable=False)
    kategorie: Mapped[str] = mapped_column(String, nullable=False)
    bezeichnung: Mapped[str] = mapped_column(String, nullable=False)
    belegstelle: Mapped[str] = mapped_column(String, nullable=False)
    gesamt: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    schluessel: Mapped[str | None] = mapped_column(String)
    zaehler: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    nenner: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    anteil: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    umlagefaehig: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    abrechnung: Mapped["WegAbrechnung"] = relationship("WegAbrechnung", back_populates="positionen")


class Wirtschaftsplan(Base):
    """Wirtschaftsplan der WEG für eine Einheit ab einem Datum.

    Beim Anlegen endet die bisherige monatliche Hausgeld-Serie der Einheit, eine neue Serie mit den drei
    Hausgeldanteilen (umlagefähig, nicht umlagefähig, Rücklage) beginnt. Die Monatsbeträge der alten Serie
    und die Zahl der schon erfassten Monate ab dem Gültigkeitsdatum bleiben für den Ausgleich gespeichert.
    Wird ein Plan rückwirkend zum selben Datum neu beschlossen, entsteht eine weitere Fassung; es gilt die höchste.
    """
    __tablename__ = "wirtschaftsplaene"
    __table_args__ = (UniqueConstraint("einheit_id", "gueltig_ab", "fassung", name="uq_wirtschaftsplan_einheit_ab_fassung"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey("einheiten.id"), nullable=False, index=True)
    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False)
    fassung: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    beschluss_am: Mapped[date | None] = mapped_column(Date)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id"), index=True)
    weg_abrechnung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("weg_abrechnungen.id", ondelete="SET NULL"), index=True)
    hausgeld_monat: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    ruecklage_jahr: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    bemerkung: Mapped[str | None] = mapped_column(Text)
    kosten_vorlage_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("kosten_vorlagen.id", ondelete="SET NULL"), index=True)
    vorgaenger_vorlage_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("kosten_vorlagen.id", ondelete="SET NULL"), index=True)
    # Serienende der Vorgängerserie vor dem Anlegen; beim Löschen des Plans wird es wiederhergestellt
    vorgaenger_ende_alt: Mapped[date | None] = mapped_column(Date)
    # Beim Anlegen gesetztes Serienende; nur wenn es noch gilt, stellt das Löschen das alte Ende wieder her
    vorgaenger_ende_neu: Mapped[date | None] = mapped_column(Date)
    # Ausgleich: erfasste Monate ab gueltig_ab zum alten Betrag und dessen Anteile je Monat
    ausgleich_monate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alt_umlagefaehig: Mapped[Decimal | None] = mapped_column(Geld())
    alt_nicht_umlagefaehig: Mapped[Decimal | None] = mapped_column(Geld())
    alt_ruecklage: Mapped[Decimal | None] = mapped_column(Geld())
    # Als Ausgabe gebuchter Ausgleich für die zum alten Betrag erfassten Monate
    ausgleich_ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", name="fk_wirtschaftsplan_ausgleich_ausgabe", ondelete="SET NULL"), index=True)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())

    positionen: Mapped[list["WirtschaftsplanPosition"]] = relationship("WirtschaftsplanPosition", back_populates="plan", cascade="all, delete-orphan",
                              order_by="WirtschaftsplanPosition.nummer")


class WirtschaftsplanPosition(Base):
    __tablename__ = "wirtschaftsplan_positionen"
    __table_args__ = (UniqueConstraint("plan_id", "nummer", name="uq_wirtschaftsplan_position_nummer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(Integer, ForeignKey("wirtschaftsplaene.id", ondelete="CASCADE"), nullable=False, index=True)
    nummer: Mapped[int] = mapped_column(Integer, nullable=False)
    kategorie: Mapped[str] = mapped_column(String, nullable=False)
    bezeichnung: Mapped[str] = mapped_column(String, nullable=False)
    # Jahresbetrag laut Plan, Anteil der Einheit
    jahresbetrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    umlagefaehig: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    plan: Mapped["Wirtschaftsplan"] = relationship("Wirtschaftsplan", back_populates="positionen")
