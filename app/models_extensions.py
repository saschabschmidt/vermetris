from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from unicodedata import normalize

from sqlalchemy import Boolean, Column, Integer, String, Float, Date, DateTime, ForeignKey, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates
from sqlalchemy import Numeric, false
from app import zeitbasis
from app.models import Base
from app.geld import Geld

if TYPE_CHECKING:
    from app.models import Darlehen, Einheit, Immobilie, Mietvertrag


class AuthSitzung(Base):
    """Serverseitig widerrufbare Benutzersitzung mit Token-Digest."""
    __tablename__ = "auth_sitzungen"
    __table_args__ = (UniqueConstraint("referenz", name="uq_auth_sitzungen_referenz"),)
    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    gueltig_bis: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    widerrufen_am: Mapped[datetime | None] = mapped_column(DateTime)
    benutzer_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("benutzer.id", name="fk_auth_sitzungen_benutzer", ondelete="RESTRICT"), index=True)
    referenz: Mapped[str | None] = mapped_column(String(64))
    zuletzt_aktiv: Mapped[datetime | None] = mapped_column(DateTime)
    leerlauf_bis: Mapped[datetime | None] = mapped_column(DateTime)
    browser: Mapped[str | None] = mapped_column(String(32))
    mit_faktor: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())

# --- Erweiterungen: Eigentümer, Eigentumsanteile, Bewertungen, Dokumente, Buchungen, variable Darlehen ---

class AuditEreignis(Base):
    """Append-only Historie gelöschter/korrigierter Finanzbuchungen."""
    __tablename__ = "audit_ereignisse"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quelle: Mapped[str] = mapped_column(String, nullable=False)
    quelle_id: Mapped[int] = mapped_column(Integer, nullable=False)
    aktion: Mapped[str] = mapped_column(String, nullable=False)
    zeitpunkt: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    vorher_json: Mapped[str] = mapped_column(Text, nullable=False)
    nachher_json: Mapped[str | None] = mapped_column(Text)
    begruendung: Mapped[str] = mapped_column(Text, nullable=False)
    akteur_benutzer_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("benutzer.id", name="fk_audit_akteur_benutzer", ondelete="RESTRICT"))


class Eigentuemer(Base):
    __tablename__ = 'eigentuemer'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    typ: Mapped[str | None] = mapped_column(String, default='natuerliche_person')  # oder 'gesellschaft'
    kontakt: Mapped[str | None] = mapped_column(Text)

    # Kein delete-orphan: Eigentumsanteile sind Eigentumshistorie und werden nie still mitgelöscht.
    anteile: Mapped[list["EigentumsAnteil"]] = relationship('EigentumsAnteil', back_populates='eigentuemer')

class EigentumsAnteil(Base):
    """Eigentum an einer Einheit: Bruch, Zeitraum, optional Erwerb."""
    __tablename__ = 'eigentumsanteile'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey('einheiten.id', name='fk_eigentumsanteile_einheit'), nullable=False, index=True)
    eigentuemer_id: Mapped[int] = mapped_column(Integer, ForeignKey('eigentuemer.id', name='fk_eigentumsanteile_eigentuemer'), nullable=False, index=True)
    zaehler: Mapped[int] = mapped_column(Integer, nullable=False)
    nenner: Mapped[int] = mapped_column(Integer, nullable=False)
    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False)
    gueltig_bis: Mapped[date | None] = mapped_column(Date)  # leer = laufend
    erwerb_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('erwerbe.id', name='fk_eigentumsanteile_erwerb'))

    einheit: Mapped["Einheit"] = relationship('Einheit')
    eigentuemer: Mapped["Eigentuemer"] = relationship('Eigentuemer', back_populates='anteile')

class Bewertung(Base):
    __tablename__ = 'bewertungen'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey('immobilien.id'), nullable=False)
    # Bewertung einer einzelnen Einheit (z. B. ETW); leer = ganzes Objekt.
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_bewertungen_einheit"), index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    methode: Mapped[str] = mapped_column(String, nullable=False)  # z.B. 'kaufpreis', 'gutachten', 'schaetzung'
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    quelle: Mapped[str | None] = mapped_column(String)  # Gutachter, Portal, eigene Annahme
    notizen: Mapped[str | None] = mapped_column(Text)

    immobilie: Mapped["Immobilie"] = relationship('Immobilie', back_populates='bewertungen')


