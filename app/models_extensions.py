from unicodedata import normalize

from sqlalchemy import Boolean, Column, Integer, String, Float, Date, DateTime, ForeignKey, Table, Text, UniqueConstraint
from sqlalchemy.orm import relationship, backref, validates
from sqlalchemy import Numeric, false
from app import zeitbasis
from app.models import Base
from app.geld import Geld

class AuthSitzung(Base):
    """Serverseitig widerrufbare Benutzersitzung mit Token-Digest."""
    __tablename__ = "auth_sitzungen"
    __table_args__ = (UniqueConstraint("referenz", name="uq_auth_sitzungen_referenz"),)
    token_digest = Column(String(64), primary_key=True)
    erstellt_am = Column(DateTime, nullable=False)
    gueltig_bis = Column(DateTime, nullable=False)
    widerrufen_am = Column(DateTime)
    benutzer_id = Column(Integer, ForeignKey("benutzer.id", name="fk_auth_sitzungen_benutzer", ondelete="RESTRICT"), index=True)
    referenz = Column(String(64))
    zuletzt_aktiv = Column(DateTime)
    leerlauf_bis = Column(DateTime)
    browser = Column(String(32))
    mit_faktor = Column(Boolean, nullable=False, server_default=false())

# --- Erweiterungen: Eigentümer, Eigentumsanteile, Bewertungen, Dokumente, Buchungen, variable Darlehen ---

class AuditEreignis(Base):
    """Append-only Historie gelöschter/korrigierter Finanzbuchungen."""
    __tablename__ = "audit_ereignisse"
    id = Column(Integer, primary_key=True)
    quelle = Column(String, nullable=False)
    quelle_id = Column(Integer, nullable=False)
    aktion = Column(String, nullable=False)
    zeitpunkt = Column(DateTime, nullable=False)
    vorher_json = Column(Text, nullable=False)
    nachher_json = Column(Text)
    begruendung = Column(Text, nullable=False)
    akteur_benutzer_id = Column(Integer, ForeignKey("benutzer.id", name="fk_audit_akteur_benutzer", ondelete="RESTRICT"))


class Eigentuemer(Base):
    __tablename__ = 'eigentuemer'
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    typ = Column(String, default='natuerliche_person')  # oder 'gesellschaft'
    kontakt = Column(Text)

    # Kein delete-orphan: Eigentumsanteile sind Eigentumshistorie und werden nie still mitgelöscht.
    anteile = relationship('EigentumsAnteil', back_populates='eigentuemer')

class EigentumsAnteil(Base):
    """Eigentum an einer Einheit: Bruch, Zeitraum, optional Erwerb."""
    __tablename__ = 'eigentumsanteile'
    id = Column(Integer, primary_key=True)
    einheit_id = Column(Integer, ForeignKey('einheiten.id', name='fk_eigentumsanteile_einheit'), nullable=False, index=True)
    eigentuemer_id = Column(Integer, ForeignKey('eigentuemer.id', name='fk_eigentumsanteile_eigentuemer'), nullable=False, index=True)
    zaehler = Column(Integer, nullable=False)
    nenner = Column(Integer, nullable=False)
    gueltig_ab = Column(Date, nullable=False)
    gueltig_bis = Column(Date)  # leer = laufend
    erwerb_id = Column(Integer, ForeignKey('erwerbe.id', name='fk_eigentumsanteile_erwerb'))

    einheit = relationship('Einheit')
    eigentuemer = relationship('Eigentuemer', back_populates='anteile')

class Bewertung(Base):
    __tablename__ = 'bewertungen'
    id = Column(Integer, primary_key=True)
    immobilie_id = Column(Integer, ForeignKey('immobilien.id'), nullable=False)
    # Bewertung einer einzelnen Einheit (z. B. ETW); leer = ganzes Objekt.
    einheit_id = Column(Integer, ForeignKey("einheiten.id", name="fk_bewertungen_einheit"), index=True)
    datum = Column(Date, nullable=False)
    methode = Column(String, nullable=False)  # z.B. 'kaufpreis', 'gutachten', 'schaetzung'
    betrag = Column(Geld(), nullable=False)
    quelle = Column(String)  # Gutachter, Portal, eigene Annahme
    notizen = Column(Text)

    immobilie = relationship('Immobilie', backref='bewertungen')


