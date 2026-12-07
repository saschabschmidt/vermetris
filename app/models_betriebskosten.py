"""Erfasste Betriebskostenabrechnungen mit Fassungen, Ablösungen und Ausgleichen."""

from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.geld import Geld
from app.models import Base


class BetriebskostenAbrechnung(Base):
    __tablename__ = "betriebskosten_abrechnungen"
    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id"), nullable=False, index=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id"), nullable=False)
    forderung_id = Column(Integer, ForeignKey("forderungen.id"), unique=True)
    von = Column(Date, nullable=False)
    bis = Column(Date, nullable=False)
    umfang = Column(String(20), nullable=False)
    herkunft = Column(String(10), nullable=False, default="extern")

    mietvertrag = relationship("Mietvertrag")
    einheit = relationship("Einheit")
    forderung = relationship("Forderung")
    fassungen = relationship("BetriebskostenFassung", order_by="BetriebskostenFassung.nummer")
    ausgleiche = relationship("BetriebskostenAusgleich", back_populates="abrechnung", order_by="BetriebskostenAusgleich.id")


class BetriebskostenFassung(Base):
    __tablename__ = "betriebskosten_fassungen"
    __table_args__ = (UniqueConstraint("abrechnung_id", "nummer", name="uq_betriebskosten_fassung"),)
    id = Column(Integer, primary_key=True)
    abrechnung_id = Column(Integer, ForeignKey("betriebskosten_abrechnungen.id"), nullable=False, index=True)
    nummer = Column(Integer, nullable=False)
    einheiten_ids = Column(JSON, nullable=False)
    nutzung_von = Column(Date, nullable=False)
    nutzung_bis = Column(Date, nullable=False)
    saldo = Column(Geld(), nullable=False)
    kosten = Column(Geld())
    vorauszahlungen = Column(Geld())
    abrechnungsdatum = Column(Date)
    versandt_am = Column(Date)
    zugegangen_am = Column(Date)
    faellig_am = Column(Date)
    erstellt_am = Column(DateTime, nullable=False)
    uebernommen_am = Column(DateTime)
    anschreiben_id = Column(Integer, ForeignKey("dokumente.id"))
    abrechnung_dokument_id = Column(Integer, ForeignKey("dokumente.id"))
    heizkosten_id = Column(Integer, ForeignKey("dokumente.id"))
    zugangsnachweis_id = Column(Integer, ForeignKey("dokumente.id"))
    glasfaser_beleg_id = Column(Integer, ForeignKey("dokumente.id"))
    glasfaser = Column(JSON)
    berechnung = Column(JSON(none_as_null=True))
    vermieter_id = Column(Integer, ForeignKey("eigentuemer.id"))
    eigentumsuebergang = Column(Date)
    eigentumsabschnitte = Column(JSON)
    fehlende_belege = Column(Text)
    pruefvermerk = Column(Text)
    verspaetungsgrund = Column(Text)
    nur_zahlungshistorie = Column(Boolean, nullable=False, default=False)
    korrekturgrund = Column(Text)
    vorschuss_neu = Column(Geld())
    vorschuss_ab = Column(Date)
    vorschuss_grund = Column(Text)
    kondition_id = Column(Integer, ForeignKey("mietkonditionen.id"))
    abloesungen = relationship("BetriebskostenAbloesung", back_populates="fassung")
    quellbelege = relationship("BetriebskostenQuellbeleg", cascade="all, delete-orphan")


class BetriebskostenQuellbeleg(Base):
    __tablename__ = "betriebskosten_quellbelege"
    fassung_id = Column(Integer, ForeignKey("betriebskosten_fassungen.id"), primary_key=True)
    dokument_id = Column(Integer, ForeignKey("dokumente.id"), primary_key=True, index=True)


class BetriebskostenAbloesung(Base):
    __tablename__ = "betriebskosten_abloesungen"
    __table_args__ = (UniqueConstraint("fassung_id", "forderung_id", name="uq_betriebskosten_abloesung"),)
    id = Column(Integer, primary_key=True)
    fassung_id = Column(Integer, ForeignKey("betriebskosten_fassungen.id"), nullable=False)
    forderung_id = Column(Integer, ForeignKey("forderungen.id"), nullable=False, index=True)
    betrag = Column(Geld(), nullable=False)
    wirksam_am = Column(Date, nullable=False)
    aufgehoben_am = Column(Date)

    fassung = relationship("BetriebskostenFassung", back_populates="abloesungen")
    forderung = relationship("Forderung", back_populates="betriebskosten_abloesungen")


class BetriebskostenAusgleich(Base):
    __tablename__ = "betriebskosten_ausgleiche"
    id = Column(Integer, primary_key=True)
    abrechnung_id = Column(Integer, ForeignKey("betriebskosten_abrechnungen.id"), nullable=False, index=True)
    art = Column(String(20), nullable=False)
    datum = Column(Date, nullable=False)
    betrag = Column(Geld(), nullable=False)  # Betrag immer positiv, Richtung steht in art
    zahlung_id = Column(Integer, ForeignKey("zahlungen.id", ondelete="SET NULL"), index=True)
    zuordnung_id = Column(Integer, ForeignKey("zahlung_zuordnungen.id", ondelete="SET NULL"))
    gegen_zahlung_id = Column(Integer, ForeignKey("zahlungen.id", ondelete="SET NULL"))
    gegen_forderung_id = Column(Integer, ForeignKey("forderungen.id"))
    beleg_id = Column(Integer, ForeignKey("dokumente.id"))
    aufrechnungslage_am = Column(Date)
    notiz = Column(Text)
    zahlung_erstellt = Column(Boolean, nullable=False)
    aus_bank_gebucht = Column(Boolean, nullable=False)
    urspruengliche_zahlungsart = Column(String(30))
    erstellt_am = Column(DateTime, nullable=False)
    storniert_am = Column(DateTime)
    storno_grund = Column(Text)

    abrechnung = relationship("BetriebskostenAbrechnung", back_populates="ausgleiche")
    zahlung = relationship("Zahlung", back_populates="betriebskosten_ausgleiche", foreign_keys=[zahlung_id])
    zuordnung = relationship("ZahlungZuordnung")
