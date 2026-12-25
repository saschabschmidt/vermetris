"""Eingaben und Prüfvorschau für in Vermetris erstellte Abrechnungen."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Betrag = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
Positiv = Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=6)]


class TelekommunikationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    errichtet_am: date
    erhebung_von: date | None = None
    erhebung_bis: date | None = None
    betrag_jahr: Annotated[Betrag, Field(gt=0)] | None = None
    betrag_gesamt: Annotated[Betrag, Field(gt=0)] | None = None
    faser_und_anbieterwahl: bool = False
    modernisierungserhoehung: bool = False


class HeizkostenUmrechnungIn(BaseModel):
    """Heizkosten der Einheit ohne nutzbare Zwischenablesung auf die Mietzeit umrechnen."""

    model_config = ConfigDict(extra="forbid")

    warmwasser: Annotated[Betrag, Field(ge=0)]  # im Gesamtbetrag enthalten; Rest = Heizung
    grund: Text
    verbrauch_geschaetzt: bool = False


class HeizkostenAufteilungIn(BaseModel):
    """Bestandteile der Heizkostenabrechnung, die neben Heizung und Warmwasser im Gesamtbetrag stehen."""

    model_config = ConfigDict(extra="forbid")

    kaltwasser: Annotated[Betrag, Field(ge=0)] = Decimal("0.00")
    nicht_umlagefaehig: Annotated[Betrag, Field(ge=0)] = Decimal("0.00")
    nicht_umlagefaehig_grund: Text | None = None
    co2_vermieter: Annotated[Betrag, Field(ge=0)] | None = None  # None = nicht angegeben
    co2_abgezogen: bool = False  # True: im Gesamtbetrag nicht mehr enthalten, nur Ausweis


class KostenzeileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    einheit_id: int
    beleg_id: int
    belegzeile: Text
    bezeichnung: Text
    kategorie: Text
    quelle: Literal["weg", "direkt", "messdienst"]
    zeitraum_von: date | None = None
    zeitraum_bis: date | None = None
    gesamt: Betrag
    umlagefaehig: bool
    schluessel: Text | None = None
    zaehler: Positiv | None = None
    nenner: Positiv | None = None
    ausgabe_position_id: int | None = None
    grundsteuerbescheid_id: int | None = None
    abdeckung_weg_zeile: int | None = None
    abdeckung_betrag: Annotated[Betrag, Field(gt=0)] | None = None
    fachvermerk: Text | None = None
    telekommunikation: TelekommunikationIn | None = None
    umrechnung: HeizkostenUmrechnungIn | None = None
    heizkosten: HeizkostenAufteilungIn | None = None


class BerechnungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    von: date
    bis: date
    einheit_id: int | None = None
    positionen: Annotated[list[KostenzeileIn], Field(min_length=1, max_length=200)]
    heizung: Literal["messdienst", "kein_vermieteraufwand"]
    # Freiwilliger Prüfvermerk zu den Heizkosten (kein Pflichtfeld)
    waerme_pruefung: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    gezahlt_extern: Annotated[Betrag, Field(ge=0)] = Decimal("0.00")
    zahlungsnachweis_id: int | None = None
    zahlungsabgleich: Text
    umlagegrundlage: Text
    absender: Text
    empfaengeranschrift: Text
    # Frist für eine Nachzahlung ab Zugang; leer = das Anschreiben nennt keine
    zahlungsfrist_tage: Annotated[int, Field(ge=1, le=90)] | None = None
    vorschuss_neu: Annotated[Betrag, Field(ge=0)] | None = None
    vorschuss_ab: date | None = None
    vorschuss_grund: Text | None = None
    korrekturgrund: Text | None = None


class HeizkostenUmrechnungRead(BaseModel):
    heizung: Decimal
    heizung_anteil: Decimal
    gradtage: Decimal
    gradtage_gesamt: Decimal
    warmwasser: Decimal
    warmwasser_anteil: Decimal
    tage: int
    gesamttage: int
    grund: str
    verbrauch_geschaetzt: bool
    nutzerwechsel: bool


class HeizkostenAufteilungRead(BaseModel):
    """Beträge der Einheit laut Heizkostenabrechnung; heizkosten und kaltwasser sind umlagefähig."""

    heizkosten: Decimal
    heizkosten_anteil: Decimal
    kaltwasser: Decimal
    kaltwasser_anteil: Decimal
    nicht_umlagefaehig: Decimal
    nicht_umlagefaehig_grund: str | None
    co2_vermieter: Decimal | None
    co2_abgezogen: bool
    co2_heizung: Decimal  # abgezogener Vermieteranteil, bei einer Umrechnung nach Kostenteilen
    co2_warmwasser: Decimal


class KostenzeileRead(BaseModel):
    bezeichnung: str
    einheit: str
    beleg_id: int
    belegname: str
    belegzeile: str
    beleg_sha256: str | None
    zeitraum_von: date
    zeitraum_bis: date
    gesamt: Decimal
    abgedeckt: Decimal
    schluessel: str
    einheitsanteil: Decimal
    mieteranteil: Decimal
    rest_einheit: Decimal
    tage: int
    gesamttage: int
    umlagefaehig: bool
    umrechnung: HeizkostenUmrechnungRead | None = None
    heizkosten: HeizkostenAufteilungRead | None = None


class VorauszahlungRead(BaseModel):
    zuordnung_id: int
    zahlung_id: int
    forderung_id: int
    zahlungsdatum: date
    betrag: Decimal


class BerechnungRead(BaseModel):
    nutzung_von: date
    nutzung_bis: date
    positionen: list[KostenzeileRead]
    kosten: Decimal
    voraus_soll: Decimal
    voraus_ist: Decimal
    zahlungszuordnungen: list[VorauszahlungRead]
    anrechnung: Decimal
    saldo: Decimal
    # Maskierte IBAN des Empfangskontos, das bei einer Nachzahlung im Anschreiben steht; leer = Verweis auf das Mietkonto
    zahlungskonto: str | None = None


class Berechnungsstand(BaseModel):
    eingabe: BerechnungIn
    ergebnis: BerechnungRead
    abrechnungs_sha256: str
    anschreiben_sha256: str


class BerechnungVorschau(BaseModel):
    ergebnis: BerechnungRead
    pruefsumme: str


class BerechnungSpeichern(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eingabe: BerechnungIn
    pruefsumme: str
    erwartete_fassung_id: int | None = None


class EntwurfZeile(BaseModel):
    """Vorschlag für eine Kostenzeile aus der Vorjahresabrechnung (ohne Beleg und Betrag)."""
    quelle: Literal["weg", "direkt", "messdienst"]
    kategorie: str
    bezeichnung: str
    belegzeile: str
    umlagefaehig: bool
    einheit_id: int
    schluessel: str | None = None
    zaehler: Decimal | None = None
    nenner: Decimal | None = None
    fachvermerk: str | None = None


class BerechnungsEntwurf(BaseModel):
    """Vorbelegung für „Abrechnung erstellen“: Zeitraum, Mietzeit darin, Anschriften, Vorjahreszeilen."""
    von: date
    bis: date
    nutzung_von: date | None
    nutzung_bis: date | None
    empfaengeranschrift: str
    absender: str
    umlagegrundlage: str = ""
    heizung: str = ""
    waerme_pruefung: str = ""
    zahlungsabgleich: str = ""
    vorlage_von: date | None = None  # Zeitraum der Abrechnung, aus der die Zeilen stammen
    vorlage_gleicher_vertrag: bool = False
    positionen: list[EntwurfZeile] = []
