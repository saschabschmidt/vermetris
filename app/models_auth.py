"""Persistente Identität, Rollen und kurzlebige Anmeldezustände."""

from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, false

from app.geld import Geld
from app.models import Base


class AuthZustand(Base):
    __tablename__ = "auth_zustand"
    id = Column(Integer, primary_key=True)
    initialisiert_am = Column(DateTime)


class Benutzer(Base):
    __tablename__ = "benutzer"
    id = Column(Integer, primary_key=True)
    login = Column(String(128), nullable=False)
    login_schluessel = Column(String(256), nullable=False, unique=True)
    anzeigename = Column(String(128), nullable=False)
    passwort_hash = Column(String(256))
    aktiv = Column(Boolean, nullable=False, default=True)
    erstellt_am = Column(DateTime, nullable=False)
    geaendert_am = Column(DateTime, nullable=False)
    passwort_geaendert_am = Column(DateTime)
    muss_passwort_aendern = Column(Boolean, nullable=False, default=True)
    fehlversuche = Column(Integer, nullable=False, default=0)
    gesperrt_bis = Column(DateTime)
    letzter_login = Column(DateTime)


class BenutzerEinstellung(Base):
    """Pro Benutzer gespeicherte Einstellung (z. B. Block-Anordnung einer Seite), als JSON-Text."""
    __tablename__ = "benutzer_einstellungen"
    __table_args__ = (UniqueConstraint("benutzer_id", "schluessel", name="uq_benutzer_einstellungen_schluessel"),)
    id = Column(Integer, primary_key=True)
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", ondelete="CASCADE"), nullable=False, index=True)
    schluessel = Column(String(100), nullable=False)
    wert = Column(Text, nullable=False)
    aktualisiert_am = Column(DateTime, nullable=False)


class Rolle(Base):
    __tablename__ = "rollen"
    schluessel = Column(String(32), primary_key=True)


class BenutzerRolle(Base):
    __tablename__ = "benutzer_rollen"
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), primary_key=True)
    rolle = Column(String(32), ForeignKey("rollen.schluessel", ondelete="RESTRICT"), primary_key=True)


class BenutzerEigentuemer(Base):
    __tablename__ = "benutzer_eigentuemer"
    __table_args__ = (
        CheckConstraint("gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab", name="ck_benutzer_eigentuemer_gueltig"),
        CheckConstraint("daten_ab IS NULL OR daten_bis IS NULL OR daten_bis >= daten_ab",
                        name="ck_benutzer_eigentuemer_daten"),
    )
    id = Column(Integer, primary_key=True)
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False, index=True)
    eigentuemer_id = Column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"), nullable=False, index=True)
    gueltig_ab = Column(Date, nullable=False)
    gueltig_bis = Column(Date)
    daten_ab = Column(Date)
    daten_bis = Column(Date)
    widerrufen_am = Column(DateTime)


class DarlehenszahlungFreigabe(Base):
    """Belegter Zusammenhang zwischen gebuchter Rate und finanzierten Einheiten."""

    __tablename__ = "darlehenszahlung_freigaben"
    zahlung_id = Column(Integer, ForeignKey("darlehenszahlungen.id", ondelete="CASCADE"), primary_key=True)
    bindung = Column(Text, nullable=False)
    grundlage = Column(Text, nullable=False)
    erteilt_von = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    erstellt_am = Column(DateTime, nullable=False)
    widerrufen_am = Column(DateTime)


class AuthAnmeldegrenze(Base):
    __tablename__ = "auth_anmeldegrenzen"
    schluessel = Column(String(64), primary_key=True)
    versuche = Column(Integer, nullable=False)
    gesperrt_bis = Column(DateTime)
    gueltig_bis = Column(DateTime, nullable=False, index=True)


class AuthFaktor(Base):
    __tablename__ = "auth_faktoren"
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), primary_key=True)
    art = Column(String(32), primary_key=True)
    schluessel_version = Column(String(64), nullable=False)
    einrichtung_bis = Column(DateTime, nullable=False)
    einrichtung_sitzung = Column(String(64), nullable=False)
    aktiviert_am = Column(DateTime)
    letzter_schritt = Column(Integer)


class AuthTotpVorstufe(Base):
    __tablename__ = "auth_totp_vorstufen"
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), primary_key=True)
    token_digest = Column(String(64), nullable=False, unique=True)
    schluessel_version = Column(String(64), nullable=False)
    gueltig_bis = Column(DateTime, nullable=False)
    ersatz = Column(Boolean, nullable=False)


class AuthWiederherstellungscode(Base):
    __tablename__ = "auth_wiederherstellungscodes"
    digest = Column(String(64), primary_key=True)
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False, index=True)
    erstellt_am = Column(DateTime, nullable=False)
    verbraucht_am = Column(DateTime)


class KontoRuecksetzung(Base):
    __tablename__ = "konto_ruecksetzungen"
    token_digest = Column(String(64), primary_key=True)
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False, index=True)
    erteilt_von = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    erstellt_am = Column(DateTime, nullable=False)
    gueltig_bis = Column(DateTime, nullable=False)
    verbraucht_am = Column(DateTime)
    widerrufen_am = Column(DateTime)