class MietwertOrt(Base):
    __tablename__ = "mietwert_orte"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    namensschluessel = Column(String, nullable=False, unique=True)
    art = Column(String(10), nullable=False)
    wert = Column(Numeric(12, 6), nullable=False)
    # Geschätzte Marktmiete in EUR je m² Wohnfläche und Monat für Leerstand (30.11.2026)
    marktmiete_qm = Column(Numeric(10, 2))

    @validates("name")
    def _namensschluessel_setzen(self, _attribut: str, name: str) -> str:
        # Namensvergleich mit Unicode-Groß-/Kleinschreibung, Anzeige mit der erfassten Schreibweise.
        self.namensschluessel = normalize("NFC", name.casefold())
        return name


class MietwertObjekt(Base):
    __tablename__ = "mietwert_objekte"

    immobilie_id = Column(Integer, ForeignKey("immobilien.id", ondelete="CASCADE"), primary_key=True)
    ort_id = Column(Integer, ForeignKey("mietwert_orte.id"), index=True)
    art = Column(String(10))
    wert = Column(Numeric(12, 6))
    marktmiete_qm = Column(Numeric(10, 2))


class EinheitBankangaben(Base):
    """Bank- und Bewertungsangaben einer Einheit (30.11.2026).

    Abweichender Bewertungsansatz und Marktmiete (sonst gilt Objekt, dann Ort) sowie der Freitext
    „Besonderheit“ für die Banktabellen.
    """
    __tablename__ = "einheit_bankangaben"

    einheit_id = Column(Integer, ForeignKey("einheiten.id", ondelete="CASCADE"), primary_key=True)
    art = Column(String(10))
    wert = Column(Numeric(12, 6))
    marktmiete_qm = Column(Numeric(10, 2))
    besonderheit = Column(Text)

    def leer(self) -> bool:
        return self.art is None and self.wert is None and self.marktmiete_qm is None and not self.besonderheit


class MietvertragEmpfangskonto(Base):
    """Vertraglich vorgesehenes Empfangskonto der Miete mit Gültigkeit (Banktabelle 2, 30.11.2026)."""
    __tablename__ = "mietvertrag_empfangskonten"
    __table_args__ = (UniqueConstraint("mietvertrag_id", "gueltig_ab", name="uq_empfangskonto_vertrag_ab"),)

    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id", ondelete="CASCADE"), nullable=False, index=True)
    bankkonto_id = Column(Integer, ForeignKey("bankkonten.id", ondelete="RESTRICT"), nullable=False, index=True)
    gueltig_ab = Column(Date, nullable=False)
    gueltig_bis = Column(Date)

    bankkonto = relationship("Bankkonto")


class Dokument(Base):
    __tablename__ = 'dokumente'
    id = Column(Integer, primary_key=True)
    objekt_typ = Column(String, nullable=False)  # 'immobilie', 'einheit', 'mietvertrag', 'darlehen', 'projekt'
    objekt_id = Column(Integer, nullable=False)
    kategorie = Column(String, nullable=False)  # 'mietvertrag', 'rechnung', 'darlehensvertrag', ...
    dateiname = Column(String, nullable=False)
    pfad = Column(Text, nullable=False)  # z.B. Pfad im Dateisystem oder S3/MinIO-Key
    sha256 = Column(String, index=True)
    hochgeladen_am = Column(Date)
    beschreibung = Column(Text)
    # Ergänzt in Schritt 2.6
    groesse = Column(Integer)  # Bytes
    mime_typ = Column(String)
    dokument_datum = Column(Date)  # Datum des Schriftstücks, z. B. des Schreibens
    geloescht_am = Column(DateTime)  # gesetzt = im Papierkorb

class Buchung(Base):
    __tablename__ = 'buchungen'
    id = Column(Integer, primary_key=True)
    immobilie_id = Column(Integer, ForeignKey('immobilien.id'), nullable=False)
    einheit_id = Column(Integer, ForeignKey('einheiten.id'))
    datum = Column(Date, nullable=False)
    betrag = Column(Geld(), nullable=False)  # positive Einnahme, negative Ausgabe
    typ = Column(String, nullable=False)  # 'miete', 'ausgabe', 'zins', 'tilgung', 'sonstiges'
    kategorie = Column(String)  # feiner: 'nebenkosten', 'verwaltung', 'ruecklage', 'wartung', ...
    beschreibung = Column(Text)
    dokument_id = Column(Integer, ForeignKey('dokumente.id'))

    immobilie = relationship('Immobilie', backref='buchungen')
    einheit = relationship('Einheit', backref='buchungen')
    dokument = relationship('Dokument')

