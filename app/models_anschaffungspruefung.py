"""Belegte Grundlagen und Kostenpositionen für die Prüfung nach § 6 Abs. 1 Nr. 1a EStG."""

from sqlalchemy import Column, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.geld import Geld
from app.models import Base


class Anschaffungspruefung(Base):
    __tablename__ = "anschaffungspruefungen"
    __table_args__ = (UniqueConstraint("erwerb_id", "einheit_id", name="uq_anschaffungspruefung_erwerb_einheit"),)

    id = Column(Integer, primary_key=True)
    erwerb_id = Column(Integer, ForeignKey("erwerbe.id"), nullable=False, index=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id"), nullable=False, index=True)
    gebaeudeanschaffung = Column(Geld())
    stichtag = Column(Date)
    beginnart = Column(String(14))
    beleg_id = Column(Integer, ForeignKey("dokumente.id"))
    grundlage = Column(Text())

    positionen = relationship("AnschaffungspruefungPosition", order_by="AnschaffungspruefungPosition.id")


class AnschaffungspruefungPosition(Base):
    __tablename__ = "anschaffungspruefung_positionen"
    __table_args__ = (
        UniqueConstraint("pruefung_id", "beleg_id", "belegstellen_schluessel", name="uq_anschaffungspruefung_belegstelle"),
        UniqueConstraint("pruefung_id", "ausgabe_position_id", name="uq_anschaffungspruefung_ausgabe"),
    )

    id = Column(Integer, primary_key=True)
    pruefung_id = Column(Integer, ForeignKey("anschaffungspruefungen.id"), nullable=False, index=True)
    bezeichnung = Column(String(240), nullable=False)
    quelle = Column(String(12), nullable=False)
    einstufung = Column(String(30), nullable=False)
    begruendung = Column(Text())
    beleg_id = Column(Integer, ForeignKey("dokumente.id"))
    belegstelle = Column(String(160))
    belegstellen_schluessel = Column(String(64))
    ausgabe_position_id = Column(Integer, ForeignKey("ausgabe_positionen.id", ondelete="SET NULL"))
    leistung_von = Column(Date)
    leistung_bis = Column(Date)
    nettoanteil = Column(Geld())
    umsatzsteueranteil = Column(Geld())
    erstattung_netto = Column(Geld())
    teilleistung_netto = Column(Geld())
    teilerstattung_netto = Column(Geld())
    abgrenzung = Column(Text())
    mittelherkunft = Column(String(20))
    verausgabt_am = Column(Date)
