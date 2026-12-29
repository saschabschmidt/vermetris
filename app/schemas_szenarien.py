"""Schemas der Szenarien: Annahmen (Eingabe) und Prognose je Szenario (Ausgabe)."""
from datetime import date
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

SzenarioSchluessel = Literal["vorsichtig", "basis", "guenstig"]
Prozent = Annotated[float, Field(ge=-20, le=50, allow_inf_nan=False)]
Anteil = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
Zinssatz = Annotated[float, Field(ge=0, le=20, allow_inf_nan=False)]
Euro = Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)]


class SzenarioAnnahmen(BaseModel):
    """Annahmen eines Szenarios; Prozentwerte je Jahr."""
    model_config = ConfigDict(extra="forbid")

    inflation: dict[int, Prozent] = Field(description="Inflation einzelner Jahre in Prozent")
    inflation_danach: Prozent = Field(description="Inflation aller übrigen Jahre in Prozent")
    anschlusszins: Zinssatz
    tilgung: Annotated[float, Field(ge=0, le=20, allow_inf_nan=False)]
    mietsteigerung: Prozent = Field(description="Erhöhung von Mieten ohne Indexklausel in Prozent je Jahr")
    kosten_ueber_inflation: Prozent = Field(description="Kostensteigerung über der Inflation in Prozentpunkten")
    mietausfall: Anteil
    leerstand_monate: Annotated[int, Field(ge=0, le=36)]
    wertentwicklung: Prozent


class GemeinsameAnnahmen(BaseModel):
    """Annahmen, die in allen Szenarien gleich sind."""
    model_config = ConfigDict(extra="forbid")

    angespannter_markt: bool = Field(description="Kappungsgrenze 15 statt 20 Prozent in drei Jahren")
    indexbremse: bool = Field(description="Indexsteigerungen über 3 Prozent im Jahr zählen nur zur Hälfte")
    freie_einheiten_vermieten: bool
    instandhaltung_qm: Euro = Field(description="Richtwert je m² Wohnfläche und Jahr")
    verwaltung_einheit: Euro = Field(description="Richtwert je Eigentumswohnung und Jahr")
    massnahmen_jahr: Optional[int] = Field(description="Jahr der geplanten Maßnahmen; leer = nicht einrechnen")


class SzenarienAnnahmen(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gemeinsam: GemeinsameAnnahmen
    vorsichtig: SzenarioAnnahmen
    basis: SzenarioAnnahmen
    guenstig: SzenarioAnnahmen


class SzenarienAnfrage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    immobilie_id: Optional[int] = None
    einheit_id: Optional[int] = None
    jahre: Annotated[int, Field(ge=1, le=30)] = 15
    annahmen: Optional[SzenarienAnnahmen] = Field(None, description="leer = Vorgabewerte")


class SzenarioJahr(BaseModel):
    jahr: int
    miete: float
    kosten: float
    massnahmen: float
    zins: float
    tilgung: float
    tilgungsersatz: float = Field(description="Beiträge zu Verträgen, die ein Darlehen am Ende ablösen")
    ueberschuss: float
    restschuld: float
    wert: Optional[float]


class SzenarioEreignis(BaseModel):
    monat: date
    art: Literal["darlehen", "vermietung", "miete", "massnahme"]
    titel: str
    text: str


class SzenarioErgebnis(BaseModel):
    schluessel: SzenarioSchluessel
    jahre: list[SzenarioJahr]
    summe: float
    schwaechstes_jahr: int
    ereignisse: list[SzenarioEreignis]


class SzenarienHinweis(BaseModel):
    """Hinweis mit dem Ort, an dem sich die Angabe erfassen lässt."""
    text: str
    ziel: Optional[Literal["einheit", "vertrag", "objekt", "darlehen", "kosten", "massnahmen"]] = None
    ziel_id: Optional[int] = None


class Szenarien(BaseModel):
    stichtag: date
    erstes_jahr: int
    letztes_jahr: int
    annahmen: SzenarienAnnahmen
    leer: bool = Field(description="Weder Miete noch Darlehen noch Kosten in der Auswahl")
    szenarien: list[SzenarioErgebnis]
    angenommen: list[SzenarienHinweis]
    nicht_enthalten: list[SzenarienHinweis]
    moeglich: list[SzenarienHinweis]