class Zinsperiode(Base):
    __tablename__ = 'zinsperioden'
    id = Column(Integer, primary_key=True)
    darlehen_id = Column(Integer, ForeignKey('darlehen.id'), nullable=False)
    beginn = Column(Date, nullable=False)
    ende = Column(Date, nullable=False)
    zinssatz = Column(Float, nullable=False)
    rate = Column(Geld())  # neue monatliche Rate ab dieser Zinsperiode; leer = bisherige Rate

    darlehen = relationship('Darlehen', backref='zinsperioden')

class Sondertilgung(Base):
    __tablename__ = 'sondertilgungen'
    id = Column(Integer, primary_key=True)
    darlehen_id = Column(Integer, ForeignKey('darlehen.id'), nullable=False)
    datum = Column(Date, nullable=False)
    betrag = Column(Geld(), nullable=False)
    quelle = Column(String)  # z.B. 'Eigenkapital', 'Rücklagen'

    darlehen = relationship('Darlehen', backref='sondertilgungen')


class DarlehensBelastung(Base):
    """Belastung am Darlehenskonto, z. B. Bereitstellungszinsen oder Gebühr (30.11.2026).

    Erhöht die Restschuld zum Datum und wird ab dem Folgetag mitverzinst. Steuerlich als
    Finanzierungskosten über die verknüpfte Ausgabe (nicht zahlungswirksam).
    """
    __tablename__ = "darlehen_belastungen"
    id = Column(Integer, primary_key=True)
    darlehen_id = Column(Integer, ForeignKey("darlehen.id", ondelete="CASCADE"), nullable=False, index=True)
    datum = Column(Date, nullable=False)
    betrag = Column(Geld(), nullable=False)
    art = Column(String(30), nullable=False)  # bereitstellungszinsen | gebuehr | sonstiges
    notiz = Column(Text)
    ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", ondelete="SET NULL"), index=True)

    darlehen = relationship("Darlehen", backref=backref("belastungen", passive_deletes=True))


class Auszahlung(Base):
    """Teilauszahlung eines Darlehens (Valuta + Betrag); leer = einmalige Vollauszahlung am laufzeit_beginn (T3a)."""
    __tablename__ = 'darlehen_auszahlungen'
    id = Column(Integer, primary_key=True)
    darlehen_id = Column(Integer, ForeignKey('darlehen.id', ondelete='CASCADE'), nullable=False, index=True)
    datum = Column(Date, nullable=False)  # Valuta
    betrag = Column(Geld(), nullable=False)
    notiz = Column(String)

    darlehen = relationship('Darlehen', backref=backref('auszahlungen', cascade='all, delete-orphan', passive_deletes=True))

class DarlehenRatenaenderung(Base):
    """Ratenänderung eines Darlehens (05.12.2026): neue Rate, Tilgungsaussetzung oder Ratenaussetzung.

    `ab` muss kein Ratentermin sein; es gilt der erste Ratentermin >= ab (bzw. der letzte <= bis).
    """
    __tablename__ = "darlehen_ratenaenderungen"
    id = Column(Integer, primary_key=True)
    darlehen_id = Column(Integer, ForeignKey("darlehen.id", ondelete="CASCADE"), nullable=False, index=True)
    art = Column(String(30), nullable=False)  # rate | tilgungsaussetzung | ratenaussetzung
    ab = Column(Date, nullable=False)  # erster betroffener Ratentermin (erster Termin >= ab)
    bis = Column(Date)  # letzter betroffener Ratentermin; Pflicht bei den beiden Aussetzungen, leer bei rate
    rate = Column(Geld())  # Pflicht bei art=rate; optional bei Aussetzungen = Rate danach
    notiz = Column(Text)
    dokument_id = Column(Integer, ForeignKey("dokumente.id", ondelete="SET NULL"), index=True)  # z. B. Vereinbarung
    erstellt_am = Column(DateTime, nullable=False, default=lambda: zeitbasis.jetzt())

    darlehen = relationship("Darlehen", backref=backref("ratenaenderungen", cascade="all, delete-orphan", passive_deletes=True))
    dokument = relationship("Dokument")


