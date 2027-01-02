from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, Column, Integer, String, Float, Boolean, Date, DateTime, ForeignKey, Index, JSON, Numeric, Table, Text, UniqueConstraint, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app import zeitbasis
from app.geld import Geld

if TYPE_CHECKING:
    from app.models_betriebskosten import BetriebskostenAbloesung, BetriebskostenAusgleich
    from app.models_extensions import Auszahlung, Bewertung, Buchung, DarlehenRatenaenderung, DarlehensBelastung, EinheitBankangaben, EinheitGebaeudeanteil, Mietkondition, Sondertilgung, Zinsperiode
    from app.models_mahnwesen import Mahnzahlung
    from app.models_tilgungsersatz import Tilgungsersatz


class Base(DeclarativeBase):
    """Gemeinsame Basis aller Modelle; die Spalten sind mit Mapped[...] typisiert."""


# Weitere Einheiten eines Mietvertrags; die Haupteinheit steht in
# mietvertraege.einheit_id.
mietvertrag_einheiten = Table(
    "mietvertrag_einheiten",
    Base.metadata,
    Column("mietvertrag_id", Integer, ForeignKey("mietvertraege.id", name="fk_mve_mietvertrag"), primary_key=True),
    Column("einheit_id", Integer, ForeignKey("einheiten.id", name="fk_mve_einheit"), primary_key=True),
)

# Einheiten, die ein Darlehen finanziert (für Restschuld und Beleihung je Einheit).
# Leer = Standard: die Einheiten des finanzierten Erwerbs im Objekt, ohne Erwerb alle Einheiten des Objekts.
darlehen_einheiten = Table(
    "darlehen_einheiten",
    Base.metadata,
    Column("darlehen_id", Integer, ForeignKey("darlehen.id", name="fk_dle_darlehen", ondelete="CASCADE"), primary_key=True),
    Column("einheit_id", Integer, ForeignKey("einheiten.id", name="fk_dle_einheit", ondelete="CASCADE"), primary_key=True),
)


class Erwerb(Base):
    """Ein Kaufvorgang; umfasst Einheiten aus einem oder mehreren Objekten."""
    __tablename__ = "erwerbe"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bezeichnung: Mapped[str | None] = mapped_column(String)
    # Stichtag des Erwerbs: Übergang von Nutzen und Lasten. Er steuert
    # Eigentum ab, Mietzuordnung und den AfA-Beginn, jeweils abweichend regelbar.
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    datum_vorlaeufig: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    assistent_anfrage_id: Mapped[str | None] = mapped_column(String(32), unique=True, index=True)
    art: Mapped[str] = mapped_column(String, nullable=False, default="kauf", server_default="kauf")  # kauf | erbschaft | schenkung | neubau | sonstiges
    vertragsdatum: Mapped[date | None] = mapped_column(Date)  # Beurkundung
    mieten_ab: Mapped[date | None] = mapped_column(Date)  # abweichend laut Notarvertrag; leer = datum
    lasten_ab: Mapped[date | None] = mapped_column(Date)  # abweichend laut Notarvertrag; leer = datum
    kaufpreis: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # bei Erbschaft/Schenkung 0
    notiz: Mapped[str | None] = mapped_column(Text)
    # Unentgeltlicher Erwerb: Werte des Rechtsvorgängers (Fortführung der AfA; Vorschlag)
    vorgaenger_afa_basis: Mapped[Decimal | None] = mapped_column(Geld())
    vorgaenger_afa_bisher: Mapped[Decimal | None] = mapped_column(Geld())
    vorgaenger_anschaffung_am: Mapped[date | None] = mapped_column(Date)
    # Steuer: Aufteilung Gebäude/Boden und AfA
    gebaeudeanteil_methode: Mapped[str | None] = mapped_column(String)  # frei | kaufvertrag | arbeitshilfe
    gebaeudeanteil: Mapped[Decimal | None] = mapped_column(Geld())  # Prozent der Anschaffungskosten, die auf das Gebäude entfallen
    afa_satz: Mapped[Decimal | None] = mapped_column(Geld())  # Prozent je Jahr
    afa_beginn: Mapped[date | None] = mapped_column(Date)  # leer = Kaufdatum
    baujahr: Mapped[int | None] = mapped_column(Integer)
    arbeitshilfe: Mapped[str | None] = mapped_column(Text)  # JSON: Eingaben für die BMF-Arbeitshilfe

    einheiten: Mapped[list["Einheit"]] = relationship("Einheit", back_populates="erwerb")
    nebenkosten_positionen: Mapped[list["ErwerbNebenkosten"]] = relationship("ErwerbNebenkosten", back_populates="erwerb", cascade="all, delete-orphan",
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
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    erwerb_id: Mapped[int] = mapped_column(Integer, ForeignKey("erwerbe.id", name="fk_erwerb_nebenkosten_erwerb", ondelete="CASCADE"), nullable=False, index=True)
    art: Mapped[str] = mapped_column(String, nullable=False)
    bezeichnung: Mapped[str | None] = mapped_column(String)
    betrag: Mapped[Decimal | None] = mapped_column(Geld())  # bei Kostenträger Verkäufer optional
    status: Mapped[str] = mapped_column(String, nullable=False, default="rechnung", server_default="rechnung")  # schaetzung | rechnung
    traeger: Mapped[str] = mapped_column(String, nullable=False, default="kaeufer", server_default="kaeufer")  # kaeufer | verkaeufer
    steuer: Mapped[str] = mapped_column(String, nullable=False, default="anschaffung", server_default="anschaffung")  # anschaffung | finanzierung | sofort
    schaetz_satz: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))  # Prozent vom Kaufpreis, wenn geschätzt
    beleg_dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", name="fk_erwerb_nebenkosten_beleg", ondelete="SET NULL"))
    # Finanzierungskosten (z. B. Grundschuld) einem Darlehen zuordnen
    darlehen_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("darlehen.id", name="fk_erwerb_nebenkosten_darlehen", ondelete="SET NULL"))
    bezahlt_am: Mapped[date | None] = mapped_column(Date)  # Zahlungsdatum; auch von Hand pflegbar, sonst aus Bankzuordnungen
    notiz: Mapped[str | None] = mapped_column(Text)

    erwerb: Mapped["Erwerb"] = relationship("Erwerb", back_populates="nebenkosten_positionen")