class MietNachlaufFreigabe(Base):
    """Belegte Teilzahlung für einen früheren Eigentümer."""

    __tablename__ = "miet_nachlauf_freigaben"
    __table_args__ = (CheckConstraint("betrag > 0", name="ck_miet_nachlauf_betrag"),)
    id = Column(Integer, primary_key=True)
    zuordnung_id = Column(Integer, ForeignKey("zahlung_zuordnungen.id", ondelete="SET NULL"), index=True)
    eigentuemer_id = Column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"), nullable=False)
    beleg_id = Column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"))
    erteilt_von = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    betrag = Column(Geld(), nullable=False)
    erstellt_am = Column(DateTime, nullable=False)
    widerrufen_am = Column(DateTime)


class DokumentFreigabe(Base):
    """Inhaltlich geprüfte Version eines Dokuments mit belegtem Zeitraum."""

    __tablename__ = "dokument_freigaben"
    __table_args__ = (CheckConstraint("bis >= von", name="ck_dokument_freigabe_zeitraum"),)
    id = Column(Integer, primary_key=True)
    dokument_id = Column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"), index=True)
    erteilt_von = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    objekt_typ = Column(String, nullable=False)
    objekt_id = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    von = Column(Date, nullable=False)
    bis = Column(Date, nullable=False)
    grundlage = Column(Text, nullable=False)
    erstellt_am = Column(DateTime, nullable=False)
    widerrufen_am = Column(DateTime)
    nur_aenderung = Column(Boolean, nullable=False, default=False, server_default=false())


class DokumentFreigabeEinheit(Base):
    __tablename__ = "dokument_freigabe_einheiten"
    id = Column(Integer, primary_key=True)
    freigabe_id = Column(Integer, ForeignKey("dokument_freigaben.id", ondelete="CASCADE"), nullable=False, index=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id", ondelete="SET NULL"))


class BankkontoInhaberschaft(Base):
    """Belegte Kontoinhaberschaft mit Gültigkeit je Buchungstag."""

    __tablename__ = "bankkonto_inhaberschaften"
    __table_args__ = (
        CheckConstraint("bis IS NULL OR bis >= von", name="ck_bankkonto_inhaberschaft_zeitraum"),
    )
    id = Column(Integer, primary_key=True)
    bankkonto_id = Column(Integer, ForeignKey("bankkonten.id", ondelete="SET NULL"), index=True)
    eigentuemer_id = Column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"), nullable=False)
    erteilt_von = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    von = Column(Date, nullable=False)
    bis = Column(Date)
    grundlage = Column(Text, nullable=False)
    erstellt_am = Column(DateTime, nullable=False)
    widerrufen_am = Column(DateTime)


class Q5FeldFreigabe(Base):
    """Ein Feld für ein Empfängerkonto und einen bestätigten Steuerabschluss."""

    __tablename__ = "q5_feld_freigaben"
    __table_args__ = (
        CheckConstraint("gueltig_bis IS NULL OR gueltig_bis >= gueltig_ab", name="ck_q5_feld_freigabe_zeitraum"),
    )
    id = Column(Integer, primary_key=True)
    abschluss_id = Column(Integer, ForeignKey("steuer_jahresabschluesse.id", ondelete="RESTRICT"), nullable=False, index=True)
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False, index=True)
    # NULL bezeichnet ein gemeinsames Feld. Andernfalls gehört das Feld der genannten Person.
    eigentuemer_id = Column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"))
    feld = Column(String(32), nullable=False)
    zweck = Column(Text, nullable=False)
    grundlage = Column(Text, nullable=False)
    gueltig_ab = Column(Date, nullable=False)
    gueltig_bis = Column(Date)
    erteilt_von = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    erstellt_am = Column(DateTime, nullable=False)
    widerrufen_am = Column(DateTime)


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
    id = Column(Integer, primary_key=True)
    immobilie_id = Column(Integer, ForeignKey("immobilien.id", ondelete="SET NULL"), index=True)
    ziel_typ = Column(String(16), nullable=False, server_default="stammdaten")
    darlehen_id = Column(Integer, ForeignKey("darlehen.id", name="fk_objektaenderung_darlehen"), index=True)
    beleg_freigabe_id = Column(Integer, ForeignKey("dokument_freigaben.id", ondelete="RESTRICT"), nullable=False)
    erfasst_von = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"), nullable=False)
    erfasst_fuer = Column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"))
    version = Column(String(32), nullable=False, unique=True)
    bisher = Column(Text, nullable=False)
    vorschlag = Column(Text, nullable=False)
    beteiligung = Column(Text, nullable=False)
    status = Column(String(16), nullable=False)
    erfasst_am = Column(DateTime, nullable=False)
    erledigt_am = Column(DateTime)


class ObjektAenderungBestaetigung(Base):
    __tablename__ = "objekt_aenderung_bestaetigungen"
    aenderung_id = Column(Integer, ForeignKey("objekt_aenderungen.id", ondelete="RESTRICT"), primary_key=True)
    eigentuemer_id = Column(Integer, ForeignKey("eigentuemer.id", ondelete="RESTRICT"), primary_key=True)
    bestaetigt_von = Column(Integer, ForeignKey("benutzer.id", ondelete="RESTRICT"))
    bestaetigt_am = Column(DateTime)