class Mietkondition(Base):
    __tablename__ = "mietkonditionen"

    id = Column(Integer, primary_key=True, index=True)
    mietvertrag_id = Column(
        Integer, ForeignKey("mietvertraege.id"), nullable=False, index=True
    )

    gueltig_ab = Column(Date, nullable=False)
    gueltig_bis = Column(Date, nullable=True)

    kaltmiete = Column(Geld(), nullable=True)
    nk_vorauszahlung = Column(Geld(), nullable=True)
    stellplatzmiete = Column(Geld(), nullable=True)
    # Beleg der Kondition, z. B. das Mieterhöhungsschreiben
    dokument_id = Column(Integer, ForeignKey("dokumente.id", name="fk_mietkonditionen_dokument_id"), nullable=True)

    kommentar = Column(String, nullable=True)

    mietvertrag = relationship("Mietvertrag", back_populates="konditionen")


# --- Bankumsatzimport ---
# Lokal exportierte Kontoumsätze; keine Bankzugangsdaten. Umsätze sind beobachteter Zahlungsfluss,
# keine Buchungen: Zuordnungen zu Mieten, Ausgaben usw. entstehen erst nach Bestätigung.

# Kontoinhaber (23.11.2026): meist die Eigentümer der Einheiten, aber nicht zwingend; auch Gemeinschaftskonten.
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
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    iban = Column(String)  # wird in der Oberfläche maskiert
    bank = Column(String)
    art = Column(String, nullable=False, default="objekt")  # objekt | gemischt (auch private Umsätze)
    aktiv = Column(Boolean, nullable=False, default=True)
    notiz = Column(Text)
    entgelt_grundlage = Column(String, nullable=False, default="gleich", server_default="gleich")
    abgeglichen_bis = Column(Date)  # vom Nutzer bestätigter Kontoabgleich

    inhaber = relationship("Eigentuemer", secondary=bankkonto_inhaber, order_by="Eigentuemer.name", passive_deletes=True)
    einheiten = relationship("Einheit", secondary=bankkonto_einheiten, order_by="Einheit.id", passive_deletes=True)


class BankImportLauf(Base):
    __tablename__ = "bank_importlaeufe"
    id = Column(Integer, primary_key=True)
    bankkonto_id = Column(Integer, ForeignKey("bankkonten.id", name="fk_bank_importlaeufe_konto"), nullable=False, index=True)
    zeitpunkt = Column(DateTime, nullable=False)
    dateiname = Column(String)
    sha256 = Column(String(64), nullable=False, index=True)
    groesse = Column(Integer, nullable=False)
    profil_json = Column(Text, nullable=False)  # Spaltenzuordnung und Format, so wie importiert
    zeilen = Column(Integer, nullable=False)
    importiert = Column(Integer, nullable=False)
    dubletten = Column(Integer, nullable=False)
    fehler = Column(Integer, nullable=False)
    status = Column(String, nullable=False)  # importiert | wiederholung


class BankUmsatz(Base):
    __tablename__ = "bank_umsaetze"
    id = Column(Integer, primary_key=True)
    bankkonto_id = Column(Integer, ForeignKey("bankkonten.id", name="fk_bank_umsaetze_konto"), nullable=False, index=True)
    importlauf_id = Column(Integer, ForeignKey("bank_importlaeufe.id", name="fk_bank_umsaetze_lauf"), nullable=False, index=True)
    quellzeile = Column(Integer, nullable=False)  # Zeilennummer in der Datei (1 = erste Zeile)
    buchungstag = Column(Date, nullable=False)
    valuta = Column(Date)
    betrag = Column(Geld(), nullable=False)  # mit Vorzeichen: Eingang positiv, Ausgang negativ
    saldo = Column(Geld())  # Saldo nach Buchung, falls die Datei ihn enthält (hilft bei Dubletten ohne Bank-ID)
    waehrung = Column(String(3), nullable=False, default="EUR")
    gegenpartei = Column(String)
    gegen_iban = Column(String)
    verwendungszweck = Column(Text)
    bank_id = Column(String)  # Transaktions-ID der Bank, falls vorhanden
    fingerprint = Column(String(64), nullable=False, index=True)
    status = Column(String, nullable=False, default="offen")  # offen | teilweise | zugeordnet
    hinweis = Column(Text)  # z. B. „gleiche Buchung mehrfach in der Datei“