class Immobilie(Base):
    __tablename__ = 'immobilien'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    adresse: Mapped[str] = mapped_column(String, nullable=False)
    # Kaufdaten am Erwerb, Eigentum je Einheit, „finanziert“ ergibt sich aus den Darlehen.
    bundesland: Mapped[str | None] = mapped_column(String(2))  # z. B. "NW"; bestimmt die Feiertage für die Fälligkeit
    flurstueck: Mapped[str | None] = mapped_column(Text)  # Gemarkung, Flur, Flurstück(e) – Freitext
    titelbild_dokument_id: Mapped[int | None] = mapped_column(Integer)  # Foto aus den Dokumenten des Objekts (z. B. für den Bankbericht)
   
    einheiten: Mapped[list["Einheit"]] = relationship('Einheit', back_populates='immobilie')
    darlehen: Mapped[list["Darlehen"]] = relationship('Darlehen', back_populates='immobilie')
    # Gegenseiten der Beziehungen in models_extensions
    bewertungen: Mapped[list["Bewertung"]] = relationship("Bewertung", back_populates="immobilie")
    buchungen: Mapped[list["Buchung"]] = relationship("Buchung", back_populates="immobilie")

class Einheit(Base):
    __tablename__ = 'einheiten'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey('immobilien.id'), nullable=False)
    typ: Mapped[str] = mapped_column(String, nullable=False)  # Wohnung, Garage, Stellplatz
    bezeichnung: Mapped[str | None] = mapped_column(String)  # z. B. "WE 12" oder "TG 4"; eigene Nummerierung, nur intern
    # Nummer der Hausverwaltung, an Klingel und Briefkasten; nur in Schreiben an Mieter und Verwaltung
    nummer_im_haus: Mapped[str | None] = mapped_column(String)
    adresse: Mapped[str | None] = mapped_column(String)  # abweichende Adresse, z. B. andere Hausnummer der WEG; leer = Adresse des Objekts
    flaeche: Mapped[float | None] = mapped_column(Float)
    zimmeranzahl: Mapped[float | None] = mapped_column(Float)  # auch halbe Zimmer, z. B. 2,5
    erwerb_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("erwerbe.id", name="fk_einheiten_erwerb_id"), index=True)
    # Anteil am Kaufpreis des Erwerbs; nötig, wenn ein Erwerb mehrere Objekte umfasst.
    kaufpreisanteil: Mapped[Decimal | None] = mapped_column(Geld())
    # Miteigentumsanteil (MEA) bzw. Bruchteil am Flurstück laut Teilungserklärung, z. B. 125/1000
    mea_zaehler: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))  # MEA laut Teilungserklärung bzw. Grundbuch; auch mit Nachkommastellen, z. B. 4,888/1000
    mea_nenner: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))  # MEA bzw. Bruchteil am Flurstück laut Teilungserklärung bzw. Grundbuch
    # Aktenzeichen laut Grundsteuermessbescheid (bisher Einheitswert-Aktenzeichen), Anlage V Zeile 6
    grundsteuer_aktenzeichen: Mapped[str | None] = mapped_column(String)
    titelbild_dokument_id: Mapped[int | None] = mapped_column(Integer)  # Foto aus den Dokumenten der Einheit
    # Bank- und Bewertungsangaben in eigener Tabelle, damit ältere Migrationsstände
    # die Einheitentabelle unverändert behalten.
    bankangaben: Mapped["EinheitBankangaben | None"] = relationship("EinheitBankangaben", uselist=False, cascade="all, delete-orphan", passive_deletes=True)
    # Abweichender Gebäudeanteil innerhalb eines Erwerbs; gilt nur, solange die Einheit zu diesem Erwerb gehört.
    gebaeudeanteil_eintrag: Mapped["EinheitGebaeudeanteil | None"] = relationship("EinheitGebaeudeanteil", uselist=False, cascade="all, delete-orphan", passive_deletes=True)

    immobilie: Mapped["Immobilie"] = relationship('Immobilie', back_populates='einheiten')
    erwerb: Mapped["Erwerb | None"] = relationship("Erwerb", back_populates="einheiten")
    mietvertraege: Mapped[list["Mietvertrag"]] = relationship('Mietvertrag', back_populates='einheit')
    buchungen: Mapped[list["Buchung"]] = relationship("Buchung", back_populates="einheit")  # Gegenseite in models_extensions

    @property
    def eigener_gebaeudeanteil(self) -> "EinheitGebaeudeanteil | None":
        """Gebäudeanteil nur dieser Einheit; None = es gilt der des Erwerbs."""
        eintrag = self.gebaeudeanteil_eintrag
        return eintrag if eintrag is not None and eintrag.erwerb_id == self.erwerb_id else None

    @property
    def anschrift(self) -> str:
        """Eigene Adresse der Einheit, sonst die des Objekts."""
        return self.adresse or (self.immobilie.adresse if self.immobilie is not None else "") or ""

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
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vorname: Mapped[str] = mapped_column(String, nullable=False)
    nachname: Mapped[str] = mapped_column(String, nullable=False)
    kontakt_daten: Mapped[str | None] = mapped_column(Text)  # JSON or structured text

    parteien: Mapped[list["MietvertragPartei"]] = relationship("MietvertragPartei", back_populates="mieter")

