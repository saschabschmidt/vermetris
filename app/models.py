from decimal import Decimal

from sqlalchemy import CheckConstraint, Column, Integer, String, Float, Boolean, Date, DateTime, ForeignKey, Index, JSON, Numeric, Table, Text, UniqueConstraint, false
from sqlalchemy.orm import relationship, declarative_base

from app import zeitbasis
from app.geld import Geld

Base = declarative_base()

# Weitere Einheiten eines Mietvertrags (Entscheidung 3.4); die Haupteinheit steht in
# mietvertraege.einheit_id.
mietvertrag_einheiten = Table(
    "mietvertrag_einheiten",
    Base.metadata,
    Column("mietvertrag_id", Integer, ForeignKey("mietvertraege.id", name="fk_mve_mietvertrag"), primary_key=True),
    Column("einheit_id", Integer, ForeignKey("einheiten.id", name="fk_mve_einheit"), primary_key=True),
)

# Einheiten, die ein Darlehen finanziert (Wunsch vom 23.11.2026: Restschuld und Beleihung je Einheit).
# Leer = Standard: die Einheiten des finanzierten Erwerbs im Objekt, ohne Erwerb alle Einheiten des Objekts.
darlehen_einheiten = Table(
    "darlehen_einheiten",
    Base.metadata,
    Column("darlehen_id", Integer, ForeignKey("darlehen.id", name="fk_dle_darlehen", ondelete="CASCADE"), primary_key=True),
    Column("einheit_id", Integer, ForeignKey("einheiten.id", name="fk_dle_einheit", ondelete="CASCADE"), primary_key=True),
)


class Erwerb(Base):
    """Ein Kaufvorgang (Entscheidung 3.7); umfasst Einheiten aus einem oder mehreren Objekten."""
    __tablename__ = "erwerbe"
    id = Column(Integer, primary_key=True)
    bezeichnung = Column(String)
    # Stichtag des Erwerbs: Übergang von Nutzen und Lasten. Er steuert
    # Eigentum ab, Mietzuordnung und den AfA-Beginn, jeweils abweichend regelbar.
    datum = Column(Date, nullable=False)
    datum_vorlaeufig = Column(Boolean, nullable=False, default=False, server_default=false())
    assistent_anfrage_id = Column(String(32), unique=True, index=True)
    art = Column(String, nullable=False, default="kauf", server_default="kauf")  # kauf | erbschaft | schenkung | neubau | sonstiges
    vertragsdatum = Column(Date)  # Beurkundung
    mieten_ab = Column(Date)  # abweichend laut Notarvertrag; leer = datum
    lasten_ab = Column(Date)  # abweichend laut Notarvertrag; leer = datum
    kaufpreis = Column(Geld(), nullable=False)  # bei Erbschaft/Schenkung 0
    notiz = Column(Text)
    # Unentgeltlicher Erwerb: Werte des Rechtsvorgängers (Fortführung der AfA; Vorschlag)
    vorgaenger_afa_basis = Column(Geld())
    vorgaenger_afa_bisher = Column(Geld())
    vorgaenger_anschaffung_am = Column(Date)
    # Steuer: Aufteilung Gebäude/Boden und AfA
    gebaeudeanteil_methode = Column(String)  # frei | kaufvertrag | arbeitshilfe
    gebaeudeanteil = Column(Geld())  # Prozent der Anschaffungskosten, die auf das Gebäude entfallen
    afa_satz = Column(Geld())  # Prozent je Jahr
    afa_beginn = Column(Date)  # leer = Kaufdatum
    baujahr = Column(Integer)
    arbeitshilfe = Column(Text)  # JSON: Eingaben für die BMF-Arbeitshilfe

    einheiten = relationship("Einheit", back_populates="erwerb")
    nebenkosten_positionen = relationship("ErwerbNebenkosten", back_populates="erwerb", cascade="all, delete-orphan",
                                          order_by="ErwerbNebenkosten.id")

    @property
    def nebenkosten(self):
        """Anschaffungsnebenkosten: Käufer-Positionen mit steuerlichem Vorschlag
        „Anschaffung“. None, solange keine Position erfasst ist."""
        if not self.nebenkosten_positionen:
            return None
        from decimal import Decimal
        return sum((p.betrag for p in self.nebenkosten_positionen
                    if p.traeger == "kaeufer" and p.steuer == "anschaffung" and p.betrag is not None), Decimal("0.00"))


class ErwerbNebenkosten(Base):
    """Eine Nebenkostenposition eines Erwerbs."""
    __tablename__ = "erwerb_nebenkosten"
    id = Column(Integer, primary_key=True)
    erwerb_id = Column(Integer, ForeignKey("erwerbe.id", name="fk_erwerb_nebenkosten_erwerb", ondelete="CASCADE"), nullable=False, index=True)
    art = Column(String, nullable=False)
    bezeichnung = Column(String)
    betrag = Column(Geld())  # bei Kostenträger Verkäufer optional
    status = Column(String, nullable=False, default="rechnung", server_default="rechnung")  # schaetzung | rechnung
    traeger = Column(String, nullable=False, default="kaeufer", server_default="kaeufer")  # kaeufer | verkaeufer
    steuer = Column(String, nullable=False, default="anschaffung", server_default="anschaffung")  # anschaffung | finanzierung | sofort
    schaetz_satz = Column(Numeric(6, 3))  # Prozent vom Kaufpreis, wenn geschätzt
    beleg_dokument_id = Column(Integer, ForeignKey("dokumente.id", name="fk_erwerb_nebenkosten_beleg", ondelete="SET NULL"))
    # Finanzierungskosten (z. B. Grundschuld) einem Darlehen zuordnen
    darlehen_id = Column(Integer, ForeignKey("darlehen.id", name="fk_erwerb_nebenkosten_darlehen", ondelete="SET NULL"))
    bezahlt_am = Column(Date)  # Zahlungsdatum; auch von Hand pflegbar, sonst aus Bankzuordnungen (04.12.2026)
    notiz = Column(Text)

    erwerb = relationship("Erwerb", back_populates="nebenkosten_positionen")

