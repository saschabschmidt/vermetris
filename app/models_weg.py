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