class Mietvertrag(Base):
    __tablename__ = 'mietvertraege'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey('einheiten.id'), nullable=False)
    startdatum: Mapped[date] = mapped_column(Date, nullable=False)
    enddatum: Mapped[date | None] = mapped_column(Date)
    miete_brutto: Mapped[Decimal | None] = mapped_column(Geld(), nullable=True)  # veraltet, Soll kommt aus Mietkondition
    dokumente: Mapped[str | None] = mapped_column(Text)  # Pfade oder Referenzen zu PDFs
    # Abweichender Fälligkeitstag (Kalendertag 1–28); leer = 3. Werktag
    faelligkeitstag: Mapped[int | None] = mapped_column(Integer)
    # Mietkonto geführt ab (Monatserster, leer = ab Vertragsbeginn) und Saldo
    # zu diesem Stichtag (> 0 Rückstand, < 0 Guthaben). Vorverlegen trägt Historie nach.
    konto_ab: Mapped[date | None] = mapped_column(Date)
    anfangssaldo: Mapped[Decimal | None] = mapped_column(Geld())
    anfangssaldo_kommentar: Mapped[str | None] = mapped_column(Text)
    # Kündigung: Erinnerung in den Übersichten; setzt das Vertragsende nicht selbst
    kuendigung_zum: Mapped[date | None] = mapped_column(Date)
    kuendigung_eingang: Mapped[date | None] = mapped_column(Date)
    kuendigung_durch: Mapped[str | None] = mapped_column(String)  # mieter | vermieter | einvernehmlich
    kuendigung_notiz: Mapped[str | None] = mapped_column(Text)
    # Mietart und Nebenkosten: standard | index (§ 557b BGB) | staffel (§ 557a BGB)
    mietart: Mapped[str] = mapped_column(String, nullable=False, default="standard", server_default="standard")
    # vorauszahlung (mit Abrechnung) | pauschale (Betriebskostenpauschale) | inklusiv (Bruttomiete)
    nebenkosten_art: Mapped[str] = mapped_column(String, nullable=False, default="vorauszahlung", server_default="vorauszahlung")
    # Indexmiete: Ausgangsindex laut Vertrag (Monat und Wert des Verbraucherpreisindex, Basisjahr der Reihe)
    index_basis_monat: Mapped[date | None] = mapped_column(Date)
    index_basis_wert: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    index_basisjahr: Mapped[int | None] = mapped_column(Integer)
    abschluss_am: Mapped[date | None] = mapped_column(Date)  # Tag des Vertragsschlusses (für den damals veröffentlichten Indexstand)

    einheit: Mapped["Einheit"] = relationship('Einheit', back_populates='mietvertraege')
    zahlungen: Mapped[list["Zahlung"]] = relationship('Zahlung', back_populates='mietvertrag')
    rueckzahlungen: Mapped[list["Mietrueckzahlung"]] = relationship("Mietrueckzahlung", passive_deletes="all", order_by="(Mietrueckzahlung.datum, Mietrueckzahlung.id)")
    konditionen: Mapped[list["Mietkondition"]] = relationship("Mietkondition", back_populates="mietvertrag", cascade="all, delete-orphan",)
    parteien: Mapped[list["MietvertragPartei"]] = relationship(
        "MietvertragPartei", back_populates="mietvertrag", cascade="all, delete-orphan",
        order_by="[MietvertragPartei.reihenfolge, MietvertragPartei.id]",
    )
    weitere_einheiten: Mapped[list["Einheit"]] = relationship("Einheit", secondary=mietvertrag_einheiten, order_by="Einheit.id")
    forderungen: Mapped[list["Forderung"]] = relationship("Forderung", back_populates="mietvertrag", cascade="all, delete-orphan")
    kautionsbewegungen: Mapped[list["Kautionsbewegung"]] = relationship("Kautionsbewegung", back_populates="mietvertrag", cascade="all, delete-orphan", order_by="Kautionsbewegung.datum")
    kautionsanteile: Mapped[list["Kautionsanteil"]] = relationship("Kautionsanteil", back_populates="mietvertrag", cascade="all, delete-orphan", order_by="Kautionsanteil.id")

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
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey('mietvertraege.id'), nullable=False, index=True)
    mieter_id: Mapped[int] = mapped_column(Integer, ForeignKey('mieter.id'), nullable=False, index=True)
    reihenfolge: Mapped[int] = mapped_column(Integer, nullable=False)  # ab 1, je Vertrag eindeutig
    eintritt: Mapped[date | None] = mapped_column(Date)  # leer = Vertragsbeginn
    austritt: Mapped[date | None] = mapped_column(Date)  # leer = Vertragsende
    eintritt_dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('dokumente.id'))  # Beleg des Eintritts
    eintritt_notiz: Mapped[str | None] = mapped_column(Text)
    austritt_dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey('dokumente.id'))  # Beleg des Austritts
    austritt_notiz: Mapped[str | None] = mapped_column(Text)

    mietvertrag: Mapped["Mietvertrag"] = relationship("Mietvertrag", back_populates="parteien")
    mieter: Mapped["Mieter"] = relationship("Mieter", back_populates="parteien")

    @property
    def name(self) -> str:
        return f"{self.mieter.vorname} {self.mieter.nachname}".strip() if self.mieter else ""

class Zahlung(Base):
    __tablename__ = 'zahlungen'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey('mietvertraege.id'), nullable=False)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    status: Mapped[str | None] = mapped_column(String, default='offen')  # bezahlt/offen
    kommentar: Mapped[str | None] = mapped_column(Text)
    # miete | kaution | sonstiges – nur "miete" zählt in der Mietübersicht als Ist
    art: Mapped[str] = mapped_column(String, nullable=False, default="miete", server_default="miete")
    # Kautionseingang je Kautionsanteil; leer = nicht zugeordnet
    kautionsanteil_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("kautionsanteile.id", name="fk_zahlungen_kautionsanteil"), index=True)

    mietvertrag: Mapped["Mietvertrag"] = relationship('Mietvertrag', back_populates='zahlungen')
    zuordnungen: Mapped[list["ZahlungZuordnung"]] = relationship("ZahlungZuordnung", back_populates="zahlung", cascade="all, delete-orphan")
    mahnzahlungen: Mapped[list["Mahnzahlung"]] = relationship("Mahnzahlung", back_populates="zahlung", lazy="selectin", passive_deletes="all")
    rueckzahlungsanteile: Mapped[list["Mietrueckzahlungsanteil"]] = relationship("Mietrueckzahlungsanteil", lazy="selectin", passive_deletes="all")
    betriebskosten_ausgleiche: Mapped[list["BetriebskostenAusgleich"]] = relationship("BetriebskostenAusgleich", back_populates="zahlung",
                                            foreign_keys="BetriebskostenAusgleich.zahlung_id")