class Immobilie(Base):
    __tablename__ = 'immobilien'
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    adresse = Column(String, nullable=False)
    # Kaufdaten am Erwerb, Eigentum je Einheit, „finanziert“ ergibt sich aus den Darlehen.
    bundesland = Column(String(2))  # z. B. "NW"; bestimmt die Feiertage für die Fälligkeit (3.2)
    flurstueck = Column(Text)  # Gemarkung, Flur, Flurstück(e) – Freitext
    titelbild_dokument_id = Column(Integer)  # Foto aus den Dokumenten des Objekts (z. B. für den Bankbericht)
   
    einheiten = relationship('Einheit', back_populates='immobilie')
    darlehen = relationship('Darlehen', back_populates='immobilie')

class Einheit(Base):
    __tablename__ = 'einheiten'
    id = Column(Integer, primary_key=True)
    immobilie_id = Column(Integer, ForeignKey('immobilien.id'), nullable=False)
    typ = Column(String, nullable=False)  # Wohnung, Garage, Stellplatz
    bezeichnung = Column(String)  # z. B. "WE 12" oder "TG 4"; eigene Nummerierung, nur intern
    # Nummer der Hausverwaltung, an Klingel und Briefkasten (11.12.2026); nur in Schreiben an Mieter und Verwaltung
    nummer_im_haus = Column(String)
    flaeche = Column(Float)
    zimmeranzahl = Column(Float)  # auch halbe Zimmer, z. B. 2,5 (11.12.2026)
    erwerb_id = Column(Integer, ForeignKey("erwerbe.id", name="fk_einheiten_erwerb_id"), index=True)
    # Anteil am Kaufpreis des Erwerbs; nötig, wenn ein Erwerb mehrere Objekte umfasst.
    kaufpreisanteil = Column(Geld())
    # Miteigentumsanteil (MEA) bzw. Bruchteil am Flurstück laut Teilungserklärung, z. B. 125/1000
    mea_zaehler = Column(Numeric(18, 6))  # MEA laut Teilungserklärung bzw. Grundbuch; auch mit Nachkommastellen, z. B. 4,888/1000 (23.11.2026)
    mea_nenner = Column(Numeric(18, 6))  # MEA bzw. Bruchteil am Flurstück laut Teilungserklärung bzw. Grundbuch
    # Aktenzeichen laut Grundsteuermessbescheid (bisher Einheitswert-Aktenzeichen), Anlage V Zeile 6
    grundsteuer_aktenzeichen = Column(String)
    titelbild_dokument_id = Column(Integer)  # Foto aus den Dokumenten der Einheit
    # Bank- und Bewertungsangaben in eigener Tabelle (30.11.2026), damit ältere Migrationsstände
    # die Einheitentabelle unverändert behalten.
    bankangaben = relationship("EinheitBankangaben", uselist=False, cascade="all, delete-orphan", passive_deletes=True)

    immobilie = relationship('Immobilie', back_populates='einheiten')
    erwerb = relationship("Erwerb", back_populates="einheiten")
    mietvertraege = relationship('Mietvertrag', back_populates='einheit')

    @property
    def besonderheit(self):
        """Freitext „Besonderheit“ für die Banktabellen; nur in der Verwaltung sichtbar."""
        return self.bankangaben.besonderheit if self.bankangaben is not None else None

    @besonderheit.setter
    def besonderheit(self, wert):
        if self.bankangaben is None:
            if wert is None:
                return
            from app.models_extensions import EinheitBankangaben
            self.bankangaben = EinheitBankangaben()
        self.bankangaben.besonderheit = wert

class Mieter(Base):
    __tablename__ = 'mieter'
    id = Column(Integer, primary_key=True)
    vorname = Column(String, nullable=False)
    nachname = Column(String, nullable=False)
    kontakt_daten = Column(Text)  # JSON or structured text

    parteien = relationship("MietvertragPartei", back_populates="mieter")

