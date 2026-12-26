"""Ein- und Ausgaben der WEG-Jahresabrechnung."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Notiz = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Betrag = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
NichtNegativ = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Positiv = Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=6)]


class WegPositionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kategorie: Text
    bezeichnung: Text
    # Fundstelle in der Abrechnung der Verwaltung (Seite, Nummer); ohne Angabe „Pos. <Nummer>“
    belegstelle: Text | None = None
    gesamt: Betrag
    schluessel: Text | None = None
    zaehler: Positiv | None = None
    nenner: Positiv | None = None
    # Anteil der Einheit; ohne Angabe Gesamt × Zähler / Nenner
    anteil: Betrag | None = None
    umlagefaehig: bool = False


class WegAbrechnungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    einheit_id: int
    von: date
    bis: date
    beschluss_am: date | None = None
    dokument_id: int | None = None
    vorschuesse_soll: NichtNegativ | None = None
    ruecklage_zufuehrung: NichtNegativ | None = None
    # Die Verwaltung rechnet Kosten + Zuführung gegen die Vorschüsse ab; sonst ist die Zuführung nur eine Angabe
    zufuehrung_in_spitze: bool = False
    ruecklage_entnahme_erhaltung: NichtNegativ | None = None
    ruecklage_anteil_ende: Betrag | None = None
    bemerkung: Notiz | None = None
    positionen: Annotated[list[WegPositionIn], Field(min_length=1, max_length=200)]


class WegPositionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nummer: int
    kategorie: str
    bezeichnung: str
    belegstelle: str
    gesamt: Decimal
    schluessel: str | None
    zaehler: Decimal | None
    nenner: Decimal | None
    anteil: Decimal
    umlagefaehig: bool


class HausgeldAnteile(BaseModel):
    umlagefaehig: Decimal
    nicht_umlagefaehig: Decimal
    ruecklage: Decimal


class BuchenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    datum: date


class WegAbrechnungRead(BaseModel):
    id: int
    einheit_id: int
    von: date
    bis: date
    beschluss_am: date | None
    dokument_id: int | None
    vorschuesse_soll: Decimal | None
    ruecklage_zufuehrung: Decimal | None
    zufuehrung_in_spitze: bool
    ruecklage_entnahme_erhaltung: Decimal | None
    ruecklage_anteil_ende: Decimal | None
    bemerkung: str | None
    erstellt_am: datetime
    positionen: list[WegPositionRead]
    # Summen für die Einheit
    kosten: Decimal
    umlagefaehig: Decimal
    nicht_umlagefaehig: Decimal
    # Kosten (je nach Verwaltung + Zuführung zur Rücklage) − Vorschüsse laut Plan (einschließlich Rücklagenanteil);
    # positiv = Nachzahlung an die WEG. Ohne Vorschüsse nicht berechenbar.
    abrechnungsspitze: Decimal | None
    # Aufteilung der Spitze auf die Hausgeldanteile (Vorschüsse laut Wirtschaftsplan) und gebuchte Ausgabe
    spitze_aufteilung: HausgeldAnteile | None
    spitze_hinweise: list[str]
    spitze_ausgabe_id: int | None


class PlanPositionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kategorie: Text
    bezeichnung: Text
    # Jahresbetrag laut Plan, Anteil der Einheit
    jahresbetrag: Betrag
    umlagefaehig: bool = False


class WirtschaftsplanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    einheit_id: int
    gueltig_ab: date
    beschluss_am: date | None = None
    dokument_id: int | None = None
    weg_abrechnung_id: int | None = None
    hausgeld_monat: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    ruecklage_jahr: NichtNegativ = Decimal("0.00")
    # Empfänger und Konto der neuen Hausgeld-Serie, wenn es noch keine Serie gibt
    lieferant: Text | None = None
    bankkonto_id: int | None = None
    # Beim Anlegen: rückwirkend neu beschlossen, ersetzt den Plan mit demselben Gültigkeitsdatum
    ersetzen: bool = False
    bemerkung: Notiz | None = None
    positionen: Annotated[list[PlanPositionIn], Field(min_length=1, max_length=200)]


class PlanPositionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nummer: int
    kategorie: str
    bezeichnung: str
    jahresbetrag: Decimal
    umlagefaehig: bool


class PlanAusgleich(HausgeldAnteile):
    monate: int
    summe: Decimal


class SerieKurz(BaseModel):
    id: int
    bezeichnung: str
    erster_termin: date
    letzter_termin: date | None


class WirtschaftsplanRead(BaseModel):
    id: int
    einheit_id: int
    gueltig_ab: date
    fassung: int
    # Eine neuere Fassung mit demselben Gültigkeitsdatum gilt an seiner Stelle
    ersetzt: bool
    beschluss_am: date | None
    dokument_id: int | None
    weg_abrechnung_id: int | None
    hausgeld_monat: Decimal
    ruecklage_jahr: Decimal
    bemerkung: str | None
    erstellt_am: datetime
    positionen: list[PlanPositionRead]
    kosten_jahr: Decimal
    umlagefaehig_jahr: Decimal
    # Aufteilung des monatlichen Hausgelds in der Serie
    monat: HausgeldAnteile
    # Differenz für Monate ab gueltig_ab, die schon zum alten Betrag erfasst waren; positiv = Nachzahlung
    ausgleich: PlanAusgleich | None
    ausgleich_ausgabe_id: int | None
    serie: SerieKurz | None
    # Die Serie des Plans wurde gelöscht und lässt sich wiederherstellen
    serie_fehlt: bool
    vorgaenger: SerieKurz | None
    hinweise: list[str]