class Forderung(Base):
    """Sollstellung eines Monats je Position (Mietkonto).

    Wird aus den Konditionen erzeugt und abgeglichen; Zahlungen und Erlasse
    beziehen sich auf die gespeicherte Forderung.
    """
    __tablename__ = "forderungen"
    __table_args__ = (
        UniqueConstraint("mietvertrag_id", "monat", "typ", "kondition_id", name="uq_forderung_position"),
        UniqueConstraint("mahnzahlung_id", "typ", name="uq_forderung_mahnzahlung_typ"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietvertraege.id", name="fk_forderungen_mietvertrag"), nullable=False, index=True)
    monat: Mapped[date] = mapped_column(Date, nullable=False)  # Monatserster
    typ: Mapped[str] = mapped_column(String, nullable=False)  # Mietkondition, Anfangssaldo, Betriebskosten oder Titelbuchung
    mahnzahlung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mahnzahlungen.id", name="fk_forderungen_mahnzahlung", ondelete="CASCADE"))
    kondition_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mietkonditionen.id", name="fk_forderungen_kondition"))
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_forderungen_einheit"))
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    faellig_am: Mapped[date] = mapped_column(Date, nullable=False)
    von: Mapped[date] = mapped_column(Date, nullable=False)
    bis: Mapped[date] = mapped_column(Date, nullable=False)
    tage: Mapped[int] = mapped_column(Integer, nullable=False)
    tage_im_monat: Mapped[int] = mapped_column(Integer, nullable=False)
    erstellt_am: Mapped[datetime | None] = mapped_column(DateTime)

    mietvertrag: Mapped["Mietvertrag"] = relationship("Mietvertrag", back_populates="forderungen")
    kondition: Mapped["Mietkondition | None"] = relationship("Mietkondition")
    zuordnungen: Mapped[list["ZahlungZuordnung"]] = relationship("ZahlungZuordnung", back_populates="forderung")
    erlasse: Mapped[list["Forderungserlass"]] = relationship("Forderungserlass", back_populates="forderung", order_by="Forderungserlass.id", lazy="selectin")
    betriebskosten_abloesungen: Mapped[list["BetriebskostenAbloesung"]] = relationship("BetriebskostenAbloesung", back_populates="forderung")


class Forderungserlass(Base):
    __tablename__ = "forderungserlasse"
    __table_args__ = {"sqlite_autoincrement": True}
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    forderung_id: Mapped[int] = mapped_column(Integer, ForeignKey("forderungen.id", name="fk_erlass_forderung"), nullable=False, index=True)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    wirksam_am: Mapped[date] = mapped_column(Date, nullable=False)
    grund: Mapped[str | None] = mapped_column(Text)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    forderung: Mapped["Forderung"] = relationship("Forderung", back_populates="erlasse")


class ZahlungZuordnung(Base):
    """Welcher Teil einer Zahlung welche Forderung tilgt."""
    __tablename__ = "zahlung_zuordnungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    zahlung_id: Mapped[int] = mapped_column(Integer, ForeignKey("zahlungen.id", name="fk_zuordnungen_zahlung"), nullable=False, index=True)
    forderung_id: Mapped[int] = mapped_column(Integer, ForeignKey("forderungen.id", name="fk_zuordnungen_forderung"), nullable=False, index=True)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    methode: Mapped[str] = mapped_column(String, nullable=False)  # manuell | vorschlag | buchung | mietmonat | verrechnung | betriebskosten | mahnwesen
    mahnzahlung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mahnzahlungen.id", name="fk_zuordnungen_mahnzahlung", ondelete="CASCADE"), index=True)
    erstellt_am: Mapped[datetime | None] = mapped_column(DateTime)

    zahlung: Mapped["Zahlung"] = relationship("Zahlung", back_populates="zuordnungen")
    forderung: Mapped["Forderung"] = relationship("Forderung", back_populates="zuordnungen")
    mahnzahlung: Mapped["Mahnzahlung | None"] = relationship("Mahnzahlung")

class Mietrueckzahlung(Base):
    """Tatsächliche Auszahlung aus freiem Mietguthaben, mit nachvollziehbarer Herkunft."""

    __tablename__ = "mietrueckzahlungen"
    __table_args__ = (
        CheckConstraint("betrag > 0", name="ck_mietrueckzahlung_betrag"),
        UniqueConstraint("bank_zuordnung_id", name="uq_mietrueckzahlung_bankzuordnung"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietvertraege.id"), nullable=False, index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    grund: Mapped[str] = mapped_column(Text, nullable=False)
    mahnvorgang_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mahnvorgaenge.id", ondelete="SET NULL"), index=True)
    bank_zuordnung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("bank_zuordnungen.id"))
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    anteile: Mapped[list["Mietrueckzahlungsanteil"]] = relationship("Mietrueckzahlungsanteil", cascade="all, delete-orphan", order_by="Mietrueckzahlungsanteil.id")


class Mietrueckzahlungsanteil(Base):
    __tablename__ = "mietrueckzahlungsanteile"
    __table_args__ = (CheckConstraint("betrag > 0", name="ck_mietrueckzahlungsanteil_betrag"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rueckzahlung_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietrueckzahlungen.id", ondelete="CASCADE"), nullable=False, index=True)
    zahlung_id: Mapped[int] = mapped_column(Integer, ForeignKey("zahlungen.id"), nullable=False, index=True)
    mahnzahlung_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mahnzahlungen.id", ondelete="SET NULL"), index=True)
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)


class Sanierungsprojekt(Base):
    __tablename__ = 'sanierungsprojekte'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey('einheiten.id'), nullable=False)
    titel: Mapped[str] = mapped_column(String, nullable=False)
    beschreibung: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(String, default='offen')  # offen, in Arbeit, erledigt
    budget_geplant: Mapped[Decimal | None] = mapped_column(Geld())
    budget_ist: Mapped[Decimal | None] = mapped_column(Geld())
    startdatum: Mapped[date | None] = mapped_column(Date)
    enddatum: Mapped[date | None] = mapped_column(Date)

    einheit: Mapped["Einheit"] = relationship('Einheit')
    angebote: Mapped[list["Angebot"]] = relationship('Angebot', back_populates='projekt')

class Dienstleister(Base):
    __tablename__ = 'dienstleister'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    kontakt: Mapped[str | None] = mapped_column(Text)
    gewerk: Mapped[str | None] = mapped_column(String)

    angebote: Mapped[list["Angebot"]] = relationship('Angebot', back_populates='dienstleister')

class Angebot(Base):
    __tablename__ = 'angebote'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    projekt_id: Mapped[int] = mapped_column(Integer, ForeignKey('sanierungsprojekte.id'), nullable=False)
    dienstleister_id: Mapped[int] = mapped_column(Integer, ForeignKey('dienstleister.id'), nullable=False)
    datei: Mapped[str | None] = mapped_column(Text)
    betrag: Mapped[Decimal | None] = mapped_column(Geld())
    status: Mapped[str | None] = mapped_column(String, default='offen')

    projekt: Mapped["Sanierungsprojekt"] = relationship('Sanierungsprojekt', back_populates='angebote')
    dienstleister: Mapped["Dienstleister"] = relationship('Dienstleister', back_populates='angebote')

class Darlehen(Base):
    __tablename__ = 'darlehen'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey('immobilien.id'), nullable=False)
    kreditgeber: Mapped[str] = mapped_column(String, nullable=False)
    kreditgeber_art: Mapped[str] = mapped_column(String, nullable=False, server_default='bank')  # bank | privat (Zinsbescheinigung); Python-Default bewusst nur serverseitig (historische Migrationstests)
    glaeubiger_anschrift: Mapped[str | None] = mapped_column(Text)  # nur bei privat
    vertragsdatum: Mapped[date | None] = mapped_column(Date)  # nur bei privat
    ursprungsbetrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    restschuld: Mapped[Decimal | None] = mapped_column(Geld())
    zinssatz: Mapped[float | None] = mapped_column(Float)
    erwerb_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("erwerbe.id", name="fk_darlehen_erwerb_id"))
    assistent_anfrage_id: Mapped[str | None] = mapped_column(String(32), unique=True, index=True)
    laufzeit_beginn: Mapped[date | None] = mapped_column(Date)
    abgeloest_am: Mapped[date | None] = mapped_column(Date)  # Nur durch einen bestätigten Ablösevorschlag gesetzt.
    laufzeitende: Mapped[date | None] = mapped_column(Date)
    end_zinsbindung: Mapped[date | None] = mapped_column(Date)
    tilgungsmodalitaet: Mapped[str | None] = mapped_column(String)
    # Darlehensplan: leer = kein Plan, es gilt die gepflegte Restschuld
    art: Mapped[str | None] = mapped_column(String)  # annuitaet | endfaellig (tilgungsfreie Anlaufmonate über tilgungsfreie_monate)
    rate: Mapped[Decimal | None] = mapped_column(Geld())  # monatliche Rate aus Zins und Tilgung
    anfaengliche_tilgung: Mapped[Decimal | None] = mapped_column(Geld())  # Prozent p. a.; ergibt die Rate, wenn keine angegeben ist
    tilgungsfreie_monate: Mapped[int | None] = mapped_column(Integer)  # zu Beginn nur Zinsen (z. B. KfW)
    zinsmethode: Mapped[str | None] = mapped_column(String)  # 30/360 (Standard) | act/365 | act/360
    erste_rate_am: Mapped[date | None] = mapped_column(Date)  # leer = einen Monat nach Auszahlung (laufzeit_beginn)
    zinsbelastung: Mapped[str | None] = mapped_column(String)  # leer = Zinsen mit der Rate | monatsende = am Monatsletzten zugeschlagen
    ratentag: Mapped[str | None] = mapped_column(String)  # leer = Tag der ersten Rate | monatsende = jeweils am Monatsletzten

    immobilie: Mapped["Immobilie"] = relationship('Immobilie', back_populates='darlehen')
    tilgungsplan: Mapped[list["Tilgungsplan"]] = relationship('Tilgungsplan', back_populates='darlehen')
    einheiten: Mapped[list["Einheit"]] = relationship("Einheit", secondary=darlehen_einheiten, order_by="Einheit.id", passive_deletes=True)
    # Gegenseiten der Beziehungen in models_extensions
    zinsperioden: Mapped[list["Zinsperiode"]] = relationship("Zinsperiode", back_populates="darlehen")
    sondertilgungen: Mapped[list["Sondertilgung"]] = relationship("Sondertilgung", back_populates="darlehen")
    belastungen: Mapped[list["DarlehensBelastung"]] = relationship("DarlehensBelastung", back_populates="darlehen", passive_deletes=True)
    auszahlungen: Mapped[list["Auszahlung"]] = relationship("Auszahlung", back_populates="darlehen", cascade="all, delete-orphan", passive_deletes=True)
    ratenaenderungen: Mapped[list["DarlehenRatenaenderung"]] = relationship("DarlehenRatenaenderung", back_populates="darlehen", cascade="all, delete-orphan",
                                    passive_deletes=True)
    tilgungsersatz: Mapped[list["Tilgungsersatz"]] = relationship("Tilgungsersatz", back_populates="darlehen", cascade="all, delete-orphan",
                                  passive_deletes=True, order_by="Tilgungsersatz.id")

    @property
    def einheit_ids(self) -> list[int]:
        """Ausdrücklich zugeordnete Einheiten; leer = Standard (siehe darlehen_einheiten)."""
        return [e.id for e in self.einheiten]

class Tilgungsplan(Base):
    __tablename__ = 'tilgungsplaene'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    darlehen_id: Mapped[int] = mapped_column(Integer, ForeignKey('darlehen.id'), nullable=False)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    rate: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    zinsanteil: Mapped[Decimal | None] = mapped_column(Geld())
    tilgungsanteil: Mapped[Decimal | None] = mapped_column(Geld())
    restschuld: Mapped[Decimal | None] = mapped_column(Geld())

    darlehen: Mapped["Darlehen"] = relationship('Darlehen', back_populates='tilgungsplan')


class Kautionsbewegung(Base):
    """Bewegungen auf dem Kautionskonto außer Einzahlungen.

    Einzahlungen sind Zahlungen mit Art „kaution“; hier stehen Zinsen,
    Rückzahlung und Einbehalt.
    """
    __tablename__ = "kautionsbewegungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietvertraege.id", name="fk_kautionsbewegungen_mietvertrag"), nullable=False, index=True)
    kautionsanteil_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("kautionsanteile.id", name="fk_kautionsbewegungen_anteil"), index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    typ: Mapped[str] = mapped_column(String, nullable=False)  # zinsen | rueckzahlung | einbehalt
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # immer positiv
    notiz: Mapped[str | None] = mapped_column(Text)

    mietvertrag: Mapped["Mietvertrag"] = relationship("Mietvertrag", back_populates="kautionsbewegungen")
    kautionsanteil: Mapped["Kautionsanteil | None"] = relationship("Kautionsanteil", back_populates="bewegungen")


