from datetime import date, datetime
from typing import Annotated, Optional, Literal
from decimal import Decimal
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

# Pydantic v2-kompatible Config (Fallback für v1 unten)
try:
    from pydantic import ConfigDict  # v2
    V2 = True
except Exception:  # pragma: no cover
    V2 = False
    ConfigDict = None  # type: ignore

# -------------------------
# Immobilie Schemas
# -------------------------
class ImmobilieBase(BaseModel):
    name: str = Field(..., example="Mein Haus")
    adresse: str = Field(..., example="Musterstraße 1, 12345 Musterstadt")
    bundesland: Optional[str] = Field(None, example="NW", description="Kürzel, bestimmt die Feiertage für die Fälligkeit")
    flurstueck: Optional[str] = Field(None, example="Gemarkung Musterstadt, Flur 3, Flurstück 123/4")
    baujahr: Optional[int] = Field(None, ge=1000, le=2200)
    grundstuecksflaeche: Optional[float] = Field(None, gt=0, le=9_999_999, description="m², ganzes Grundstück")

class ImmobilieCreate(ImmobilieBase):
    if V2:
        model_config = ConfigDict(extra="forbid")

class ImmobilieUpdate(BaseModel):
    name: Optional[str] = None
    adresse: Optional[str] = None
    bundesland: Optional[str] = None
    flurstueck: Optional[str] = None
    baujahr: Optional[int] = Field(None, ge=1000, le=2200)
    grundstuecksflaeche: Optional[float] = Field(None, gt=0, le=9_999_999)
    titelbild_dokument_id: Optional[int] = None  # Foto aus den Dokumenten des Objekts; null = keins

    if V2:
        model_config = ConfigDict(extra="forbid")

class Immobilie(ImmobilieBase):
    id: int
    titelbild_dokument_id: Optional[int] = None

    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:  # Pydantic v1
        class Config:
            orm_mode = True

# -------------------------
# Eigentümer & Eigentumsanteile je Einheit
# -------------------------
class EigentuemerBase(BaseModel):
    name: str
    typ: Optional[Literal['natuerliche_person','gesellschaft']] = 'natuerliche_person'
    kontakt: Optional[str] = None

class EigentuemerCreate(EigentuemerBase):
    if V2:
        model_config = ConfigDict(extra='forbid')

class EigentuemerUpdate(BaseModel):
    name: Optional[str] = None
    typ: Optional[Literal['natuerliche_person','gesellschaft']] = None
    kontakt: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra='forbid')

class Eigentuemer(EigentuemerBase):
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True

class EigentumsAnteilCreate(BaseModel):
    """Eigentum an Einheiten: ein Anteil je ausgewählter Einheit."""
    eigentuemer_id: int
    einheit_ids: list[int] = Field(min_length=1)
    anteil: str = Field(description='Bruch, z. B. "1/2", oder "1" für Alleineigentum')
    gueltig_ab: date
    gueltig_bis: Optional[date] = None
    erwerb_id: Optional[int] = None
    if V2:
        model_config = ConfigDict(extra='forbid')

class EigentumsAnteilUpdate(BaseModel):
    anteil: Optional[str] = None
    gueltig_ab: Optional[date] = None
    gueltig_bis: Optional[date] = None
    if V2:
        model_config = ConfigDict(extra='forbid')

class EigentumsAnteil(BaseModel):
    id: int
    einheit_id: int
    eigentuemer_id: int
    zaehler: int
    nenner: int
    anteil: str  # "1/2"
    prozent: float
    gueltig_ab: date
    gueltig_bis: Optional[date] = None
    erwerb_id: Optional[int] = None


# -------------------------
# Mieter / Mietverträge / Zahlungen Schemas
# -------------------------
class MieterBase(BaseModel):
    vorname: str
    nachname: str
    kontakt_daten: Optional[str] = None

class MieterCreate(MieterBase):
    if V2:
        model_config = ConfigDict(extra="forbid")

class MieterUpdate(BaseModel):
    vorname: Optional[str] = None
    nachname: Optional[str] = None
    kontakt_daten: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

        @model_validator(mode="after")
        def _namen_getrimmt_nicht_leer(self):
            for feld in ("vorname", "nachname"):
                wert = getattr(self, feld)
                if wert is not None:
                    wert = wert.strip()
                    if not wert:
                        raise ValueError("Vor- und Nachname des Mieters dürfen nicht leer sein.")
                    setattr(self, feld, wert)
            return self

class Mieter(MieterBase):
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True

class MietvertragBase(BaseModel):
    einheit_id: int
    # deprecated, abgeleitet aus parteien: erste heute beteiligte Partei, sonst erste in der Reihenfolge
    mieter_id: int
    startdatum: date
    enddatum: Optional[date] = None
    # Veraltet: Das Soll kommt aus den Mietkonditionen. Feld bleibt vorerst optional bestehen.
    miete_brutto: Optional[float] = None
    # deprecated, abgeleitet aus kautionsanteilen: Summe der Anteile bzw. Wert des einzigen Anteils
    kaution: Optional[float] = None
    # Abweichender Fälligkeitstag (1–28); leer = 3. Werktag
    faelligkeitstag: Optional[int] = Field(None, ge=1, le=28)
    # Kaution in bis zu drei Raten (§ 551 Abs. 2 BGB) und Angaben zur Anlage
    # deprecated, abgeleitet aus kautionsanteilen: Wert des einzigen Anteils
    kaution_raten: Optional[int] = Field(None, ge=1, le=3)
    kaution_anlage: Optional[str] = None
    # Mietkonto geführt ab (Monat; leer = volle Historie ab Vertragsbeginn)
    # und Saldo zum Stichtag (> 0 Rückstand, < 0 Guthaben)
    konto_ab: Optional[date] = None
    anfangssaldo: Optional[float] = None
    anfangssaldo_kommentar: Optional[str] = None
    kuendigung_zum: Optional[date] = None
    kuendigung_eingang: Optional[date] = None
    kuendigung_durch: Optional[Literal["mieter", "vermieter", "einvernehmlich"]] = None
    kuendigung_notiz: Optional[str] = None
    # Mietart und Nebenkostenart; leer beim Anlegen = standard bzw. vorauszahlung
    mietart: Optional[Literal["standard", "index", "staffel"]] = None
    nebenkosten_art: Optional[Literal["vorauszahlung", "pauschale", "inklusiv"]] = None
    index_basis_monat: Optional[date] = None
    index_basis_wert: Optional[float] = Field(None, gt=0)
    index_basisjahr: Optional[int] = Field(None, ge=1990, le=2100)
    abschluss_am: Optional[date] = None  # Tag des Vertragsschlusses

class ErsteKondition(BaseModel):
    """Erste Mietkondition beim Anlegen eines Vertrags; gilt ab Vertragsbeginn."""
    kaltmiete: Optional[float] = None
    nk_vorauszahlung: Optional[float] = None
    stellplatzmiete: Optional[float] = None
    kommentar: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class VertragsparteiIn(BaseModel):
    """Partei beim Anlegen eines Vertrags; Reihenfolge = Listenreihenfolge."""
    mieter_id: int
    eintritt: Optional[date] = None  # leer = Vertragsbeginn
    austritt: Optional[date] = None  # leer = Vertragsende
    if V2:
        model_config = ConfigDict(extra="forbid")


class MietvertragCreate(MietvertragBase):
    # Weitere Einheiten neben der Haupteinheit, z. B. ein Stellplatz.
    weitere_einheit_ids: list[int] = []
    # Optional: Vertrag und erste Kondition werden zusammen geprüft und gespeichert.
    erste_kondition: Optional[ErsteKondition] = None
    # genau eine der beiden Angaben – mieter_id (wie bisher) oder parteien.
    mieter_id: Optional[int] = None
    parteien: Optional[list[VertragsparteiIn]] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

        @model_validator(mode="after")
        def _genau_eine_parteienangabe(self):
            if (self.mieter_id is None) == (self.parteien is None):
                raise ValueError("Genau eine Angabe erforderlich: mieter_id oder parteien.")
            return self

class MietvertragUpdate(BaseModel):
    einheit_id: Optional[int] = None
    mieter_id: Optional[int] = None
    startdatum: Optional[date] = None
    enddatum: Optional[date] = None
    miete_brutto: Optional[float] = None
    kaution: Optional[float] = None
    weitere_einheit_ids: Optional[list[int]] = None
    faelligkeitstag: Optional[int] = Field(None, ge=1, le=28)
    kaution_raten: Optional[int] = Field(None, ge=1, le=3)
    kaution_anlage: Optional[str] = None
    konto_ab: Optional[date] = None
    anfangssaldo: Optional[float] = None
    anfangssaldo_kommentar: Optional[str] = None
    kuendigung_zum: Optional[date] = None
    kuendigung_eingang: Optional[date] = None
    kuendigung_durch: Optional[Literal["mieter", "vermieter", "einvernehmlich"]] = None
    kuendigung_notiz: Optional[str] = None
    mietart: Optional[Literal["standard", "index", "staffel"]] = None
    nebenkosten_art: Optional[Literal["vorauszahlung", "pauschale", "inklusiv"]] = None
    index_basis_monat: Optional[date] = None
    index_basis_wert: Optional[float] = Field(None, gt=0)
    index_basisjahr: Optional[int] = Field(None, ge=1990, le=2100)
    abschluss_am: Optional[date] = None  # Tag des Vertragsschlusses
    if V2:
        model_config = ConfigDict(extra="forbid")

class Vertragspartei(BaseModel):
    """Partei eines Mietvertrags in der Vertrags-API; Beleg/Notiz je Ereignis getrennt."""
    id: int
    mieter_id: int
    name: str
    reihenfolge: int
    eintritt: Optional[date] = None  # leer = Vertragsbeginn
    austritt: Optional[date] = None  # leer = Vertragsende
    eintritt_dokument_id: Optional[int] = None
    eintritt_notiz: Optional[str] = None
    austritt_dokument_id: Optional[int] = None
    austritt_notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(from_attributes=True)


class NeuerMieterIn(BaseModel):
    """Neuer Mieter, der direkt beim Eintritt in einen Vertrag angelegt wird; Vor- und Nachname Pflicht (getrimmt, nicht leer)."""
    vorname: str
    nachname: str
    kontakt_daten: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

        @model_validator(mode="after")
        def _namen_getrimmt_nicht_leer(self):
            self.vorname = self.vorname.strip()
            self.nachname = self.nachname.strip()
            if not self.vorname or not self.nachname:
                raise ValueError("Vor- und Nachname des neuen Mieters dürfen nicht leer sein.")
            return self


class ParteiEintrittIn(BaseModel):
    """Partei tritt in einen bestehenden Vertrag ein; eintritt ist Pflicht. Setzt die Eintrittsfelder.

    Genau eine Angabe: mieter_id (bestehender Mieter) oder neuer_mieter (wird in derselben Transaktion angelegt)."""
    mieter_id: Optional[int] = None
    neuer_mieter: Optional[NeuerMieterIn] = None
    eintritt: date
    austritt: Optional[date] = None
    eintritt_dokument_id: Optional[int] = None  # Beleg; ohne Beleg ist eintritt_notiz Pflicht (vorläufige Regel)
    eintritt_notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

        @model_validator(mode="after")
        def _genau_eine_mieterangabe(self):
            if (self.mieter_id is None) == (self.neuer_mieter is None):
                raise ValueError("Genau eine Angabe erforderlich: mieter_id oder neuer_mieter.")
            return self


class ParteiAustrittIn(BaseModel):
    """Austritt einer Partei setzen; austritt ist Pflicht. Setzt die Austrittsfelder."""
    austritt: date
    austritt_dokument_id: Optional[int] = None  # Beleg; ohne Beleg ist austritt_notiz Pflicht (vorläufige Regel)
    austritt_notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class ParteiKorrekturIn(BaseModel):
    """Partei korrigieren: Mieter, eintritt/austritt, Reihenfolge sowie beide Beleg/Notiz-Paare."""
    mieter_id: Optional[int] = None
    eintritt: Optional[date] = None
    austritt: Optional[date] = None
    reihenfolge: Optional[int] = Field(None, ge=1)  # je Vertrag eindeutig
    eintritt_dokument_id: Optional[int] = None  # Beleg; ohne Beleg ist eintritt_notiz Pflicht (vorläufige Regel)
    eintritt_notiz: Optional[str] = None
    austritt_dokument_id: Optional[int] = None  # Beleg; ohne Beleg ist austritt_notiz Pflicht (vorläufige Regel)
    austritt_notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class Mietvertrag(MietvertragBase):
    id: int
    weitere_einheit_ids: list[int] = []
    einheit_ids: list[int] = []
    parteien: list[Vertragspartei] = []
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True


class Vertragsueberschneidung(BaseModel):
    einheit_id: int
    einheit_bezeichnung: str
    vertrag_ids: list[int]
    von: date
    bis: date | None


# "anfangsguthaben" legt nur das System an: Guthaben zum Stichtag, keine Einnahme.
ZahlungsArt = Literal["miete", "kaution", "sonstiges", "anfangsguthaben"]


class ZahlungBase(BaseModel):
    mietvertrag_id: int
    datum: date
    betrag: float
    status: Optional[str] = "offen"  # bezahlt/offen
    kommentar: Optional[str] = None
    # Nur "miete" fließt in der Mietübersicht in Ist und Offen ein.
    art: ZahlungsArt = "miete"
    # nur bei art="kaution"; bei mehreren Anteilen Pflicht, sonst automatisch der einzige
    kautionsanteil_id: Optional[int] = None

class ZuordnungIn(BaseModel):
    forderung_id: int
    betrag: float


class ZahlungCreate(ZahlungBase):
    # Optional sofort zuordnen (z. B. beim Buchen in der Mietübersicht für den angezeigten Monat)
    zuordnungen: list[ZuordnungIn] = []
    # Statt fester Zuordnung: nur den Zielmonat zuordnen (im Verwendungszweck genannter Monat,
    # sonst laufender Monat, sofern dort offen); ein Überschuss bleibt Guthaben.
    nach_vorschlag_zuordnen: bool = False
    # Oder: diesem Mietmonat zuordnen (Monatserster), serverseitig wie „Mietmonat ändern“ – auch
    # NK-Vorauszahlungen, die eine Abrechnung erst nach dem Zahlungsdatum abgelöst hat.
    mietmonat: Optional[date] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

class ZahlungUpdate(BaseModel):
    mietvertrag_id: Optional[int] = None
    datum: Optional[date] = None
    betrag: Optional[float] = None
    status: Optional[str] = None
    kommentar: Optional[str] = None
    art: Optional[ZahlungsArt] = None
    # nur bei art="kaution“
    kautionsanteil_id: Optional[int] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

class Zahlung(ZahlungBase):
    art: str = "miete"  # zusätzliche Arten werden ausschließlich durch ihre Fachabläufe gebucht
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True


# -------------------------
# Einheiten (Wohnungen/Stellplätze) Schemas
# -------------------------
# Leerer Text gilt als „nicht erfasst“, damit die Adresse des Objekts greift
EinheitAdresse = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200), AfterValidator(lambda t: t or None)]


