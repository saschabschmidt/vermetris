from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.schemas import SerienTermin

PositiverGeldbetrag = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


class GrundsteuerRateIn(BaseModel):
    termin: date
    betrag: PositiverGeldbetrag


class GrundsteuerbescheidIn(BaseModel):
    immobilie_id: int
    einheit_id: int | None
    bankkonto_id: int | None = None
    jahresbetrag: PositiverGeldbetrag
    leistung_von: date
    leistung_bis: date
    lieferant: str = Field(min_length=1, max_length=200)
    referenz: str | None = Field(default=None, max_length=200)
    dokument_id: int | None = None
    raten: list[GrundsteuerRateIn] = Field(min_length=1, max_length=366)

    @model_validator(mode="after")
    def bescheid_pruefen(self):
        self.lieferant = self.lieferant.strip()
        self.referenz = (self.referenz or "").strip() or None
        if not self.lieferant:
            raise ValueError("Bitte die erhebende Stelle angeben.")
        if not 0 <= (self.leistung_bis - self.leistung_von).days <= 365:
            raise ValueError("Bitte einen Leistungszeitraum von höchstens einem Jahr angeben.")
        if len({r.termin for r in self.raten}) != len(self.raten):
            raise ValueError("Jede Fälligkeit darf nur einmal eingetragen werden.")
        if sum(r.betrag for r in self.raten) != self.jahresbetrag:
            raise ValueError("Die Raten müssen sich centgenau zum Jahresbetrag addieren.")
        return self


class GrundsteuerRateAenderung(GrundsteuerRateIn):
    ausgabe_id: int | None = None  # bestehende Rate dieses Bescheids; null legt eine neue Rate an


class GrundsteuerbescheidAenderung(GrundsteuerbescheidIn):
    """Korrektur eines erfassten Bescheids: Objekt und Kostenbezug bleiben unverändert."""

    raten: list[GrundsteuerRateAenderung] = Field(min_length=1, max_length=366)

    @model_validator(mode="after")
    def raten_eindeutig(self):
        ids = [r.ausgabe_id for r in self.raten if r.ausgabe_id is not None]
        if len(set(ids)) != len(ids):
            raise ValueError("Jede bestehende Rate darf nur einmal vorkommen.")
        return self


class GrundsteuerRateAnlage(BaseModel):
    termin: date
    ausgabe_id: int | None = None  # null bestätigt eine neu anzulegende Rate


class GrundsteuerbescheidAnlage(GrundsteuerbescheidIn):
    anlage_id: UUID
    auswahl: list[GrundsteuerRateAnlage] = Field(default_factory=list, max_length=366)


class GrundsteuerAltbestand(BaseModel):
    id: int
    datum: date
    bezeichnung: str
    betrag: Decimal
    bezahlt_am: date | None
    referenz: str | None
    dokument_id: int | None
    uebernehmbar: bool


class GrundsteuerRatenvorschau(GrundsteuerRateIn):
    altbestand: list[GrundsteuerAltbestand]


class GrundsteuerAnlagevorschau(BaseModel):
    raten: list[GrundsteuerRatenvorschau]
    konflikte: list[GrundsteuerAltbestand]


class GrundsteuerbescheidRead(BaseModel):
    id: int
    immobilie_id: int
    einheit_id: int | None
    bankkonto_id: int | None
    jahresbetrag: Decimal
    leistung_von: date
    leistung_bis: date
    lieferant: str
    referenz: str | None
    dokument_id: int | None


class GrundsteuerBankzahlung(BaseModel):
    umsatz_id: int
    buchungstag: date
    betrag: Decimal


class GrundsteuerRateRead(SerienTermin):
    bankzahlungen: list[GrundsteuerBankzahlung]


class GrundsteuerbescheidDetail(GrundsteuerbescheidRead):
    raten: list[GrundsteuerRateRead]