class Kautionsanteil(Base):
    """Kautionsanteil je Vertrag: einer Partei (partei_id) oder „gemeinsam“ (leer).

    Eigener Zahler, Rückzahlungsberechtigter und eigene Anlage; Bewegungen hängen am Anteil
    (kautionsbewegungen.kautionsanteil_id), Kautionseingänge als Zahlungen mit
    kautionsanteil_id. Der Anteil bleibt bei Austritt der Partei Sicherheit des Vertrags.
    """
    __tablename__ = "kautionsanteile"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mietvertrag_id: Mapped[int] = mapped_column(Integer, ForeignKey("mietvertraege.id", name="fk_kautionsanteile_mietvertrag"), nullable=False, index=True)
    partei_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("mietvertrag_parteien.id", name="fk_kautionsanteile_partei"))  # leer = gemeinsam
    betrag: Mapped[Decimal | None] = mapped_column(Geld())  # vereinbarter Anteil
    raten: Mapped[int | None] = mapped_column(Integer)  # 1–3 (§ 551 Abs. 2 BGB)
    zahler_art: Mapped[str | None] = mapped_column(String)  # mieter | dritter
    zahler_name: Mapped[str | None] = mapped_column(String)  # Freitext, z. B. Jobcenter
    rueckzahlung_an: Mapped[str | None] = mapped_column(String)  # mieter | dritter
    rueckzahlung_name: Mapped[str | None] = mapped_column(String)
    abtretung_angezeigt_am: Mapped[date | None] = mapped_column(Date)
    abtretung_dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", name="fk_kautionsanteile_dokument"))
    anlage: Mapped[str | None] = mapped_column(Text)  # z. B. eigenes Kautionskonto
    notiz: Mapped[str | None] = mapped_column(Text)

    mietvertrag: Mapped["Mietvertrag"] = relationship("Mietvertrag", back_populates="kautionsanteile")
    partei: Mapped["MietvertragPartei | None"] = relationship("MietvertragPartei")
    bewegungen: Mapped[list["Kautionsbewegung"]] = relationship("Kautionsbewegung", back_populates="kautionsanteil", order_by="Kautionsbewegung.datum")