class Mietvertrag(Base):
    __tablename__ = 'mietvertraege'
    id = Column(Integer, primary_key=True)
    einheit_id = Column(Integer, ForeignKey('einheiten.id'), nullable=False)
    startdatum = Column(Date, nullable=False)
    enddatum = Column(Date)
    miete_brutto = Column(Geld(), nullable=True)  # veraltet, Soll kommt aus Mietkondition
    dokumente = Column(Text)  # Pfade oder Referenzen zu PDFs
    # Abweichender Fälligkeitstag (Kalendertag 1–28); leer = 3. Werktag (3.2)
    faelligkeitstag = Column(Integer)
    # Mietkonto geführt ab (Monatserster, leer = ab Vertragsbeginn) und Saldo
    # zu diesem Stichtag (> 0 Rückstand, < 0 Guthaben). Vorverlegen trägt Historie nach.
    konto_ab = Column(Date)
    anfangssaldo = Column(Geld())
    anfangssaldo_kommentar = Column(Text)
    # Kündigung (23.11.2026): Erinnerung in den Übersichten; setzt das Vertragsende nicht selbst
    kuendigung_zum = Column(Date)
    kuendigung_eingang = Column(Date)
    kuendigung_durch = Column(String)  # mieter | vermieter | einvernehmlich
    kuendigung_notiz = Column(Text)
    # Mietart und Nebenkosten (23.11.2026): standard | index (§ 557b BGB) | staffel (§ 557a BGB)
    mietart = Column(String, nullable=False, default="standard", server_default="standard")
    # vorauszahlung (mit Abrechnung) | pauschale (Betriebskostenpauschale) | inklusiv (Bruttomiete)
    nebenkosten_art = Column(String, nullable=False, default="vorauszahlung", server_default="vorauszahlung")
    # Indexmiete: Ausgangsindex laut Vertrag (Monat und Wert des Verbraucherpreisindex, Basisjahr der Reihe)
    index_basis_monat = Column(Date)
    index_basis_wert = Column(Numeric(8, 2))
    index_basisjahr = Column(Integer)
    abschluss_am = Column(Date)  # Tag des Vertragsschlusses (für den damals veröffentlichten Indexstand)

    einheit = relationship('Einheit', back_populates='mietvertraege')
    zahlungen = relationship('Zahlung', back_populates='mietvertrag')
    rueckzahlungen = relationship("Mietrueckzahlung", passive_deletes="all", order_by="(Mietrueckzahlung.datum, Mietrueckzahlung.id)")
    konditionen = relationship("Mietkondition", back_populates="mietvertrag", cascade="all, delete-orphan",)
    parteien = relationship(
        "MietvertragPartei", back_populates="mietvertrag", cascade="all, delete-orphan",
        order_by="[MietvertragPartei.reihenfolge, MietvertragPartei.id]",
    )
    weitere_einheiten = relationship("Einheit", secondary=mietvertrag_einheiten, order_by="Einheit.id")
    forderungen = relationship("Forderung", back_populates="mietvertrag", cascade="all, delete-orphan")
    kautionsbewegungen = relationship("Kautionsbewegung", back_populates="mietvertrag", cascade="all, delete-orphan", order_by="Kautionsbewegung.datum")
    kautionsanteile = relationship("Kautionsanteil", back_populates="mietvertrag", cascade="all, delete-orphan", order_by="Kautionsanteil.id")

    @property
    def kaution(self):
        """Deprecated, abgeleitet aus kautionsanteilen: Summe der Anteile (None ohne Anteil)."""
        if not self.kautionsanteile:
            return None
        return sum((a.betrag for a in self.kautionsanteile if a.betrag is not None), Decimal("0.00"))

    @kaution.setter
    def kaution(self, wert):
        """Setzt den Betrag des einzigen Anteils bzw. legt einen Anteil „gemeinsam“ an
        (Übergang, damit kaution=... in API und Tests weiter funktioniert)."""
        if not self.kautionsanteile:
            self.kautionsanteile.append(Kautionsanteil(betrag=wert))
        elif len(self.kautionsanteile) == 1:
            self.kautionsanteile[0].betrag = wert
        else:
            raise ValueError("Bei mehreren Kautionsanteilen bitte die Anteile einzeln ändern.")

    @property
    def kaution_raten(self):
        """Deprecated, abgeleitet: Raten des einzigen Anteils, sonst None."""
        anteil = self.kautionsanteile[0] if len(self.kautionsanteile) == 1 else None
        return anteil.raten if anteil is not None else None

    @kaution_raten.setter
    def kaution_raten(self, wert):
        if not self.kautionsanteile:
            self.kautionsanteile.append(Kautionsanteil(raten=wert))
        elif len(self.kautionsanteile) == 1:
            self.kautionsanteile[0].raten = wert
        else:
            raise ValueError("Bei mehreren Kautionsanteilen bitte die Anteile einzeln ändern.")

    @property
    def kaution_anlage(self):
        """Deprecated, abgeleitet: Anlage des einzigen Anteils, sonst None."""
        anteil = self.kautionsanteile[0] if len(self.kautionsanteile) == 1 else None
        return anteil.anlage if anteil is not None else None

    @kaution_anlage.setter
    def kaution_anlage(self, wert):
        if not self.kautionsanteile:
            self.kautionsanteile.append(Kautionsanteil(anlage=wert))
        elif len(self.kautionsanteile) == 1:
            self.kautionsanteile[0].anlage = wert
        else:
            raise ValueError("Bei mehreren Kautionsanteilen bitte die Anteile einzeln ändern.")

    @property
    def weitere_einheit_ids(self) -> list[int]:
        return [e.id for e in self.weitere_einheiten]

    @property
    def einheit_ids(self) -> list[int]:
        """Alle Einheiten des Vertrags, Haupteinheit zuerst."""
        return [self.einheit_id, *self.weitere_einheit_ids]

    def _partei_aktuell(self):
        """Erste heute beteiligte Partei (eintritt <= heute <= austritt, leer = offen), sonst erste in der Reihenfolge."""
        heute = zeitbasis.heute()
        for p in self.parteien:
            if (p.eintritt is None or p.eintritt <= heute) and (p.austritt is None or heute <= p.austritt):
                return p
        return self.parteien[0] if self.parteien else None

    @property
    def mieter_id(self) -> int | None:
        """Deprecated, abgeleitet aus parteien: id der ersten heute beteiligten Partei, sonst der ersten in der Reihenfolge."""
        partei = self._partei_aktuell()
        return partei.mieter_id if partei is not None else None

    @mieter_id.setter
    def mieter_id(self, wert: int) -> None:
        """Setzt bzw. ersetzt die Partei mit reihenfolge 1 (Übergang, damit Aufrufe mit mieter_id weiter funktionieren)."""
        partei = next((p for p in self.parteien if p.reihenfolge == 1), None)
        if partei is None:
            partei = MietvertragPartei(reihenfolge=1)
            self.parteien.append(partei)
        partei.mieter_id = wert

    @property
    def mieter(self):
        """Mieter-Objekt der ersten heute beteiligten Partei, sonst der ersten in der Reihenfolge."""
        partei = self._partei_aktuell()
        return partei.mieter if partei is not None else None


class MietvertragPartei(Base):
    """Vertragspartei: Mieter mit Reihenfolge sowie Ein- und Austritt im Vertrag.

    eintritt/austritt leer = Vertragsbeginn bzw. Vertragsende. Beleg und Notiz getrennt
    je Ereignis (eintritt_* / austritt_*).
    """
    __tablename__ = 'mietvertrag_parteien'
    __table_args__ = (UniqueConstraint("mietvertrag_id", "reihenfolge", name="uq_mietvertrag_parteien_reihenfolge"),)
    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey('mietvertraege.id'), nullable=False, index=True)
    mieter_id = Column(Integer, ForeignKey('mieter.id'), nullable=False, index=True)
    reihenfolge = Column(Integer, nullable=False)  # ab 1, je Vertrag eindeutig
    eintritt = Column(Date)  # leer = Vertragsbeginn
    austritt = Column(Date)  # leer = Vertragsende
    eintritt_dokument_id = Column(Integer, ForeignKey('dokumente.id'))  # Beleg des Eintritts
    eintritt_notiz = Column(Text)
    austritt_dokument_id = Column(Integer, ForeignKey('dokumente.id'))  # Beleg des Austritts
    austritt_notiz = Column(Text)

    mietvertrag = relationship("Mietvertrag", back_populates="parteien")
    mieter = relationship("Mieter", back_populates="parteien")

    @property
    def name(self) -> str:
        return f"{self.mieter.vorname} {self.mieter.nachname}".strip() if self.mieter else ""