class MietwertOrt(Base):
    __tablename__ = "mietwert_orte"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    namensschluessel: Mapped[str] = mapped_column(String, nullable=False, unique=True)
    art: Mapped[str] = mapped_column(String(10), nullable=False)
    wert: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    # Geschätzte Marktmiete in EUR je m² Wohnfläche und Monat für Leerstand
    marktmiete_qm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))

    @validates("name")
    def _namensschluessel_setzen(self, _attribut: str, name: str) -> str:
        # Namensvergleich mit Unicode-Groß-/Kleinschreibung, Anzeige mit der erfassten Schreibweise.
        self.namensschluessel = normalize("NFC", name.casefold())
        return name


class MietwertObjekt(Base):
    __tablename__ = "mietwert_objekte"

    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey("immobilien.id", ondelete="CASCADE"), primary_key=True)
    ort_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mietwert_orte.id"), index=True)
    art: Mapped[str | None] = mapped_column(String(10))
    wert: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    marktmiete_qm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))


class EinheitBankangaben(Base):
    """Bank- und Bewertungsangaben einer Einheit.

    Abweichender Bewertungsansatz und Marktmiete (sonst gilt Objekt, dann Ort) sowie der Freitext
    „Besonderheit“ für die Banktabellen.
    """
    __tablename__ = "einheit_bankangaben"

    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey("einheiten.id", ondelete="CASCADE"), primary_key=True)
    art: Mapped[str | None] = mapped_column(String(10))
    wert: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    marktmiete_qm: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    besonderheit: Mapped[str | None] = mapped_column(Text)

    def leer(self) -> bool:
        return self.art is None and self.wert is None and self.marktmiete_qm is None and not self.besonderheit


class EinheitGebaeudeanteil(Base):
    """Gebäudeanteil einer einzelnen Einheit, abweichend vom Erwerb (z. B. Stellplatz mit eigenem Preis)."""
    __tablename__ = "einheit_gebaeudeanteile"

    einheit_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("einheiten.id", name="fk_einheit_gebaeudeanteil_einheit", ondelete="CASCADE"), primary_key=True)
    # Der Wert gilt nur für diesen Erwerb; wechselt die Einheit den Erwerb, zählt er nicht mehr.
    erwerb_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("erwerbe.id", name="fk_einheit_gebaeudeanteil_erwerb", ondelete="CASCADE"), nullable=False, index=True)
    gebaeudeanteil: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # Prozent
    methode: Mapped[str] = mapped_column(String, nullable=False)  # frei | kaufvertrag | arbeitshilfe


