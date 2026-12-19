"""Persistente Identität, Rollen und kurzlebige Anmeldezustände."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from app.geld import Geld
from app.models import Base


class AuthZustand(Base):
    __tablename__ = "auth_zustand"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    initialisiert_am: Mapped[datetime | None] = mapped_column(DateTime)


class Benutzer(Base):
    __tablename__ = "benutzer"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    login: Mapped[str] = mapped_column(String(128), nullable=False)
    login_schluessel: Mapped[str] = mapped_column(String(256), nullable=False, unique=True)
    anzeigename: Mapped[str] = mapped_column(String(128), nullable=False)
    passwort_hash: Mapped[str | None] = mapped_column(String(256))
    aktiv: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    geaendert_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    passwort_geaendert_am: Mapped[datetime | None] = mapped_column(DateTime)
    muss_passwort_aendern: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    fehlversuche: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    gesperrt_bis: Mapped[datetime | None] = mapped_column(DateTime)
    letzter_login: Mapped[datetime | None] = mapped_column(DateTime)


class BenutzerEinstellung(Base):
    """Pro Benutzer gespeicherte Einstellung (z. B. Block-Anordnung einer Seite), als JSON-Text."""
    __tablename__ = "benutzer_einstellungen"
    __table_args__ = (UniqueConstraint("benutzer_id", "schluessel", name="uq_benutzer_einstellungen_schluessel"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    benutzer_id: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="CASCADE"), nullable=False, index=True)
    schluessel: Mapped[str] = mapped_column(String(100), nullable=False)
    wert: Mapped[str] = mapped_column(Text, nullable=False)
    aktualisiert_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Rolle(Base):
    __tablename__ = "rollen"
    schluessel: Mapped[str] = mapped_column(String(32), primary_key=True)


class BenutzerRolle(Base):
    __tablename__ = "benutzer_rollen"
    benutzer_id: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), primary_key=True)
    rolle: Mapped[str] = mapped_column(String(32), ForeignKey("rollen.schluessel", ondelete="RESTRICT"), primary_key=True)


class BenutzerEigentuemer(Base):
    __tablename__ = "benutzer_eigentuemer"
    __table_args__ = (
        CheckConstraint("gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab", name="ck_benutzer_eigentuemer_gueltig"),
        CheckConstraint("daten_ab IS NULL OR daten_bis IS NULL OR daten_bis >= daten_ab",
                        name="ck_benutzer_eigentuemer_daten"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    benutzer_id: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False, index=True)
    eigentuemer_id: Mapped[int] = mapped_column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"), nullable=False, index=True)
    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False)
    gueltig_bis: Mapped[date | None] = mapped_column(Date)
    daten_ab: Mapped[date | None] = mapped_column(Date)
    daten_bis: Mapped[date | None] = mapped_column(Date)
    widerrufen_am: Mapped[datetime | None] = mapped_column(DateTime)


class DarlehenszahlungFreigabe(Base):
    """Belegter Zusammenhang zwischen gebuchter Rate und finanzierten Einheiten."""

    __tablename__ = "darlehenszahlung_freigaben"
    zahlung_id: Mapped[int] = mapped_column(Integer, ForeignKey("darlehenszahlungen.id", ondelete="CASCADE"), primary_key=True)
    bindung: Mapped[str] = mapped_column(Text, nullable=False)
    grundlage: Mapped[str] = mapped_column(Text, nullable=False)
    erteilt_von: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    widerrufen_am: Mapped[datetime | None] = mapped_column(DateTime)


class AuthAnmeldegrenze(Base):
    __tablename__ = "auth_anmeldegrenzen"
    schluessel: Mapped[str] = mapped_column(String(64), primary_key=True)
    versuche: Mapped[int] = mapped_column(Integer, nullable=False)
    gesperrt_bis: Mapped[datetime | None] = mapped_column(DateTime)
    gueltig_bis: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


class AuthFaktor(Base):
    __tablename__ = "auth_faktoren"
    benutzer_id: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), primary_key=True)
    art: Mapped[str] = mapped_column(String(32), primary_key=True)
    schluessel_version: Mapped[str] = mapped_column(String(64), nullable=False)
    einrichtung_bis: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    einrichtung_sitzung: Mapped[str] = mapped_column(String(64), nullable=False)
    aktiviert_am: Mapped[datetime | None] = mapped_column(DateTime)
    letzter_schritt: Mapped[int | None] = mapped_column(Integer)


class AuthTotpVorstufe(Base):
    __tablename__ = "auth_totp_vorstufen"
    benutzer_id: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), primary_key=True)
    token_digest: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    schluessel_version: Mapped[str] = mapped_column(String(64), nullable=False)
    gueltig_bis: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ersatz: Mapped[bool] = mapped_column(Boolean, nullable=False)


class AuthWiederherstellungscode(Base):
    __tablename__ = "auth_wiederherstellungscodes"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    benutzer_id: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False, index=True)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    verbraucht_am: Mapped[datetime | None] = mapped_column(DateTime)


class KontoRuecksetzung(Base):
    __tablename__ = "konto_ruecksetzungen"
    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    benutzer_id: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False, index=True)
    erteilt_von: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    gueltig_bis: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    verbraucht_am: Mapped[datetime | None] = mapped_column(DateTime)
    widerrufen_am: Mapped[datetime | None] = mapped_column(DateTime)


class MietNachlaufFreigabe(Base):
    """Belegte Teilzahlung für einen früheren Eigentümer."""

    __tablename__ = "miet_nachlauf_freigaben"
    __table_args__ = (CheckConstraint("betrag > 0", name="ck_miet_nachlauf_betrag"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    zuordnung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("zahlung_zuordnungen.id", ondelete="SET NULL"), index=True)
    eigentuemer_id: Mapped[int] = mapped_column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"), nullable=False)
    beleg_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"))
    erteilt_von: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    widerrufen_am: Mapped[datetime | None] = mapped_column(DateTime)


class DokumentFreigabe(Base):
    """Inhaltlich geprüfte Version eines Dokuments mit belegtem Zeitraum."""

    __tablename__ = "dokument_freigaben"
    __table_args__ = (CheckConstraint("bis >= von", name="ck_dokument_freigabe_zeitraum"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"), index=True)
    erteilt_von: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    objekt_typ: Mapped[str] = mapped_column(String, nullable=False)
    objekt_id: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    von: Mapped[date] = mapped_column(Date, nullable=False)
    bis: Mapped[date] = mapped_column(Date, nullable=False)
    grundlage: Mapped[str] = mapped_column(Text, nullable=False)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    widerrufen_am: Mapped[datetime | None] = mapped_column(DateTime)
    nur_aenderung: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())


class DokumentFreigabeEinheit(Base):
    __tablename__ = "dokument_freigabe_einheiten"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    freigabe_id: Mapped[int] = mapped_column(Integer, ForeignKey("dokument_freigaben.id", ondelete="CASCADE"), nullable=False, index=True)
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", ondelete="SET NULL"))


class BankkontoInhaberschaft(Base):
    """Belegte Kontoinhaberschaft mit Gültigkeit je Buchungstag."""

    __tablename__ = "bankkonto_inhaberschaften"
    __table_args__ = (
        CheckConstraint("bis IS NULL OR bis >= von", name="ck_bankkonto_inhaberschaft_zeitraum"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bankkonto_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("bankkonten.id", ondelete="SET NULL"), index=True)
    eigentuemer_id: Mapped[int] = mapped_column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"), nullable=False)
    erteilt_von: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    von: Mapped[date] = mapped_column(Date, nullable=False)
    bis: Mapped[date | None] = mapped_column(Date)
    grundlage: Mapped[str] = mapped_column(Text, nullable=False)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    widerrufen_am: Mapped[datetime | None] = mapped_column(DateTime)


class Q5FeldFreigabe(Base):
    """Ein Feld für ein Empfängerkonto und einen bestätigten Steuerabschluss."""

    __tablename__ = "q5_feld_freigaben"
    __table_args__ = (
        CheckConstraint("gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab", name="ck_q5_feld_freigabe_zeitraum"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    abschluss_id: Mapped[int] = mapped_column(Integer, ForeignKey("steuer_jahresabschluesse.id", ondelete="RESTRICT"), nullable=False, index=True)
    benutzer_id: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False, index=True)
    # NULL bezeichnet ein gemeinsames Feld. Andernfalls gehört das Feld der genannten Person.
    eigentuemer_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"))
    feld: Mapped[str] = mapped_column(String(32), nullable=False)
    zweck: Mapped[str] = mapped_column(Text, nullable=False)
    grundlage: Mapped[str] = mapped_column(Text, nullable=False)
    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False)
    gueltig_bis: Mapped[date | None] = mapped_column(Date)
    erteilt_von: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    widerrufen_am: Mapped[datetime | None] = mapped_column(DateTime)


class ObjektAenderung(Base):
    """Versionsgebundener Vorschlag für ein Objekt oder seine Finanzierung."""

    __tablename__ = "objekt_aenderungen"
    __table_args__ = (
        CheckConstraint("status IN ('offen', 'wirksam', 'veraltet', 'widerrufen')", name="ck_objekt_aenderung_status"),
        CheckConstraint(
            "(ziel_typ = 'stammdaten' AND darlehen_id IS NULL)"
            " OR (ziel_typ = 'darlehen' AND darlehen_id IS NOT NULL)"
            " OR (ziel_typ = 'darlehen_anlegen'"
            " AND ((status = 'wirksam' AND darlehen_id IS NOT NULL)"
            " OR (status <> 'wirksam' AND darlehen_id IS NULL)))",
            name="ck_objekt_aenderung_ziel",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    immobilie_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("immobilien.id", ondelete="SET NULL"), index=True)
    ziel_typ: Mapped[str] = mapped_column(String(16), nullable=False, server_default="stammdaten")
    darlehen_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("darlehen.id", name="fk_objektaenderung_darlehen"), index=True)
    beleg_freigabe_id: Mapped[int] = mapped_column(Integer, ForeignKey("dokument_freigaben.id", ondelete="RESTRICT"), nullable=False)
    erfasst_von: Mapped[int] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    erfasst_fuer: Mapped[int | None] = mapped_column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"))
    version: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    bisher: Mapped[str] = mapped_column(Text, nullable=False)
    vorschlag: Mapped[str] = mapped_column(Text, nullable=False)
    beteiligung: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    erfasst_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    erledigt_am: Mapped[datetime | None] = mapped_column(DateTime)


class ObjektAenderungBestaetigung(Base):
    __tablename__ = "objekt_aenderung_bestaetigungen"
    aenderung_id: Mapped[int] = mapped_column(Integer, ForeignKey("objekt_aenderungen.id", ondelete="RESTRICT"), primary_key=True)
    eigentuemer_id: Mapped[int] = mapped_column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"), primary_key=True)
    bestaetigt_von: Mapped[int | None] = mapped_column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"))
    bestaetigt_am: Mapped[datetime | None] = mapped_column(DateTime)