class EigeneKategorie(Base):
    """Eigene Unterkategorie, hängt an einer festen Grundkategorie."""
    __tablename__ = "eigene_kategorien"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    grundkategorie: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)


class AusgabeGruppe(Base):
    """Gemeinsamer Beleg oder gemeinsame Vorlage für reguläre Teilausgaben."""
    __tablename__ = "ausgabengruppen"
    __table_args__ = (
        UniqueConstraint("vorlage_gruppe_id", "vorlage_termin", name="uq_ausgabengruppen_vorlage_termin"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bankkonto_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("bankkonten.id", name="fk_ausgabengruppen_bankkonto"))
    anlage_id: Mapped[str | None] = mapped_column(String(36), unique=True, index=True)
    bezeichnung: Mapped[str] = mapped_column(String, nullable=False)
    gesamtbetrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    quoten: Mapped[Any] = mapped_column(JSON, nullable=False, default=dict)
    grundlage: Mapped[str] = mapped_column(String(30), nullable=False)
    begruendung: Mapped[str | None] = mapped_column(Text)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", name="fk_ausgabengruppen_dokument"), index=True)
    ist_vorlage: Mapped[bool] = mapped_column(Boolean, nullable=False)
    vorlage_gruppe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgabengruppen.id", name="fk_ausgabengruppen_vorlage", ondelete="SET NULL"))
    vorlage_termin: Mapped[date | None] = mapped_column(Date)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    aktualisiert_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    ausgaben: Mapped[list["Ausgabe"]] = relationship("Ausgabe", order_by="Ausgabe.einheit_id")
    vorlagen: Mapped[list["KostenVorlage"]] = relationship("KostenVorlage", order_by="KostenVorlage.einheit_id")


class Ausgabe(Base):
    """Rechnung oder sonstige Ausgabe; Beträge stehen in den Positionen."""
    __tablename__ = "ausgaben"
    __table_args__ = (
        Index("ix_ausgaben_gruppe_einheit", "gruppe_id", "einheit_id", unique=True),
        Index("ix_ausgaben_vorlage_termin", "vorlage_id", "vorlage_termin"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gruppe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgabengruppen.id", name="fk_ausgaben_gruppe"))
    datum: Mapped[date] = mapped_column(Date, nullable=False)  # Rechnungs- bzw. Belegdatum
    bezahlt_am: Mapped[date | None] = mapped_column(Date)  # leer = noch offen
    lieferant: Mapped[str | None] = mapped_column(String)
    rechnungsnummer: Mapped[str | None] = mapped_column(String)
    beschreibung: Mapped[str | None] = mapped_column(Text)
    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey("immobilien.id", name="fk_ausgaben_immobilie"), nullable=False, index=True)
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_ausgaben_einheit"))
    erwerb_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("erwerbe.id", name="fk_ausgaben_erwerb"))
    leistung_von: Mapped[date | None] = mapped_column(Date)  # Leistungszeitraum, wichtig für Nebenkosten
    leistung_bis: Mapped[date | None] = mapped_column(Date)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", name="fk_ausgaben_dokument"))
    vorlage_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("kosten_vorlagen.id", name="fk_ausgaben_vorlage"))
    vorlage_termin: Mapped[date | None] = mapped_column(Date)  # Termin der wiederkehrenden Kosten, den diese Ausgabe erfüllt
    massnahme_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("massnahmen.id", name="fk_ausgaben_massnahme"), index=True)
    darlehen_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("darlehen.id", name="fk_ausgaben_darlehen"), index=True)  # Schuldzinsen aus dem Plan
    skonto: Mapped[Decimal | None] = mapped_column(Geld())  # Skontobetrag gesamt; leer = kein Skonto

    vorlage: Mapped["KostenVorlage | None"] = relationship("KostenVorlage", back_populates="ausgaben")
    positionen: Mapped[list["AusgabePosition"]] = relationship("AusgabePosition", back_populates="ausgabe", cascade="all, delete-orphan", order_by="AusgabePosition.id")

    @property
    def grundsteuerbescheid_id(self) -> int | None:
        return self.vorlage.id if self.vorlage is not None and self.vorlage.turnus == "individuell" else None


class AusgabePosition(Base):
    __tablename__ = "ausgabe_positionen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ausgabe_id: Mapped[int] = mapped_column(Integer, ForeignKey("ausgaben.id", name="fk_positionen_ausgabe"), nullable=False, index=True)
    kategorie: Mapped[str] = mapped_column(String, nullable=False)  # Schlüssel der Grundkategorie
    eigene_kategorie_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("eigene_kategorien.id", name="fk_positionen_eigene_kategorie"))
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # tatsächlich gezahlter Betrag (nach Skonto)
    rechnungsbetrag: Mapped[Decimal | None] = mapped_column(Geld())  # Betrag laut Rechnung vor Skonto; nur gesetzt, wenn die Ausgabe Skonto hat
    umlagefaehig: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    text: Mapped[str | None] = mapped_column(String)

    ausgabe: Mapped["Ausgabe"] = relationship("Ausgabe", back_populates="positionen")