class MietvertragEmpfangskonto(Base):
    """Vertraglich vorgesehenes Empfangskonto der Miete mit Gültigkeit (Banktabelle 2)."""
    __tablename__ = "mietvertrag_empfangskonten"
    __table_args__ = (UniqueConstraint("mietvertrag_id", "gueltig_ab", name="uq_empfangskonto_vertrag_ab"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietvertraege.id", ondelete="CASCADE"), nullable=False, index=True)
    bankkonto_id: Mapped[int] = mapped_column(Integer, ForeignKey("bankkonten.id", ondelete="RESTRICT"), nullable=False, index=True)
    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False)
    gueltig_bis: Mapped[date | None] = mapped_column(Date)

    bankkonto: Mapped["Bankkonto"] = relationship("Bankkonto")


class Dokument(Base):
    __tablename__ = 'dokumente'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    objekt_typ: Mapped[str] = mapped_column(String, nullable=False)  # 'immobilie', 'einheit', 'mietvertrag', 'darlehen', 'projekt'
    objekt_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kategorie: Mapped[str] = mapped_column(String, nullable=False)  # 'mietvertrag', 'rechnung', 'darlehensvertrag', ...
    dateiname: Mapped[str] = mapped_column(String, nullable=False)
    pfad: Mapped[str] = mapped_column(Text, nullable=False)  # z.B. Pfad im Dateisystem oder S3/MinIO-Key
    sha256: Mapped[str | None] = mapped_column(String, index=True)
    hochgeladen_am: Mapped[date | None] = mapped_column(Date)
    beschreibung: Mapped[str | None] = mapped_column(Text)
    # Ergänzt in Schritt 2.6
    groesse: Mapped[int | None] = mapped_column(Integer)  # Bytes
    mime_typ: Mapped[str | None] = mapped_column(String)
    dokument_datum: Mapped[date | None] = mapped_column(Date)  # Datum des Schriftstücks, z. B. des Schreibens
    geloescht_am: Mapped[datetime | None] = mapped_column(DateTime)  # gesetzt = im Papierkorb

class Buchung(Base):
    __tablename__ = 'buchungen'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey('immobilien.id'), nullable=False)
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('einheiten.id'))
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # positive Einnahme, negative Ausgabe
    typ: Mapped[str] = mapped_column(String, nullable=False)  # 'miete', 'ausgabe', 'zins', 'tilgung', 'sonstiges'
    kategorie: Mapped[str | None] = mapped_column(String)  # feiner: 'nebenkosten', 'verwaltung', 'ruecklage', 'wartung', ...
    beschreibung: Mapped[str | None] = mapped_column(Text)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('dokumente.id'))

    immobilie: Mapped["Immobilie"] = relationship('Immobilie', back_populates='buchungen')
    einheit: Mapped["Einheit | None"] = relationship('Einheit', back_populates='buchungen')
    dokument: Mapped["Dokument | None"] = relationship('Dokument')

class Zinsperiode(Base):
    __tablename__ = 'zinsperioden'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    darlehen_id: Mapped[int] = mapped_column(Integer, ForeignKey('darlehen.id'), nullable=False)
    beginn: Mapped[date] = mapped_column(Date, nullable=False)
    ende: Mapped[date] = mapped_column(Date, nullable=False)
    zinssatz: Mapped[float] = mapped_column(Float, nullable=False)
    rate: Mapped[Decimal | None] = mapped_column(Geld())  # neue monatliche Rate ab dieser Zinsperiode; leer = bisherige Rate

    darlehen: Mapped["Darlehen"] = relationship('Darlehen', back_populates='zinsperioden')

class Sondertilgung(Base):
    __tablename__ = 'sondertilgungen'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    darlehen_id: Mapped[int] = mapped_column(Integer, ForeignKey('darlehen.id'), nullable=False)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    quelle: Mapped[str | None] = mapped_column(String)  # z.B. 'Eigenkapital', 'Rücklagen'

    darlehen: Mapped["Darlehen"] = relationship('Darlehen', back_populates='sondertilgungen')


class DarlehensBelastung(Base):
    """Belastung am Darlehenskonto, z. B. Bereitstellungszinsen oder Gebühr.

    Erhöht die Restschuld zum Datum und wird ab dem Folgetag mitverzinst. Steuerlich als
    Finanzierungskosten über die verknüpfte Ausgabe (nicht zahlungswirksam).
    """
    __tablename__ = "darlehen_belastungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    darlehen_id: Mapped[int] = mapped_column(Integer, ForeignKey("darlehen.id", ondelete="CASCADE"), nullable=False, index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    art: Mapped[str] = mapped_column(String(30), nullable=False)  # bereitstellungszinsen | gebuehr | sonstiges
    notiz: Mapped[str | None] = mapped_column(Text)
    ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", ondelete="SET NULL"), index=True)

    darlehen: Mapped["Darlehen"] = relationship("Darlehen", back_populates="belastungen")


class Auszahlung(Base):
    """Teilauszahlung eines Darlehens (Valuta + Betrag); leer = einmalige Vollauszahlung am laufzeit_beginn (T3a)."""
    __tablename__ = 'darlehen_auszahlungen'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    darlehen_id: Mapped[int] = mapped_column(Integer, ForeignKey('darlehen.id', ondelete='CASCADE'), nullable=False, index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)  # Valuta
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    notiz: Mapped[str | None] = mapped_column(String)

    darlehen: Mapped["Darlehen"] = relationship('Darlehen', back_populates='auszahlungen')