class Zahlung(Base):
    __tablename__ = 'zahlungen'
    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey('mietvertraege.id'), nullable=False)
    datum = Column(Date, nullable=False)
    betrag = Column(Geld(), nullable=False)
    status = Column(String, default='offen')  # bezahlt/offen
    kommentar = Column(Text)
    # miete | kaution | sonstiges – nur "miete" zählt in der Mietübersicht als Ist
    art = Column(String, nullable=False, default="miete", server_default="miete")
    # Kautionseingang je Kautionsanteil; leer = nicht zugeordnet
    kautionsanteil_id = Column(Integer, ForeignKey("kautionsanteile.id", name="fk_zahlungen_kautionsanteil"), index=True)

    mietvertrag = relationship('Mietvertrag', back_populates='zahlungen')
    zuordnungen = relationship("ZahlungZuordnung", back_populates="zahlung", cascade="all, delete-orphan")
    mahnzahlungen = relationship("Mahnzahlung", back_populates="zahlung", lazy="selectin", passive_deletes="all")
    rueckzahlungsanteile = relationship("Mietrueckzahlungsanteil", lazy="selectin", passive_deletes="all")
    betriebskosten_ausgleiche = relationship("BetriebskostenAusgleich", back_populates="zahlung",
                                            foreign_keys="BetriebskostenAusgleich.zahlung_id")


class Forderung(Base):
    """Sollstellung eines Monats je Position (Mietkonto, Entscheidungen 3.1 bis 3.3).

    Wird aus den Konditionen erzeugt und abgeglichen; Zahlungen und Erlasse
    beziehen sich auf die gespeicherte Forderung.
    """
    __tablename__ = "forderungen"
    __table_args__ = (
        UniqueConstraint("mietvertrag_id", "monat", "typ", "kondition_id", name="uq_forderung_position"),
        UniqueConstraint("mahnzahlung_id", "typ", name="uq_forderung_mahnzahlung_typ"),
    )
    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id", name="fk_forderungen_mietvertrag"), nullable=False, index=True)
    monat = Column(Date, nullable=False)  # Monatserster
    typ = Column(String, nullable=False)  # Mietkondition, Anfangssaldo, Betriebskosten oder Titelbuchung
    mahnzahlung_id = Column(Integer, ForeignKey("mahnzahlungen.id", name="fk_forderungen_mahnzahlung", ondelete="CASCADE"))
    kondition_id = Column(Integer, ForeignKey("mietkonditionen.id", name="fk_forderungen_kondition"))
    einheit_id = Column(Integer, ForeignKey("einheiten.id", name="fk_forderungen_einheit"))
    betrag = Column(Geld(), nullable=False)
    faellig_am = Column(Date, nullable=False)
    von = Column(Date, nullable=False)
    bis = Column(Date, nullable=False)
    tage = Column(Integer, nullable=False)
    tage_im_monat = Column(Integer, nullable=False)
    erstellt_am = Column(DateTime)

    mietvertrag = relationship("Mietvertrag", back_populates="forderungen")
    kondition = relationship("Mietkondition")
    zuordnungen = relationship("ZahlungZuordnung", back_populates="forderung")
    erlasse = relationship("Forderungserlass", back_populates="forderung", order_by="Forderungserlass.id", lazy="selectin")
    betriebskosten_abloesungen = relationship("BetriebskostenAbloesung", back_populates="forderung")


class Forderungserlass(Base):
    __tablename__ = "forderungserlasse"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True)
    forderung_id = Column(Integer, ForeignKey("forderungen.id", name="fk_erlass_forderung"), nullable=False, index=True)
    betrag = Column(Geld(), nullable=False)
    wirksam_am = Column(Date, nullable=False)
    grund = Column(Text)
    erstellt_am = Column(DateTime, nullable=False)

    forderung = relationship("Forderung", back_populates="erlasse")


class ZahlungZuordnung(Base):
    """Welcher Teil einer Zahlung welche Forderung tilgt (3.3)."""
    __tablename__ = "zahlung_zuordnungen"
    id = Column(Integer, primary_key=True)
    zahlung_id = Column(Integer, ForeignKey("zahlungen.id", name="fk_zuordnungen_zahlung"), nullable=False, index=True)
    forderung_id = Column(Integer, ForeignKey("forderungen.id", name="fk_zuordnungen_forderung"), nullable=False, index=True)
    betrag = Column(Geld(), nullable=False)
    methode = Column(String, nullable=False)  # manuell | vorschlag | buchung | mietmonat | verrechnung | betriebskosten | mahnwesen
    mahnzahlung_id = Column(Integer, ForeignKey("mahnzahlungen.id", name="fk_zuordnungen_mahnzahlung", ondelete="CASCADE"), index=True)
    erstellt_am = Column(DateTime)

    zahlung = relationship("Zahlung", back_populates="zuordnungen")
    forderung = relationship("Forderung", back_populates="zuordnungen")
    mahnzahlung = relationship("Mahnzahlung")

class Mietrueckzahlung(Base):
    """Tatsächliche Auszahlung aus freiem Mietguthaben, mit nachvollziehbarer Herkunft."""

    __tablename__ = "mietrueckzahlungen"
    __table_args__ = (
        CheckConstraint("betrag > 0", name="ck_mietrueckzahlung_betrag"),
        UniqueConstraint("bank_zuordnung_id", name="uq_mietrueckzahlung_bankzuordnung"),
    )
    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id"), nullable=False, index=True)
    datum = Column(Date, nullable=False)
    betrag = Column(Geld(), nullable=False)
    grund = Column(Text, nullable=False)
    mahnvorgang_id = Column(Integer, ForeignKey("mahnvorgaenge.id", ondelete="SET NULL"), index=True)
    bank_zuordnung_id = Column(Integer, ForeignKey("bank_zuordnungen.id"))
    erstellt_am = Column(DateTime, nullable=False)

    anteile = relationship("Mietrueckzahlungsanteil", cascade="all, delete-orphan", order_by="Mietrueckzahlungsanteil.id")