class BankZuordnung(Base):
    """Bestätigte Zuordnung (eines Teils) eines Bankumsatzes.

    Wird nie gelöscht: Eine Korrektur storniert die Zuordnung und macht ihre Wirkung rückgängig
    (Zahlung/Ausgabe mit Audit-Snapshot), die Zuordnung selbst bleibt als Historie erhalten.
    """
    __tablename__ = "bank_zuordnungen"
    id = Column(Integer, primary_key=True)
    bankumsatz_id = Column(Integer, ForeignKey("bank_umsaetze.id", name="fk_bank_zuordnungen_umsatz"), nullable=False, index=True)
    # mietzahlung | kaution | mieter_sonstiges | kaution_rueckzahlung | ausgabe | darlehensrate | umbuchung | privat | sonstiges
    # | ruecklastschrift (Abfluss, der eine frühere Gutschrift zurückbucht) | zurueckgebucht (Gegenstück an der Gutschrift)
    # | erwerb (Kauf/Erwerbsnebenkosten, beide Richtungen) | darlehen_auszahlung (Eingang) | bankentgelt (Ausgang) | kapitalertrag (Eingang)
    ziel = Column(String, nullable=False)
    betrag = Column(Geld(), nullable=False)  # Anteil, bei gerundeten Teilausgaben auch null
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id", name="fk_bank_zuordnungen_vertrag"))
    zahlung_id = Column(Integer, ForeignKey("zahlungen.id", name="fk_bank_zuordnungen_zahlung", ondelete="SET NULL"))
    kautionsbewegung_id = Column(Integer, ForeignKey("kautionsbewegungen.id", name="fk_bank_zuordnungen_kaution", ondelete="SET NULL"))
    ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", name="fk_bank_zuordnungen_ausgabe", ondelete="SET NULL"))
    gruppenbuchung = Column(String(32), index=True)
    ausgabe_erstellt = Column(Boolean, nullable=False, default=False)  # Ausgabe wurde aus dem Umsatz angelegt
    ausgabe_bezahlt_gesetzt = Column(Boolean, nullable=False, default=False)  # „bezahlt am“ wurde durch die Zuordnung gesetzt
    skonto_uebernehmen_gesetzt = Column(Boolean, nullable=False, default=False)  # Zuordnung hat ein Skonto auf die Ausgabe gesetzt (02.12.2026)
    darlehen_id = Column(Integer, ForeignKey("darlehen.id", name="fk_bank_zuordnungen_darlehen"))
    # Erwerb / Erwerbsnebenkosten (04.12.2026): Ziel "erwerb" (beide Richtungen: Zahlung = Ausgang, Erstattung = Eingang)
    erwerb_id = Column(Integer, ForeignKey("erwerbe.id", name="fk_bank_zuordnungen_erwerb"), index=True)
    erwerb_nebenkosten_id = Column(Integer, ForeignKey("erwerb_nebenkosten.id", name="fk_bank_zuordnungen_nk"), index=True)
    erwerb_bezahlt_gesetzt = Column(Boolean, nullable=False, default=False)  # "bezahlt am" wurde durch die Zuordnung gesetzt
    bankentgelt_art = Column(String)  # Ziel "bankentgelt": kontofuehrung | sollzinsen | sonstiges_entgelt (04.12.2026)
    # Rücklastschrift: Verweis zwischen Rücklastschrift und zurückgebuchter Gutschrift
    bezug_umsatz_id = Column(Integer, ForeignKey("bank_umsaetze.id", name="fk_bank_zuordnungen_bezug"))
    notiz = Column(Text)
    status = Column(String, nullable=False, default="bestaetigt")  # bestaetigt | storniert
    erstellt_am = Column(DateTime, nullable=False)
    storniert_am = Column(DateTime)
    storno_grund = Column(Text)


