"""Eingaben und nachvollziehbares Ergebnis der Anschaffungsprüfung."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Betrag = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
PositiverBetrag = Annotated[Betrag, Field(gt=0)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Quelle = Literal["direkt", "weg"]
Einstufung = Literal["offen", "einbeziehen", "jaehrlicher_erhalt", "erweiterung", "ruecklagenzufuehrung", "ausgeschlossen"]
Mittelherkunft = Literal["laufendes_hausgeld", "ruecklage", "sonderumlage", "gemischt"]


class AnschaffungsgrundlageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gebaeudeanschaffung: PositiverBetrag | None = None
    stichtag: date | None = None
    beginnart: Literal["tagesbeginn", "ereignis"] | None = None
    beleg_id: int | None = None
    grundlage: Text | None = None


class AnschaffungspositionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bezeichnung: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
    quelle: Quelle
    einstufung: Einstufung = "offen"
    begruendung: Text | None = None
    beleg_id: int | None = None
    belegstelle: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)] | None = None
    ausgabe_position_id: int | None = None
    leistung_von: date | None = None
    leistung_bis: date | None = None
    nettoanteil: Betrag | None = None
    umsatzsteueranteil: Betrag | None = None
    erstattung_netto: Betrag | None = None
    teilleistung_netto: Betrag | None = None
    teilerstattung_netto: Betrag | None = None
    abgrenzung: Text | None = None
    mittelherkunft: Mittelherkunft | None = None
    verausgabt_am: date | None = None


class AnschaffungspositionRead(AnschaffungspositionIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: Literal["einbezogen", "offen", "ausserhalb", "ausgeschlossen"]
    pruefbetrag: Decimal | None
    hinweise: list[str]


class AnschaffungseinheitRead(BaseModel):
    id: int
    immobilie_id: int
    bezeichnung: str


class AnschaffungspruefungRead(BaseModel):
    erwerb_id: int
    einheit: AnschaffungseinheitRead
    grundlage: AnschaffungsgrundlageIn
    basis_vorschlag: Decimal | None
    stichtag_vorschlag: date | None
    frist_von: date | None
    frist_bis: date | None
    grenzbetrag: Decimal | None
    summe: Decimal
    verbleibend: Decimal | None
    status: Literal["grundlage_offen", "ueberschritten", "offene_positionen", "erreicht", "unter_grenze"]
    basis_hinweise: list[str]
    positionen: list[AnschaffungspositionRead]
    moeglich_betroffene_vorjahre: list[int]
    rueckwirkung_pruefen: bool