class DarlehenRatenaenderung(Base):
    """Ratenänderung eines Darlehens: neue Rate, Tilgungsaussetzung oder Ratenaussetzung.

    `ab` muss kein Ratentermin sein; es gilt der erste Ratentermin >= ab (bzw. der letzte <= bis).
    """
    __tablename__ = "darlehen_ratenaenderungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    darlehen_id: Mapped[int] = mapped_column(Integer, ForeignKey("darlehen.id", ondelete="CASCADE"), nullable=False, index=True)
    art: Mapped[str] = mapped_column(String(30), nullable=False)  # rate | tilgungsaussetzung | ratenaussetzung
    ab: Mapped[date] = mapped_column(Date, nullable=False)  # erster betroffener Ratentermin (erster Termin >= ab)
    bis: Mapped[date | None] = mapped_column(Date)  # letzter betroffener Ratentermin; Pflicht bei den beiden Aussetzungen, leer bei rate
    rate: Mapped[Decimal | None] = mapped_column(Geld())  # Pflicht bei art=rate; optional bei Aussetzungen = Rate danach
    notiz: Mapped[str | None] = mapped_column(Text)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"), index=True)  # z. B. Vereinbarung
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())

    darlehen: Mapped["Darlehen"] = relationship("Darlehen", back_populates="ratenaenderungen")
    dokument: Mapped["Dokument | None"] = relationship("Dokument")


class Mietkondition(Base):
    __tablename__ = "mietkonditionen"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    mietvertrag_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("mietvertraege.id"), nullable=False, index=True
    )

    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False)
    gueltig_bis: Mapped[date | None] = mapped_column(Date, nullable=True)

    kaltmiete: Mapped[Decimal | None] = mapped_column(Geld(), nullable=True)
    nk_vorauszahlung: Mapped[Decimal | None] = mapped_column(Geld(), nullable=True)
    stellplatzmiete: Mapped[Decimal | None] = mapped_column(Geld(), nullable=True)
    # Beleg der Kondition, z. B. das Mieterhöhungsschreiben
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", name="fk_mietkonditionen_dokument_id"), nullable=True)

    kommentar: Mapped[str | None] = mapped_column(String, nullable=True)

    mietvertrag: Mapped["Mietvertrag"] = relationship("Mietvertrag", back_populates="konditionen")


# --- Bankumsatzimport ---
# Lokal exportierte Kontoumsätze; keine Bankzugangsdaten. Umsätze sind beobachteter Zahlungsfluss,
# keine Buchungen: Zuordnungen zu Mieten, Ausgaben usw. entstehen erst nach Bestätigung.

# Kontoinhaber: meist die Eigentümer der Einheiten, aber nicht zwingend; auch Gemeinschaftskonten.
bankkonto_inhaber = Table(
    "bankkonto_inhaber",
    Base.metadata,
    Column("bankkonto_id", Integer, ForeignKey("bankkonten.id", name="fk_bki_konto", ondelete="CASCADE"), primary_key=True),
    Column("eigentuemer_id", Integer, ForeignKey("eigentuemer.id", name="fk_bki_eigentuemer"), primary_key=True),
)

# Einheiten, denen Bankentgelte dieses Kontos zugeordnet werden.
bankkonto_einheiten = Table(
    "bankkonto_einheiten",
    Base.metadata,
    Column("bankkonto_id", Integer, ForeignKey("bankkonten.id", name="fk_bke_konto", ondelete="CASCADE"), primary_key=True),
    Column("einheit_id", Integer, ForeignKey("einheiten.id", name="fk_bke_einheit", ondelete="CASCADE"), primary_key=True),
)