class DarlehensZahlung(Base):
    """Tatsächlich gezahlte Darlehensrate – getrennt vom Plan.

    Aus der Bank (Zuordnung „Darlehensrate“) oder von Hand erfasst. Zins und Tilgung bleiben leer,
    bis der Nutzer sie einträgt oder die Aufteilung des Plans ausdrücklich übernimmt: keine erfundene Aufteilung.
    """
    __tablename__ = "darlehenszahlungen"
    __table_args__ = (UniqueConstraint("bank_zuordnung_id", name="uq_dz_bankzuordnung"),)
    id = Column(Integer, primary_key=True)
    darlehen_id = Column(Integer, ForeignKey("darlehen.id", name="fk_dz_darlehen"), nullable=False, index=True)
    datum = Column(Date, nullable=False)
    ratenmonat = Column(Date)  # Monatserster, optional (06.12.2026); leer = Monat von datum
    betrag = Column(Geld(), nullable=False)  # immer positiv
    zinsen = Column(Geld())
    tilgung = Column(Geld())
    aufteilung = Column(String)  # manuell | plan (aus dem Plan übernommen) | leer
    quelle = Column(String, nullable=False)  # bank | manuell
    bank_zuordnung_id = Column(Integer, ForeignKey("bank_zuordnungen.id", name="fk_dz_bankzuordnung"))
    notiz = Column(Text)
    erstellt_am = Column(DateTime, nullable=False)


class Verbraucherpreisindex(Base):
    """Verbraucherpreisindex für Deutschland (Destatis, Tabelle 61111-0002), je Monat und Basisjahr (23.11.2026)."""
    __tablename__ = "verbraucherpreisindex"
    __table_args__ = (UniqueConstraint("monat", "basisjahr", name="uq_vpi_monat_basis"),)
    id = Column(Integer, primary_key=True)
    monat = Column(Date, nullable=False)  # Monatserster
    basisjahr = Column(Integer, nullable=False)  # z. B. 2020 (2020 = 100)
    wert = Column(Numeric(8, 2), nullable=False)
    quelle = Column(String, nullable=False)  # manuell | api (z. B. n8n) | genesis
    erfasst_am = Column(DateTime, nullable=False)


class Indexanpassung(Base):
    """Durchgeführte Mietanpassung einer Indexmiete (§ 557b BGB) mit allen Angaben der Erklärung."""
    __tablename__ = "indexanpassungen"
    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id", name="fk_indexanpassungen_vertrag"), nullable=False, index=True)
    zugang_am = Column(Date)  # Bei historischen Nachträgen ggf. unbekannt
    historisch = Column(Boolean, nullable=False, server_default=false())
    wirksam_ab = Column(Date, nullable=False)  # Beginn des übernächsten Monats nach Zugang
    basisjahr = Column(Integer, nullable=False)
    index_alt_monat = Column(Date, nullable=False)
    index_alt_wert = Column(Numeric(8, 2), nullable=False)
    index_neu_monat = Column(Date, nullable=False)
    index_neu_wert = Column(Numeric(8, 2), nullable=False)
    miete_alt = Column(Geld(), nullable=False)
    miete_neu = Column(Geld(), nullable=False)
    kondition_id = Column(Integer, ForeignKey("mietkonditionen.id", name="fk_indexanpassungen_kondition", ondelete="SET NULL"))
    notiz = Column(Text)
    erstellt_am = Column(DateTime, nullable=False)


# --- Datensicherung über die Oberfläche ---
# Zugangsdaten (Sicherungspasswort, WebDAV-Passwort) liegen NICHT hier, sondern verschlüsselt in data/geheim.

