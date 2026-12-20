"""Format `vermetris-grundriss` 1.0 und die API-Schemas der digitalen Grundrisse.

Das Format beschreibt den Grundriss einer Einheit als JSON: Wände als Mittellinien mit Stärke,
Öffnungen an den Wänden und Räume als Polygone nach lichten Maßen (fertige Wandoberflächen).
Alle Längen in Metern, x nach rechts und y nach oben, so wie der Plan auf dem Blatt liegt.
Wände und Räume sind bewusst getrennte Angaben: Die Wände dienen der Zeichnung, die Räume den
Flächen nach der Wohnflächenverordnung (WoFlV). Ein KI-Werkzeug kann die lichten Maße direkt
aus der Bemaßung lesen; aus Wandmittellinien abgeleitete Flächen wären fehleranfälliger.

Das JSON Schema für KI-Werkzeuge wird aus diesen Modellen erzeugt, damit es nur eine Quelle gibt.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

FORMAT = "vermetris-grundriss"
VERSION = "1.0"

Id = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$",
                          description="Kurzer, sprechender Schlüssel: a-z, 0-9, Bindestrich, Unterstrich")]
Koordinate = Annotated[float, Field(ge=-200, le=200)]
Punkt = tuple[Koordinate, Koordinate]
Laenge = Annotated[float, Field(ge=0, le=200)]
Flaeche = Annotated[float, Field(ge=0, le=5000)]
Polygon = Annotated[list[Punkt], Field(min_length=3, max_length=200,
                                       description="Eckpunkte gegen den Uhrzeigersinn, ohne den ersten Punkt am Ende zu wiederholen")]

Nutzung = Literal[
    "wohnen", "schlafen", "kind", "arbeiten", "essen", "kueche", "bad", "wc",
    "flur", "abstellraum", "hauswirtschaft", "balkon", "loggia", "terrasse",
    "dachgarten", "wintergarten_beheizt", "wintergarten_unbeheizt",
    "keller", "abstellraum_ausserhalb", "dachboden", "garage", "sonstiges",
]
Oeffnungsart = Literal["tuer", "wohnungstuer", "balkontuer", "schiebetuer", "durchgang", "fenster"]


class _Streng(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Quelle(_Streng):
    art: Optional[Literal["scan", "cad", "aufmass", "handskizze"]] = None
    werkzeug: Optional[str] = Field(None, max_length=100)
    massstab: Optional[str] = Field(None, pattern=r"^1:[0-9]+$")
    plan_stand: Optional[str] = Field(None, max_length=100)


class Wand(_Streng):
    id: Id
    von: Punkt = Field(description="Anfang der Mittellinie")
    bis: Punkt = Field(description="Ende der Mittellinie")
    staerke: float = Field(gt=0, le=2)
    art: Literal["aussen", "innen", "wohnungstrenn"] = "innen"
    tragend: Literal["ja", "nein", "unbekannt"] = "unbekannt"
    material: Optional[str] = Field(None, max_length=100)


class Oeffnung(_Streng):
    id: Id
    wand_id: Id
    art: Oeffnungsart
    abstand: Laenge = Field(description="Abstand vom Wandanfang (von) bis zur ersten Kante der Öffnung, entlang der Mittellinie")
    breite: float = Field(gt=0, le=10)
    hoehe: Optional[float] = Field(None, gt=0, le=10)
    bruestung: Optional[Laenge] = None
    anschlag: Optional[Literal["links", "rechts"]] = Field(
        None, description="Seite der Bänder, gesehen vom Wandanfang zum Wandende")
    oeffnet_zur: Optional[Literal["linken_seite", "rechten_seite"]] = Field(
        None, description="Seite der Wand, in die das Türblatt schwenkt, gesehen vom Wandanfang zum Wandende")


class Hoehenzone(_Streng):
    polygon: Polygon
    hoehe: Literal["1_bis_2m", "unter_1m"]


class Aussparung(_Streng):
    polygon: Polygon
    grund: Literal["schornstein", "pfeiler", "treppe", "schacht", "sonstiges"]


class Anrechnung(_Streng):
    """Vom Standard abweichender WoFlV-Faktor für einen Raum, immer mit Begründung."""
    faktor: float = Field(json_schema_extra={"enum": [0, 0.25, 0.5, 1]})
    grund: str = Field(min_length=1, max_length=300)

    @field_validator("faktor")
    @classmethod
    def _faktor_erlaubt(cls, wert: float) -> float:
        if wert not in (0, 0.25, 0.5, 1):
            raise ValueError("Faktor 0, 0.25, 0.5 oder 1 erwartet")
        return wert


class Raum(_Streng):
    id: Id
    name: str = Field(max_length=100)
    nutzung: Nutzung
    polygon: Polygon = Field(description="Grundfläche nach lichten Maßen zwischen den fertigen Wandoberflächen")
    hoehe: Optional[Laenge] = Field(None, description="lichte Raumhöhe, falls abweichend vom Geschoss")
    hoehenzonen: list[Hoehenzone] = Field(default_factory=list,
                                          description="Teilflächen mit geringerer lichter Höhe, z. B. unter Dachschrägen")
    aussparungen: list[Aussparung] = Field(default_factory=list,
                                           description="Abzuziehende Teilflächen, z. B. Schornstein, Pfeiler, Treppe")
    anrechnung: Optional[Anrechnung] = None
    flaeche_laut_plan: Optional[Flaeche] = None
    bodenbelag: Optional[str] = Field(None, max_length=100)


class Geschoss(_Streng):
    id: Id
    name: str = Field(max_length=100)
    lichte_hoehe: Optional[Laenge] = None
    waende: list[Wand]
    oeffnungen: list[Oeffnung] = Field(default_factory=list)
    raeume: list[Raum]


class Unsicherheit(_Streng):
    element_id: Optional[Id] = None
    hinweis: str = Field(max_length=500)


class GrundrissModell(_Streng):
    """Grundriss einer Einheit im Format vermetris-grundriss 1.0."""
    model_config = ConfigDict(extra="forbid", title="Vermetris-Grundriss")
    format: Literal["vermetris-grundriss"]
    version: Literal["1.0"]
    bezeichnung: Optional[str] = Field(None, max_length=200)
    quelle: Optional[Quelle] = None
    flaeche_laut_plan: Optional[Flaeche] = None
    geschosse: list[Geschoss] = Field(min_length=1)
    unsicherheiten: list[Unsicherheit] = Field(default_factory=list)


def json_schema() -> dict:
    """JSON Schema des Formats zum Herunterladen für KI-Werkzeuge."""
    schema = GrundrissModell.model_json_schema()
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **schema}


# --- API ---------------------------------------------------------------------

Aussenfaktor = Literal["0.25", "0.5"]


class Befund(BaseModel):
    stufe: Literal["fehler", "warnung"]
    pruefung: str = Field(description="Kurzname der Prüfung, z. B. schema, ids, flaeche_laut_plan")
    element_id: Optional[str] = None
    meldung: str


class RaumFlaeche(BaseModel):
    geschoss_id: str
    geschoss: str
    id: str
    name: str
    nutzung: str
    grundflaeche: Decimal = Field(description="Fläche nach lichten Maßen abzüglich Aussparungen, ohne Faktoren")
    faktor: Decimal = Field(description="Anrechnungsfaktor nach Nutzung (0, 0,25, 0,5 oder 1)")
    faktor_grund: Optional[str] = None
    hoehenabzug: Decimal = Field(description="Abzug für Flächen unter 2 m lichter Höhe")
    angerechnet: Decimal = Field(description="Angerechnete Wohnfläche nach WoFlV")
    nutzflaeche: bool = Field(description="Zubehörraum: zählt nicht zur Wohnfläche, wird als Nutzfläche ausgewiesen")
    flaeche_laut_plan: Optional[Decimal] = None


class Flaechenberechnung(BaseModel):
    raeume: list[RaumFlaeche]
    wohnflaeche: Decimal
    nutzflaeche: Decimal
    flaeche_laut_plan: Optional[Decimal] = None
    faktor_aussenflaechen: Aussenfaktor
    zimmer: Decimal = Field(description="Zimmeranzahl aus den Räumen (ab 10 m² ein Zimmer, 6 bis 10 m² ein halbes)")


class Pruefbericht(BaseModel):
    gueltig: bool = Field(description="Keine Fehler: Der Grundriss lässt sich speichern")
    befunde: list[Befund]
    unsicherheiten: list[Unsicherheit] = Field(default_factory=list)
    berechnung: Optional[Flaechenberechnung] = None


class GrundrissPruefen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inhalt: str = Field(min_length=1, max_length=1_000_000,
                        description="JSON im Format vermetris-grundriss; ein umschließender ```json-Block wird entfernt")
    faktor_aussenflaechen: Aussenfaktor = "0.25"


class GrundrissCreate(GrundrissPruefen):
    gueltig_ab: date
    bezeichnung: Optional[str] = Field(None, max_length=200)


class GrundrissUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gueltig_ab: Optional[date] = None
    bezeichnung: Optional[str] = Field(None, max_length=200)
    faktor_aussenflaechen: Optional[Aussenfaktor] = None
    status: Optional[Literal["entwurf", "geprueft"]] = None


class GrundrissKurz(BaseModel):
    id: int
    einheit_id: int
    gueltig_ab: date
    bezeichnung: Optional[str] = None
    status: Literal["entwurf", "geprueft"]
    format_version: str
    faktor_aussenflaechen: Aussenfaktor
    wohnflaeche_berechnet: Decimal
    erstellt_am: datetime
    geaendert_am: datetime


class GrundrissRead(GrundrissKurz):
    modell: dict
    pruefbericht: Pruefbericht
