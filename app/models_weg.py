"""WEG-Jahresabrechnung: Einzelabrechnung einer Einheit je Wirtschaftsjahr (15.12.2026).

Die Positionen tragen die Gesamtkosten der WEG mit Schlüssel und den Anteil der Einheit. Betriebskosten-
abrechnungen der Mieter übernehmen die umlagefähigen Positionen als Kopie; der Wirtschaftsplan wird daraus
vorbelegt.
"""
from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app import zeitbasis
from app.geld import Geld
from app.models import Base


class WegAbrechnung(Base):
    __tablename__ = "weg_abrechnungen"
    __table_args__ = (
        UniqueConstraint("einheit_id", "von", name="uq_weg_abrechnung_einheit_von"),
        CheckConstraint("bis >= von", name="ck_weg_abrechnung_zeitraum"),
    )

    id = Column(Integer, primary_key=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id"), nullable=False, index=True)
    von = Column(Date, nullable=False)
    bis = Column(Date, nullable=False)
    beschluss_am = Column(Date)
    dokument_id = Column(Integer, ForeignKey("dokumente.id"), index=True)
    # Hausgeld-Vorschüsse laut Wirtschaftsplan für den Zeitraum (Soll), Grundlage der Abrechnungsspitze
    vorschuesse_soll = Column(Geld())
    ruecklage_zufuehrung = Column(Geld())
    ruecklage_entnahme_erhaltung = Column(Geld())
    ruecklage_anteil_ende = Column(Geld())
    bemerkung = Column(Text)
    erstellt_am = Column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())
    # Als Ausgabe gebuchte Abrechnungsspitze (Nachzahlung oder Erstattung an die WEG)
    spitze_ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", name="fk_weg_abrechnung_spitze_ausgabe", ondelete="SET NULL"), index=True)

    einheit = relationship("Einheit")
    positionen = relationship("WegAbrechnungPosition", back_populates="abrechnung", cascade="all, delete-orphan",
                              order_by="WegAbrechnungPosition.nummer")


class WegAbrechnungPosition(Base):
    __tablename__ = "weg_abrechnung_positionen"
    __table_args__ = (UniqueConstraint("abrechnung_id", "nummer", name="uq_weg_abrechnung_position_nummer"),)

    id = Column(Integer, primary_key=True)
    abrechnung_id = Column(Integer, ForeignKey("weg_abrechnungen.id", ondelete="CASCADE"), nullable=False, index=True)
    nummer = Column(Integer, nullable=False)
    kategorie = Column(String, nullable=False)
    bezeichnung = Column(String, nullable=False)
    belegstelle = Column(String, nullable=False)
    gesamt = Column(Geld(), nullable=False)
    schluessel = Column(String)
    zaehler = Column(Numeric(18, 6))
    nenner = Column(Numeric(18, 6))
    anteil = Column(Geld(), nullable=False)
    umlagefaehig = Column(Boolean, nullable=False, default=False)

    abrechnung = relationship("WegAbrechnung", back_populates="positionen")


class Wirtschaftsplan(Base):
    """Wirtschaftsplan der WEG für eine Einheit ab einem Datum (15.12.2026).

    Beim Anlegen endet die bisherige monatliche Hausgeld-Serie der Einheit, eine neue Serie mit den drei
    Hausgeldanteilen (umlagefähig, nicht umlagefähig, Rücklage) beginnt. Die Monatsbeträge der alten Serie
    und die Zahl der schon erfassten Monate ab dem Gültigkeitsdatum bleiben für den Ausgleich gespeichert.
    """
    __tablename__ = "wirtschaftsplaene"
    __table_args__ = (UniqueConstraint("einheit_id", "gueltig_ab", name="uq_wirtschaftsplan_einheit_ab"),)

    id = Column(Integer, primary_key=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id"), nullable=False, index=True)
    gueltig_ab = Column(Date, nullable=False)
    beschluss_am = Column(Date)
    dokument_id = Column(Integer, ForeignKey("dokumente.id"), index=True)
    weg_abrechnung_id = Column(Integer, ForeignKey("weg_abrechnungen.id", ondelete="SET NULL"), index=True)
    hausgeld_monat = Column(Geld(), nullable=False)
    ruecklage_jahr = Column(Geld(), nullable=False)
    bemerkung = Column(Text)
    kosten_vorlage_id = Column(Integer, ForeignKey("kosten_vorlagen.id", ondelete="SET NULL"), index=True)
    vorgaenger_vorlage_id = Column(Integer, ForeignKey("kosten_vorlagen.id", ondelete="SET NULL"), index=True)
    # Serienende der Vorgängerserie vor dem Anlegen; beim Löschen des Plans wird es wiederhergestellt
    vorgaenger_ende_alt = Column(Date)
    # Beim Anlegen gesetztes Serienende; nur wenn es noch gilt, stellt das Löschen das alte Ende wieder her
    vorgaenger_ende_neu = Column(Date)
    # Ausgleich: erfasste Monate ab gueltig_ab zum alten Betrag und dessen Anteile je Monat
    ausgleich_monate = Column(Integer, nullable=False, default=0)
    alt_umlagefaehig = Column(Geld())
    alt_nicht_umlagefaehig = Column(Geld())
    alt_ruecklage = Column(Geld())
    # Als Ausgabe gebuchter Ausgleich für die zum alten Betrag erfassten Monate
    ausgleich_ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", name="fk_wirtschaftsplan_ausgleich_ausgabe", ondelete="SET NULL"), index=True)
    erstellt_am = Column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())

    positionen = relationship("WirtschaftsplanPosition", back_populates="plan", cascade="all, delete-orphan",
                              order_by="WirtschaftsplanPosition.nummer")


class WirtschaftsplanPosition(Base):
    __tablename__ = "wirtschaftsplan_positionen"
    __table_args__ = (UniqueConstraint("plan_id", "nummer", name="uq_wirtschaftsplan_position_nummer"),)

    id = Column(Integer, primary_key=True)
    plan_id = Column(Integer, ForeignKey("wirtschaftsplaene.id", ondelete="CASCADE"), nullable=False, index=True)
    nummer = Column(Integer, nullable=False)
    kategorie = Column(String, nullable=False)
    bezeichnung = Column(String, nullable=False)
    # Jahresbetrag laut Plan, Anteil der Einheit
    jahresbetrag = Column(Geld(), nullable=False)
    umlagefaehig = Column(Boolean, nullable=False, default=False)

    plan = relationship("Wirtschaftsplan", back_populates="positionen")