class SicherungEinstellung(Base):
    """Zeitplan und Aufbewahrung; genau eine Zeile (id = 1)."""
    __tablename__ = "sicherung_einstellungen"
    id = Column(Integer, primary_key=True)
    aktiv = Column(Boolean, nullable=False, default=False, server_default="0")  # Zeitplan an/aus
    rhythmus = Column(String, nullable=False, default="taeglich", server_default="taeglich")  # taeglich | woechentlich
    uhrzeit = Column(String, nullable=False, default="03:15", server_default="03:15")  # HH:MM Ortszeit
    wochentag = Column(Integer, nullable=False, default=6, server_default="6")  # 0 = Montag … 6 = Sonntag
    behalten_taeglich = Column(Integer, nullable=False, default=7, server_default="7")
    behalten_woechentlich = Column(Integer, nullable=False, default=4, server_default="4")
    behalten_monatlich = Column(Integer, nullable=False, default=12, server_default="12")
    pruefen_tage = Column(Integer, nullable=False, default=30, server_default="30")  # 0 = keine geplante Prüfung
    geaendert_am = Column(DateTime)  # Zeitplan gilt ab hier (keine Nachholung davor)
    eingerichtet_am = Column(DateTime)  # Sicherungspasswort erzeugt
    notfallblatt_am = Column(DateTime)  # Notfallblatt zuletzt abgerufen


class SicherungZiel(Base):
    __tablename__ = "sicherung_ziele"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    art = Column(String, nullable=False)  # lokal | webdav | smb
    pfad = Column(String, nullable=False)  # lokal: eingehängter Ordner; webdav: Ordner auf dem Server; smb: Unterordner in der Freigabe
    url = Column(String)  # webdav: z. B. https://cloud.example.de/remote.php/dav/files/NAME/; smb: Server (Hostname oder IP)
    benutzer = Column(String)
    anbieter = Column(String)  # webdav: nextcloud | owncloud | other
    port = Column(Integer)  # smb: Standard 445
    freigabe = Column(String)  # smb: Name der Freigabe (Share)
    smb_domaene = Column(String)  # smb: optionale Domäne für NTLM-Anmeldung
    http_erlaubt = Column(Boolean, nullable=False, default=False, server_default="0")
    aktiv = Column(Boolean, nullable=False, default=True, server_default="1")
    angelegt_am = Column(DateTime, nullable=False)
    verbunden_am = Column(DateTime)  # Repository angelegt bzw. Passwort bestätigt


class SicherungLauf(Base):
    __tablename__ = "sicherung_laeufe"
    id = Column(Integer, primary_key=True)
    art = Column(String, nullable=False)  # sicherung | pruefung | verbindung
    ausloeser = Column(String, nullable=False)  # hand | plan
    ziel_id = Column(Integer, ForeignKey("sicherung_ziele.id", name="fk_sicherung_laeufe_ziel", ondelete="SET NULL"), index=True)
    ziel_name = Column(String)
    gestartet_am = Column(DateTime, nullable=False, index=True)
    beendet_am = Column(DateTime)
    status = Column(String, nullable=False)  # laeuft | ok | fehler | abgebrochen
    meldung = Column(Text)
    snapshot = Column(String)
    dateien = Column(Integer)
    bytes = Column(Integer)


# --- Kennzahl-Einstellungen (03.12.2026): Wertbasis f\u00fcr den LTV ---

class KennzahlEinstellung(Base):
    """Wertbasis f\u00fcr die Beleihung (LTV); genau eine Zeile (id = 1)."""
    __tablename__ = "kennzahl_einstellungen"
    id = Column(Integer, primary_key=True)
    ltv_wertbasis = Column(String, nullable=False, default="bewertung", server_default="bewertung")  # bewertung | ertragswert
    geaendert_am = Column(DateTime)


class VpiAbruf(Base):
    """Protokoll der Abrufe des Verbraucherpreisindex bei GENESIS-Online (Destatis)."""
    __tablename__ = "vpi_abrufe"
    id = Column(Integer, primary_key=True)
    zeitpunkt = Column(DateTime, nullable=False, index=True)
    ausloeser = Column(String, nullable=False)  # hand | plan
    status = Column(String, nullable=False)  # ok | fehler
    basisjahr = Column(Integer)
    neue = Column(Integer)  # neu übernommene Monatswerte
    abweichungen = Column(Integer)  # vorhandene Werte mit anderem Wert (nicht überschrieben)
    meldung = Column(Text)

# Erweiterungsmodelle für Alembic und eigenständig gestartete Skripte registrieren.
import app.models_q5  # noqa: E402,F401
import app.models_betriebskosten  # noqa: E402,F401
import app.models_weg  # noqa: E402,F401
import app.models_anschaffungspruefung  # noqa: E402,F401
import app.models_mahnwesen  # noqa: E402,F401
import app.models_darlehensgruppe  # noqa: E402,F401
