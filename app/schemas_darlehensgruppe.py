"""Schemas der Darlehensgruppe (ein Bankdarlehen für mehrere Objekte)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import DarlehenArt, KreditgeberArt, Ratentag, Zinsbelastung, Zinsmethode


class MitgliedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    darlehen_id: int = Field(gt=0)
    mittelverwendung: Optional[Decimal] = Field(None, gt=0, max_digits=12, decimal_places=2,
                                                description="Betrag der Mittelverwendung; leer = Ursprungsbetrag des Teildarlehens")


class DarlehensgruppeZusammenfassen(BaseModel):
    """Vorhandene Teildarlehen zu einer Gruppe zusammenfassen."""
    model_config = ConfigDict(extra="forbid")
    bezeichnung: str = Field(min_length=1, max_length=200)
    kreditgeber: Optional[str] = Field(None, max_length=200)
    notiz: Optional[str] = Field(None, max_length=2000)
    dokument_id: Optional[int] = Field(None, gt=0, description="Beleg der Aufteilung")
    mitglieder: list[MitgliedIn] = Field(min_length=2)


class DarlehensgruppeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bezeichnung: Optional[str] = Field(None, min_length=1, max_length=200)
    kreditgeber: Optional[str] = Field(None, max_length=200)
    notiz: Optional[str] = Field(None, max_length=2000)
    dokument_id: Optional[int] = Field(None, gt=0, description="Beleg der Aufteilung")
    mitglieder: Optional[list[MitgliedIn]] = Field(None, min_length=2)


class VerwendungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    immobilie_id: int = Field(gt=0)
    mittelverwendung: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    einheit_ids: Optional[list[int]] = None
    erwerb_id: Optional[int] = None


class GruppendarlehenCreate(BaseModel):
    """Neues Bankdarlehen für mehrere Objekte: Vertragsdaten des Gesamtdarlehens plus Mittelverwendung je Objekt."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    bezeichnung: str = Field(min_length=1, max_length=200)
    notiz: Optional[str] = Field(None, max_length=2000)
    dokument_id: Optional[int] = Field(None, gt=0, description="Beleg der Aufteilung")
    kreditgeber: str = Field(min_length=1)
    kreditgeber_art: KreditgeberArt = "bank"
    glaeubiger_anschrift: Optional[str] = None  # nur bei privat
    vertragsdatum: Optional[date] = None  # nur bei privat
    ursprungsbetrag: float = Field(gt=0)
    restschuld: Optional[float] = Field(None, ge=0)
    zinssatz: Optional[float] = None
    laufzeit_beginn: Optional[date] = None
    laufzeitende: Optional[date] = None
    end_zinsbindung: Optional[date] = None
    grundschuld: Optional[float] = Field(default=None, ge=0, le=9_999_999_999)
    tilgungsmodalitaet: Optional[str] = None
    art: Optional[DarlehenArt] = None
    rate: Optional[float] = Field(None, ge=0)
    anfaengliche_tilgung: Optional[float] = Field(None, ge=0, le=100)
    tilgungsfreie_monate: Optional[int] = Field(None, ge=0, le=600)
    zinsmethode: Optional[Zinsmethode] = None
    zinsbelastung: Optional[Zinsbelastung] = None
    erste_rate_am: Optional[date] = None
    ratentag: Optional[Ratentag] = None
    verwendungen: list[VerwendungIn] = Field(min_length=2)


class TeildarlehenRead(BaseModel):
    darlehen_id: int
    immobilie_id: int
    objekt: Optional[str] = None
    mittelverwendung: float
    quote_prozent: float
    ursprungsbetrag: float
    restschuld_aktuell: Optional[float] = None
    rate_aktuell: Optional[float] = None
    abgeloest_am: Optional[date] = None


class DarlehensgruppeRead(BaseModel):
    id: int
    bezeichnung: str
    kreditgeber: str
    notiz: Optional[str] = None
    dokument_id: Optional[int] = None
    erstellt_am: datetime
    teildarlehen: list[TeildarlehenRead]
    mittelverwendung_summe: float
    ursprungsbetrag_summe: float
    restschuld_aktuell: Optional[float] = None
    rate_aktuell: Optional[float] = None
    hinweise: list[str] = []


class GruppenvorschlagRead(BaseModel):
    kreditgeber: str
    laufzeit_beginn: date
    zinssatz: Optional[float] = None
    darlehen_ids: list[int]
    grund: str


class GruppenrateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    datum: date
    betrag: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    ratenmonat: Optional[date] = None
    notiz: Optional[str] = Field(None, max_length=2000)


class AufteilungsteilRead(BaseModel):
    darlehen_id: int
    betrag: float
    id: Optional[int] = None  # angelegte Ist-Zahlung bzw. Sondertilgung


class AufteilungRead(BaseModel):
    grundlage: str  # plan | quote | restschuld
    teile: list[AufteilungsteilRead]
    hinweise: list[str] = []


class GruppensondertilgungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    datum: date
    betrag: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    quelle: Optional[str] = Field(None, max_length=200)


class GruppenabloesungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    datum: date
    bankbetrag: Optional[Decimal] = Field(None, gt=0, max_digits=12, decimal_places=2)
    quelle: Optional[str] = Field(None, max_length=200)


class AbloesungsteilRead(BaseModel):
    darlehen_id: int
    immobilie_id: int
    restschuld: float


class GruppenabloesungRead(BaseModel):
    datum: date
    teildarlehen: list[AbloesungsteilRead]
    restschuld_summe: float
    bankbetrag: Optional[float] = None
    differenz: Optional[float] = None
    hinweise: list[str] = []
    gebucht: bool = False