class Bankkonto(Base):
    __tablename__ = "bankkonten"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    iban: Mapped[str | None] = mapped_column(String)  # wird in der Oberfläche maskiert
    bank: Mapped[str | None] = mapped_column(String)
    art: Mapped[str] = mapped_column(String, nullable=False, default="objekt")  # objekt | gemischt (auch private Umsätze)
    aktiv: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notiz: Mapped[str | None] = mapped_column(Text)
    entgelt_grundlage: Mapped[str] = mapped_column(String, nullable=False, default="gleich", server_default="gleich")
    abgeglichen_bis: Mapped[date | None] = mapped_column(Date)  # vom Nutzer bestätigter Kontoabgleich

    inhaber: Mapped[list["Eigentuemer"]] = relationship("Eigentuemer", secondary=bankkonto_inhaber, order_by="Eigentuemer.name", passive_deletes=True)
    einheiten: Mapped[list["Einheit"]] = relationship("Einheit", secondary=bankkonto_einheiten, order_by="Einheit.id", passive_deletes=True)


class BankImportLauf(Base):
    __tablename__ = "bank_importlaeufe"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bankkonto_id: Mapped[int] = mapped_column(Integer, ForeignKey("bankkonten.id", name="fk_bank_importlaeufe_konto"), nullable=False, index=True)
    zeitpunkt: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    dateiname: Mapped[str | None] = mapped_column(String)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    groesse: Mapped[int] = mapped_column(Integer, nullable=False)
    profil_json: Mapped[str] = mapped_column(Text, nullable=False)  # Spaltenzuordnung und Format, so wie importiert
    zeilen: Mapped[int] = mapped_column(Integer, nullable=False)
    importiert: Mapped[int] = mapped_column(Integer, nullable=False)
    dubletten: Mapped[int] = mapped_column(Integer, nullable=False)
    fehler: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)  # importiert | wiederholung


class BankUmsatz(Base):
    __tablename__ = "bank_umsaetze"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bankkonto_id: Mapped[int] = mapped_column(Integer, ForeignKey("bankkonten.id", name="fk_bank_umsaetze_konto"), nullable=False, index=True)
    importlauf_id: Mapped[int] = mapped_column(Integer, ForeignKey("bank_importlaeufe.id", name="fk_bank_umsaetze_lauf"), nullable=False, index=True)
    quellzeile: Mapped[int] = mapped_column(Integer, nullable=False)  # Zeilennummer in der Datei (1 = erste Zeile)
    buchungstag: Mapped[date] = mapped_column(Date, nullable=False)
    valuta: Mapped[date | None] = mapped_column(Date)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # mit Vorzeichen: Eingang positiv, Ausgang negativ
    saldo: Mapped[Decimal | None] = mapped_column(Geld())  # Saldo nach Buchung, falls die Datei ihn enthält (hilft bei Dubletten ohne Bank-ID)
    waehrung: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    gegenpartei: Mapped[str | None] = mapped_column(String)
    gegen_iban: Mapped[str | None] = mapped_column(String)
    verwendungszweck: Mapped[str | None] = mapped_column(Text)
    bank_id: Mapped[str | None] = mapped_column(String)  # Transaktions-ID der Bank, falls vorhanden
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="offen")  # offen | teilweise | zugeordnet
    hinweis: Mapped[str | None] = mapped_column(Text)  # z. B. „gleiche Buchung mehrfach in der Datei“


