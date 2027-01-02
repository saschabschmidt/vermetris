"""Ein- und Ausgaben zur Kaufpreisaufteilung und zur Arbeitshilfe des BMF."""
from __future__ import annotations

from datetime import date
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Methode = Literal["frei", "kaufvertrag", "arbeitshilfe"]
Kurz = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class Flurstueck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bezeichnung: Kurz = ""
    flaeche: Optional[float] = Field(default=None, ge=0, le=10_000_000, description="Fläche des ganzen Flurstücks in m²")
    bodenrichtwert: Optional[float] = Field(default=None, ge=0, le=1_000_000, description="€/m²")
    mea_zaehler: Optional[float] = Field(default=None, ge=0, le=1_000_000_000)
    mea_nenner: Optional[float] = Field(default=None, gt=0, le=1_000_000_000)


class AufteilungEingaben(BaseModel):
    """Angaben zum Erwerb; das erste Flurstück ist das des Gebäudes mit der Wohnung."""
    model_config = ConfigDict(extra="forbid")
    einheit_ids: list[int] = Field(min_length=1, max_length=500)
    lage: Kurz = ""
    grundstuecksart: Optional[Kurz] = None
    vertragsdatum: Optional[date] = None
    kaufpreis: Optional[float] = Field(default=None, ge=0, le=1_000_000_000, description="einschließlich Anschaffungsnebenkosten")
    baujahr: Optional[int] = Field(default=None, ge=1000, le=2200)
    wohnflaeche: Optional[float] = Field(default=None, ge=0, le=1_000_000)
    garagen: int = Field(default=0, ge=0, le=100)
    tiefgaragen: int = Field(default=0, ge=0, le=100)
    flurstuecke: list[Flurstueck] = Field(default_factory=list, max_length=20)
    miete_monat: Optional[float] = Field(default=None, ge=0, le=100_000_000, description="Nettokaltmiete einschließlich Stellplätzen")
    anzahl_einheiten: Optional[int] = Field(default=None, ge=1, le=10_000)


class AufteilungEinheit(BaseModel):
    einheit_id: int
    name: str
    typ: str
    objekt: str
    gebaeudeanteil: Optional[float] = Field(description="wirksamer Gebäudeanteil in Prozent")
    methode: Optional[Methode]
    eigener: bool = Field(description="abweichend vom Gebäudeanteil des Erwerbs")


class ArbeitshilfeFassung(BaseModel):
    name: str
    gueltig_bis: date


class KaufpreisaufteilungRead(BaseModel):
    einheiten: list[AufteilungEinheit]
    gebaeudeanteil: Optional[float] = Field(description="Gebäudeanteil des ganzen Erwerbs in Prozent")
    fehlt: Optional[str]
    rechtshinweis: str
    arbeitshilfe_url: str
    fassungen: list[ArbeitshilfeFassung]
    grundstuecksarten: list[str]


class AufteilungVorschlag(BaseModel):
    eingaben: AufteilungEingaben
    gespeichert: bool = Field(description="true = zuletzt verwendete Angaben, false = aus den Stammdaten abgeleitet")
    hinweise: list[str]


class AufteilungZelle(BaseModel):
    zelle: str
    bezeichnung: str
    wert: str


class AufteilungBerechnung(BaseModel):
    zellen: list[AufteilungZelle]
    rechenweg: list[str]
    hinweise: list[str]
    fehlend: list[str]


class AufteilungErgebnis(BaseModel):
    gebaeudeanteil: float
    verfahren: str
    fassung: Optional[str]
    abweichungen: list[str]


class AufteilungUebernahme(BaseModel):
    """Gebäudeanteil für Einheiten setzen; alle Einheiten zusammen = Gebäudeanteil des Erwerbs."""
    model_config = ConfigDict(extra="forbid")
    einheit_ids: list[int] = Field(min_length=1, max_length=500)
    gebaeudeanteil: Optional[float] = Field(ge=0, le=100, description="null = eigenen Gebäudeanteil der Einheiten entfernen")
    methode: Methode = "frei"