class Mietrueckzahlungsanteil(Base):
    __tablename__ = "mietrueckzahlungsanteile"
    __table_args__ = (CheckConstraint("betrag > 0", name="ck_mietrueckzahlungsanteil_betrag"),)

    id = Column(Integer, primary_key=True)
    rueckzahlung_id = Column(Integer, ForeignKey("mietrueckzahlungen.id", ondelete="CASCADE"), nullable=False, index=True)
    zahlung_id = Column(Integer, ForeignKey("zahlungen.id"), nullable=False, index=True)
    mahnzahlung_id = Column(Integer, ForeignKey("mahnzahlungen.id", ondelete="SET NULL"), index=True)
    betrag = Column(Geld(), nullable=False)


class Sanierungsprojekt(Base):
    __tablename__ = 'sanierungsprojekte'
    id = Column(Integer, primary_key=True)
    einheit_id = Column(Integer, ForeignKey('einheiten.id'), nullable=False)
    titel = Column(String, nullable=False)
    beschreibung = Column(Text)
    status = Column(String, default='offen')  # offen, in Arbeit, erledigt
    budget_geplant = Column(Geld())
    budget_ist = Column(Geld())
    startdatum = Column(Date)
    enddatum = Column(Date)

    einheit = relationship('Einheit')
    angebote = relationship('Angebot', back_populates='projekt')

class Dienstleister(Base):
    __tablename__ = 'dienstleister'
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    kontakt = Column(Text)
    gewerk = Column(String)

    angebote = relationship('Angebot', back_populates='dienstleister')

class Angebot(Base):
    __tablename__ = 'angebote'
    id = Column(Integer, primary_key=True)
    projekt_id = Column(Integer, ForeignKey('sanierungsprojekte.id'), nullable=False)
    dienstleister_id = Column(Integer, ForeignKey('dienstleister.id'), nullable=False)
    datei = Column(Text)
    betrag = Column(Geld())
    status = Column(String, default='offen')

    projekt = relationship('Sanierungsprojekt', back_populates='angebote')
    dienstleister = relationship('Dienstleister', back_populates='angebote')

class Darlehen(Base):
    __tablename__ = 'darlehen'
    id = Column(Integer, primary_key=True)
    immobilie_id = Column(Integer, ForeignKey('immobilien.id'), nullable=False)
    kreditgeber = Column(String, nullable=False)
    kreditgeber_art = Column(String, nullable=False, server_default='bank')  # bank | privat (Zinsbescheinigung, 04.12.2026); Python-Default bewusst nur serverseitig (historische Migrationstests)
    glaeubiger_anschrift = Column(Text)  # nur bei privat
    vertragsdatum = Column(Date)  # nur bei privat
    ursprungsbetrag = Column(Geld(), nullable=False)
    restschuld = Column(Geld())
    zinssatz = Column(Float)
    erwerb_id = Column(Integer, ForeignKey("erwerbe.id", name="fk_darlehen_erwerb_id"))
    assistent_anfrage_id = Column(String(32), unique=True, index=True)
    laufzeit_beginn = Column(Date)
    abgeloest_am = Column(Date)  # Nur durch einen bestätigten Ablösevorschlag gesetzt.
    laufzeitende = Column(Date)
    end_zinsbindung = Column(Date)
    tilgungsmodalitaet = Column(String)
    # Darlehensplan (5.2): leer = kein Plan, es gilt die gepflegte Restschuld
    art = Column(String)  # annuitaet | endfaellig (tilgungsfreie Anlaufmonate über tilgungsfreie_monate)
    rate = Column(Geld())  # monatliche Rate aus Zins und Tilgung
    anfaengliche_tilgung = Column(Geld())  # Prozent p. a.; ergibt die Rate, wenn keine angegeben ist
    tilgungsfreie_monate = Column(Integer)  # zu Beginn nur Zinsen (z. B. KfW)
    zinsmethode = Column(String)  # 30/360 (Standard) | act/365 | act/360
    erste_rate_am = Column(Date)  # leer = einen Monat nach Auszahlung (laufzeit_beginn)
    zinsbelastung = Column(String)  # leer = Zinsen mit der Rate | monatsende = am Monatsletzten zugeschlagen (09.12.2026)
    ratentag = Column(String)  # leer = Tag der ersten Rate | monatsende = jeweils am Monatsletzten (10.12.2026)

    immobilie = relationship('Immobilie', back_populates='darlehen')
    tilgungsplan = relationship('Tilgungsplan', back_populates='darlehen')
    einheiten = relationship("Einheit", secondary=darlehen_einheiten, order_by="Einheit.id", passive_deletes=True)

    @property
    def einheit_ids(self) -> list[int]:
        """Ausdrücklich zugeordnete Einheiten; leer = Standard (siehe darlehen_einheiten)."""
        return [e.id for e in self.einheiten]

class Tilgungsplan(Base):
    __tablename__ = 'tilgungsplaene'
    id = Column(Integer, primary_key=True)
    darlehen_id = Column(Integer, ForeignKey('darlehen.id'), nullable=False)
    datum = Column(Date, nullable=False)
    rate = Column(Geld(), nullable=False)
    zinsanteil = Column(Geld())
    tilgungsanteil = Column(Geld())
    restschuld = Column(Geld())

    darlehen = relationship('Darlehen', back_populates='tilgungsplan')