class BankZuordnung(Base):
    """Bestätigte Zuordnung (eines Teils) eines Bankumsatzes.

    Wird nie gelöscht: Eine Korrektur storniert die Zuordnung und macht ihre Wirkung rückgängig
    (Zahlung/Ausgabe mit Audit-Snapshot), die Zuordnung selbst bleibt als Historie erhalten.
    """
    __tablename__ = "bank_zuordnungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bankumsatz_id: Mapped[int] = mapped_column(Integer, ForeignKey("bank_umsaetze.id", name="fk_bank_zuordnungen_umsatz"), nullable=False, index=True)
    # mietzahlung | kaution | mieter_sonstiges | kaution_rueckzahlung | ausgabe | darlehensrate | umbuchung | privat | sonstiges
    # | ruecklastschrift (Abfluss, der eine frühere Gutschrift zurückbucht) | zurueckgebucht (Gegenstück an der Gutschrift)
    # | erwerb (Kauf/Erwerbsnebenkosten, beide Richtungen) | darlehen_auszahlung (Eingang) | bankentgelt (Ausgang) | kapitalertrag (Eingang)
    # | ruecklage (Zuführung oder Entnahme, beide Richtungen)
    # | tilgungsersatz (Beitrag = Ausgang, Erstattung oder Auszahlung = Eingang)
    ziel: Mapped[str] = mapped_column(String, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # Anteil, bei gerundeten Teilausgaben auch null
    mietvertrag_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mietvertraege.id", name="fk_bank_zuordnungen_vertrag"))
    zahlung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("zahlungen.id", name="fk_bank_zuordnungen_zahlung", ondelete="SET NULL"))
    kautionsbewegung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("kautionsbewegungen.id", name="fk_bank_zuordnungen_kaution", ondelete="SET NULL"))
    ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", name="fk_bank_zuordnungen_ausgabe", ondelete="SET NULL"))
    gruppenbuchung: Mapped[str | None] = mapped_column(String(32), index=True)
    ausgabe_erstellt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # Ausgabe wurde aus dem Umsatz angelegt
    ausgabe_bezahlt_gesetzt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # „bezahlt am“ wurde durch die Zuordnung gesetzt
    skonto_uebernehmen_gesetzt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # Zuordnung hat ein Skonto auf die Ausgabe gesetzt
    darlehen_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("darlehen.id", name="fk_bank_zuordnungen_darlehen"))
    # Darlehensrate einer Darlehensgruppe: Gruppe zum Zeitpunkt der Buchung (für „wie zuletzt“)
    darlehensgruppe_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("darlehensgruppen.id", name="fk_bank_zuordnungen_darlehensgruppe", ondelete="SET NULL"), index=True)
    # Erwerb / Erwerbsnebenkosten: Ziel "erwerb" (beide Richtungen: Zahlung = Ausgang, Erstattung = Eingang)
    erwerb_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("erwerbe.id", name="fk_bank_zuordnungen_erwerb"), index=True)
    erwerb_nebenkosten_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("erwerb_nebenkosten.id", name="fk_bank_zuordnungen_nk"), index=True)
    erwerb_bezahlt_gesetzt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # "bezahlt am" wurde durch die Zuordnung gesetzt
    bankentgelt_art: Mapped[str | None] = mapped_column(String)  # Ziel "bankentgelt": kontofuehrung | sollzinsen | sonstiges_entgelt
    # Ziel "ruecklage": erzeugte Einlage oder Entnahme (beide Richtungen, je nach importiertem Konto)
    ruecklage_bewegung_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("ruecklage_bewegungen.id", name="fk_bank_zuordnungen_ruecklagebewegung", ondelete="SET NULL"), index=True)
    # Ziel "tilgungsersatz": erzeugte Zahlung am Vertrag
    tilgungsersatz_zahlung_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("tilgungsersatz_zahlungen.id", name="fk_bank_zuordnungen_tilgungsersatz", ondelete="SET NULL"), index=True)
    # Rücklastschrift: Verweis zwischen Rücklastschrift und zurückgebuchter Gutschrift
    bezug_umsatz_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("bank_umsaetze.id", name="fk_bank_zuordnungen_bezug"))
    notiz: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, nullable=False, default="bestaetigt")  # bestaetigt | storniert
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    storniert_am: Mapped[datetime | None] = mapped_column(DateTime)
    storno_grund: Mapped[str | None] = mapped_column(Text)