class EinheitBase(BaseModel):
    immobilie_id: int
    typ: str  # z.B. wohnung, garage, stellplatz
    bezeichnung: Optional[str] = None  # z. B. "WE 12"; eigene Nummerierung, nur intern
    # Nummer der Hausverwaltung, an Klingel und Briefkasten; nur in Schreiben an Mieter und Verwaltung
    nummer_im_haus: Optional[str] = Field(None, max_length=40)
    # Abweichende Adresse, z. B. andere Hausnummer der WEG; leer = Adresse des Objekts
    adresse: Optional[EinheitAdresse] = None
    flaeche: Optional[float] = None  # bei Stellplätzen oft ohne Angabe
    erwerb_id: Optional[int] = None
    kaufpreisanteil: Optional[float] = None  # Anteil am Kaufpreis des Erwerbs
    zimmeranzahl: Optional[float] = Field(None, gt=0, le=99, multiple_of=0.5)  # auch 2,5 Zimmer
    # Miteigentumsanteil (MEA) bzw. Bruchteil am Flurstück laut Teilungserklärung, z. B. 125/1000
    mea_zaehler: Optional[float] = Field(None, gt=0)  # auch mit Nachkommastellen, z. B. 4,888/1000
    mea_nenner: Optional[float] = Field(None, gt=0)  # MEA bzw. Bruchteil am Flurstück
    # Aktenzeichen laut Grundsteuermessbescheid (bisher Einheitswert-Aktenzeichen)
    grundsteuer_aktenzeichen: Optional[str] = None
    # Freitext „Besonderheit“ für die Banktabellen; nur in der Verwaltung sichtbar
    besonderheit: Optional[str] = Field(None, max_length=500)

class EinheitCreate(EinheitBase):
    if V2:
        model_config = ConfigDict(extra="forbid")

class EinheitUpdate(BaseModel):
    immobilie_id: Optional[int] = None
    typ: Optional[str] = None
    bezeichnung: Optional[str] = None
    nummer_im_haus: Optional[str] = Field(None, max_length=40)
    adresse: Optional[EinheitAdresse] = None  # leer = Adresse des Objekts
    flaeche: Optional[float] = None
    zimmeranzahl: Optional[float] = Field(None, gt=0, le=99, multiple_of=0.5)  # auch 2,5 Zimmer
    erwerb_id: Optional[int] = None
    kaufpreisanteil: Optional[float] = None
    # Miteigentumsanteil (MEA) bzw. Bruchteil am Flurstück
    mea_zaehler: Optional[float] = Field(None, gt=0)
    mea_nenner: Optional[float] = Field(None, gt=0)
    # Aktenzeichen laut Grundsteuermessbescheid (bisher Einheitswert-Aktenzeichen)
    grundsteuer_aktenzeichen: Optional[str] = None
    besonderheit: Optional[str] = Field(None, max_length=500)
    titelbild_dokument_id: Optional[int] = None  # Foto aus den Dokumenten der Einheit; null = keins
    if V2:
        model_config = ConfigDict(extra="forbid")

class Einheit(EinheitBase):
    id: int
    titelbild_dokument_id: Optional[int] = None
    # In der DB optional (z. B. Stellplatz ohne Flächenangabe).
    flaeche: Optional[float] = None
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True


# -------------------------
# Finanzierung: Darlehen / Zinsperioden / Sondertilgungen
# -------------------------

DarlehenArt = Literal["annuitaet", "endfaellig"]
Zinsmethode = Literal["30/360", "act/365", "act/360", "act/act"]
Zinsbelastung = Literal["ratentermin", "monatsende"]
Ratentag = Literal["erste_rate", "monatsende"]
KreditgeberArt = Literal["bank", "privat"]


class DarlehenBase(BaseModel):
    immobilie_id: int
    erwerb_id: Optional[int] = None  # finanzierter Erwerb
    kreditgeber: str
    kreditgeber_art: KreditgeberArt = "bank"  # privat = Zinsbescheinigung möglich
    glaeubiger_anschrift: Optional[str] = None  # nur bei privat
    vertragsdatum: Optional[date] = None  # nur bei privat
    ursprungsbetrag: float
    restschuld: Optional[float] = None
    zinssatz: Optional[float] = None  # nominal p.a. (fallback, falls keine Zinsperioden gepflegt)
    laufzeit_beginn: Optional[date] = None
    laufzeitende: Optional[date] = None
    end_zinsbindung: Optional[date] = None
    grundschuld: Optional[float] = Field(default=None, ge=0, le=9_999_999_999, description="Eingetragener Betrag; 0 = keine Grundschuld")
    tilgungsmodalitaet: Optional[str] = None
    # Darlehensplan
    art: Optional[DarlehenArt] = None
    rate: Optional[float] = Field(None, ge=0)
    anfaengliche_tilgung: Optional[float] = Field(None, ge=0, le=100)
    tilgungsfreie_monate: Optional[int] = Field(None, ge=0, le=600)
    zinsmethode: Optional[Zinsmethode] = None
    # leer/ratentermin = Zinsen mit der Rate; monatsende = am Monatsletzten zugeschlagen
    zinsbelastung: Optional[Zinsbelastung] = None
    erste_rate_am: Optional[date] = None
    # leer/erste_rate = am Tag der ersten Rate; monatsende = jeweils am Monatsletzten
    ratentag: Optional[Ratentag] = None
    # Finanzierte Einheiten; leer = Einheiten des Erwerbs im Objekt, sonst alle des Objekts.
    einheit_ids: Optional[list[int]] = None

class DarlehenCreate(DarlehenBase):
    if V2:
        model_config = ConfigDict(extra="forbid")

class GemeinsamesDarlehenCreate(DarlehenCreate):
    """Neuanlage mit ausdrücklicher Zuordnung aller Einheiten des Objekts."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    einheit_ids: list[int] = Field(min_length=1)
    ursprungsbetrag: float = Field(gt=0)


class DarlehenUpdate(BaseModel):
    immobilie_id: Optional[int] = None
    erwerb_id: Optional[int] = None
    kreditgeber: Optional[str] = None
    kreditgeber_art: Optional[KreditgeberArt] = None
    glaeubiger_anschrift: Optional[str] = None
    vertragsdatum: Optional[date] = None
    ursprungsbetrag: Optional[float] = None
    restschuld: Optional[float] = None
    zinssatz: Optional[float] = None
    laufzeit_beginn: Optional[date] = None
    laufzeitende: Optional[date] = None
    end_zinsbindung: Optional[date] = None
    grundschuld: Optional[float] = Field(default=None, ge=0, le=9_999_999_999, description="Eingetragener Betrag; 0 = keine Grundschuld")
    tilgungsmodalitaet: Optional[str] = None
    art: Optional[DarlehenArt] = None
    rate: Optional[float] = Field(None, ge=0)
    anfaengliche_tilgung: Optional[float] = Field(None, ge=0, le=100)
    tilgungsfreie_monate: Optional[int] = Field(None, ge=0, le=600)
    zinsmethode: Optional[Zinsmethode] = None
    # leer/ratentermin = Zinsen mit der Rate; monatsende = am Monatsletzten zugeschlagen
    zinsbelastung: Optional[Zinsbelastung] = None
    erste_rate_am: Optional[date] = None
    # leer/erste_rate = am Tag der ersten Rate; monatsende = jeweils am Monatsletzten
    ratentag: Optional[Ratentag] = None
    einheit_ids: Optional[list[int]] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

class DarlehensZinsperiodeVorschlag(BaseModel):
    """Zinsperiode eines gemeinsamen Darlehens. Ohne ID wird sie neu angelegt."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, from_attributes=True)
    id: Optional[int] = Field(None, gt=0)
    beginn: date
    ende: date
    zinssatz: float
    rate: Optional[float] = Field(None, ge=0)