class KostenVorlage(Base):
    """Wiederkehrende Kosten, z. B. Grundsteuer vierteljährlich oder Hausgeld monatlich."""
    __tablename__ = "kosten_vorlagen"
    __table_args__ = (Index("ix_kosten_vorlagen_gruppe_einheit", "gruppe_id", "einheit_id", unique=True),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bankkonto_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("bankkonten.id", name="fk_kosten_vorlagen_bankkonto"))
    anlage_id: Mapped[str | None] = mapped_column(String(36), unique=True, index=True)
    gruppe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgabengruppen.id", name="fk_kosten_vorlagen_gruppe"))
    bezeichnung: Mapped[str] = mapped_column(String, nullable=False)
    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey("immobilien.id", name="fk_vorlagen_immobilie"), nullable=False, index=True)
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_vorlagen_einheit"))
    lieferant: Mapped[str | None] = mapped_column(String)
    turnus: Mapped[str] = mapped_column(String, nullable=False)  # regulärer Turnus oder individuell (Grundsteuerbescheid)
    erster_termin: Mapped[date] = mapped_column(Date, nullable=False)
    letzter_termin: Mapped[date | None] = mapped_column(Date)

    ausgaben: Mapped[list["Ausgabe"]] = relationship("Ausgabe", back_populates="vorlage", order_by="Ausgabe.vorlage_termin")
    grundsteuerbescheid: Mapped["Grundsteuerbescheid | None"] = relationship("Grundsteuerbescheid", back_populates="vorlage", uselist=False)
    positionen: Mapped[list["KostenVorlagePosition"]] = relationship("KostenVorlagePosition", back_populates="vorlage", cascade="all, delete-orphan", order_by="KostenVorlagePosition.id")


class Grundsteuerbescheid(Base):
    """Jahresbezug zu einer Kostenvorlage mit einzeln erfassten Ratenausgaben."""

    __tablename__ = "grundsteuerbescheide"
    vorlage_id: Mapped[int] = mapped_column(Integer, ForeignKey("kosten_vorlagen.id", name="fk_grundsteuerbescheid_vorlage"), primary_key=True)
    jahresbetrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    leistung_von: Mapped[date] = mapped_column(Date, nullable=False)
    leistung_bis: Mapped[date] = mapped_column(Date, nullable=False)
    referenz: Mapped[str | None] = mapped_column(String(200))
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", name="fk_grundsteuerbescheid_dokument"), index=True)

    vorlage: Mapped["KostenVorlage"] = relationship("KostenVorlage", back_populates="grundsteuerbescheid")


class KostenVorlagePosition(Base):
    __tablename__ = "kosten_vorlage_positionen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vorlage_id: Mapped[int] = mapped_column(Integer, ForeignKey("kosten_vorlagen.id", name="fk_vorlage_positionen_vorlage"), nullable=False, index=True)
    kategorie: Mapped[str] = mapped_column(String, nullable=False)
    eigene_kategorie_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("eigene_kategorien.id", name="fk_vorlage_positionen_eigene"))
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    umlagefaehig: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    text: Mapped[str | None] = mapped_column(String)

    vorlage: Mapped["KostenVorlage"] = relationship("KostenVorlage", back_populates="positionen")


class Massnahme(Base):
    """Instandhaltung oder Sanierung (ein gemeinsames Modell)."""
    __tablename__ = "massnahmen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    titel: Mapped[str] = mapped_column(String, nullable=False)
    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey("immobilien.id", name="fk_massnahmen_immobilie"), nullable=False, index=True)
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_massnahmen_einheit"))
    status: Mapped[str] = mapped_column(String, nullable=False, default="gemeldet")  # gemeldet | beauftragt | in_arbeit | erledigt | verworfen
    gemeldet_am: Mapped[date] = mapped_column(Date, nullable=False)
    beauftragt_am: Mapped[date | None] = mapped_column(Date)
    erledigt_am: Mapped[date | None] = mapped_column(Date)
    dienstleister: Mapped[str | None] = mapped_column(String)
    beschreibung: Mapped[str | None] = mapped_column(Text)
    budget: Mapped[Decimal | None] = mapped_column(Geld())  # nur bei größeren Maßnahmen

    angebote: Mapped[list["MassnahmeAngebot"]] = relationship("MassnahmeAngebot", back_populates="massnahme", cascade="all, delete-orphan", order_by="MassnahmeAngebot.id")


class MassnahmeAngebot(Base):
    __tablename__ = "massnahme_angebote"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    massnahme_id: Mapped[int] = mapped_column(Integer, ForeignKey("massnahmen.id", name="fk_angebote_massnahme"), nullable=False, index=True)
    anbieter: Mapped[str] = mapped_column(String, nullable=False)
    gewerk: Mapped[str | None] = mapped_column(String)  # Unterposition, z. B. Elektro, Sanitär
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)
    datum: Mapped[date | None] = mapped_column(Date)
    angenommen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    dokument_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("dokumente.id", name="fk_angebote_dokument"))

    massnahme: Mapped["Massnahme"] = relationship("Massnahme", back_populates="angebote")