class DarlehensZahlung(Base):
    """Tatsächlich gezahlte Darlehensrate – getrennt vom Plan.

    Aus der Bank (Zuordnung „Darlehensrate“) oder von Hand erfasst. Zins und Tilgung bleiben leer,
    bis der Nutzer sie einträgt oder die Aufteilung des Plans ausdrücklich übernimmt: keine erfundene Aufteilung.
    """
    __tablename__ = "darlehenszahlungen"
    __table_args__ = (UniqueConstraint("bank_zuordnung_id", name="uq_dz_bankzuordnung"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    darlehen_id: Mapped[int] = mapped_column(Integer, ForeignKey("darlehen.id", name="fk_dz_darlehen"), nullable=False, index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    ratenmonat: Mapped[date | None] = mapped_column(Date)  # Monatserster, optional; leer = Monat von datum
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # immer positiv
    zinsen: Mapped[Decimal | None] = mapped_column(Geld())
    tilgung: Mapped[Decimal | None] = mapped_column(Geld())
    aufteilung: Mapped[str | None] = mapped_column(String)  # manuell | plan (aus dem Plan übernommen) | leer
    quelle: Mapped[str] = mapped_column(String, nullable=False)  # bank | manuell
    bank_zuordnung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("bank_zuordnungen.id", name="fk_dz_bankzuordnung"))
    # Gemeinsame Kennung der Teile einer von Hand erfassten Gruppenrate (Darlehensgruppe); Löschen nur gemeinsam
    gruppenbuchung: Mapped[str | None] = mapped_column(String(32), index=True)
    notiz: Mapped[str | None] = mapped_column(Text)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Verbraucherpreisindex(Base):
    """Verbraucherpreisindex für Deutschland (Destatis, Tabelle 61111-0002), je Monat und Basisjahr."""
    __tablename__ = "verbraucherpreisindex"
    __table_args__ = (UniqueConstraint("monat", "basisjahr", name="uq_vpi_monat_basis"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    monat: Mapped[date] = mapped_column(Date, nullable=False)  # Monatserster
    basisjahr: Mapped[int] = mapped_column(Integer, nullable=False)  # z. B. 2020 (2020 = 100)
    wert: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    quelle: Mapped[str] = mapped_column(String, nullable=False)  # manuell | api (z. B. n8n) | genesis
    erfasst_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Indexanpassung(Base):
    """Durchgeführte Mietanpassung einer Indexmiete (§ 557b BGB) mit allen Angaben der Erklärung."""
    __tablename__ = "indexanpassungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietvertraege.id", name="fk_indexanpassungen_vertrag"), nullable=False, index=True)
    zugang_am: Mapped[date | None] = mapped_column(Date)  # Bei historischen Nachträgen ggf. unbekannt
    historisch: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    wirksam_ab: Mapped[date] = mapped_column(Date, nullable=False)  # Beginn des übernächsten Monats nach Zugang
    basisjahr: Mapped[int] = mapped_column(Integer, nullable=False)
    index_alt_monat: Mapped[date] = mapped_column(Date, nullable=False)
    index_alt_wert: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    index_neu_monat: Mapped[date] = mapped_column(Date, nullable=False)
    index_neu_wert: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    miete_alt: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    miete_neu: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    kondition_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mietkonditionen.id", name="fk_indexanpassungen_kondition", ondelete="SET NULL"))
    notiz: Mapped[str | None] = mapped_column(Text)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)


# --- Datensicherung über die Oberfläche ---
# Zugangsdaten (Sicherungspasswort, WebDAV-Passwort) liegen NICHT hier, sondern verschlüsselt in data/geheim.

class SicherungEinstellung(Base):
    """Zeitplan und Aufbewahrung; genau eine Zeile (id = 1)."""
    __tablename__ = "sicherung_einstellungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    aktiv: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")  # Zeitplan an/aus
    rhythmus: Mapped[str] = mapped_column(String, nullable=False, default="taeglich", server_default="taeglich")  # taeglich | woechentlich
    uhrzeit: Mapped[str] = mapped_column(String, nullable=False, default="03:15", server_default="03:15")  # HH:MM Ortszeit
    wochentag: Mapped[int] = mapped_column(Integer, nullable=False, default=6, server_default="6")  # 0 = Montag … 6 = Sonntag
    behalten_taeglich: Mapped[int] = mapped_column(Integer, nullable=False, default=7, server_default="7")
    behalten_woechentlich: Mapped[int] = mapped_column(Integer, nullable=False, default=4, server_default="4")
    behalten_monatlich: Mapped[int] = mapped_column(Integer, nullable=False, default=12, server_default="12")
    pruefen_tage: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")  # 0 = keine geplante Prüfung
    geaendert_am: Mapped[datetime | None] = mapped_column(DateTime)  # Zeitplan gilt ab hier (keine Nachholung davor)
    eingerichtet_am: Mapped[datetime | None] = mapped_column(DateTime)  # Sicherungspasswort erzeugt
    notfallblatt_am: Mapped[datetime | None] = mapped_column(DateTime)  # Notfallblatt zuletzt abgerufen


