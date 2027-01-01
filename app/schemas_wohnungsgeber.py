"""Ein- und Ausgaben der Wohnungsgeberbestätigung (§ 19 BMG)."""
from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Anschrift = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Einzug(BaseModel):
    """Alle Mieter, die laut Vertrag am selben Tag eintreten."""
    datum: date
    personen: list[str]


class WohnungsgeberEntwurf(BaseModel):
    """Vorbelegung aus Vertrag, Einheit und Eigentum; alles ist vor dem Erstellen änderbar."""
    einzuege: list[Einzug]
    wohnung: str
    lage: str
    wohnungsgeber: str
    wohnungsgeber_anschrift: str
    eigentuemer: str | None = Field(None, description="Nur gesetzt, wenn der Wohnungsgeber nicht Eigentümer ist")
    hinweise: list[str]


class WohnungsgeberEingabe(BaseModel):
    """Geprüfte Angaben für das PDF; sie werden nicht gespeichert."""
    einzug: date
    personen: list[Name] = Field(min_length=1, max_length=20)
    wohnung: Anschrift
    lage: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    wohnungsgeber: Name
    wohnungsgeber_anschrift: Anschrift
    eigentuemer: Name | None = Field(None, description="Nur angeben, wenn der Wohnungsgeber nicht Eigentümer ist")
    model_config = ConfigDict(extra="forbid")