class Ruecklage(Base):
    """Rücklagentopf je Objekt oder je Einheit (rechnerisch).

    Der Bestand ergibt sich aus Anfangsbestand, geplanter Zuführung und den
    Bewegungen; mit zufuehrung_gebucht zählt die geplante Zuführung nicht mit. Ohne einheit_id ist der Topf objektweit (gemeinsam); mit
    einheit_id gelten Soll-Kaltmiete und Fläche dieser Einheit. Die Felder
    konto_* sind für die spätere Erweiterung um ein echtes Konto mit Ist-Stand
    vorgesehen und werden derzeit nur angezeigt.
    """
    __tablename__ = "ruecklagen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    immobilie_id: Mapped[int] = mapped_column(Integer, ForeignKey("immobilien.id", name="fk_ruecklagen_immobilie"), nullable=False, index=True)
    einheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_ruecklagen_einheit"), index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    zweck: Mapped[str] = mapped_column(String, nullable=False, default="sonstiges")  # instandhaltung | mietausfall | steuern | grundsteuer | sonstiges
    zufuehrung_art: Mapped[str] = mapped_column(String, nullable=False, default="betrag")  # betrag (€/Monat) | prozent (% der Soll-Kaltmiete) | flaeche (€ je m² und Jahr)
    zufuehrung_wert: Mapped[Decimal] = mapped_column(Geld(), nullable=False, default=0)  # € je Monat, Prozent oder € je m² Wohnfläche und Jahr
    beginn: Mapped[date] = mapped_column(Date, nullable=False)  # ab diesem Monat wird zugeführt
    ende: Mapped[date | None] = mapped_column(Date)
    anfangsbestand: Mapped[Decimal] = mapped_column(Geld(), nullable=False, default=0)
    zielbestand: Mapped[Decimal | None] = mapped_column(Geld())  # Hinweis bei Unterdeckung
    # True: Der Bestand wächst nur durch gebuchte Einlagen; der Plan ist dann nur der Vergleich
    zufuehrung_gebucht: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=false())
    konto_bezeichnung: Mapped[str | None] = mapped_column(String)  # Vorbereitung B-1 Option 2
    notiz: Mapped[str | None] = mapped_column(Text)

    bewegungen: Mapped[list["RuecklageBewegung"]] = relationship("RuecklageBewegung", back_populates="ruecklage", cascade="all, delete-orphan", order_by="RuecklageBewegung.datum")
    stufen: Mapped[list["RuecklageStufe"]] = relationship("RuecklageStufe", back_populates="ruecklage", cascade="all, delete-orphan", order_by="RuecklageStufe.gueltig_ab")


class RuecklageStufe(Base):
    """Geänderte Zuführung ab einem Monat; bis dahin gilt die Zuführung davor, zu Beginn die der Rücklage."""
    __tablename__ = "ruecklage_stufen"
    __table_args__ = (UniqueConstraint("ruecklage_id", "gueltig_ab", name="uq_ruecklage_stufen_monat"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ruecklage_id: Mapped[int] = mapped_column(Integer, ForeignKey("ruecklagen.id", name="fk_ruecklage_stufen_ruecklage", ondelete="CASCADE"), nullable=False, index=True)
    gueltig_ab: Mapped[date] = mapped_column(Date, nullable=False)  # immer ein Monatserster
    zufuehrung_art: Mapped[str] = mapped_column(String, nullable=False)  # wie Ruecklage.zufuehrung_art
    zufuehrung_wert: Mapped[Decimal] = mapped_column(Geld(), nullable=False)

    ruecklage: Mapped["Ruecklage"] = relationship("Ruecklage", back_populates="stufen")


class RuecklageBewegung(Base):
    """Entnahme, Einlage oder Korrektur; Entnahmen können auf eine Ausgabe verweisen."""
    __tablename__ = "ruecklage_bewegungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ruecklage_id: Mapped[int] = mapped_column(Integer, ForeignKey("ruecklagen.id", name="fk_ruecklage_bewegungen_ruecklage"), nullable=False, index=True)
    datum: Mapped[date] = mapped_column(Date, nullable=False)
    typ: Mapped[str] = mapped_column(String, nullable=False)  # entnahme | einlage | korrektur
    betrag: Mapped[Decimal] = mapped_column(Geld(), nullable=False)  # Entnahme und Einlage positiv; Korrektur mit Vorzeichen
    ausgabe_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("ausgaben.id", name="fk_ruecklage_bewegungen_ausgabe"), index=True)
    notiz: Mapped[str | None] = mapped_column(Text)
    # Historischer Bezug bei der Buchung, auch wenn die Rücklage umgehängt oder die Ausgabe gelöscht wird.
    ursprungsobjekt_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("immobilien.id", name="fk_ruecklage_bewegung_ursprungsobjekt", ondelete="SET NULL"))
    # RESTRICT statt SET NULL: der historische Einheitsbezug darf nicht verloren gehen,
    # sonst würde die Zugriffsprüfung die Bewegung als objektweit (sichtbarer) werten.
    ursprungseinheit_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_ruecklage_bewegung_ursprungseinheit", ondelete="RESTRICT"), index=True)
    ursprungsausgabe_id: Mapped[int | None] = mapped_column(Integer)

    ruecklage: Mapped["Ruecklage"] = relationship("Ruecklage", back_populates="bewegungen")


# --- Anmietung zur Untervermietung ---
# Ein Hauptmietvertrag über eine oder mehrere Einheiten, die weitervermietet werden. Die Einheiten
# gehören nicht dem Nutzer; der Untermietvertrag ist ein gewöhnlicher Mietvertrag der Einheit.
# Wird eine Einheit später gekauft, endet ihre Anmietung rechnerisch am Tag vor dem Mietübergang
# des Erwerbs (mieten_ab bzw. Übergang); gespeichert wird das nicht.
class Anmietung(Base):
    __tablename__ = "anmietungen"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    hauptvermieter: Mapped[str] = mapped_column(String(200), nullable=False)
    beginn: Mapped[date] = mapped_column(Date, nullable=False)
    ende: Mapped[date | None] = mapped_column(Date)  # leer = läuft
    ortsuebliche_miete: Mapped[Decimal | None] = mapped_column(Geld())  # optional, monatlich (§ 21 Abs. 2 EStG, nur Hinweis)
    kaution: Mapped[Decimal | None] = mapped_column(Geld())  # an den Hauptvermieter gezahlt; kein Aufwand
    notiz: Mapped[str | None] = mapped_column(Text)
    erstellt_am: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    einheiten: Mapped[list["AnmietungEinheit"]] = relationship("AnmietungEinheit", back_populates="anmietung", cascade="all, delete-orphan",
                             order_by="AnmietungEinheit.id")


class AnmietungEinheit(Base):
    __tablename__ = "anmietung_einheiten"
    __table_args__ = (UniqueConstraint("anmietung_id", "einheit_id", name="uq_anmietung_einheit"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    anmietung_id: Mapped[int] = mapped_column(Integer, ForeignKey("anmietungen.id", name="fk_ame_anmietung", ondelete="CASCADE"), nullable=False, index=True)
    einheit_id: Mapped[int] = mapped_column(Integer, ForeignKey("einheiten.id", name="fk_ame_einheit"), nullable=False, index=True)
    ende: Mapped[date | None] = mapped_column(Date)  # eigenes Ende dieser Einheit (z. B. Garage früher zurückgegeben); leer = wie Anmietung
    anmietung: Mapped["Anmietung"] = relationship("Anmietung", back_populates="einheiten")
    einheit: Mapped["Einheit"] = relationship("Einheit")
