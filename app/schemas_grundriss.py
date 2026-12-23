"""Format `vermetris-grundriss` 1.0 und die API-Schemas der digitalen Grundrisse.

Das Format beschreibt den Grundriss einer Einheit als JSON: Wände als Mittellinien mit Stärke,
Öffnungen an den Wänden und Räume als Polygone nach lichten Maßen (fertige Wandoberflächen).
Alle Längen in Metern, x nach rechts und y nach oben, so wie der Plan auf dem Blatt liegt.
Wände und Räume sind bewusst getrennte Angaben: Die Wände dienen der Zeichnung, die Räume den
Flächen nach der Wohnflächenverordnung (WoFlV). Ein KI-Werkzeug kann die lichten Maße direkt
aus der Bemaßung lesen; aus Wandmittellinien abgeleitete Flächen wären fehleranfälliger.

Ein Raum kann statt eines Polygons auch nur Maße haben (`masse`): Teilflächen wie in einer
klassischen Wohnflächenberechnung, etwa „4,20 × 3,50 abzüglich 0,40 × 0,30“. Solche Räume haben
keine Lage im Plan; sie entstehen bei der Eingabe von Hand und lassen sich später mit einem
Polygon ergänzen.

Das JSON Schema für KI-Werkzeuge wird aus diesen Modellen erzeugt, damit es nur eine Quelle gibt.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


class Teilflaeche(_Streng):
    """Eine Zeile einer klassischen Wohnflächenberechnung: Länge × Breite oder eine Fläche."""
    laenge: Optional[Laenge] = None
    breite: Optional[Laenge] = None
    flaeche: Optional[Flaeche] = Field(None, description="Nur angeben, wenn keine Maße bekannt sind")
    abzug: bool = Field(False, description="Abzuziehende Teilfläche, z. B. Vorsprung oder Schornstein")
    hoehe: Literal["ab_2m", "1_bis_2m", "unter_1m"] = Field("ab_2m", description="Lichte Höhe der Teilfläche")
    bezeichnung: Optional[str] = Field(None, max_length=100)

    @model_validator(mode="after")
    def _masse_oder_flaeche(self) -> "Teilflaeche":
        hat_masse = self.laenge is not None and self.breite is not None
        if hat_masse == (self.flaeche is not None) or (self.laenge is None) != (self.breite is None):
            raise ValueError("Teilfläche: Länge und Breite oder eine Fläche angeben")
        return self

    @property
    def wert(self) -> float:
        return self.flaeche if self.flaeche is not None else (self.laenge or 0) * (self.breite or 0)


class Raum(_Streng):
    id: Id
    name: str = Field(max_length=100)
    nutzung: Nutzung
    polygon: Optional[Polygon] = Field(
        None, description="Grundfläche nach lichten Maßen zwischen den fertigen Wandoberflächen")
    masse: Optional[list[Teilflaeche]] = Field(
        None, min_length=1, max_length=50,
        description="Statt polygon: Teilflächen wie in einer Wohnflächenberechnung (Raum ohne Zeichnung)")
    hoehe: Optional[Laenge] = Field(None, description="lichte Raumhöhe, falls abweichend vom Geschoss")
    hoehenzonen: list[Hoehenzone] = Field(default_factory=list,
                                          description="Teilflächen mit geringerer lichter Höhe, z. B. unter Dachschrägen")
    aussparungen: list[Aussparung] = Field(default_factory=list,
                                           description="Abzuziehende Teilflächen, z. B. Schornstein, Pfeiler, Treppe")
    anrechnung: Optional[Anrechnung] = None
    flaeche_laut_plan: Optional[Flaeche] = None
    bodenbelag: Optional[str] = Field(None, max_length=100)

    @model_validator(mode="after")
    def _polygon_oder_masse(self) -> "Raum":
        if (self.polygon is None) == (self.masse is None):
            raise ValueError(f"Raum {self.id}: entweder polygon oder masse angeben")
        if self.masse is not None and (self.hoehenzonen or self.aussparungen):
            raise ValueError(f"Raum {self.id}: Höhenzonen und Aussparungen nur mit polygon; bei masse als Teilflächen erfassen")
        return self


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
    zimmer: Decimal = Field(description="Zimmeranzahl aus den Räumen: jeder Wohn- oder Schlafraum ab 6 m² ist ein Zimmer")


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
    inhalt: Optional[str] = Field(None, min_length=1, max_length=1_000_000,
                                  description="Geänderter Grundriss; wird wie beim Import geprüft")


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
    flaechenabgleich: Optional[Literal["uebernommen", "behalten"]] = None
    flaechenabgleich_am: Optional[datetime] = None
    gezeichnet: bool = Field(False, description="Mindestens ein Raum oder eine Wand hat eine Lage im Plan")
    abgleich_offen: bool = Field(
        False, description="Geprüfte, aktuell gültige Fassung weicht von der Fläche der Einheit ab und es ist nichts entschieden")


class Flaechenabgleich(BaseModel):
    model_config = ConfigDict(extra="forbid")
    aktion: Literal["uebernehmen", "behalten", "offen"] = Field(
        description="uebernehmen: berechnete Wohnfläche in die Einheit schreiben; behalten: bisherige Fläche bleibt; "
                    "offen: Entscheidung zurücknehmen (die Fläche der Einheit bleibt, wie sie ist)")


class RaumMengen(BaseModel):
    """Grobe Mengen eines Raums für Renovierungen; kein Aufmaß."""
    geschoss: str
    id: str
    name: str
    nutzung: str
    boden: Decimal = Field(description="Bodenfläche nach lichten Maßen abzüglich Aussparungen, ohne Faktoren, m²")
    decke: Optional[Decimal] = Field(None, description="Deckenfläche wie Boden, Dachschrägen nicht berücksichtigt; leer bei Außenflächen")
    umfang: Optional[Decimal] = Field(None, description="Umfang in m; bei Räumen nur mit Maßen nur für ein einzelnes Rechteck")
    sockelleisten: Optional[Decimal] = Field(None, description="Umfang abzüglich Türbreiten, m")
    hoehe: Optional[Decimal] = Field(None, description="Lichte Raumhöhe (Raum, sonst Geschoss), m")
    wandflaeche: Optional[Decimal] = Field(None, description="Umfang × Raumhöhe abzüglich Türen und Fenster, m²")
    tueren: int
    fenster: int
    oeffnungen: list[str] = Field(default_factory=list, description="Türen und Fenster mit Breite × Höhe")
    hinweise: list[str] = Field(default_factory=list)


class GrundrissMassnahme(BaseModel):
    massnahme_id: int
    titel: str
    status: str
    gemeldet_am: date
    raum_ids: list[str]


class GrundrissRead(GrundrissKurz):
    modell: dict
    pruefbericht: Pruefbericht
    massnahmen: list[GrundrissMassnahme] = Field(default_factory=list, description="Maßnahmen, die Räumen dieser Fassung zugeordnet sind")
    mengen: list[RaumMengen] = Field(default_factory=list, description="Grobe Mengen je Raum für Renovierungen")


class MassnahmeRaeumeSetzen(BaseModel):
    """Räume einer Maßnahme festlegen. Ersetzt die bisherige Zuordnung; eine leere Liste hebt sie auf."""
    model_config = ConfigDict(extra="forbid")
    grundriss_id: Optional[int] = Field(None, description="Fassung des Grundrisses; bei leerer Raumliste ohne Bedeutung")
    raum_ids: list[Id] = Field(default_factory=list, max_length=200)


class RaumVergleich(BaseModel):
    """Ein Raum im Vergleich zweier Fassungen."""
    art: Literal["neu", "entfallen", "geaendert", "gleich"]
    zuordnung: Optional[Literal["id", "name"]] = Field(
        default=None, description="Wie der Raum der früheren Fassung gefunden wurde: über die ID oder, wenn die ID fehlt, über den Namen")
    geschoss: str
    id: str = Field(description="ID in der späteren Fassung, bei entfallenen Räumen in der früheren")
    id_vorher: Optional[str] = None
    name: str
    name_vorher: Optional[str] = None
    nutzung: str
    nutzung_vorher: Optional[str] = None
    grundflaeche_vorher: Optional[Decimal] = None
    grundflaeche: Optional[Decimal] = None
    angerechnet_vorher: Optional[Decimal] = Field(default=None, description="Wohnfläche nach WoFlV in der früheren Fassung")
    angerechnet: Optional[Decimal] = None
    differenz: Decimal = Field(description="Änderung der angerechneten Wohnfläche")
    aenderungen: list[str] = Field(default_factory=list)


class ElementVergleich(BaseModel):
    """Eine neue, entfallene oder geänderte Wand oder Öffnung."""
    art: Literal["neu", "entfallen", "geaendert"]
    geschoss: str
    id: str
    beschreibung: str


class GrundrissVergleich(BaseModel):
    """Unterschiede zwischen einer früheren und einer späteren Fassung, etwa nach einem Umbau."""
    vorher: GrundrissKurz
    nachher: GrundrissKurz
    wohnflaeche_vorher: Decimal
    wohnflaeche: Decimal
    differenz: Decimal
    nutzflaeche_vorher: Decimal
    nutzflaeche: Decimal
    zimmer_vorher: Decimal
    zimmer: Decimal
    raeume: list[RaumVergleich]
    waende: list[ElementVergleich]
    oeffnungen: list[ElementVergleich]
    grob: bool = Field(False, description="Kein Raum ließ sich zuordnen; nur die Summen sind vergleichbar")
    gezeichnet: bool = Field(False, description="Es gibt eine Zeichnung mit den markierten Änderungen")
    hinweise: list[str] = Field(default_factory=list)