class SicherungZiel(Base):
    __tablename__ = "sicherung_ziele"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    art: Mapped[str] = mapped_column(String, nullable=False)  # lokal | webdav | smb
    pfad: Mapped[str] = mapped_column(String, nullable=False)  # lokal: eingehängter Ordner; webdav: Ordner auf dem Server; smb: Unterordner in der Freigabe
    url: Mapped[str | None] = mapped_column(String)  # webdav: z. B. https://cloud.example.de/remote.php/dav/files/NAME/; smb: Server (Hostname oder IP)
    benutzer: Mapped[str | None] = mapped_column(String)
    anbieter: Mapped[str | None] = mapped_column(String)  # webdav: nextcloud | owncloud | other
    port: Mapped[int | None] = mapped_column(Integer)  # smb: Standard 445
    freigabe: Mapped[str | None] = mapped_column(String)  # smb: Name der Freigabe (Share)
    smb_domaene: Mapped[str | None] = mapped_column(String)  # smb: optionale Domäne für NTLM-Anmeldung
    http_erlaubt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    aktiv: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    angelegt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    verbunden_am: Mapped[datetime | None] = mapped_column(DateTime)  # Repository angelegt bzw. Passwort bestätigt


class SicherungLauf(Base):
    __tablename__ = "sicherung_laeufe"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    art: Mapped[str] = mapped_column(String, nullable=False)  # sicherung | pruefung | verbindung
    ausloeser: Mapped[str] = mapped_column(String, nullable=False)  # hand | plan
    ziel_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("sicherung_ziele.id", name="fk_sicherung_laeufe_ziel", ondelete="SET NULL"), index=True)
    ziel_name: Mapped[str | None] = mapped_column(String)
    gestartet_am: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    beendet_am: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String, nullable=False)  # laeuft | ok | fehler | abgebrochen
    meldung: Mapped[str | None] = mapped_column(Text)
    snapshot: Mapped[str | None] = mapped_column(String)
    dateien: Mapped[int | None] = mapped_column(Integer)
    bytes: Mapped[int | None] = mapped_column(Integer)


# --- Kennzahl-Einstellungen: Wertbasis f\u00fcr den LTV ---

class KennzahlEinstellung(Base):
    """Wertbasis f\u00fcr die Beleihung (LTV); genau eine Zeile (id = 1)."""
    __tablename__ = "kennzahl_einstellungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ltv_wertbasis: Mapped[str] = mapped_column(String, nullable=False, default="bewertung", server_default="bewertung")  # bewertung | ertragswert
    geaendert_am: Mapped[datetime | None] = mapped_column(DateTime)


class VpiAbruf(Base):
    """Protokoll der Abrufe des Verbraucherpreisindex bei GENESIS-Online (Destatis)."""
    __tablename__ = "vpi_abrufe"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    zeitpunkt: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    ausloeser: Mapped[str] = mapped_column(String, nullable=False)  # hand | plan
    status: Mapped[str] = mapped_column(String, nullable=False)  # ok | fehler
    basisjahr: Mapped[int | None] = mapped_column(Integer)
    neue: Mapped[int | None] = mapped_column(Integer)  # neu übernommene Monatswerte
    abweichungen: Mapped[int | None] = mapped_column(Integer)  # vorhandene Werte mit anderem Wert (nicht überschrieben)
    meldung: Mapped[str | None] = mapped_column(Text)

# Erweiterungsmodelle für Alembic und eigenständig gestartete Skripte registrieren.
import app.models_q5  # noqa: E402,F401
import app.models_betriebskosten  # noqa: E402,F401
import app.models_weg  # noqa: E402,F401
import app.models_anschaffungspruefung  # noqa: E402,F401
import app.models_mahnwesen  # noqa: E402,F401
import app.models_darlehensgruppe  # noqa: E402,F401
import app.models_grundriss  # noqa: E402,F401
import app.models_tilgungsersatz  # noqa: E402,F401
import app.models_uebergabe  # noqa: E402,F401