class Kautionsbewegung(Base):
    """Bewegungen auf dem Kautionskonto außer Einzahlungen (3.5).

    Einzahlungen sind Zahlungen mit Art „kaution“; hier stehen Zinsen,
    Rückzahlung und Einbehalt.
    """
    __tablename__ = "kautionsbewegungen"
    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id", name="fk_kautionsbewegungen_mietvertrag"), nullable=False, index=True)
    kautionsanteil_id = Column(Integer, ForeignKey("kautionsanteile.id", name="fk_kautionsbewegungen_anteil"), index=True)
    datum = Column(Date, nullable=False)
    typ = Column(String, nullable=False)  # zinsen | rueckzahlung | einbehalt
    betrag = Column(Geld(), nullable=False)  # immer positiv
    notiz = Column(Text)

    mietvertrag = relationship("Mietvertrag", back_populates="kautionsbewegungen")
    kautionsanteil = relationship("Kautionsanteil", back_populates="bewegungen")


class Kautionsanteil(Base):
    """Kautionsanteil je Vertrag: einer Partei (partei_id) oder „gemeinsam“ (leer).

    Eigener Zahler, Rückzahlungsberechtigter und eigene Anlage; Bewegungen hängen am Anteil
    (kautionsbewegungen.kautionsanteil_id), Kautionseingänge als Zahlungen mit
    kautionsanteil_id. Der Anteil bleibt bei Austritt der Partei Sicherheit des Vertrags.
    """
    __tablename__ = "kautionsanteile"
    id = Column(Integer, primary_key=True)
    mietvertrag_id = Column(Integer, ForeignKey("mietvertraege.id", name="fk_kautionsanteile_mietvertrag"), nullable=False, index=True)
    partei_id = Column(Integer, ForeignKey("mietvertrag_parteien.id", name="fk_kautionsanteile_partei"))  # leer = gemeinsam
    betrag = Column(Geld())  # vereinbarter Anteil
    raten = Column(Integer)  # 1–3 (§ 551 Abs. 2 BGB)
    zahler_art = Column(String)  # mieter | dritter
    zahler_name = Column(String)  # Freitext, z. B. Jobcenter
    rueckzahlung_an = Column(String)  # mieter | dritter
    rueckzahlung_name = Column(String)
    abtretung_angezeigt_am = Column(Date)
    abtretung_dokument_id = Column(Integer, ForeignKey("dokumente.id", name="fk_kautionsanteile_dokument"))
    anlage = Column(Text)  # z. B. eigenes Kautionskonto
    notiz = Column(Text)

    mietvertrag = relationship("Mietvertrag", back_populates="kautionsanteile")
    partei = relationship("MietvertragPartei")
    bewegungen = relationship("Kautionsbewegung", back_populates="kautionsanteil", order_by="Kautionsbewegung.datum")


class EigeneKategorie(Base):
    """Eigene Unterkategorie, hängt an einer festen Grundkategorie (B-2)."""
    __tablename__ = "eigene_kategorien"
    id = Column(Integer, primary_key=True)
    grundkategorie = Column(String, nullable=False)
    name = Column(String, nullable=False)


class AusgabeGruppe(Base):
    """Gemeinsamer Beleg oder gemeinsame Vorlage für reguläre Teilausgaben."""
    __tablename__ = "ausgabengruppen"
    __table_args__ = (
        UniqueConstraint("vorlage_gruppe_id", "vorlage_termin", name="uq_ausgabengruppen_vorlage_termin"),
    )
    id = Column(Integer, primary_key=True)
    bankkonto_id = Column(Integer, ForeignKey("bankkonten.id", name="fk_ausgabengruppen_bankkonto"))
    anlage_id = Column(String(36), unique=True, index=True)
    bezeichnung = Column(String, nullable=False)
    gesamtbetrag = Column(Geld(), nullable=False)
    quoten = Column(JSON, nullable=False, default=dict)
    grundlage = Column(String(30), nullable=False)
    begruendung = Column(Text)
    dokument_id = Column(Integer, ForeignKey("dokumente.id", name="fk_ausgabengruppen_dokument"), index=True)
    ist_vorlage = Column(Boolean, nullable=False)
    vorlage_gruppe_id = Column(Integer, ForeignKey("ausgabengruppen.id", name="fk_ausgabengruppen_vorlage", ondelete="SET NULL"))
    vorlage_termin = Column(Date)
    erstellt_am = Column(DateTime, nullable=False)
    aktualisiert_am = Column(DateTime, nullable=False)

    ausgaben = relationship("Ausgabe", order_by="Ausgabe.einheit_id")
    vorlagen = relationship("KostenVorlage", order_by="KostenVorlage.einheit_id")


