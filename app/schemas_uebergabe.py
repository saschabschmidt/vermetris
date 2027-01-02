"""Ein- und Ausgaben der Übergabeprotokolle.

Die Felder halten Wahrnehmungen fest („Kratzer im Laminat“), keine rechtlichen Wertungen: Es gibt bewusst
kein Feld „mängelfrei“ und keine Aussage zur Kaution, weil beides als Verzicht auf Ansprüche gelesen werden kann.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Art = Literal["einzug", "auszug"]
Raumstatus = Literal["offen", "nichts_aufgefallen", "feststellung", "nicht_besichtigt", "nicht_erwaehnt"]
# „renovierungsbeduerftig“ wertet statt zu beschreiben und wird nicht mehr angeboten, bleibt aber in älteren Protokollen lesbar.
Waende = Literal["frisch", "gebraucht", "stark_abgenutzt", "renovierungsbeduerftig"]
Vorschaden = Literal["unveraendert", "verschlimmert", "beseitigt"]
Raeumung = Literal["vollstaendig", "nicht_vollstaendig"]
Reinigung = Literal["besenrein", "nicht_besenrein"]
Unterschrift = Literal["offen", "beide", "verweigert", "nicht_erschienen"]

Kennung = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Kurz = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Lang = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class _Zeile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Kennung
    einheit_id: int = Field(description="Einheit des Vertrags, zu der die Zeile gehört")


class Raum(_Zeile):
    name: Name
    nutzung: Optional[Kurz] = Field(default=None, description="Nutzung wie im Grundriss, z. B. bad")
    pruefen: Lang = Field(default="", description="Stichworte für die Besichtigung")
    status: Raumstatus = "offen"
    teilweise: bool = Field(default=False, description="Nur ein Teil des Raums ließ sich besichtigen")
    vorschaden: Optional[Vorschaden] = Field(default=None, description="Beim Auszug: was aus dem Schaden laut Einzugsprotokoll wurde")
    waende: Optional[Waende] = Field(default=None, description="Zustand der Wandflächen; wichtig für Schönheitsreparaturen")
    feststellung: Lang = ""


class Schluessel(_Zeile):
    bezeichnung: Name
    anzahl: Optional[int] = Field(default=None, ge=0, le=99)
    bemerkung: Kurz = ""


class EinheitZaehlerEintrag(BaseModel):
    """Ein Zähler der Einheit, ohne Stand."""
    model_config = ConfigDict(extra="forbid")
    bezeichnung: Name
    nummer: Kurz = ""
    ort: Kurz = Field(default="", description="Wo der Zähler sitzt, z. B. Keller oder Bad")
    masseinheit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""


class EinheitZaehlerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    zaehler: list[EinheitZaehlerEintrag] = Field(max_length=50)


class EinheitZaehlerRead(BaseModel):
    zaehler: Optional[list[EinheitZaehlerEintrag]] = Field(description="null = noch nicht hinterlegt, leer = keine eigenen Zähler")
    vorschlag: list[EinheitZaehlerEintrag] = Field(
        description="Was Vermetris ohne Eintrag verwendet, sonst Zähler aus dem letzten Protokoll, die in der Liste fehlen")
    protokoll_vom: Optional[date] = Field(default=None, description="Übergabetag des Protokolls, aus dem der Vorschlag stammt")


class Zaehler(_Zeile, EinheitZaehlerEintrag):
    stand: Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)] = ""
    bemerkung: Kurz = ""


class OffenerPunkt(BaseModel):
    """Etwas, das noch zu klären ist, oder eine ausdrückliche Vereinbarung beider Seiten."""
    model_config = ConfigDict(extra="forbid")
    id: Kennung
    was: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    wer: Kurz = ""
    bis: Optional[date] = None
    vereinbarung: bool = Field(default=False, description="Verbindlich vereinbart; sonst nur festgehalten, ohne Verpflichtung")


class UebergabeInhalt(BaseModel):
    """Was im Protokoll steht."""
    model_config = ConfigDict(extra="forbid")
    mietsache: Lang
    vermieter: Lang = Field(default="", description="Name und Anschrift")
    mieter: list[Name] = Field(default=[], max_length=20)
    mietvertrag: Kurz = Field(default="", description="Bezug auf den Mietvertrag, z. B. Datum des Vertrags und Mietbeginn")
    vertretung: Kurz = Field(default="", description="Wer die Übergabe in Vertretung des Vermieters macht und unterschreibt")
    zeugen: list[Name] = Field(default=[], max_length=10, description="Zeugen, die mit unterschreiben; freiwillig")
    anwesende: Lang = Field(default="", description="Wer außerdem dabei war, auch in Vollmacht des Mieters")
    neue_anschrift: Lang = Field(default="", description="Beim Auszug: Anschrift für Abrechnung und Kaution")
    schluesselrueckgabe: Kurz = Field(default="", description="Beim Auszug: wie und an wen die Schlüssel kamen, z. B. Briefkasten")
    keine_weiteren_schluessel: bool = Field(default=False, description="Nach Angabe des Mieters gibt es keine weiteren Schlüssel oder Nachschlüssel")
    raeumung: Optional[Raeumung] = None
    reinigung: Optional[Reinigung] = None
    einbauten: Lang = Field(default="", description="Beim Auszug: Einbauten und Veränderungen des Mieters, die noch da sind")
    kopie_erhalten: bool = Field(default=False, description="Der Mieter hat eine Kopie des Protokolls bekommen")
    zurueckgelassen: Lang = Field(default="", description="Beim Auszug: Sachen und Müll, die in der Mietsache geblieben sind")
    raeume: list[Raum] = Field(default=[], max_length=100)
    schluessel: list[Schluessel] = Field(default=[], max_length=50)
    zaehler: list[Zaehler] = Field(default=[], max_length=50)
    offene_punkte: list[OffenerPunkt] = Field(default=[], max_length=50)
    abweichende_ansichten: Lang = ""

    @model_validator(mode="after")
    def _kennungen(self):
        for liste in (self.raeume, self.schluessel, self.zaehler, self.offene_punkte):
            if len({z.id for z in liste}) != len(liste):
                raise ValueError("Jede Zeile braucht eine eigene Kennung.")
        return self


class UebergabeNeu(BaseModel):
    model_config = ConfigDict(extra="forbid")
    art: Art
    nachgetragen: bool = Field(default=False, description="Altes, schon unterschriebenes Protokoll übertragen")


class UebergabeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    termin_am: Optional[date] = None
    termin_uhrzeit: Optional[Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]] = None
    uebergeben_am: Optional[date] = Field(default=None, description="Tag der Übergabe mit den Schlüsseln; beim Auszug Rückgabetag und Beginn der Frist nach § 548 BGB")
    unterschrift: Unterschrift = "offen"
    unterschrift_notiz: Optional[Lang] = Field(default=None, description="Zeugen oder Grund, wenn nicht beide Seiten unterschrieben haben")
    notiz: Optional[Lang] = Field(default=None, description="Interne Notiz; steht nie im Protokoll")
    inhalt: UebergabeInhalt


class NachtragIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class NachtragRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    text: str
    erstellt_am: datetime


class FotoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dokument_id: int
    raum_id: Optional[Kennung] = None


class FotoRaumIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    raum_id: Optional[Kennung] = Field(description="Raum des Protokolls; null ordnet das Foto allgemein zu")


class FotoRead(BaseModel):
    id: int
    dokument_id: int
    dateiname: str
    raum_id: Optional[str] = None


class ScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dokument_id: Optional[int] = Field(description="Dokument des Vertrags; null nimmt die Zuordnung im Entwurf zurück")


class UebergabeFristIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    erledigt: bool


class UebergabeEinheit(BaseModel):
    id: int
    name: str


class UebergabeVergleich(BaseModel):
    """Angaben aus dem Einzugsprotokoll, je Kennung der Zeile im Auszugsprotokoll."""
    einzug_id: int
    uebergeben_am: date
    raeume: dict[str, str]
    vorschaeden: list[str] = Field(description="Räume, zu denen das Einzugsprotokoll einen Schaden beschreibt")
    schluessel: dict[str, str]


class UebergabeRead(BaseModel):
    id: int
    mietvertrag_id: int
    art: Art
    nachgetragen: bool
    status: Literal["entwurf", "abgeschlossen"]
    termin_am: Optional[date] = None
    termin_uhrzeit: Optional[str] = None
    uebergeben_am: Optional[date] = None
    unterschrift: Unterschrift
    unterschrift_notiz: Optional[str] = None
    notiz: Optional[str] = None
    inhalt: UebergabeInhalt
    einheiten: list[UebergabeEinheit]
    vergleich: Optional[UebergabeVergleich] = None
    protokoll_dokument_id: Optional[int] = None
    fotos: list[FotoRead]
    nachtraege: list[NachtragRead]
    abgeschlossen_am: Optional[datetime] = None
    frist_bis: Optional[date] = Field(default=None, description="Ablauf der sechs Monate nach § 548 BGB; nur beim abgeschlossenen Auszug")
    frist_erledigt_am: Optional[date] = None
    offen: list[str] = Field(description="Was vor dem Abschließen noch fehlt")
    hinweise: list[str] = Field(description="Nur für den Vermieter; stehen nie im Protokoll")


class UebergabeFrist(BaseModel):
    """Auszug, dessen Ansprüche bald verjähren."""
    uebergabe_id: int
    mietvertrag_id: int
    mieter: str
    mietsache: str
    rueckgabe_am: date
    frist_bis: date
