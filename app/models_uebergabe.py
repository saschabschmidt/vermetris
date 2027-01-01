"""Übergabe einer Mietsache beim Ein- oder Auszug: Protokoll, Fotos und Nachträge; dazu die Zähler je Einheit.

Was vor Ort festgehalten wird (Räume, Schlüssel, Zählerstände, offene Punkte), wird als Ganzes gelesen
und geschrieben und liegt deshalb wie beim Grundriss in einer JSON-Spalte (Form: ``UebergabeInhalt`` in
app/schemas_uebergabe.py). Nach dem Abschließen ändert sich der Inhalt nicht mehr; was später auffällt,
kommt als Nachtrag mit Datum dazu.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app import zeitbasis
from app.models import Base, Mietvertrag
from app.models_extensions import Dokument


class Uebergabe(Base):
    __tablename__ = "uebergaben"
    __table_args__ = (
        CheckConstraint("art IN ('einzug', 'auszug')", name="ck_uebergaben_art"),
        CheckConstraint("status IN ('entwurf', 'abgeschlossen')", name="ck_uebergaben_status"),
        CheckConstraint("unterschrift IN ('offen', 'beide', 'verweigert', 'nicht_erschienen')", name="ck_uebergaben_unterschrift"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("mietvertraege.id", name="fk_uebergaben_mietvertrag"), nullable=False, index=True)
    art: Mapped[str] = mapped_column(String(10), nullable=False)
    # Aus einem alten Protokoll übertragen; Räume, die es nicht erwähnt, brauchen dann keine Angabe.
    nachgetragen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    status: Mapped[str] = mapped_column(String(15), nullable=False, default="entwurf")
    termin_am: Mapped[date | None] = mapped_column(Date)
    termin_uhrzeit: Mapped[str | None] = mapped_column(String(5))  # „14:30“
    # Tag, an dem die Schlüssel den Besitzer wechselten; beim Auszug beginnt damit die Frist des § 548 BGB,
    # unabhängig vom Vertragsende.
    uebergeben_am: Mapped[date | None] = mapped_column(Date)
    unterschrift: Mapped[str] = mapped_column(String(20), nullable=False, default="offen")
    unterschrift_notiz: Mapped[str | None] = mapped_column(Text)  # z. B. Zeugen bei verweigerter Unterschrift
    inhalt: Mapped[Any] = mapped_column(JSON, nullable=False)
    notiz: Mapped[str | None] = mapped_column(Text)  # nur intern, steht nie im Protokoll
    protokoll_dokument_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("dokumente.id", name="fk_uebergaben_protokoll"), index=True)
    frist_erledigt_am: Mapped[date | None] = mapped_column(Date)  # Erinnerung an die Verjährung abgehakt
    abgeschlossen_am: Mapped[datetime | None] = mapped_column(DateTime)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())
    geaendert_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())

    mietvertrag: Mapped[Mietvertrag] = relationship("Mietvertrag")
    protokoll: Mapped[Dokument | None] = relationship("Dokument")
    fotos: Mapped[list[UebergabeFoto]] = relationship(
        "UebergabeFoto", back_populates="uebergabe", cascade="all, delete-orphan", passive_deletes=True, order_by="UebergabeFoto.id")
    nachtraege: Mapped[list[UebergabeNachtrag]] = relationship(
        "UebergabeNachtrag", back_populates="uebergabe", cascade="all, delete-orphan", passive_deletes=True,
        order_by="UebergabeNachtrag.id")


class UebergabeFoto(Base):
    """Foto aus den Dokumenten des Vertrags, einem Raum des Protokolls zugeordnet oder allgemein."""
    __tablename__ = "uebergabe_fotos"
    __table_args__ = (UniqueConstraint("uebergabe_id", "dokument_id", name="uq_uebergabe_foto"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    uebergabe_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("uebergaben.id", name="fk_uebergabe_fotos_uebergabe", ondelete="CASCADE"), nullable=False, index=True)
    dokument_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("dokumente.id", name="fk_uebergabe_fotos_dokument"), nullable=False, index=True)
    raum_id: Mapped[str | None] = mapped_column(String(40))  # leer = allgemein

    uebergabe: Mapped[Uebergabe] = relationship("Uebergabe", back_populates="fotos")
    dokument: Mapped[Dokument] = relationship("Dokument")


class UebergabeNachtrag(Base):
    """Ergänzung nach dem Abschließen; wird nur angefügt, nie geändert."""
    __tablename__ = "uebergabe_nachtraege"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    uebergabe_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("uebergaben.id", name="fk_uebergabe_nachtraege_uebergabe", ondelete="CASCADE"), nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())

    uebergabe: Mapped[Uebergabe] = relationship("Uebergabe", back_populates="nachtraege")


class EinheitZaehler(Base):
    """Welche Zähler eine Einheit hat, als Vorlage für neue Protokolle. Ohne Zeile ist nichts hinterlegt; eine leere Liste heißt: keine."""
    __tablename__ = "einheit_zaehler"
    einheit_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("einheiten.id", name="fk_einheit_zaehler_einheit", ondelete="CASCADE"), primary_key=True)
    zaehler: Mapped[Any] = mapped_column(JSON, nullable=False)  # Form: list[EinheitZaehlerEintrag]