class Ausgabe(Base):
    """Rechnung oder sonstige Ausgabe; Beträge stehen in den Positionen."""
    __tablename__ = "ausgaben"
    __table_args__ = (
        Index("ix_ausgaben_gruppe_einheit", "gruppe_id", "einheit_id", unique=True),
        Index("ix_ausgaben_vorlage_termin", "vorlage_id", "vorlage_termin"),
    )
    id = Column(Integer, primary_key=True)
    gruppe_id = Column(Integer, ForeignKey("ausgabengruppen.id", name="fk_ausgaben_gruppe"))
    datum = Column(Date, nullable=False)  # Rechnungs- bzw. Belegdatum
    bezahlt_am = Column(Date)  # leer = noch offen
    lieferant = Column(String)
    rechnungsnummer = Column(String)
    beschreibung = Column(Text)
    immobilie_id = Column(Integer, ForeignKey("immobilien.id", name="fk_ausgaben_immobilie"), nullable=False, index=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id", name="fk_ausgaben_einheit"))
    erwerb_id = Column(Integer, ForeignKey("erwerbe.id", name="fk_ausgaben_erwerb"))
    leistung_von = Column(Date)  # Leistungszeitraum, wichtig für Nebenkosten
    leistung_bis = Column(Date)
    dokument_id = Column(Integer, ForeignKey("dokumente.id", name="fk_ausgaben_dokument"))
    vorlage_id = Column(Integer, ForeignKey("kosten_vorlagen.id", name="fk_ausgaben_vorlage"))
    vorlage_termin = Column(Date)  # Termin der wiederkehrenden Kosten, den diese Ausgabe erfüllt
    massnahme_id = Column(Integer, ForeignKey("massnahmen.id", name="fk_ausgaben_massnahme"), index=True)
    darlehen_id = Column(Integer, ForeignKey("darlehen.id", name="fk_ausgaben_darlehen"), index=True)  # Schuldzinsen aus dem Plan (5.2)
    skonto = Column(Geld())  # Skontobetrag gesamt; leer = kein Skonto (02.12.2026)

    vorlage = relationship("KostenVorlage", back_populates="ausgaben")
    positionen = relationship("AusgabePosition", back_populates="ausgabe", cascade="all, delete-orphan", order_by="AusgabePosition.id")

    @property
    def grundsteuerbescheid_id(self) -> int | None:
        return self.vorlage.id if self.vorlage is not None and self.vorlage.turnus == "individuell" else None


class AusgabePosition(Base):
    __tablename__ = "ausgabe_positionen"
    id = Column(Integer, primary_key=True)
    ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", name="fk_positionen_ausgabe"), nullable=False, index=True)
    kategorie = Column(String, nullable=False)  # Schlüssel der Grundkategorie
    eigene_kategorie_id = Column(Integer, ForeignKey("eigene_kategorien.id", name="fk_positionen_eigene_kategorie"))
    betrag = Column(Geld(), nullable=False)  # tatsächlich gezahlter Betrag (nach Skonto)
    rechnungsbetrag = Column(Geld())  # Betrag laut Rechnung vor Skonto; nur gesetzt, wenn die Ausgabe Skonto hat (02.12.2026)
    umlagefaehig = Column(Boolean, nullable=False, default=False)
    text = Column(String)

    ausgabe = relationship("Ausgabe", back_populates="positionen")


class KostenVorlage(Base):
    """Wiederkehrende Kosten, z. B. Grundsteuer vierteljährlich oder Hausgeld monatlich."""
    __tablename__ = "kosten_vorlagen"
    __table_args__ = (Index("ix_kosten_vorlagen_gruppe_einheit", "gruppe_id", "einheit_id", unique=True),)
    id = Column(Integer, primary_key=True)
    bankkonto_id = Column(Integer, ForeignKey("bankkonten.id", name="fk_kosten_vorlagen_bankkonto"))
    anlage_id = Column(String(36), unique=True, index=True)
    gruppe_id = Column(Integer, ForeignKey("ausgabengruppen.id", name="fk_kosten_vorlagen_gruppe"))
    bezeichnung = Column(String, nullable=False)
    immobilie_id = Column(Integer, ForeignKey("immobilien.id", name="fk_vorlagen_immobilie"), nullable=False, index=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id", name="fk_vorlagen_einheit"))
    lieferant = Column(String)
    turnus = Column(String, nullable=False)  # regulärer Turnus oder individuell (Grundsteuerbescheid)
    erster_termin = Column(Date, nullable=False)
    letzter_termin = Column(Date)

    ausgaben = relationship("Ausgabe", back_populates="vorlage", order_by="Ausgabe.vorlage_termin")
    grundsteuerbescheid = relationship("Grundsteuerbescheid", back_populates="vorlage", uselist=False)
    positionen = relationship("KostenVorlagePosition", back_populates="vorlage", cascade="all, delete-orphan", order_by="KostenVorlagePosition.id")


class Grundsteuerbescheid(Base):
    """Jahresbezug zu einer Kostenvorlage mit einzeln erfassten Ratenausgaben."""

    __tablename__ = "grundsteuerbescheide"
    vorlage_id = Column(Integer, ForeignKey("kosten_vorlagen.id", name="fk_grundsteuerbescheid_vorlage"), primary_key=True)
    jahresbetrag = Column(Geld(), nullable=False)
    leistung_von = Column(Date, nullable=False)
    leistung_bis = Column(Date, nullable=False)
    referenz = Column(String(200))
    dokument_id = Column(Integer, ForeignKey("dokumente.id", name="fk_grundsteuerbescheid_dokument"), index=True)

    vorlage = relationship("KostenVorlage", back_populates="grundsteuerbescheid")


class KostenVorlagePosition(Base):
    __tablename__ = "kosten_vorlage_positionen"
    id = Column(Integer, primary_key=True)
    vorlage_id = Column(Integer, ForeignKey("kosten_vorlagen.id", name="fk_vorlage_positionen_vorlage"), nullable=False, index=True)
    kategorie = Column(String, nullable=False)
    eigene_kategorie_id = Column(Integer, ForeignKey("eigene_kategorien.id", name="fk_vorlage_positionen_eigene"))
    betrag = Column(Geld(), nullable=False)
    umlagefaehig = Column(Boolean, nullable=False, default=False)
    text = Column(String)

    vorlage = relationship("KostenVorlage", back_populates="positionen")


class Massnahme(Base):
    """Instandhaltung oder Sanierung (ein gemeinsames Modell)."""
    __tablename__ = "massnahmen"
    id = Column(Integer, primary_key=True)
    titel = Column(String, nullable=False)
    immobilie_id = Column(Integer, ForeignKey("immobilien.id", name="fk_massnahmen_immobilie"), nullable=False, index=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id", name="fk_massnahmen_einheit"))
    status = Column(String, nullable=False, default="gemeldet")  # gemeldet | beauftragt | in_arbeit | erledigt | verworfen
    gemeldet_am = Column(Date, nullable=False)
    beauftragt_am = Column(Date)
    erledigt_am = Column(Date)
    dienstleister = Column(String)
    beschreibung = Column(Text)
    budget = Column(Geld())  # nur bei größeren Maßnahmen

    angebote = relationship("MassnahmeAngebot", back_populates="massnahme", cascade="all, delete-orphan", order_by="MassnahmeAngebot.id")


class MassnahmeAngebot(Base):
    __tablename__ = "massnahme_angebote"
    id = Column(Integer, primary_key=True)
    massnahme_id = Column(Integer, ForeignKey("massnahmen.id", name="fk_angebote_massnahme"), nullable=False, index=True)
    anbieter = Column(String, nullable=False)
    gewerk = Column(String)  # Unterposition, z. B. Elektro, Sanitär
    betrag = Column(Geld(), nullable=False)
    datum = Column(Date)
    angenommen = Column(Boolean, nullable=False, default=False)
    dokument_id = Column(Integer, ForeignKey("dokumente.id", name="fk_angebote_dokument"))

    massnahme = relationship("Massnahme", back_populates="angebote")



class Ruecklage(Base):
    """Rücklagentopf je Objekt oder je Einheit (rechnerisch).

    Der Bestand ergibt sich aus Anfangsbestand, geplanter Zuführung und den
    Bewegungen. Ohne einheit_id ist der Topf objektweit (gemeinsam); mit
    einheit_id gelten Soll-Kaltmiete und Fläche dieser Einheit. Die Felder
    konto_* sind für die spätere Erweiterung um ein echtes Konto mit Ist-Stand
    vorgesehen und werden derzeit nur angezeigt.
    """
    __tablename__ = "ruecklagen"
    id = Column(Integer, primary_key=True)
    immobilie_id = Column(Integer, ForeignKey("immobilien.id", name="fk_ruecklagen_immobilie"), nullable=False, index=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id", name="fk_ruecklagen_einheit"), index=True)
    name = Column(String, nullable=False)
    zweck = Column(String, nullable=False, default="sonstiges")  # instandhaltung | mietausfall | steuern | grundsteuer | sonstiges
    zufuehrung_art = Column(String, nullable=False, default="betrag")  # betrag (€/Monat) | prozent (% der Soll-Kaltmiete) | flaeche (€ je m² und Jahr)
    zufuehrung_wert = Column(Geld(), nullable=False, default=0)  # € je Monat, Prozent oder € je m² Wohnfläche und Jahr
    beginn = Column(Date, nullable=False)  # ab diesem Monat wird zugeführt
    ende = Column(Date)
    anfangsbestand = Column(Geld(), nullable=False, default=0)
    zielbestand = Column(Geld())  # Hinweis bei Unterdeckung
    konto_bezeichnung = Column(String)  # Vorbereitung B-1 Option 2
    notiz = Column(Text)

    bewegungen = relationship("RuecklageBewegung", back_populates="ruecklage", cascade="all, delete-orphan", order_by="RuecklageBewegung.datum")


class RuecklageBewegung(Base):
    """Entnahme, Einlage oder Korrektur; Entnahmen können auf eine Ausgabe verweisen."""
    __tablename__ = "ruecklage_bewegungen"
    id = Column(Integer, primary_key=True)
    ruecklage_id = Column(Integer, ForeignKey("ruecklagen.id", name="fk_ruecklage_bewegungen_ruecklage"), nullable=False, index=True)
    datum = Column(Date, nullable=False)
    typ = Column(String, nullable=False)  # entnahme | einlage | korrektur
    betrag = Column(Geld(), nullable=False)  # Entnahme und Einlage positiv; Korrektur mit Vorzeichen
    ausgabe_id = Column(Integer, ForeignKey("ausgaben.id", name="fk_ruecklage_bewegungen_ausgabe"), index=True)
    notiz = Column(Text)
    # Historischer Bezug bei der Buchung, auch wenn die Rücklage umgehängt oder die Ausgabe gelöscht wird.
    ursprungsobjekt_id = Column(Integer, ForeignKey("immobilien.id", name="fk_ruecklage_bewegung_ursprungsobjekt", ondelete="SET NULL"))
    # RESTRICT statt SET NULL: der historische Einheitsbezug darf nicht verloren gehen,
    # sonst würde die Zugriffsprüfung die Bewegung als objektweit (sichtbarer) werten.
    ursprungseinheit_id = Column(Integer, ForeignKey("einheiten.id", name="fk_ruecklage_bewegung_ursprungseinheit", ondelete="RESTRICT"), index=True)
    ursprungsausgabe_id = Column(Integer)

    ruecklage = relationship("Ruecklage", back_populates="bewegungen")


# --- Anmietung zur Untervermietung ---
# Ein Hauptmietvertrag über eine oder mehrere Einheiten, die weitervermietet werden. Die Einheiten
# gehören nicht dem Nutzer; der Untermietvertrag ist ein gewöhnlicher Mietvertrag der Einheit.
# Wird eine Einheit später gekauft, endet ihre Anmietung rechnerisch am Tag vor dem Mietübergang
# des Erwerbs (mieten_ab bzw. Übergang); gespeichert wird das nicht.
class Anmietung(Base):
    __tablename__ = "anmietungen"
    id = Column(Integer, primary_key=True)
    hauptvermieter = Column(String(200), nullable=False)
    beginn = Column(Date, nullable=False)
    ende = Column(Date)  # leer = läuft
    ortsuebliche_miete = Column(Geld())  # optional, monatlich (§ 21 Abs. 2 EStG, nur Hinweis)
    kaution = Column(Geld())  # an den Hauptvermieter gezahlt; kein Aufwand
    notiz = Column(Text)
    erstellt_am = Column(DateTime, nullable=False)
    einheiten = relationship("AnmietungEinheit", back_populates="anmietung", cascade="all, delete-orphan",
                             order_by="AnmietungEinheit.id")


class AnmietungEinheit(Base):
    __tablename__ = "anmietung_einheiten"
    __table_args__ = (UniqueConstraint("anmietung_id", "einheit_id", name="uq_anmietung_einheit"),)
    id = Column(Integer, primary_key=True)
    anmietung_id = Column(Integer, ForeignKey("anmietungen.id", name="fk_ame_anmietung", ondelete="CASCADE"), nullable=False, index=True)
    einheit_id = Column(Integer, ForeignKey("einheiten.id", name="fk_ame_einheit"), nullable=False, index=True)
    ende = Column(Date)  # eigenes Ende dieser Einheit (z. B. Garage früher zurückgegeben); leer = wie Anmietung
    anmietung = relationship("Anmietung", back_populates="einheiten")
    einheit = relationship("Einheit")