class DarlehensKonditionenUpdate(BaseModel):
    """Vertragskonditionen eines ausdrücklich objektweiten Darlehens."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    zinssatz: Optional[float] = None
    rate: Optional[float] = Field(None, ge=0)
    laufzeitende: Optional[date] = None
    end_zinsbindung: Optional[date] = None
    zinsperioden: Optional[list[DarlehensZinsperiodeVorschlag]] = Field(
        None, description="Vollständige Liste der laufenden und künftigen Perioden. Weglassen lässt die Perioden unverändert.",
    )


class DarlehensErwerbswechsel(BaseModel):
    """Neuer Erwerbsbezug eines gemeinsamen Darlehens am selben Objekt."""

    model_config = ConfigDict(extra="forbid")
    erwerb_id: int = Field(gt=0)


class DarlehensAbloesung(BaseModel):
    """Datum der belegten vollständigen Ablösung eines gemeinsamen Darlehens."""

    model_config = ConfigDict(extra="forbid")
    abgeloest_am: date


class DarlehensAuszahlungVorschlag(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, from_attributes=True)
    id: Optional[int] = Field(None, gt=0)
    datum: date
    betrag: float = Field(gt=0)
    notiz: Optional[str] = None


class DarlehensAuszahlungen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auszahlungen: list[DarlehensAuszahlungVorschlag]


class DarlehensErstzuordnung(DarlehensAuszahlungen):
    """Belegte Zuordnung eines bisher implizit objektweiten Bestandsdarlehens."""

    einheit_ids: list[int]


class AuszahlungHistorisch(BaseModel):
    datum: date
    betrag: Decimal


class Darlehen(DarlehenBase):
    id: int
    abgeloest_am: Optional[date] = None
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True


class DarlehenRead(Darlehen):
    """Darlehen mit Werten aus dem Plan."""
    restschuld_aktuell: Optional[float] = None
    rate_aktuell: Optional[float] = None
    plan_quelle: str = "keiner"  # plan | bank | keiner
    auszahlungen_direkt_bearbeitbar: bool = False
    einheit_ids_wirksam: list[int] = []  # tatsächlich finanzierte Einheiten (ausdrücklich oder Standard)
    immobilie_ids: list[int] = []  # finanzierte Objekte, das führende zuerst
    objekt_aufteilung: str = ""  # „Haus A 90 %, Haus B 10 %“, nur bei mehreren Objekten
    ungeteilte_zinsen: list[int] = []  # Jahre, deren übernommene Zinsen noch vollständig beim führenden Objekt stehen
    ausgezahlt_laut_bank: float = 0.0  # Summe der Darlehensauszahlungen laut Bank (Ziel "darlehen_auszahlung")
    auszahlungen_laut_bank: list["BankNebenkostenZahlung"] = []
    hinweise: list[str] = []


class ZinsperiodeBase(BaseModel):
    darlehen_id: int
    beginn: date
    ende: date
    zinssatz: float  # nominal p.a.
    rate: Optional[float] = Field(None, ge=0)  # neue Monatsrate ab Beginn; leer = bisherige

class ZinsperiodeCreate(ZinsperiodeBase):
    if V2:
        model_config = ConfigDict(extra="forbid")

class ZinsperiodeUpdate(BaseModel):
    beginn: Optional[date] = None
    ende: Optional[date] = None
    zinssatz: Optional[float] = None
    rate: Optional[float] = Field(None, ge=0)
    if V2:
        model_config = ConfigDict(extra="forbid")

class Zinsperiode(ZinsperiodeBase):
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True


class SondertilgungBase(BaseModel):
    darlehen_id: int
    datum: date
    betrag: float
    quelle: Optional[str] = None

class SondertilgungCreate(SondertilgungBase):
    if V2:
        model_config = ConfigDict(extra="forbid")

class SondertilgungUpdate(BaseModel):
    datum: Optional[date] = None
    betrag: Optional[float] = None
    quelle: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

BelastungArt = Literal["bereitstellungszinsen", "gebuehr", "sonstiges"]


class BelastungIn(BaseModel):
    """Belastung am Darlehenskonto: erhöht die Restschuld, steuerlich Finanzierungskosten."""
    model_config = ConfigDict(extra="forbid")
    datum: date
    betrag: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    art: BelastungArt
    notiz: Optional[str] = Field(None, max_length=500)


class BelastungRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    darlehen_id: int
    datum: date
    betrag: float
    art: BelastungArt
    notiz: Optional[str] = None
    ausgabe_id: Optional[int] = None
    objekt: Optional[str] = None  # nur bei Darlehen über mehrere Objekte: Objekt dieses Anteils


class Sondertilgung(SondertilgungBase):
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True


class AuszahlungBase(BaseModel):
    darlehen_id: int
    datum: date  # Valuta
    betrag: float = Field(..., gt=0)
    notiz: Optional[str] = None

class AuszahlungCreate(AuszahlungBase):
    if V2:
        model_config = ConfigDict(extra="forbid")

class AuszahlungUpdate(BaseModel):
    datum: Optional[date] = None
    betrag: Optional[float] = Field(None, gt=0)
    notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

class Auszahlung(AuszahlungBase):
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True


RatenaenderungArt = Literal["rate", "tilgungsaussetzung", "ratenaussetzung"]


class RatenaenderungBase(BaseModel):
    """Ratenänderung eines Darlehens; ab muss kein Ratentermin sein."""
    darlehen_id: int
    art: RatenaenderungArt
    ab: date  # erster betroffener Ratentermin (erster Termin >= ab)
    bis: Optional[date] = None  # letzter betroffener Ratentermin; Pflicht bei den Aussetzungen
    rate: Optional[float] = None  # Pflicht bei art=rate; optional bei Aussetzungen = Rate danach
    notiz: Optional[str] = None
    dokument_id: Optional[int] = None  # z. B. Vereinbarung

class RatenaenderungCreate(RatenaenderungBase):
    if V2:
        model_config = ConfigDict(extra="forbid")

class RatenaenderungUpdate(BaseModel):
    art: Optional[RatenaenderungArt] = None
    ab: Optional[date] = None
    bis: Optional[date] = None
    rate: Optional[float] = None
    notiz: Optional[str] = None
    dokument_id: Optional[int] = None
    if V2:
        model_config = ConfigDict(extra="forbid")

class Ratenaenderung(RatenaenderungBase):
    id: int
    erstellt_am: datetime
    if V2:
        model_config = ConfigDict(from_attributes=True)
    else:
        class Config:
            orm_mode = True

class RatenaenderungVorschau(BaseModel):
    """Vorschau einer Ratenänderung: Plan mit der Änderung berechnet, nicht gespeichert."""
    model_config = ConfigDict(extra="forbid")
    rate_danach: Optional[float] = None  # Rate laut Plan nach der Änderung
    laufzeitende_neu: Optional[date] = None  # voraussichtliches Tilgungsdatum mit der Änderung
    zugeschlagene_zinsen: float = 0.0  # bei Ratenaussetzung dem Saldo zugeschlagene Zinsen
    hinweise: list[str] = []


class ZinsAbweichung(BaseModel):
    """Übernommene Ausgabe mit abweichender Planrate im Leistungszeitraum (T6a: nur lesend melden)."""
    ausgabe_id: int
    datum: date
    von: date
    bis: date
    betrag: float
    erwartet: Optional[float] = None  # Plan-Zinsen der Raten im Leistungszeitraum; None = keine Planrate
    hinweis: str



class MietkonditionBase(BaseModel):
    mietvertrag_id: int
    gueltig_ab: date
    gueltig_bis: Optional[date] = None
    kaltmiete: Optional[float] = None
    nk_vorauszahlung: Optional[float] = None
    stellplatzmiete: Optional[float] = None
    kommentar: Optional[str] = None
    # Beleg, z. B. das Mieterhöhungsschreiben; muss ein Dokument desselben Vertrags sein.
    dokument_id: Optional[int] = None


class MietkonditionCreate(MietkonditionBase):
    pass


class MietkonditionUpdate(BaseModel):
    """Teiländerung; der Vertrag einer Kondition ist nicht änderbar."""
    gueltig_ab: Optional[date] = None
    gueltig_bis: Optional[date] = None
    kaltmiete: Optional[float] = None
    nk_vorauszahlung: Optional[float] = None
    stellplatzmiete: Optional[float] = None
    kommentar: Optional[str] = None
    dokument_id: Optional[int] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class MietkonditionRead(MietkonditionBase):
    id: int

    class Config:
        from_attributes = True


# -------------------------
# Mietübersicht (GET /miete/uebersicht)
# Beträge werden intern als Decimal gerechnet und als Zahl mit höchstens zwei
# Nachkommastellen ausgegeben.
# -------------------------
UebersichtStatus = Literal["bezahlt", "ausgeglichen", "offen", "teilweise", "ueberfaellig", "kondition_fehlt"]


class UebersichtPosition(BaseModel):
    forderung_id: int
    typ: str
    bezeichnung: str
    betrag: float
    offen: float
    faellig_am: date
    tage: int
    tage_im_monat: int
    # Durch eine Betriebskostenabrechnung abgelöst, aber für Zahlungen bis `abgeloest_bis`
    # (Zugang der Abrechnung) weiter buchbar
    abgeloest: float = 0.0
    abgeloest_bis: Optional[date] = None


class UebersichtZahlung(BaseModel):
    id: int
    datum: date
    betrag: float
    art: str
    kommentar: Optional[str] = None
    rest: float  # noch keiner Forderung zugeordnet


class UebersichtZeile(BaseModel):
    mietvertrag_id: int
    mieter_id: int
    mieter: str
    einheit_id: int
    einheit: str
    immobilie_id: int
    immobilie: str
    vertragsbeginn: date
    vertragsende: Optional[date] = None
    gekuendigt_zum: Optional[date] = None
    soll_positionen: list[UebersichtPosition]
    soll: Optional[float] = None
    ist: float
    offen: Optional[float] = None
    kaution_eingang: float
    sonstige_eingang: float
    unzugeordnet: float
    guthaben: float
    zufluss: float = 0.0
    rueckzahlungen: float = 0.0
    # Offene, bereits fällige Forderungen aus Monaten vor dem angezeigten Monat
    rueckstand: float = 0.0
    rueckstand_monate: int = 0
    rueckstand_seit: Optional[date] = None
    # Fällige, offene Nachforderungen aus Betriebskostenabrechnungen und Titelzinsen/-kosten; Summe mit rueckstand
    rueckstand_nachzahlungen: float = 0.0
    rueckstand_titel: float = 0.0
    rueckstand_gesamt: float = 0.0
    faellig_am: Optional[date] = None
    status: UebersichtStatus
    hinweise: list[str]
    zahlungen: list[UebersichtZahlung]


class UebersichtSummen(BaseModel):
    soll: float
    ist: float
    offen: float
    rueckstand: float = 0.0
    rueckstand_nachzahlungen: float = 0.0
    rueckstand_titel: float = 0.0
    rueckstand_gesamt: float = 0.0
    zufluss: float = 0.0
    rueckzahlungen: float = 0.0
    guthaben: float = 0.0  # offenes Mietguthaben (nicht verrechnete Überzahlungen), Summe über alle Verträge
    anzahl_vertraege: int
    anzahl_je_status: dict[str, int]


class BeendeterSaldo(BaseModel):
    """Beendeter Vertrag mit offenem Saldo: für Übersicht und Einheitenliste, abschaltbar."""
    mietvertrag_id: int
    einheit_ids: list[int]  # Haupteinheit zuerst
    mieter: str
    vertragsende: date
    rueckstand: float  # fällige, offene Forderungen aller Arten (Miete, Nachzahlungen, Titel)
    guthaben: float  # nicht verrechnete Zahlungen


class Mietuebersicht(BaseModel):
    jahr: int
    monat: int
    zeilen: list[UebersichtZeile]
    summen: UebersichtSummen


# -------------------------
# Dokumente (Plan-Schritt 2.6)
# -------------------------
class DokumentRead(BaseModel):
    id: int
    objekt_typ: str
    objekt_id: int
    kategorie: str
    dateiname: str
    pfad: str
    sha256: Optional[str] = None
    groesse: Optional[int] = None
    mime_typ: Optional[str] = None
    dokument_datum: Optional[date] = None
    hochgeladen_am: Optional[date] = None
    beschreibung: Optional[str] = None
    geloescht_am: Optional[datetime] = None
    if V2:
        model_config = ConfigDict(from_attributes=True)


class DokumentUpdate(BaseModel):
    kategorie: Optional[str] = None
    dokument_datum: Optional[date] = None
    beschreibung: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class AblageStatusRead(BaseModel):
    eigener_ort: bool
    verfuegbar: bool
    meldung: str


class PruefsummeRead(BaseModel):
    unveraendert: bool
    sha256_gespeichert: Optional[str] = None
    sha256_aktuell: str


# -------------------------
# Portfolio-Kennzahlen (GET /finanzierung/kpis/portfolio)
# -------------------------
class PortfolioSumme(BaseModel):
    summe_ursprungsdarlehen: float
    restschuld: Optional[float] = None
    wert_basis_summe: float
    ltv: Optional[float] = None
    ltv_basis_summe: Optional[float] = None  # Summe der LTV-Wertbasen nach der eingestellten Wertbasis
    ltv_quelle: Optional[str] = None  # Sammelangabe, wenn alle Objekte dieselbe LTV-Quelle haben
    objekte: int


class PortfolioObjekt(BaseModel):
    immobilie_id: int
    immobilie_name: str
    kaufpreis_summe: Optional[float] = None  # aus den Erwerben; None = Aufteilung fehlt
    erstes_kaufdatum: Optional[str] = None
    hinweise: list[str] = []
    summe_ursprungsdarlehen: float
    restschuld: Optional[float] = None
    wert_basis: float
    ltv: Optional[float] = None
    ltv_basis: Optional[float] = None  # Wertbasis des LTV nach der eingestellten Wertbasis
    ltv_quelle: Optional[str] = None  # ertragswert | gutachten | bewertung | kaufpreis | None
    ltv_details: dict = {}  # Grundlage des LTV an dieser Zeile (siehe Doku)
    bewertung_datum: Optional[str] = None
    bewertung_methode: Optional[str] = None


class EinheitBeleihungRead(BaseModel):
    """Restschuld und Beleihung je Einheit; anteilig = aufgeteilt, als Vorschlag."""
    einheit_id: int
    immobilie_id: int
    summe_ursprungsdarlehen: float
    restschuld: Optional[float] = None  # None = ein Darlehenssaldo ist unbekannt
    wert_basis: Optional[float] = None
    quelle: Optional[str] = None  # bewertung | kaufpreis
    ltv: Optional[float] = None
    ltv_basis: Optional[float] = None  # Wertbasis des LTV nach der eingestellten Wertbasis
    ltv_quelle: Optional[str] = None  # ertragswert | gutachten | bewertung | kaufpreis | None
    ltv_details: dict = {}  # Grundlage des LTV an dieser Zeile (siehe Doku)
    darlehen: int = 0
    anteilig: bool = False
    hinweise: list[str] = []


class PortfolioKpis(BaseModel):
    portfolio: PortfolioSumme
    pro_objekt: list[PortfolioObjekt]


# -------------------------
# Erwerbe
# -------------------------
class ArbeitshilfeEingaben(BaseModel):
    """Eingaben für die Arbeitshilfe des BMF zur Kaufpreisaufteilung."""
    grundstuecksflaeche: Optional[float] = Field(None, ge=0)  # m²
    bodenrichtwert: Optional[float] = Field(None, ge=0)  # €/m²
    miteigentumsanteil_zaehler: Optional[int] = Field(None, ge=0)
    miteigentumsanteil_nenner: Optional[int] = Field(None, gt=0)
    wohnflaeche: Optional[float] = Field(None, ge=0)  # m²
    gebaeudeart: Optional[str] = None
    ergebnis_vom: Optional[date] = None  # wann das Ergebnis der Arbeitshilfe ermittelt wurde
    if V2:
        model_config = ConfigDict(extra="forbid")


GebaeudeanteilMethode = Literal["frei", "kaufvertrag", "arbeitshilfe"]


ErwerbArt = Literal["kauf", "erbschaft", "schenkung", "neubau", "sonstiges"]
NebenkostenArt = Literal["grunderwerbsteuer", "notar_kaufvertrag", "grundbuch_eigentum", "makler", "gutachten",
                         "notar_grundschuld", "grundbuch_grundschuld", "finanzierungsvermittlung", "sonstiges"]
NebenkostenSteuer = Literal["anschaffung", "finanzierung", "sofort"]


class NebenkostenPosition(BaseModel):
    """Eine Nebenkostenposition. Ohne id neu, mit id eine bestehende Position."""
    id: Optional[int] = None
    art: NebenkostenArt
    bezeichnung: Optional[str] = None
    betrag: Optional[float] = Field(None, ge=0)  # bei Kostenträger Verkäufer optional
    status: Literal["schaetzung", "rechnung"] = "rechnung"
    traeger: Literal["kaeufer", "verkaeufer"] = "kaeufer"
    steuer: Optional[NebenkostenSteuer] = None  # leer = Vorschlag nach Art
    schaetz_satz: Optional[float] = Field(None, ge=0, le=100)  # Prozent vom Kaufpreis
    beleg_dokument_id: Optional[int] = None  # Rechnung als Dokument des Erwerbs
    darlehen_id: Optional[int] = None  # Finanzierungskosten eines Darlehens
    # Nur im Erwerbs-Assistenten: Index in darlehen_neu; wird vor dem Speichern auf darlehen_id aufgelöst
    darlehen_neu_index: Optional[int] = Field(None, ge=0)
    bezahlt_am: Optional[date] = None  # Zahlungsdatum; auch von Hand pflegbar
    # Nur Lesefelder der Read-Antwort; beim Schreiben werden sie ignoriert (extra="forbid" bleibt aktiv)
    bank_bezahlt: Optional[float] = None
    bank_zuordnungen: Optional[list["BankNebenkostenZahlung"]] = None
    notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class NebenkostenPositionRead(BaseModel):
    id: int
    art: str
    bezeichnung: Optional[str] = None
    betrag: Optional[float] = None
    status: str
    traeger: str
    steuer: str
    steuer_vorschlag: str  # was Vermetris nach der Art vorschlägt (nur Vorschlag)
    schaetz_satz: Optional[float] = None
    beleg_dokument_id: Optional[int] = None
    darlehen_id: Optional[int] = None
    bezahlt_am: Optional[date] = None
    bank_bezahlt: float = 0.0  # Summe der aktiven Bankzuordnungen (Ausgang minus Eingang)
    bank_zuordnungen: list["BankNebenkostenZahlung"] = []
    notiz: Optional[str] = None


class BankNebenkostenZahlung(BaseModel):
    """Eine Bankzuordnung zu einer Erwerbsnebenkostenposition."""
    datum: date
    betrag: float  # positiv = Zahlung (Ausgang), negativ = Erstattung (Eingang)
    bankumsatz_id: int


class ErwerbBase(BaseModel):
    bezeichnung: Optional[str] = None
    # Stichtag des Erwerbs: Übergang von Nutzen und Lasten
    datum: date
    datum_vorlaeufig: bool = False
    art: ErwerbArt = "kauf"
    vertragsdatum: Optional[date] = None  # Beurkundung
    mieten_ab: Optional[date] = None  # abweichend laut Notarvertrag; leer = Übergang
    lasten_ab: Optional[date] = None  # abweichend laut Notarvertrag; leer = Übergang
    kaufpreis: float = Field(ge=0)  # bei Erbschaft/Schenkung 0
    notiz: Optional[str] = None
    gebaeudeanteil_methode: Optional[GebaeudeanteilMethode] = None
    gebaeudeanteil: Optional[float] = Field(None, ge=0, le=100)
    afa_satz: Optional[float] = Field(None, ge=0, le=100)
    afa_beginn: Optional[date] = None
    baujahr: Optional[int] = Field(None, ge=1000, le=2200)
    arbeitshilfe: Optional[ArbeitshilfeEingaben] = None
    # Unentgeltlicher Erwerb: Werte des Rechtsvorgängers (Fortführung der AfA, nur Vorschlag)
    vorgaenger_afa_basis: Optional[float] = Field(None, ge=0)
    vorgaenger_afa_bisher: Optional[float] = Field(None, ge=0)
    vorgaenger_anschaffung_am: Optional[date] = None


class ErwerbCreate(ErwerbBase):
    # Einheiten, die zu diesem Erwerb gehören (aus beliebigen Objekten)
    einheit_ids: list[int] = []
    nebenkosten_positionen: Optional[list[NebenkostenPosition]] = None
    # Veraltet: ein Gesamtbetrag wird zu einer Position „Nebenkosten (Summe)“
    nebenkosten: Optional[float] = Field(None, ge=0)
    if V2:
        model_config = ConfigDict(extra="forbid")


class ErwerbUpdate(BaseModel):
    bezeichnung: Optional[str] = None
    datum: Optional[date] = None
    datum_vorlaeufig: Optional[bool] = None
    art: Optional[ErwerbArt] = None
    vertragsdatum: Optional[date] = None
    mieten_ab: Optional[date] = None
    lasten_ab: Optional[date] = None
    kaufpreis: Optional[float] = Field(None, ge=0)
    notiz: Optional[str] = None
    gebaeudeanteil_methode: Optional[GebaeudeanteilMethode] = None
    gebaeudeanteil: Optional[float] = Field(None, ge=0, le=100)
    afa_satz: Optional[float] = Field(None, ge=0, le=100)
    afa_beginn: Optional[date] = None
    baujahr: Optional[int] = Field(None, ge=1000, le=2200)
    arbeitshilfe: Optional[ArbeitshilfeEingaben] = None
    vorgaenger_afa_basis: Optional[float] = Field(None, ge=0)
    vorgaenger_afa_bisher: Optional[float] = Field(None, ge=0)
    vorgaenger_anschaffung_am: Optional[date] = None
    einheit_ids: Optional[list[int]] = None  # ersetzt die Zuordnung
    objekte: Optional[list["AssistentObjekt"]] = None  # ergänzt die Zuordnung des Assistenten
    basis_einheit_ids: Optional[list[int]] = None  # geladener Stand beim Ergänzen
    # Ersetzt die Liste: Positionen mit id werden geändert, ohne id angelegt, fehlende entfernt
    nebenkosten_positionen: Optional[list[NebenkostenPosition]] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class ErwerbOffenerPunkt(BaseModel):
    schluessel: str
    text: str
    schritt: int = Field(ge=1, le=6)


class Haltefrist(BaseModel):
    """Hinweis zur Haltefrist nach § 23 Abs. 1 Satz 1 Nr. 1 EStG; keine steuerliche Entscheidung."""
    anschaffung_am: Optional[date] = None
    quelle: Literal["vertragsdatum", "erwerbsdatum", "vorgaenger", "keine"]
    frist_endet_am: Optional[date] = None
    ausserhalb_ab: Optional[date] = None  # Folgetag des Fristendes
    status: Literal["laeuft", "abgelaufen", "unbekannt"]
    restmonate: Optional[int] = None  # volle Monate bis Fristende; None bei unbekannt
    hinweise: list[str] = []


class ErwerbRead(ErwerbBase):
    id: int
    einheit_ids: list[int]
    immobilie_ids: list[int]
    hinweise: list[str]
    offene_punkte: list[ErwerbOffenerPunkt] = []
    haltefrist: Haltefrist
    # Summe der Käufer-Positionen mit Vorschlag „Anschaffung“; None = noch keine Position
    nebenkosten: Optional[float] = None
    nebenkosten_finanzierung: float = 0.0
    nebenkosten_positionen: list[NebenkostenPositionRead] = []
    kaufpreis_bank_gezahlt: float = 0.0  # über Bankkonten gezahlter Anteil des Kaufpreises
    kaufpreis_bank_zuordnungen: list[BankNebenkostenZahlung] = []


class AssistentEinheit(BaseModel):
    """Bestehende Einheit (id) oder neue Einheit (typ, bezeichnung, …)."""
    id: Optional[int] = None
    typ: Optional[str] = None
    bezeichnung: Optional[str] = None
    flaeche: Optional[float] = Field(None, ge=0)
    zimmeranzahl: Optional[float] = Field(None, gt=0, le=99, multiple_of=0.5)
    kaufpreisanteil: Optional[float] = Field(None, ge=0)
    if V2:
        model_config = ConfigDict(extra="forbid")


class AssistentObjekt(BaseModel):
    """Bestehendes Objekt (id) oder neues Objekt (name, adresse, bundesland)."""
    id: Optional[int] = None
    name: Optional[str] = None
    adresse: Optional[str] = None
    bundesland: Optional[str] = None
    einheiten: list[AssistentEinheit] = Field(min_length=1)
    if V2:
        model_config = ConfigDict(extra="forbid")


class AssistentEigentum(BaseModel):
    eigentuemer_id: Optional[int] = None
    neuer_name: Optional[str] = None  # neuen Eigentümer anlegen
    anteil: str  # Bruch, z. B. "1/2"
    # [Objekt-Index, Einheit-Index] aus `objekte`; leer = alle Einheiten des Erwerbs
    einheiten: Optional[list[list[int]]] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class AssistentDarlehen(BaseModel):
    """Neues Darlehen im geführten Ablauf; gehört zum Objekt `objekt_index` aus `objekte`."""
    objekt_index: int = Field(0, ge=0)
    kreditgeber: str = Field(min_length=1)
    ursprungsbetrag: float = Field(gt=0)
    zinssatz: Optional[float] = None
    laufzeit_beginn: Optional[date] = None
    laufzeitende: Optional[date] = None
    end_zinsbindung: Optional[date] = None
    grundschuld: Optional[float] = Field(default=None, ge=0, le=9_999_999_999, description="Eingetragener Betrag; 0 = keine Grundschuld")
    tilgungsmodalitaet: Optional[str] = None
    art: Optional[DarlehenArt] = None
    rate: Optional[float] = Field(None, ge=0)
    anfaengliche_tilgung: Optional[float] = Field(None, ge=0, le=100)
    tilgungsfreie_monate: Optional[int] = Field(None, ge=0, le=600)
    zinsmethode: Optional[Zinsmethode] = None
    # leer/ratentermin = Zinsen mit der Rate; monatsende = am Monatsletzten zugeschlagen
    zinsbelastung: Optional[Zinsbelastung] = None
    erste_rate_am: Optional[date] = None
    # leer/erste_rate = am Tag der ersten Rate; monatsende = jeweils am Monatsletzten
    ratentag: Optional[Ratentag] = None
    # Veraltet: Finanzierungskosten bitte als Nebenkostenposition des Assistenten mit darlehen_neu_index
    # erfassen (z. B. Notar und Grundbuch für die Grundschuld). Bleibt aus Kompatibilitätsgründen
    # erhalten; das Frontend nutzt es nicht mehr.
    finanzierungskosten: Optional[list[NebenkostenPosition]] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class ErwerbAssistent(BaseModel):
    """Geführter Ablauf „Erwerb erfassen“: alles in einer Transaktion."""
    erwerb: ErwerbBase
    anfrage_id: Optional[str] = Field(None, pattern=r"^[0-9a-f]{32}$")
    nebenkosten_positionen: Optional[list[NebenkostenPosition]] = None
    objekte: list[AssistentObjekt] = Field(min_length=1)
    eigentum: Optional[list[AssistentEigentum]] = None
    darlehen_ids: Optional[list[int]] = None
    darlehen_neu: Optional[list[AssistentDarlehen]] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class ErwerbsEigentumEintrag(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eigentuemer_id: Optional[int] = None
    neuer_name: Optional[str] = None
    anteil: str
    einheit_ids: list[int] = Field(min_length=1)


class ErwerbsEigentumSpeichern(BaseModel):
    model_config = ConfigDict(extra="forbid")
    anteile: list[ErwerbsEigentumEintrag]
    einheit_ids: Optional[list[int]] = None  # ohne Auswahl den gesamten Erwerb speichern


class ErwerbAssistentStand(BaseModel):
    erwerb: ErwerbRead
    objekte: list[Immobilie]
    einheiten: list[Einheit]
    eigentum: list[EigentumsAnteil]
    eigentum_gesperrte_einheit_ids: list[int]
    darlehen: list[Darlehen]


class ErwerbsDarlehenNeu(DarlehenCreate):
    anfrage_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    ursprungsbetrag: float = Field(gt=0)


class ErwerbsFinanzierungsposition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    darlehen_id: Optional[int] = None
    darlehen_neu_index: Optional[int] = Field(None, ge=0)


class ErwerbsFinanzierungSpeichern(BaseModel):
    model_config = ConfigDict(extra="forbid")
    darlehen_ids: list[int] = []
    darlehen_neu: list[ErwerbsDarlehenNeu] = []
    zuordnungen: list[ErwerbsFinanzierungsposition] = []


class NebenkostenVorschlag(BaseModel):
    positionen: list[NebenkostenPosition]
    hinweise: list[str]
    quellen: list[str] = []


# -------------------------
# Mietkonto
# -------------------------
class KontoZuordnung(BaseModel):
    id: int
    zahlung_id: int
    forderung_id: int
    betrag: float
    methode: str
    monat: date
    typ: str


class ForderungserlassIn(BaseModel):
    betrag: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    wirksam_am: Optional[date] = None
    grund: Optional[str] = Field(None, max_length=2000)


class ForderungserlassRead(BaseModel):
    id: int
    betrag: float
    wirksam_am: date
    grund: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class MahnvorgangVerweis(BaseModel):
    id: int
    bezeichnung: str


class KontoForderung(BaseModel):
    id: int
    monat: date
    typ: str
    bezeichnung: str
    betrag: float
    offen: float
    faellig_am: date
    tage: int
    tage_im_monat: int
    einheit_id: Optional[int] = None
    zuordnungen: list[KontoZuordnung]
    erlasse: list[ForderungserlassRead]
    abgeloest: float = 0
    # Abgleich mit den Konditionen: Betrag laut Kondition, wenn er abweicht;
    # passt_zur_kondition = False, wenn die Forderung zu keiner Kondition mehr gehört
    laut_kondition: Optional[float] = None
    passt_zur_kondition: bool = True
    mahnvorgaenge: list[MahnvorgangVerweis] = Field(default_factory=list)


class KontoZahlung(BaseModel):
    id: int
    mietvertrag_id: int
    datum: date
    betrag: float
    art: str
    kommentar: Optional[str] = None
    rest: float
    zuordnungen: list[KontoZuordnung]
    mahnvorgaenge: list[MahnvorgangVerweis] = Field(default_factory=list)
    verfuegbarer_rest: float


class KontoSummen(BaseModel):
    soll_faellig: float
    zugeordnet: float
    erlassen: float
    abgeloest: float = 0
    erstattung_offen: float = 0
    offen_faellig: float
    guthaben: float
    saldo: float  # > 0: Rückstand, < 0: Guthaben


class AbgeloesteNk(BaseModel):
    monat: date
    abrechnung_id: int
    jahr: int
    wirksam_am: date


class SaldoVeraltet(BaseModel):
    abrechnung_id: int
    jahr: int
    betrag: float


class KontoauszugZeile(BaseModel):
    datum: date
    art: str  # vortrag | anfang | forderung | abloesung | guthaben | erlass | zahlung | ausgleich
    # kondition = Forderung weicht von den Konditionen ab; abloesung = durch BK-Abrechnung abgelöst
    markierung: Optional[str] = None
    mahnvorgaenge: list[MahnvorgangVerweis] = Field(default_factory=list)
    text: str
    soll: float
    haben: float
    saldo: float
    details: list[str] = []


class KontoauszugSummen(BaseModel):
    vortrag: float = 0  # Saldo vor „von“; Endsaldo = vortrag + soll − haben
    soll: float
    haben: float
    saldo: float


class Kontoauszug(BaseModel):
    """Kontoauszug zum Mietkonto: chronologisch, Soll/Haben, laufender Saldo."""
    mietvertrag_id: int
    mieter: Optional[str] = None
    objekt: Optional[str] = None
    von: Optional[date] = None
    bis: date
    zeilen: list[KontoauszugZeile]
    summen: KontoauszugSummen
    hinweise: list[str] = []


class MietrueckzahlungIn(BaseModel):
    datum: date
    betrag: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    grund: str = Field(min_length=1, max_length=2000)
    mahnvorgang_id: int | None = None


class MietrueckzahlungRead(MietrueckzahlungIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    mietvertrag_id: int
    bank_zuordnung_id: int | None


class Mietkonto(BaseModel):
    mietvertrag_id: int
    stichtag: date
    konto_ab: Optional[date] = None
    anfangssaldo: Optional[float] = None
    forderungen: list[KontoForderung]
    zahlungen: list[KontoZahlung]
    rueckzahlungen: list[MietrueckzahlungRead] = Field(default_factory=list)
    rueckzahlbares_guthaben: float = 0.0
    summen: KontoSummen
    hinweise: list[str]
    abgeloeste_nk: list[AbgeloesteNk] = []
    saldo_veraltet: list[SaldoVeraltet] = []


class ZuordnungVorschlag(BaseModel):
    forderung_id: int
    mietvertrag_id: int
    monat: date
    typ: str
    bezeichnung: str
    offen: float
    betrag: float


# -------------------------
# Kautionskonto
# -------------------------
class KautionsRate(BaseModel):
    faellig_am: date
    betrag: float
    bezahlt: float
    status: str


class KautionsEinzahlung(BaseModel):
    id: int
    datum: date
    betrag: float
    kommentar: Optional[str] = None


class KautionsbewegungIn(BaseModel):
    datum: date
    typ: Literal["zinsen", "rueckzahlung", "einbehalt"]
    betrag: float = Field(..., gt=0)
    notiz: Optional[str] = None
    kautionsanteil_id: Optional[int] = None  # leer = nicht zugeordnet
    if V2:
        model_config = ConfigDict(extra="forbid")


class KautionsbewegungRead(BaseModel):
    id: int
    datum: date
    typ: str
    betrag: float
    notiz: Optional[str] = None
    kautionsanteil_id: Optional[int] = None
    if V2:
        model_config = ConfigDict(from_attributes=True)


class KautionsanteilIn(BaseModel):
    """Kautionsanteil anlegen; partei_id leer = „gemeinsam“."""
    partei_id: Optional[int] = None
    betrag: Optional[float] = Field(None, gt=0)  # vereinbarter Anteil
    raten: Optional[int] = Field(None, ge=1, le=3)
    zahler_art: Optional[Literal["mieter", "dritter"]] = None
    zahler_name: Optional[str] = None  # Freitext, z. B. Jobcenter
    rueckzahlung_an: Optional[Literal["mieter", "dritter"]] = None
    rueckzahlung_name: Optional[str] = None
    abtretung_angezeigt_am: Optional[date] = None
    abtretung_dokument_id: Optional[int] = None
    anlage: Optional[str] = None  # z. B. eigenes Kautionskonto
    notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class KautionsanteilUpdate(BaseModel):
    """Kautionsanteil ändern; partei_id-Wechsel = Übernahme durch eine andere Partei."""
    partei_id: Optional[int] = None
    betrag: Optional[float] = Field(None, gt=0)
    raten: Optional[int] = Field(None, ge=1, le=3)
    zahler_art: Optional[Literal["mieter", "dritter"]] = None
    zahler_name: Optional[str] = None
    rueckzahlung_an: Optional[Literal["mieter", "dritter"]] = None
    rueckzahlung_name: Optional[str] = None
    abtretung_angezeigt_am: Optional[date] = None
    abtretung_dokument_id: Optional[int] = None
    anlage: Optional[str] = None
    notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class RueckzahlungVorschlag(BaseModel):
    """Vorschlag des Rückzahlungsempfängers eines Anteils (keine Buchung)."""
    an: str  # mieter | dritter
    name: str


class KautionsanteilRead(BaseModel):
    id: int
    mietvertrag_id: int
    partei_id: Optional[int] = None  # leer = gemeinsam
    betrag: Optional[float] = None
    raten: Optional[int] = None
    zahler_art: Optional[str] = None
    zahler_name: Optional[str] = None
    rueckzahlung_an: Optional[str] = None
    rueckzahlung_name: Optional[str] = None
    abtretung_angezeigt_am: Optional[date] = None
    abtretung_dokument_id: Optional[int] = None
    anlage: Optional[str] = None
    notiz: Optional[str] = None
    eingezahlt: float = 0.0  # Kautionseingänge (Zahlungen) dieses Anteils
    bestand: float = 0.0
    rueckzahlung_vorschlag: RueckzahlungVorschlag


class KautionsanteileRead(BaseModel):
    anteile: list[KautionsanteilRead]
    hinweise: list[str] = []  # z. B. Höchstgrenze § 551 Abs. 1 über die Summe aller Anteile


class VerrechnungsVorschlag(BaseModel):
    """Verrechnung bei Vertragsende als Vorschlag (nie automatisch gebucht), anteilig nach Anteilshöhe."""
    betrag: float
    anteile: list[dict]  # [{"kautionsanteil_id": int, "betrag": float}]


class Kautionskonto(BaseModel):
    mietvertrag_id: int
    soll: float
    raten: int
    anlage: Optional[str] = None
    eingezahlt: float
    zinsen: float
    rueckzahlung: float
    einbehalt: float
    bestand: float
    offen: float
    status: Literal["keine", "offen", "vollstaendig", "abgerechnet"]
    ratenplan: list[KautionsRate]
    einzahlungen: list[KautionsEinzahlung]
    bewegungen: list[KautionsbewegungRead]
    hinweise: list[str]


# -------------------------
# Ausgaben und Buchungsjournal
# -------------------------
class KategorieRead(BaseModel):
    schluessel: str
    name: str
    umlagefaehig: bool
    steuergruppe: str
    werbungskosten: bool


class EigeneKategorieIn(BaseModel):
    grundkategorie: str
    name: str = Field(..., min_length=1, max_length=80)


class EigeneKategorieRead(EigeneKategorieIn):
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)


class KategorienRead(BaseModel):
    grund: list[KategorieRead]
    eigene: list[EigeneKategorieRead]


class AusgabePositionIn(BaseModel):
    kategorie: str
    eigene_kategorie_id: Optional[int] = None
    betrag: float
    umlagefaehig: Optional[bool] = None  # leer = Voreinstellung der Kategorie
    text: Optional[str] = None


class AusgabePositionRead(BaseModel):
    id: int
    kategorie: str
    eigene_kategorie_id: Optional[int] = None
    betrag: float
    rechnungsbetrag: Optional[float] = None  # Betrag laut Rechnung vor Skonto; nur gesetzt, wenn die Ausgabe Skonto hat
    umlagefaehig: bool
    text: Optional[str] = None
    if V2:
        model_config = ConfigDict(from_attributes=True)


class AusgabeBase(BaseModel):
    datum: date
    bezahlt_am: Optional[date] = None
    lieferant: Optional[str] = None
    rechnungsnummer: Optional[str] = None
    beschreibung: Optional[str] = None
    immobilie_id: int
    einheit_id: Optional[int] = None
    erwerb_id: Optional[int] = None
    leistung_von: Optional[date] = None
    leistung_bis: Optional[date] = None
    dokument_id: Optional[int] = None
    vorlage_id: Optional[int] = None
    vorlage_termin: Optional[date] = None
    massnahme_id: Optional[int] = None
    darlehen_id: Optional[int] = None  # Schuldzinsen aus dem Darlehensplan
    skonto: Optional[float] = Field(None, ge=0)  # Skontobetrag gesamt; > 0 = Positionsbeträge sind Rechnungsbeträge


class AusgabeCreate(AusgabeBase):
    positionen: list[AusgabePositionIn] = Field(..., min_length=1)
    bankumsatz_id: Optional[int] = None  # beim Speichern diesem Bankumsatz zuordnen (kein Modellfeld)
    if V2:
        model_config = ConfigDict(extra="forbid")


class AusgabeUpdate(BaseModel):
    datum: Optional[date] = None
    bezahlt_am: Optional[date] = None
    lieferant: Optional[str] = None
    rechnungsnummer: Optional[str] = None
    beschreibung: Optional[str] = None
    immobilie_id: Optional[int] = None
    einheit_id: Optional[int] = None
    erwerb_id: Optional[int] = None
    leistung_von: Optional[date] = None
    leistung_bis: Optional[date] = None
    dokument_id: Optional[int] = None
    vorlage_id: Optional[int] = None
    vorlage_termin: Optional[date] = None
    massnahme_id: Optional[int] = None
    darlehen_id: Optional[int] = None  # Schuldzinsen aus dem Darlehensplan
    skonto: Optional[float] = Field(None, ge=0)  # leer = bestehendes Skonto behalten; 0 = Skonto entfernen
    bankumsatz_id: Optional[int] = None  # beim Speichern diesem Bankumsatz zuordnen (kein Modellfeld)
    positionen: Optional[list[AusgabePositionIn]] = None  # ersetzt alle Positionen
    if V2:
        model_config = ConfigDict(extra="forbid")


class AusgabeRead(AusgabeBase):
    grundsteuerbescheid_id: int | None = None
    id: int
    gruppe_id: Optional[int] = None
    summe: float
    rechnungssumme: float  # Summe der Rechnungsbeträge bzw. Positionssumme ohne Skonto
    bankzugeordnet: bool  # mindestens eine bestätigte Bankzuordnung (z. B. für Skonto-Prüfung im Bankabgleich)
    positionen: list[AusgabePositionRead]


class AusgabeBankvorschlagIn(BaseModel):
    """Bankumsätze, die zu einer (gerade erfassten) Ausgabe passen könnten."""
    datum: date
    zahlbetrag: float = Field(..., gt=0)  # Summe nach Skonto
    lieferant: Optional[str] = None
    rechnungsnummer: Optional[str] = None
    ausgabe_id: Optional[int] = None  # beim Bearbeiten: schon zugeordnete Umsätze ausnehmen
    if V2:
        model_config = ConfigDict(extra="forbid")


class AusgabeBankvorschlagRead(BaseModel):
    umsatz_id: int
    buchungstag: date
    betrag: float  # Betrag des Umsatzes (positiv)
    rest: float  # nicht zugeordneter Rest
    gegenpartei: Optional[str] = None
    verwendungszweck: Optional[str] = None  # auf 120 Zeichen gekürzt
    kontoname: str
    gruende: list[str]
    skonto_differenz: Optional[float] = None  # zahlbetrag − rest, wenn ≤ 5 % und Lieferant/Rechnungsnummer passen


class Buchung(BaseModel):
    datum: date
    betrag: float  # + Einnahme, − Ausgabe
    art: str  # miete | kaution | sonstige_einnahme | kaution_rueckzahlung | ausgabe
    text: str
    kategorie: Optional[str] = None
    immobilie_id: Optional[int] = None
    einheit_id: Optional[int] = None
    quelle: str  # zahlung | kautionsbewegung | ausgabe
    quelle_id: int



# -------------------------
# Wiederkehrende Kosten und Maßnahmen
# -------------------------
Turnus = Literal["monatlich", "vierteljaehrlich", "halbjaehrlich", "jaehrlich"]


class VorlageIn(BaseModel):
    bezeichnung: str = Field(..., min_length=1)
    immobilie_id: int
    einheit_id: Optional[int] = None
    bankkonto_id: Optional[int] = None
    lieferant: Optional[str] = None
    turnus: Turnus
    erster_termin: date
    letzter_termin: Optional[date] = None
    positionen: list[AusgabePositionIn] = Field(..., min_length=1)
    if V2:
        model_config = ConfigDict(extra="forbid")


class VorlageRead(BaseModel):
    id: int
    bezeichnung: str
    immobilie_id: int
    einheit_id: Optional[int] = None
    bankkonto_id: Optional[int] = None
    lieferant: Optional[str] = None
    turnus: str
    erster_termin: date
    letzter_termin: Optional[date] = None
    summe: float
    positionen: list[AusgabePositionRead]


class VorlageTermin(BaseModel):
    offen: Decimal | None = None
    vorlage_id: int
    bezeichnung: str
    immobilie_id: int
    termin: date
    betrag: float
    ausgabe_id: Optional[int] = None  # gesetzt = erfasst
    gruppe_id: Optional[int] = None
    ausgabe_gruppe_id: Optional[int] = None
    faellig: bool
    status: Literal["geplant", "nicht_erfasst", "offen", "bezahlt", "pruefen"]


class SerienAltbestand(BaseModel):
    id: int
    art: Literal["ausgabe", "gruppe"]
    datum: date
    bezeichnung: str
    betrag: Decimal
    uebernehmbar: bool


class SerienZahlungsvorschlag(BaseModel):
    umsatz_id: int
    buchungstag: date
    betrag: Decimal
    rest: Decimal
    gegenpartei: str | None
    verwendungszweck: str | None
    gruende: list[str]
    eindeutig: bool
    vorschlag_hash: str


class SerienTermin(VorlageTermin):
    altbestand: list[SerienAltbestand]
    neu_erlaubt: bool
    bankvorschlaege: list[SerienZahlungsvorschlag]


class SerienPlan(BaseModel):
    bezeichnung: str
    bankkonto_id: int | None
    termine: list[SerienTermin]


class SerienBestandIn(BaseModel):
    termin: date
    id: int
    art: Literal["ausgabe", "gruppe"]


class SerienZahlungIn(BaseModel):
    termin: date
    umsatz_id: int
    vorschlag_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


class SerienErfassenIn(BaseModel):
    termine: list[date] = Field(default_factory=list)
    bestand: list[SerienBestandIn] = Field(default_factory=list)
    trotz_altbestand: list[date] = Field(default_factory=list)
    zahlungen: list[SerienZahlungIn] = Field(default_factory=list)


MassnahmeStatus = Literal["gemeldet", "beauftragt", "in_arbeit", "erledigt", "verworfen"]


class MassnahmeIn(BaseModel):
    titel: str = Field(..., min_length=1)
    immobilie_id: int
    einheit_id: Optional[int] = None
    status: MassnahmeStatus = "gemeldet"
    gemeldet_am: date
    beauftragt_am: Optional[date] = None
    erledigt_am: Optional[date] = None
    dienstleister: Optional[str] = None
    beschreibung: Optional[str] = None
    budget: Optional[float] = Field(None, ge=0)
    if V2:
        model_config = ConfigDict(extra="forbid")


class MassnahmeUpdate(BaseModel):
    titel: Optional[str] = None
    einheit_id: Optional[int] = None
    status: Optional[MassnahmeStatus] = None
    gemeldet_am: Optional[date] = None
    beauftragt_am: Optional[date] = None
    erledigt_am: Optional[date] = None
    dienstleister: Optional[str] = None
    beschreibung: Optional[str] = None
    budget: Optional[float] = Field(None, ge=0)
    if V2:
        model_config = ConfigDict(extra="forbid")


class AngebotIn(BaseModel):
    anbieter: str = Field(..., min_length=1)
    gewerk: Optional[str] = None
    betrag: float = Field(..., ge=0)
    datum: Optional[date] = None
    angenommen: bool = False
    dokument_id: Optional[int] = None


class AngebotRead(AngebotIn):
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)


class MassnahmeRaumRead(BaseModel):
    grundriss_id: int
    gueltig_ab: date = Field(description="Fassung des Grundrisses, aus der der Raum stammt")
    raum_id: str
    name: str = Field(description="Name des Raums; „(nicht mehr im Grundriss)“, falls die Fassung ihn nicht mehr enthält")


class MassnahmeRead(BaseModel):
    id: int
    titel: str
    immobilie_id: int
    einheit_id: Optional[int] = None
    status: str
    gemeldet_am: date
    beauftragt_am: Optional[date] = None
    erledigt_am: Optional[date] = None
    dienstleister: Optional[str] = None
    beschreibung: Optional[str] = None
    budget: Optional[float] = None
    angebote: list[AngebotRead]
    rechnungen_summe: float
    rechnungen_anzahl: int
    angenommen_summe: float
    hinweise: list[str]
    raeume: list[MassnahmeRaumRead] = Field(default_factory=list, description="Zugeordnete Räume aus dem Grundriss der Einheit")


# --- Rücklagen und Bewirtschaftungsübersicht ---
RuecklageZweck = Literal["instandhaltung", "mietausfall", "steuern", "grundsteuer", "sonstiges"]


class RuecklageIn(BaseModel):
    immobilie_id: int
    einheit_id: Optional[int] = None  # leer = objektweiter (gemeinsamer) Topf; sonst Einheit des Objekts
    name: str = Field(..., min_length=1)
    zweck: RuecklageZweck = "sonstiges"
    zufuehrung_art: Literal["betrag", "prozent", "flaeche"] = "betrag"
    zufuehrung_wert: float = Field(0, ge=0)  # € je Monat | % der Soll-Kaltmiete | € je m² und Jahr (dann ≤ 1000, siehe API-Prüfung)
    beginn: date
    ende: Optional[date] = None
    anfangsbestand: float = 0
    zielbestand: Optional[float] = Field(None, ge=0)
    zufuehrung_gebucht: bool = False  # True = nur gebuchte Einlagen erhöhen den Bestand, der Plan ist nur der Vergleich
    konto_bezeichnung: Optional[str] = None
    notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class RuecklageStufeIn(BaseModel):
    """Neue Zuführung ab einem Monat; die Monate davor bleiben unverändert."""
    gueltig_ab: date  # wird auf den Monatsersten gesetzt
    zufuehrung_art: Literal["betrag", "prozent", "flaeche"]
    zufuehrung_wert: float = Field(..., ge=0)
    if V2:
        model_config = ConfigDict(extra="forbid")


class RuecklageStufeRead(RuecklageStufeIn):
    id: int
    if V2:
        model_config = ConfigDict(from_attributes=True)


class RuecklageBewegungIn(BaseModel):
    datum: date
    typ: Literal["entnahme", "einlage", "korrektur"]
    betrag: float
    ausgabe_id: Optional[int] = None
    notiz: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class RuecklageBewegungRead(RuecklageBewegungIn):
    id: int
    ruecklage_id: int
    bankumsatz_id: Optional[int] = None  # aus einem Bankumsatz gebucht: nur über das Storno der Zuordnung entfernbar
    if V2:
        model_config = ConfigDict(from_attributes=True)


class RuecklageRead(BaseModel):
    id: int
    immobilie_id: int
    einheit_id: Optional[int] = None
    name: str
    zweck: str
    zufuehrung_art: str
    zufuehrung_wert: float
    beginn: date
    ende: Optional[date] = None
    anfangsbestand: float
    zielbestand: Optional[float] = None
    zufuehrung_gebucht: bool
    konto_bezeichnung: Optional[str] = None
    notiz: Optional[str] = None
    bewegungen: list[RuecklageBewegungRead]
    stufen: list[RuecklageStufeRead]  # spätere Änderungen der Zuführung
    aktuell_art: str  # Zuführung, die im Stichtagsmonat gilt
    aktuell_wert: float
    bestand: float  # rechnerisch zum Stichtag
    zufuehrung_aktuell: float  # geplante Zuführung im Stichtagsmonat
    zufuehrung_gesamt: float  # geplant seit Beginn; zählt nur ohne zufuehrung_gebucht zum Bestand
    einlagen_gesamt: float
    entnahmen_gesamt: float
    flaeche_aktuell: Optional[float] = None  # Wohnfläche (m²) im Stichtagsmonat, nur bei Art „flaeche“
    stichtag: date
    hinweise: list[str]


class UeEinnahmen(BaseModel):
    miete: float
    umlagen: float
    nicht_zugeordnet: float
    titel: float = 0.0
    summe: float
    soll_miete: float
    soll_umlagen: float


class UeGruppe(BaseModel):
    gruppe: str
    betrag: float


class UeAusgaben(BaseModel):
    gruppen: list[UeGruppe]
    summe: float
    umlagefaehig: float
    offen: float
    offen_anzahl: int


class UeKapitaldienst(BaseModel):
    zinsen: float
    tilgung: float
    summe: float


class UeTilgungsersatz(BaseModel):
    beitraege: float  # gezahlte Beiträge abzüglich Erstattungen
    auszahlungen: float


class UeTopf(BaseModel):
    id: int
    name: str
    zufuehrung: float
    bestand: float
    hinweise: list[str]


class UeRuecklagen(BaseModel):
    toepfe: list[UeTopf]
    zufuehrung: float
    entnahmen: float
    einlagen: float
    bestand: float


class UeMassnahmen(BaseModel):
    offen: int
    volumen: float


class UeCashflow(BaseModel):
    vor_kapitaldienst: float
    nach_kapitaldienst: float
    nach_ruecklagen: float


class UeSumme(BaseModel):
    einnahmen: UeEinnahmen
    ausgaben: UeAusgaben
    kapitaldienst: UeKapitaldienst
    tilgungsersatz: UeTilgungsersatz
    ruecklagen: UeRuecklagen
    massnahmen: UeMassnahmen
    cashflow: UeCashflow


class UeEinheit(UeSumme):
    """Bewirtschaftungswerte einer Einheit; gemeinsame Beträge stehen einmal beim Objekt (»gemeinsam«)."""
    einheit_id: int
    bezeichnung: Optional[str] = None


class UeObjekt(UeSumme):
    immobilie_id: int
    name: str
    hinweise: list[str]
    einheiten: list[UeEinheit] = []  # auch Einheiten ohne Buchungen
    gemeinsam: Optional[UeSumme] = None  # gemeinsame Beträge einmal je Objekt


class Bewirtschaftung(BaseModel):
    jahr: int
    stichtag: date
    objekte: list[UeObjekt]
    summe: UeSumme


# --- Steuerliche Aufstellung ---
class StZeile(BaseModel):
    zeile: str
    betrag: float


class StVordruck(BaseModel):
    """Zeile und Kennzahl im amtlichen Vordruck der Anlage V."""
    zeile: str
    kz: Optional[str] = None
    kz_zeile: Optional[str] = None  # Zeile der Kennzahl, wenn es eine Summenzeile ist
    text: str
    pruefen: bool = False  # Zuordnung besonders mit der Steuerberatung prüfen


class StZeileVordruck(StZeile):
    vordruck: Optional[StVordruck] = None


class StGruppe(BaseModel):
    gruppe: str
    posten: list[StZeileVordruck]
    summe: float


class StAfa(BaseModel):
    erwerb_id: int
    bezeichnung: str
    methode: Optional[str] = None
    gebaeudeanteil: Optional[float] = None
    bemessungsgrundlage: Optional[float] = None
    afa_satz: Optional[float] = None
    afa_beginn: date
    anteil_objekt: Optional[float] = None
    betrag: float
    restwert: Optional[float] = None
    hinweise: list[str]
    vordruck: Optional[StVordruck] = None


class StAktenzeichen(BaseModel):
    aktenzeichen: str
    einheiten: list[str]


class Steueraufstellung(BaseModel):
    immobilie_id: int
    name: str
    adresse: str
    jahr: int
    aktenzeichen: list[StAktenzeichen] = []
    auswahl_aktenzeichen: Optional[str] = None  # gewähltes Aktenzeichen ("" = Einheiten ohne Aktenzeichen)
    auswahl_einheiten: list[str] = []
    schluessel: Optional[str] = None  # flaeche | kaufpreis, wenn gemeinsame Kosten aufgeteilt wurden
    anteil_gemeinsame_kosten: Optional[float] = None
    einnahmen: list[StZeileVordruck]
    einnahmen_summe: float
    werbungskosten: list[StGruppe]
    werbungskosten_summe: float
    afa: list[StAfa]
    afa_summe: float
    werbungskosten_gesamt: float
    ergebnis: float
    nicht_abziehbar: list[StZeile]
    hinweise: list[str]
    eigentuemer_ids: list[int] = []  # im Jahr an der ganzen Auswahl beteiligt
    formularjahr: Optional[int] = None  # Jahr, für das eine Zuordnung zum Vordruck der Anlage V hinterlegt ist


class StObjekt(BaseModel):
    immobilie_id: int
    name: str


class SteueraufstellungAktenzeichen(Steueraufstellung):
    """Aufstellung für eine Einheit, einen Erwerb oder ein Aktenzeichen, auch über mehrere Objekte."""
    immobilie_id: None
    objekte: list[StObjekt]


# --- Bewertungen ---
BewertungMethode = Literal["kaufpreis", "gutachten", "bank", "portal", "schaetzung"]


class BewertungIn(BaseModel):
    immobilie_id: int
    einheit_id: Optional[int] = None  # Bewertung einer einzelnen Einheit (z. B. ETW)
    datum: date
    methode: BewertungMethode
    betrag: float = Field(..., gt=0)
    quelle: Optional[str] = None
    notizen: Optional[str] = None
    if V2:
        model_config = ConfigDict(extra="forbid")


class BewertungRead(BaseModel):
    id: int
    immobilie_id: int
    einheit_id: Optional[int] = None
    datum: date
    methode: str  # ältere Einträge können andere Werte haben
    betrag: float
    quelle: Optional[str] = None
    notizen: Optional[str] = None
    if V2:
        model_config = ConfigDict(from_attributes=True)


# --- Darlehensplan ---
class PlanZeileRead(BaseModel):
    datum: date
    art: str  # rate | sondertilgung | auszahlung | belastung | bank | aussetzung (Ratenaussetzung)
    zinssatz: Optional[float] = None
    zinsen: float
    tilgung: float
    zahlung: float
    restschuld: Optional[float] = None  # None = unbekannt (Bankzeile ohne Restschuldwert)
    aussetzung: Optional[str] = None  # tilgungsaussetzung | ratenaussetzung an diesem Termin


class AbweichungRead(BaseModel):
    datum: date
    bank: float
    plan: float
    differenz: float


class DarlehensplanRead(BaseModel):
    darlehen_id: int
    berechnet: bool
    quelle: str
    rate: Optional[float] = None
    restschuld_heute: Optional[float] = None
    restschuld_zinsbindungsende: Optional[float] = None
    getilgt_am: Optional[date] = None
    ausgezahlt_bis_heute: Optional[float] = None  # Summe der Tranchen bis heute; nie als Restschuld ausweisen
    zinsen_summe: float
    hinweise: list[str]
    zeilen: list[PlanZeileRead]
    bank_verglichen: int
    abweichungen: list[AbweichungRead]


class BankplanZeile(BaseModel):
    datum: date
    rate: float
    zinsanteil: Optional[float] = None
    tilgungsanteil: Optional[float] = None
    restschuld: Optional[float] = None


class BankplanErgebnis(BaseModel):
    zeilen: int
    verglichen: int
    abweichungen: list[AbweichungRead]
    unklar: list[date] = []  # Termine mit mehreren Bankständen (Tagesendstand nicht eindeutig)


class ZinsVorschlag(BaseModel):
    datum: date
    von: date
    zinsen: float
    uebernommen: bool
    ausgabe_id: Optional[int] = None


class ZinsenUebernehmen(BaseModel):
    von: date
    bis: date
    zusammenfassen: bool = False  # eine Ausgabe für den Zeitraum statt je Monat
    if V2:
        model_config = ConfigDict(extra="forbid")


class AusgabenEinheitZuordnen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ausgabe_ids: list[int] = Field(min_length=1, max_length=2000)
    einheit_id: int


class AusgabenEinheitErgebnis(BaseModel):
    geaendert: int
    uebersprungen: int  # gehören zu einem Beleg für mehrere Einheiten, einem Grundsteuerbescheid oder einer Darlehensbelastung


class ZinsenAufteilen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ab_jahr: int = Field(ge=1900, le=2200)  # frühere, etwa schon erklärte Jahre bleiben unverändert


class ZinsenErgebnis(BaseModel):
    angelegt: int
    summe: float
    ausgabe_ids: list[int]


# --- Auswertung je Eigentümer ---
class EigentuemerObjekt(BaseModel):
    immobilie_id: int
    name: str
    anteil: Optional[float]  # am Objekt, zeitanteilig im Jahr, 0 bis 1; None, wenn er nur je Einheit feststeht
    einnahmen: float
    ausgaben: float
    kapitaldienst: float
    cashflow: float
    steuer_ergebnis: Optional[float]


class EigentuemerErgebnis(BaseModel):
    eigentuemer_id: int
    name: str
    objekte: list[EigentuemerObjekt]
    einnahmen: float
    ausgaben: float
    kapitaldienst: float
    cashflow: float
    steuer_ergebnis: Optional[float]


class AbrechnungObjekt(BaseModel):
    immobilie_id: int
    name: str
    miete: float
    umlagen: float
    ausgaben: float
    ergebnis: float


class AbrechnungEigentuemer(BaseModel):
    eigentuemer_id: int
    name: str
    objekte: list[AbrechnungObjekt]
    miete: float
    umlagen: float
    ausgaben: float
    ergebnis: float


class EigentuemerAbrechnung(BaseModel):
    """Wirtschaftliche Abrechnung je Eigentümer nach Leistungszeitraum."""
    jahr: int
    eigentuemer: list[AbrechnungEigentuemer]
    nicht_verteilt: dict[str, float]
    hinweise: list[str]


class EigentuemerAuswertung(BaseModel):
    jahr: int
    eigentuemer: list[EigentuemerErgebnis]
    hinweise: list[str]


# --- Rendite-Kennzahlen ---
class KennzahlWerte(BaseModel):
    grundlage: Optional[float] = None  # Anschaffungskosten oder Wert, je nach Basis
    anschaffungskosten: Optional[float] = None
    eigenkapital: Optional[float] = None
    soll_kaltmiete: float
    einnahmen: float
    bewirtschaftungskosten: Optional[float] = None  # leer, wenn sich gemeinsame Kosten nicht aufteilen lassen
    kapitaldienst: float
    tilgung: float
    tilgungsersatz: Optional[float] = None  # gezahlte Beiträge abzüglich Erstattungen
    cashflow: Optional[float] = None
    bruttorendite: Optional[float] = None
    nettorendite: Optional[float] = None
    kaufpreisfaktor: Optional[float] = None
    dscr: Optional[float] = None
    ek_rendite: Optional[float] = None
    ek_rendite_mit_tilgung: Optional[float] = None


class KennzahlObjekt(KennzahlWerte):
    immobilie_id: int
    name: str
    basis: str
    vollstaendiges_jahr: bool
    nur_angemietet: bool = False  # nur angemietet zur Untervermietung: nicht in den Portfolio-Renditen
    hinweise: list[str]


class KennzahlEinheit(KennzahlWerte):
    einheit_id: int
    immobilie_id: int
    erwerb_id: Optional[int] = None
    vollstaendiges_jahr: bool
    nur_angemietet: bool = False
    hinweise: list[str]


class KennzahlErwerb(KennzahlWerte):
    erwerb_id: int
    name: str
    datum: date
    einheit_ids: list[int]
    vollstaendiges_jahr: bool
    hinweise: list[str]


class Kennzahlen(BaseModel):
    jahr: int
    basis: str
    stichtag: date
    objekte: list[KennzahlObjekt]
    einheiten: list[KennzahlEinheit] = []
    erwerbe: list[KennzahlErwerb] = []  # bis zum Stichtag, nach Datum
    summe: KennzahlWerte
    hinweise: list[str]


# --- Bankumsatzimport ---
BankkontoArt = Literal["objekt", "gemischt"]
EntgeltGrundlage = Literal["gleich", "flaeche", "mea"]


class BankkontoIn(BaseModel):
    name: str = Field(..., min_length=1)
    iban: Optional[str] = None
    bank: Optional[str] = None
    art: Optional[BankkontoArt] = None  # objekt (Standard) | gemischt: auch private Umsätze
    aktiv: Optional[bool] = None
    notiz: Optional[str] = None
    inhaber_ids: Optional[list[int]] = None  # Eigentümer als Kontoinhaber (auch mehrere)
    einheit_ids: Optional[list[int]] = None
    entgelt_grundlage: Optional[EntgeltGrundlage] = None
    model_config = ConfigDict(extra="forbid")


class BankkontoUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1)
    iban: Optional[str] = None
    bank: Optional[str] = None
    art: Optional[BankkontoArt] = None
    aktiv: Optional[bool] = None
    notiz: Optional[str] = None
    inhaber_ids: Optional[list[int]] = None  # Eigentümer als Kontoinhaber (auch mehrere)
    einheit_ids: Optional[list[int]] = None
    entgelt_grundlage: Optional[EntgeltGrundlage] = None
    model_config = ConfigDict(extra="forbid")


class BankkontoEinheitRead(BaseModel):
    id: int
    name: str
    objektname: str


class BankkontoRead(BaseModel):
    id: int
    name: str
    iban_maskiert: Optional[str] = None
    bank: Optional[str] = None
    art: str
    aktiv: bool
    notiz: Optional[str] = None
    umsaetze: int = 0
    offen: int = 0
    letzter_buchungstag: Optional[date] = None
    inhaber_ids: list[int] = []
    inhaber: list[str] = []
    einheit_ids: list[int]
    einheiten: list[BankkontoEinheitRead]
    entgelt_grundlage: EntgeltGrundlage
    entgelt_hinweise: list[str]
    abgeglichen_bis: Optional[date] = None


class BankProfil(BaseModel):
    """Format und Spaltenzuordnung (siehe app/services/bankimport.Profil)."""
    format: Literal["csv", "camt", "mt940"] = "csv"
    zeichensatz: Literal["utf-8", "cp1252", "iso-8859-1"]
    trennzeichen: Literal[";", ",", "\t"]
    kopfzeile: int
    datumsformat: Literal["TT.MM.JJJJ", "JJJJ-MM-TT", "TT.MM.JJ"]
    dezimal: Literal["komma", "punkt"]
    spalten: dict[str, str]


class BankVorschauZeile(BaseModel):
    quellzeile: int
    buchungstag: Optional[date] = None
    valuta: Optional[date] = None
    betrag: Optional[float] = None
    gegenpartei: Optional[str] = None
    gegen_iban: Optional[str] = None
    verwendungszweck: Optional[str] = None
    bank_id: Optional[str] = None
    saldo: Optional[float] = None
    status: str  # neu | dublette | fehler
    hinweis: Optional[str] = None
    fehler: list[str] = []


class BankVorschau(BaseModel):
    profil: BankProfil
    spalten: list[str]
    zeilen_gesamt: int
    neu: int
    dubletten: int
    fehler: int
    eingang: float
    ausgang: float
    von: Optional[date] = None
    bis: Optional[date] = None
    datei_bereits_importiert: bool
    hinweise: list[str] = []
    zeilen: list[BankVorschauZeile]  # höchstens 200; Fehler und Dubletten immer enthalten


class BankImportLaufRead(BaseModel):
    id: int
    bankkonto_id: int
    zeitpunkt: datetime
    dateiname: Optional[str] = None
    sha256: str
    zeilen: int
    importiert: int
    dubletten: int
    fehler: int
    status: str
    model_config = ConfigDict(from_attributes=True)


class BankUmsatzRead(BaseModel):
    id: int
    bankkonto_id: int
    importlauf_id: int
    quellzeile: int
    buchungstag: date
    valuta: Optional[date] = None
    betrag: float
    waehrung: str
    gegenpartei: Optional[str] = None
    gegen_iban: Optional[str] = None
    verwendungszweck: Optional[str] = None
    bank_id: Optional[str] = None
    saldo: Optional[float] = None
    status: str
    hinweis: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


# --- Bankumsatzimport: Zuordnung ---
BankZiel = Literal["mietzahlung", "kaution", "mieter_sonstiges", "kaution_rueckzahlung", "ausgabe", "darlehensrate",
                   "umbuchung", "privat", "sonstiges", "ruecklastschrift", "nk_nachzahlung", "nk_erstattung", "nk_ruecklastschrift",
                   "erwerb", "darlehen_auszahlung", "bankentgelt", "kapitalertrag", "mietrueckzahlung", "ruecklage", "tilgungsersatz"]


class BankAusgabeNeu(BaseModel):
    """Neue Ausgabe aus einem Bankumsatz (eine Position über den Anteil)."""
    immobilie_id: int
    einheit_id: Optional[int] = None
    kategorie: str
    beschreibung: Optional[str] = None
    rechnungsnummer: Optional[str] = None
    dokument_id: Optional[int] = None  # vorhandener Beleg des Objekts
    model_config = ConfigDict(extra="forbid")


class VerrechnungIn(BaseModel):
    """Explizite Verrechnung des Überschusses auf eine offene Forderung (nur Ziel "mietzahlung")."""
    forderung_id: int
    betrag: float = Field(gt=0)


class BankAnteilIn(BaseModel):
    ziel: BankZiel
    abrechnung_id: Optional[int] = None
    vorhandene_zahlung_id: Optional[int] = None
    zahlungsdatum: Optional[date] = None
    betrag: Optional[float] = Field(None, gt=0)  # leer = verbleibender Rest
    mietvertrag_id: Optional[int] = None
    mietmonat: Optional[date] = Field(None, description="Zielmonat als Monatserster für eine Mietzahlung.")
    ratenmonat: Optional[date] = Field(None, description="Ratenmonat als Monatserster für eine Darlehensrate.")
    verrechnung: Optional[list[VerrechnungIn]] = None  # Ziel "mietzahlung": Überschuss auf diese Forderungen verrechnen
    ausgabe_id: Optional[int] = None
    ausgabe_neu: Optional[BankAusgabeNeu] = None
    ausgabe_gruppe_id: Optional[int] = None
    darlehen_id: Optional[int] = None
    darlehensgruppe_id: Optional[int] = None  # Darlehensrate eines Gruppendarlehens: Aufteilung auf die Teildarlehen
    bezug_umsatz_id: Optional[int] = None  # Rücklastschrift: zurückgebuchte Gutschrift
    kautionsanteil_id: Optional[int] = None  # Ziel „kaution“/„kaution_rueckzahlung“
    skonto_uebernehmen: bool = False  # Ziel „ausgabe“ mit ausgabe_id: Differenz zur Positionssumme als Skonto buchen
    # Ziel "erwerb": Pflicht erwerb_id und genau eines von erwerb_kaufpreis / erwerb_nebenkosten_id
    erwerb_id: Optional[int] = None
    erwerb_kaufpreis: bool = False  # True = Kaufpreis des Erwerbs (statt einer Nebenkostenposition)
    erwerb_nebenkosten_id: Optional[int] = None
    erwerb_betrag_uebernehmen: bool = False  # Schätzung/abweichenden Betrag: Betrag laut Bank als Rechnungsbetrag übernehmen
    # Ziel "bankentgelt"
    bankentgelt_art: Optional[Literal["kontofuehrung", "sollzinsen", "sonstiges_entgelt"]] = None
    einheit_ids: Optional[list[int]] = None
    bankentgelt_einheiten_merken: bool = False
    # Ziel "ruecklage": ohne Typ gilt ein Ausgang als Zuführung (Einlage) und ein Eingang als Entnahme
    ruecklage_id: Optional[int] = None
    ruecklage_typ: Optional[Literal["einlage", "entnahme"]] = None
    # Ziel "tilgungsersatz": ohne Art gilt ein Ausgang als Beitrag und ein Eingang als Auszahlung
    tilgungsersatz_id: Optional[int] = None
    tilgungsersatz_art: Optional[Literal["beitrag", "erstattung", "auszahlung"]] = None
    notiz: Optional[str] = None
    model_config = ConfigDict(extra="forbid")


class BankZuordnungIn(BaseModel):
    anteile: list[BankAnteilIn] = Field(..., min_length=1)
    model_config = ConfigDict(extra="forbid")


class BankStornoIn(BaseModel):
    grund: str = Field(..., min_length=1)
    model_config = ConfigDict(extra="forbid")


class BankMietmonatIn(BaseModel):
    mietmonat: date
    model_config = ConfigDict(extra="forbid")


class BankZuordnungRead(BaseModel):
    id: int
    abrechnung_id: Optional[int] = None
    ziel: str
    betrag: float
    mietvertrag_id: Optional[int] = None
    zahlung_id: Optional[int] = None
    kautionsbewegung_id: Optional[int] = None
    ausgabe_id: Optional[int] = None
    ausgabe_erstellt: bool
    gruppenbuchung: Optional[str] = None
    darlehen_id: Optional[int] = None
    darlehensgruppe_id: Optional[int] = None
    bezug_umsatz_id: Optional[int] = None
    erwerb_id: Optional[int] = None
    erwerb_nebenkosten_id: Optional[int] = None
    bankentgelt_art: Optional[str] = None
    ruecklage_id: Optional[int] = None  # nur solange die Zuordnung bestätigt ist
    ruecklage_typ: Optional[str] = None
    tilgungsersatz_id: Optional[int] = None  # nur solange die Zuordnung bestätigt ist
    tilgungsersatz_art: Optional[str] = None
    notiz: Optional[str] = None
    status: str
    erstellt_am: datetime
    storniert_am: Optional[datetime] = None
    storno_grund: Optional[str] = None
    mietmonate: list[date] = []
    mietguthaben: Optional[float] = None
    model_config = ConfigDict(from_attributes=True)


class BankUmsatzDetail(BankUmsatzRead):
    zugeordnet: float
    rest: float
    zuordnungen: list[BankZuordnungRead] = []


# --- Bankumsatzimport: Vorschläge und Abgleich ---
class BankAusgabeVorlage(BaseModel):
    immobilie_id: int
    einheit_id: Optional[int] = None
    kategorie: str


class BankVorschlag(BaseModel):
    ziel: str
    betrag: float
    gruende: list[str]
    staerke: Literal["hoch", "mittel"]
    anteile: list[BankAnteilIn] = []  # vollständiger Buchungsvorschlag; bei Einzelziel genau ein Anteil
    sicher: bool = False  # deckt den ganzen Rest ab und ist Gesamtmuster oder hoch mit mindestens zwei Gründen
    mietmonat: Optional[date] = None  # Mietmonat bei Ziel „mietzahlung“: genannter Monat, sonst laufender Monat
    mietvertrag_id: Optional[int] = None
    ausgabe_id: Optional[int] = None
    ausgabe_neu: Optional[BankAusgabeVorlage] = None
    darlehen_id: Optional[int] = None
    darlehensgruppe_id: Optional[int] = None
    bezug_umsatz_id: Optional[int] = None
    bezug_text: Optional[str] = None
    erwerb_id: Optional[int] = None
    erwerb_nebenkosten_id: Optional[int] = None
    erwerb_kaufpreis: bool = False
    bankentgelt_art: Optional[str] = None
    einheit_ids: Optional[list[int]] = None
    ruecklage_id: Optional[int] = None
    ruecklage_typ: Optional[Literal["einlage", "entnahme"]] = None
    tilgungsersatz_id: Optional[int] = None
    tilgungsersatz_art: Optional[Literal["beitrag", "erstattung", "auszahlung"]] = None
    doppelt_moeglich: bool = False  # vorhandene Ausgabe, neben der eine neue wohl doppelt zählt
    hinweis: Optional[str] = None  # z. B. mögliche Doppelerfassung; ein solcher Vorschlag ist nie sicher


class BankBelegvorschlag(BaseModel):
    """Abgelegter Beleg ohne Ausgabe, der zum Umsatz passt."""
    dokument_id: int
    dateiname: str
    beschreibung: Optional[str] = None
    dokument_datum: Optional[date] = None
    immobilie_id: int
    einheit_id: Optional[int] = None
    gruende: list[str]


class BankSammelEintrag(BaseModel):
    """Ein offener Umsatz mit seinem besten Vorschlag und stabilem Hash (Sammelprüfung)."""
    umsatz: BankUmsatzRead
    rest: float
    vorschlag: Optional[BankVorschlag] = None
    vorschlag_hash: Optional[str] = None


# --- Mietzahlung-Vorschau: rein lesend, Verrechnung nur auf ausdrückliche Wahl ---
class MietzahlungVorschauIn(BaseModel):
    mietvertrag_id: int
    betrag: float = Field(gt=0)
    buchungstag: date
    mietmonat: Optional[date] = None
    verwendungszweck: Optional[str] = None
    model_config = ConfigDict(extra="forbid")


class MietzahlungVorschauDeckung(BaseModel):
    forderung_id: Optional[int] = None  # None, wenn die Forderung des Monats noch nicht synchronisiert ist
    monat: date
    typ: str
    soll: float
    offen: float
    vorgesehen: float


class MietzahlungVorschauVerrechnung(BaseModel):
    forderung_id: int
    monat: date
    typ: str
    betrag: float


class MietzahlungVorschau(BaseModel):
    zielmonat: Optional[date] = None
    deckung: list[MietzahlungVorschauDeckung] = []
    ueberschuss: float = 0.0
    verrechnung: list[MietzahlungVorschauVerrechnung] = []
    guthaben_nach_verrechnung: float = 0.0


class BankSammelUebernehmenIn(BaseModel):
    umsatz_id: int
    vorschlag_hash: str
    model_config = ConfigDict(extra="forbid")


class BankSammelErgebnis(BaseModel):
    umsatz_id: int
    ergebnis: Literal["gebucht", "veraltet", "fehler"]
    text: Optional[str] = None


class BankSammelUebernehmenErgebnis(BaseModel):
    ergebnisse: list[BankSammelErgebnis]


class BankAbgleichZiel(BaseModel):
    ziel: str
    text: str
    anzahl: int
    betrag: float


class BankSaldoLuecke(BaseModel):
    umsatz_id: int
    buchungstag: date
    saldo_vorher_erwartet: float


class BankAbgleich(BaseModel):
    anzahl: int
    eingang: float
    ausgang: float
    netto: float
    je_ziel: list[BankAbgleichZiel]
    offen_anzahl: int
    teilweise_anzahl: int
    offen_betrag: float
    saldo_luecken: list[BankSaldoLuecke]
    erster_saldo: Optional[float] = None
    letzter_saldo: Optional[float] = None
    kann_abschliessen: bool
    gruende: list[str]
    abgeglichen_bis: Optional[date] = None


class BankAbgleichIn(BaseModel):
    bis: Optional[date] = None  # leer = Abgleich zurücknehmen
    model_config = ConfigDict(extra="forbid")


# --- Tatsächlich gezahlte Darlehensraten ---
class DarlehensZahlungIn(BaseModel):
    datum: date
    ratenmonat: Optional[date] = None  # Monatserster; leer = Monat von datum
    betrag: float = Field(..., gt=0)
    zinsen: Optional[float] = None
    tilgung: Optional[float] = None
    notiz: Optional[str] = None
    model_config = ConfigDict(extra="forbid")


class DarlehensZahlungAufteilung(BaseModel):
    zinsen: Optional[float] = None
    tilgung: Optional[float] = None
    aus_plan: Optional[bool] = None  # Aufteilung des Plans für diesen Monat übernehmen
    ratenmonat: Optional[date] = None  # Ratenmonat nachträglich ändern (Monatserster)
    notiz: Optional[str] = None
    model_config = ConfigDict(extra="forbid")


class DarlehensZahlungRead(BaseModel):
    id: int
    darlehen_id: int
    datum: date
    ratenmonat: Optional[date] = None  # leer = Monat von datum
    betrag: float
    zinsen: Optional[float] = None
    tilgung: Optional[float] = None
    aufteilung: Optional[str] = None  # manuell | plan
    quelle: str  # bank | manuell
    bank_zuordnung_id: Optional[int] = None
    gruppenbuchung: Optional[str] = None  # Teil einer von Hand erfassten Gruppenrate (Darlehensgruppe)
    notiz: Optional[str] = None
    plan_rate: Optional[float] = None
    plan_zinsen: Optional[float] = None
    plan_tilgung: Optional[float] = None
    hinweis: Optional[str] = None  # z. B. bei Ratenmonat-Änderung mit manueller Aufteilung


class DarlehensIstMonat(BaseModel):
    monat: date
    plan_rate: Optional[float] = None
    ist: float
    anzahl: int
    differenz: Optional[float] = None
    ist_zinsen: Optional[float] = None


class DarlehensIstPlan(BaseModel):
    darlehen_id: int
    jahr: int
    plan_quelle: str
    monate: list[DarlehensIstMonat]
    summe_plan: float
    summe_ist: float
    ist_zinsen: float
    uebernommene_zinsen: float
    hinweise: list[str]


# Zinsbescheinigung für private Darlehen
class ZinsbescheinigungPartei(BaseModel):
    name: str
    anschrift: Optional[str] = None


class ZinsbescheinigungNnehmer(BaseModel):
    name: Optional[str] = None  # leer, wenn zum Stichtag kein Eigentümer erfasst ist
    anschrift: Optional[str] = None
    stichtag: date  # 31.12. des Jahres bzw. letzter Tag des Darlehens
    ueberschrieben: bool = False  # im Dialog abweichender Name


class ZinsbescheinigungObjekt(BaseModel):
    id: int
    name: str
    adresse: str


class ZinsbescheinigungZahlung(BaseModel):
    datum: date
    betrag: float
    zinsen: Optional[float] = None
    tilgung: Optional[float] = None


class ZinsbescheinigungRestschuld(BaseModel):
    wert: Optional[float] = None
    quelle: str  # laut Plan | laut Bankplan | gepflegt


class ZinsbescheinigungRead(BaseModel):
    darlehen_id: int
    jahr: int
    darlehensgeber: ZinsbescheinigungPartei
    darlehensnehmer: ZinsbescheinigungNnehmer
    objekt: ZinsbescheinigungObjekt
    vertragsdatum: Optional[date] = None
    darlehensbetrag: float
    zinssatz: Optional[float] = None
    zahlungen: list[ZinsbescheinigungZahlung]
    summe_zinsen: float
    summe_tilgung: float
    summe_zahlungen: float
    restschuld_01_01: ZinsbescheinigungRestschuld
    restschuld_31_12: ZinsbescheinigungRestschuld
    plan_zinsen: Optional[float] = None
    hinweise: list[str]



# --- Mietarten: Index- und Staffelmiete, Verbraucherpreisindex ---
class VpiIn(BaseModel):
    wert: float = Field(..., gt=0, lt=10000)
    basisjahr: int = Field(2020, ge=1990, le=2100)
    model_config = ConfigDict(extra="forbid")


class VpiMonatIn(VpiIn):
    monat: date


class VpiRead(BaseModel):
    id: int
    monat: date
    basisjahr: int
    wert: float
    quelle: str
    erfasst_am: datetime
    model_config = ConfigDict(from_attributes=True)


class IndexVorschlag(BaseModel):
    mietvertrag_id: int
    moeglich: bool
    wohnraum: bool
    vertrag_basisjahr: Optional[int] = None  # Basis des Bezugswerts laut Vertrag/letzter Anpassung
    vertrag_basiswert: Optional[float] = None
    zugang_am: date
    wirksam_ab: date
    basisjahr: Optional[int] = None
    index_alt_monat: Optional[date] = None
    index_alt_wert: Optional[float] = None
    index_neu_monat: Optional[date] = None
    index_neu_wert: Optional[float] = None
    miete_alt: Optional[float] = None
    miete_berechnet: Optional[float] = None
    miete_neu: Optional[float] = None
    differenz: Optional[float] = None
    prozent: Optional[float] = None
    letzte_aenderung: Optional[date] = None
    fruehestens_wirksam: Optional[date] = None
    fruehester_zugang: Optional[date] = None
    erklaerung_text: Optional[str] = None
    hinweise: list[str] = []


class IndexRechenwerte(BaseModel):
    basisjahr: Optional[int] = Field(None, ge=1990, le=2100)
    index_alt_wert: Optional[Decimal] = Field(None, gt=0, lt=10000, decimal_places=2)
    index_neu_wert: Optional[Decimal] = Field(None, gt=0, lt=10000, decimal_places=2)
    abrunden: bool = False
    miete_neu: Optional[Decimal] = Field(None, ge=0, max_digits=12, decimal_places=2)


class IndexVorschlagQuery(IndexRechenwerte):
    zugang: Optional[date] = None
    index_monat: Optional[date] = None


class IndexanpassungIn(IndexRechenwerte):
    zugang_am: date
    index_monat: Optional[date] = None  # leer = neuester erfasster Indexwert
    notiz: Optional[str] = None
    erwartet_miete_alt: Optional[Decimal] = Field(None, ge=0, max_digits=12, decimal_places=2)
    erwartet_index_alt_monat: Optional[date] = None
    model_config = ConfigDict(extra="forbid")


IndexHistorieAktion = Literal["verknuepfen", "anlegen", "aendern", "dokumentieren"]


class IndexanpassungHistorischIn(BaseModel):
    anpassung_id: Optional[int] = Field(None, gt=0)
    zugang_am: Optional[date] = None
    wirksam_ab: date
    basisjahr: int = Field(..., ge=1990, le=2100)
    index_alt_monat: date
    index_alt_wert: Decimal = Field(..., gt=0, lt=10000, decimal_places=2)
    index_neu_monat: date
    index_neu_wert: Decimal = Field(..., gt=0, lt=10000, decimal_places=2)
    miete_alt: Decimal = Field(..., ge=0, max_digits=12, decimal_places=2)
    miete_neu: Optional[Decimal] = Field(None, ge=0, max_digits=12, decimal_places=2)
    abrunden: bool = False
    notiz: Optional[str] = None
    erwartete_aktion: Optional[IndexHistorieAktion] = None
    erwartet_gueltig_bis: Optional[date] = None
    model_config = ConfigDict(extra="forbid")


class IndexanpassungHistorischVorschau(BaseModel):
    aktion: IndexHistorieAktion
    gueltig_bis: Optional[date] = None
    miete_berechnet: float
    miete_neu: float
    hinweise: list[str]


class IndexBezug(BaseModel):
    basisjahr: Optional[int] = None
    index_alt_monat: Optional[date] = None
    index_alt_wert: Optional[float] = None
    miete_alt: Optional[float] = None


class IndexanpassungRead(BaseModel):
    id: int
    mietvertrag_id: int
    zugang_am: Optional[date]
    historisch: bool
    wirksam_ab: date
    basisjahr: int
    index_alt_monat: date
    index_alt_wert: float
    index_neu_monat: date
    index_neu_wert: float
    miete_alt: float
    miete_neu: float
    kondition_id: Optional[int] = None
    notiz: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class StaffelIn(BaseModel):
    ab: date
    kaltmiete: float = Field(..., gt=0)


class StaffelnIn(BaseModel):
    staffeln: list[StaffelIn] = Field(..., min_length=1)
    model_config = ConfigDict(extra="forbid")


class MietartUebersicht(BaseModel):
    mietvertrag_id: int
    mietart: str
    mietart_text: str
    nebenkosten_art: str
    nebenkosten_text: str
    wohnraum: bool
    kaltmieten: list[dict]  # [{ab, kaltmiete}] – Ausgangsmiete und Änderungen (Staffeln, Anpassungen)
    anpassungen: list[IndexanpassungRead] = []
    hinweise: list[str] = []


class IndexFaellig(BaseModel):
    mietvertrag_id: int
    mieter: str
    einheit: str
    moeglich: bool
    miete_alt: Optional[float] = None
    miete_neu: Optional[float] = None
    differenz: Optional[float] = None
    wirksam_ab: date
    fruehester_zugang: Optional[date] = None


# --- Einstellungen: Datensicherung ---

class SicherungEinstellungIn(BaseModel):
    aktiv: bool
    rhythmus: Literal["taeglich", "woechentlich"]
    uhrzeit: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    wochentag: int = Field(ge=0, le=6)
    behalten_taeglich: int = Field(ge=1, le=366)
    behalten_woechentlich: int = Field(ge=0, le=520)
    behalten_monatlich: int = Field(ge=0, le=600)
    pruefen_tage: int = Field(ge=0, le=366)


class SicherungEinstellungRead(SicherungEinstellungIn):
    eingerichtet_am: Optional[datetime] = None
    notfallblatt_am: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class KennzahlEinstellungenIn(BaseModel):
    """Wertbasis f\u00fcr den LTV; Standard bleibt \u201ebewertung\u201c."""
    ltv_wertbasis: Literal["bewertung", "ertragswert"]


class KennzahlEinstellungenRead(KennzahlEinstellungenIn):
    geaendert_am: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class SicherungZielIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    art: Literal["lokal", "webdav", "smb"]
    pfad: str = Field(min_length=1, max_length=300)  # lokal: Ordner; webdav: Ordner auf dem Server; smb: Unterordner in der Freigabe
    url: Optional[str] = Field(default=None, max_length=500)  # webdav: Adresse; smb: Server (Hostname oder IP)
    benutzer: Optional[str] = Field(default=None, max_length=200)
    anbieter: Optional[Literal["nextcloud", "owncloud", "other"]] = None
    http_erlaubt: Optional[bool] = None
    port: Optional[int] = Field(default=None, ge=1, le=65535)  # smb: Standard 445
    freigabe: Optional[str] = Field(default=None, max_length=100)  # smb: Name der Freigabe
    smb_domaene: Optional[str] = Field(default=None, max_length=100)  # smb: optionale Domäne
    aktiv: Optional[bool] = None
    # Nur zum Setzen; wird nie zurückgegeben. Leer lassen = unverändert.
    webdav_passwort: Optional[str] = Field(default=None, max_length=500)
    smb_passwort: Optional[str] = Field(default=None, max_length=500)


class SicherungZielRead(BaseModel):
    id: int
    name: str
    art: str
    pfad: str
    url: Optional[str] = None
    benutzer: Optional[str] = None
    anbieter: Optional[str] = None
    http_erlaubt: bool
    port: Optional[int] = None
    freigabe: Optional[str] = None
    smb_domaene: Optional[str] = None
    aktiv: bool
    angelegt_am: datetime
    verbunden_am: Optional[datetime] = None
    anzeige: str
    passwort_hinterlegt: bool
    gleicher_datentraeger: bool
    hinweis: Optional[str] = None


class SicherungLaufRead(BaseModel):
    id: int
    art: str
    ausloeser: str
    ziel_id: Optional[int] = None
    ziel_name: Optional[str] = None
    gestartet_am: datetime
    beendet_am: Optional[datetime] = None
    status: str
    meldung: Optional[str] = None
    snapshot: Optional[str] = None
    dateien: Optional[int] = None
    bytes: Optional[int] = None
    model_config = ConfigDict(from_attributes=True)


class SicherungStatus(BaseModel):
    geheim_eingerichtet: bool
    geheim_fehler: Optional[str] = None
    passwort_vorhanden: bool
    werkzeuge: dict[str, Optional[str]]
    einstellung: SicherungEinstellungRead
    ziele: list[SicherungZielRead]
    laeufe: list[SicherungLaufRead]
    laeuft: bool
    naechster_termin: Optional[datetime] = None
    letzte_erfolgreiche: Optional[datetime] = None
    letzte_pruefung: Optional[datetime] = None
    hinweise: list[str]


class SicherungMeldung(BaseModel):
    ok: bool
    meldung: str


class SicherungEinrichtenIn(BaseModel):
    # Leer = neues Passwort erzeugen; sonst das vorhandene Passwort vom Notfallblatt übernehmen (z. B. nach Neuinstallation).
    vorhandenes_passwort: Optional[str] = Field(default=None, max_length=500)


class PasswortBestaetigung(BaseModel):
    passwort: str = Field(default="", max_length=1024)


class SystemInfo(BaseModel):
    version: Optional[str] = None
    commit: Optional[str] = None
    alembic_revision: Optional[str] = None
    datenbank_bytes: Optional[int] = None
    datenordner: str
    frei_bytes: Optional[int] = None
    gesamt_bytes: Optional[int] = None
    werkzeuge: dict[str, Optional[str]]


# --- Verbraucherpreisindex: Abruf bei GENESIS-Online ---

class GenesisTokenIn(BaseModel):
    token: str = Field(min_length=8, max_length=200)


class GenesisAbrufIn(BaseModel):
    # Optional: Token nur für diesen Abruf (wird weder gespeichert noch protokolliert), z. B. ohne Geheimnisablage.
    token: Optional[str] = Field(default=None, max_length=200)
    # Erstes Jahr des Abrufs; leer = 2010 (bei Abruf von Hand). Die Reihe auf Basis 2020 reicht bis 1991 zurück.
    startjahr: Optional[int] = Field(default=None, ge=1991, le=2100)


class VpiAbrufRead(BaseModel):
    id: int
    zeitpunkt: datetime
    ausloeser: str
    status: str
    basisjahr: Optional[int] = None
    neue: Optional[int] = None
    abweichungen: Optional[int] = None
    meldung: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)


class VpiVorschauWert(BaseModel):
    monat: date
    wert: float
    vorhanden: Optional[float] = None  # bisher erfasster Wert (gleiche Basis), falls abweichend


class VpiVorschau(BaseModel):
    basisjahr: int
    neu: list[VpiVorschauWert]
    abweichend: list[VpiVorschauWert]
    unveraendert: int
    neuester_monat: Optional[date] = None
    hinweise: list[str]


class GenesisStatus(BaseModel):
    token_hinterlegt: bool
    geheim_eingerichtet: bool
    automatisch: bool
    abrufe: list[VpiAbrufRead]
    quelle: str


# --- Analysen ---

class MieteMonatPunkt(BaseModel):
    monat: date
    soll: float
    erfuellt: float
    zufluss: float
    offen: float


class MieteMonate(BaseModel):
    definition_version: str
    einheit: str
    von: date
    bis: date
    punkte: list[MieteMonatPunkt]
    hinweise: list[str]


class AltersKlasse(BaseModel):
    klasse: str
    betrag: float
    anzahl: int


class OffenerVertrag(BaseModel):
    mietvertrag_id: int
    offen: float
    mieter: str = ""
    einheit: str = ""


class ForderungsAlter(BaseModel):
    definition_version: str
    einheit: str
    stichtag: date
    klassen: list[AltersKlasse]
    summe: float
    vertraege: list[OffenerVertrag]
    hinweise: list[str]


# --- Analysen: Zahlungsfluss ---

class AnalyseKategorie(BaseModel):
    schluessel: str
    name: str


class EinnahmenAusgabenPunkt(BaseModel):
    periode: str  # JJJJ-MM bzw. JJJJ
    miete: float
    sonstige_einnahmen: float
    ausgaben_gesamt: float
    ausgaben_je_kategorie: dict[str, float]
    ausgaben_je_gruppe: dict[str, float] = {}
    tilgung: float = 0.0  # nur ergänzend, nicht im Saldo
    miete_je_vertrag: dict[str, float] = {}  # Schlüssel: Mietvertrag-ID
    saldo: float


class AnalyseVertrag(BaseModel):
    id: int
    name: str


class EinnahmenAusgaben(BaseModel):
    definition_version: str
    einheit: Literal["EUR"]
    von: date
    bis: date
    raster: Literal["monat", "jahr"]
    kategorien: list[AnalyseKategorie]
    gruppen: list[AnalyseKategorie] = []
    vertraege: list[AnalyseVertrag] = []
    punkte: list[EinnahmenAusgabenPunkt]
    hinweise: list[str]


# --- Analysen: Cashflow nach Kapitaldienst ---

class CashflowWerte(BaseModel):
    planersatz: bool
    quelle: Literal["ist", "ist_mit_planwerten", "prognose"]
    einnahmen: Optional[float]
    ausgaben: Optional[float]
    ausgaben_je_gruppe: dict[str, float]  # nur bekannte Beträge, auch wenn die Summe unbekannt ist
    faellige_serienausgaben: Optional[float]
    zins: Optional[float]
    tilgung: Optional[float]
    kapitaldienst_unaufgeteilt: Optional[float]
    kapitaldienst_gesamt: Optional[float]
    tilgungsersatz: Optional[float]  # Beiträge abzüglich Erstattungen und Auszahlungen
    netto: Optional[float]
    kumuliert: Optional[float]
    kumuliert_prognose: Optional[float]


class CashflowPunkt(CashflowWerte):
    periode: str
    art: Literal["ist", "prognose"]
    von: date
    bis: date
    objektebene: Optional[CashflowWerte] = None


class CashflowDarlehenOhneRate(BaseModel):
    darlehen_id: int
    bezeichnung: str
    monate: list[date]


class CashflowAnnahmen(BaseModel):
    planersatz: bool
    prognose_jahre: int
    inflation: float
    kostensteigerung: float
    anschlusszins: Optional[float]
    anschlusszins_standard: str
    stichtag: date


class Cashflow(BaseModel):
    definition_version: str
    einheit: Literal["EUR"]
    ebene: Literal["portfolio", "objekt", "einheit"]
    immobilie_id: Optional[int]
    einheit_id: Optional[int]
    annahmen: CashflowAnnahmen
    punkte: list[CashflowPunkt]
    darlehen_ohne_rate: list[CashflowDarlehenOhneRate]  # Ist-Monate ohne erfasste Rate und ohne verwendbaren Plan
    hinweise: list[str]


# --- Analysen: Mietentwicklung ---

class MietentwicklungPunkt(BaseModel):
    monat: date
    kaltmiete: Optional[float] = None
    eur_je_qm: Optional[float] = None
    vertrag_id: Optional[int] = None
    mietart: Optional[Literal["standard", "index", "staffel"]] = None
    ereignis: Optional[Literal["mieterwechsel", "indexanpassung", "staffel", "neuvertrag", "aenderung"]] = None
    aenderung_prozent: Optional[float] = None
    miete_index: Optional[float] = None
    vpi_index: Optional[float] = None


class MietentwicklungEinheit(BaseModel):
    einheit_id: int
    immobilie_id: int
    immobilie: str
    bezeichnung: str
    flaeche: Optional[float] = None
    punkte: list[MietentwicklungPunkt]


class MietentwicklungPortfolioPunkt(BaseModel):
    monat: date
    eur_je_qm: Optional[float] = None
    eur_je_qm_inflation: Optional[float] = None  # Ausgangsmieten seit Vertragsbeginn mit dem VPI fortgeschrieben
    anzahl_einheiten: int


class Mietentwicklung(BaseModel):
    definition_version: str
    von: date
    bis: date
    einheiten: list[MietentwicklungEinheit]
    portfolio: list[MietentwicklungPortfolioPunkt]
    hinweise: list[str]

# --- Analysen: Finanzierung ---

class FinanzierungsPunkt(BaseModel):
    datum: date
    restschuld: Optional[float]
    art: Literal["modell", "prognose", "gepflegt", "bestaetigt"]


class FinanzierungsDarlehen(BaseModel):
    darlehen_id: int
    immobilie_id: int
    kreditgeber: str
    immobilie_ids: list[int]  # alle finanzierten Objekte, das führende zuerst
    bezeichnung: str  # „Kreditgeber · finanzierter Erwerb“ für Grafiken und Tabellen
    beginn: Optional[date]
    beginn_fachlich: Optional[date] = None  # effektiver_beginn: Laufzeitbeginn, sonst frueheste Valuta
    laufzeitende: Optional[date]
    end_zinsbindung: Optional[date]
    abgeloest_am: Optional[date] = None
    zinssatz: Optional[float]
    restschuld: Optional[float]
    restschuld_bindungsende: Optional[float]
    quelle: Literal["plan", "bank", "keiner"]
    # Teil des Darlehens, auf den sich Restschuld und Punkte beziehen (1 = ganzes Darlehen)
    anteil: float
    anteil_text: Optional[str] = None
    punkte: list[FinanzierungsPunkt]
    hinweise: list[str]


class FinanzierungsBewertung(BaseModel):
    bewertung_id: int
    einheit_id: Optional[int]
    datum: date
    methode: str
    betrag: float
    veraltet: bool


class FinanzierungsLtv(BaseModel):
    immobilie_id: Optional[int]
    name: str
    restschuld: Optional[float]
    wert: Optional[float]
    ltv: Optional[float]
    ltv_quelle: Optional[str] = None  # ertragswert | gutachten | bewertung | kaufpreis | None
    ltv_details: dict = {}
    bewertungen: list[FinanzierungsBewertung]
    bewertungsdatum: Optional[date]
    veraltet: bool
    hinweise: list[str]


# Zwei Sichten: Zahlungsfluss und Nettokaltmiete.
class FinanzierungsDscr(BaseModel):
    jahr: int
    bis: date
    vollstaendiges_jahr: bool
    kapitaldienst: Optional[float]
    sondertilgungen: float
    einnahmen_zahlungsfluss: Optional[float]
    ausgaben_zahlungsfluss: Optional[float]
    dscr_zahlungsfluss: Optional[float]
    einnahmen_kaltmiete: Optional[float]
    ausgaben_kaltmiete: Optional[float]
    dscr_kaltmiete: Optional[float]
    # Nicht erfasste Raten aus dem Darlehensplan ergänzt; None, wenn auch der Plan sie nicht kennt.
    kapitaldienst_mit_plan: Optional[float]
    dscr_zahlungsfluss_mit_plan: Optional[float]
    dscr_kaltmiete_mit_plan: Optional[float]
    hinweise: list[str]


class FinanzierungsAnalyse(BaseModel):
    definition_version: str
    stichtag: date
    immobilie_id: Optional[int]
    darlehen: list[FinanzierungsDarlehen]
    objekte: list[FinanzierungsLtv]
    gesamt: FinanzierungsLtv
    naechste_zinsbindung: Optional[date]
    dscr: list[FinanzierungsDscr]
    definition_zahlungsfluss: str
    definition_kaltmiete: str
    dscr_status: Literal["abgestimmt"]
    hinweise: list[str]


class FinanzierungsVerlauf(BaseModel):
    """Restschuld, Zinsbindungen und Kapitaldienstdeckung eines Objekts, einer Einheit oder eines Erwerbs."""
    stichtag: date
    darlehen: list[FinanzierungsDarlehen]
    dscr: list[FinanzierungsDscr]


# --- Anmietung zur Untervermietung ---
class AnmietungEinheitIn(BaseModel):
    einheit_id: int
    ende: Optional[date] = None  # eigenes Ende dieser Einheit; leer = wie Anmietung
    model_config = ConfigDict(extra="forbid")


class AnmietungIn(BaseModel):
    hauptvermieter: str = Field(..., min_length=1, max_length=200)
    beginn: date
    ende: Optional[date] = None
    ortsuebliche_miete: Optional[float] = Field(None, ge=0)
    kaution: Optional[float] = Field(None, ge=0)
    notiz: Optional[str] = Field(None, max_length=2000)
    einheiten: list[AnmietungEinheitIn] = Field(..., min_length=1)
    model_config = ConfigDict(extra="forbid")


class AnmietungEinheitRead(BaseModel):
    einheit_id: int
    immobilie_id: int
    objekt: Optional[str] = None
    bezeichnung: str
    ende: Optional[date] = None
    bis: Optional[date] = None  # rechnerisches Ende (eigenes Ende, Anmietung oder späterer Erwerb)
    durch_erwerb: bool = False


class AnmietungRead(BaseModel):
    id: int
    hauptvermieter: str
    beginn: date
    ende: Optional[date] = None
    ortsuebliche_miete: Optional[float] = None
    kaution: Optional[float] = None
    notiz: Optional[str] = None
    einheiten: list[AnmietungEinheitRead]
    hinweise: list[str]


# --- Aufstellung Untervermietung (Anlage V-Sonstige) ---
class UvZeile(BaseModel):
    zeile: str
    betrag: float


class UvAnmietung(BaseModel):
    anmietung_id: int
    hauptvermieter: str
    einheiten: list[str]
    einnahmen: list[UvZeile]
    einnahmen_summe: float
    werbungskosten: list[UvZeile]
    werbungskosten_summe: float
    ergebnis: float
    hinweise: list[str]


class UntervermietungAufstellung(BaseModel):
    jahr: int
    zeile: str
    anmietungen: list[UvAnmietung]
    ergebnis: float
    hinweise: list[str]
