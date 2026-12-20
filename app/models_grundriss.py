"""Digitale Grundrisse: eine Fassung je Einheit und Stichtag.

Das Modell (Format vermetris-grundriss) wird als Ganzes gelesen und geschrieben und liegt deshalb
in einer JSON-Spalte. Die berechnete Wohnfläche wird beim Speichern gespiegelt, damit Listen nicht
jedes Modell auswerten müssen. Eine Fassung gilt ab `gueltig_ab` bis zur nächsten Fassung; ein
Umbau wird als neue Fassung erfasst, der alte Stand bleibt erhalten.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app import zeitbasis
from app.models import Base


class Grundriss(Base):
    __tablename__ = "grundrisse"
    __table_args__ = (
        UniqueConstraint("einheit_id", "gueltig_ab", name="uq_grundrisse_einheit_gueltig_ab"),
        CheckConstraint("status IN ('entwurf', 'geprueft')", name="ck_grundrisse_status"),
        CheckConstraint("faktor_aussenflaechen IN (0.25, 0.5)", name="ck_grundrisse_faktor_aussenflaechen"),
        CheckConstraint("flaechenabgleich IN ('uebernommen', 'behalten')", name="ck_grundrisse_flaechenabgleich"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    einheit_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("einheiten.id", name="fk_grundrisse_einheit", ondelete="CASCADE"), nullable=False, index=True)
    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False)
    bezeichnung: Mapped[str | None] = mapped_column(String(200))
    modell: Mapped[Any] = mapped_column(JSON, nullable=False)
    format_version: Mapped[str] = mapped_column(String(10), nullable=False)
    # Balkone, Loggien, Terrassen und Dachgärten: in der Regel zu einem Viertel, höchstens zur Hälfte.
    faktor_aussenflaechen: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal("0.25"))
    wohnflaeche_berechnet: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="entwurf")
    # Entscheidung zur Fläche der Einheit: berechnete Fläche übernommen oder bisherige behalten.
    # Leer = noch offen; eine inhaltliche Änderung der Fassung setzt sie zurück.
    flaechenabgleich: Mapped[str | None] = mapped_column(String(12))
    flaechenabgleich_am: Mapped[datetime | None] = mapped_column(DateTime)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())
    geaendert_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())


class MassnahmeRaum(Base):
    """Zuordnung einer Maßnahme zu Räumen eines Grundrisses.

    Die Fassung wird mitgespeichert, damit die Zuordnung auch nach einem Umbau lesbar bleibt. Der Raum
    ist die ID aus dem Modell der Fassung. Rechnungen hängen an der Maßnahme und haben keine eigene
    Raumzuordnung.
    """
    __tablename__ = "massnahme_raeume"
    __table_args__ = (
        UniqueConstraint("massnahme_id", "grundriss_id", "raum_id", name="uq_massnahme_raeume"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    massnahme_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("massnahmen.id", name="fk_massnahme_raeume_massnahme", ondelete="CASCADE"), nullable=False, index=True)
    grundriss_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("grundrisse.id", name="fk_massnahme_raeume_grundriss", ondelete="CASCADE"), nullable=False, index=True)
    raum_id: Mapped[str] = mapped_column(String(40), nullable=False)
