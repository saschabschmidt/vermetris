"""Eingaben und Vorschau für einen monatlichen DATEV-Buchungsstapel."""
from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


class DatevAuswahl(BaseModel):
    model_config = ConfigDict(extra="forbid")

    monat: date
    bankkonto_id: int | None = Field(default=None, gt=0)

    @field_validator("monat")
    @classmethod
    def monatsanfang(cls, wert: date) -> date:
        if wert.day != 1 or not 2000 <= wert.year <= 2099:
            raise ValueError("Bitte einen Monat zwischen 2000 und 2099 auswählen.")
        return wert


Kontonummer = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,9}$")]


class DatevProfil(BaseModel):
    model_config = ConfigDict(extra="forbid")

    beraternummer: int = Field(ge=1001, le=9999999)
    mandantennummer: int = Field(ge=1, le=99999)
    sachkontenlaenge: int = Field(ge=4, le=8)
    bankkonto: Kontonummer
    gegenkonten: dict[str, Kontonummer] = Field(max_length=80)

    @model_validator(mode="after")
    def konten_pruefen(self) -> "DatevProfil":
        if not int(self.bankkonto) or len(self.bankkonto) > self.sachkontenlaenge:
            raise ValueError("Das Bank-Sachkonto muss zur gewählten Sachkontenlänge passen.")
        if any(not int(k) or len(k) > self.sachkontenlaenge + 1 for k in self.gegenkonten.values()):
            raise ValueError("Die Gegenkonten müssen zur gewählten Sachkontenlänge passen.")
        if any(int(k) == int(self.bankkonto) for k in self.gegenkonten.values()):
            raise ValueError("Bankkonto und Gegenkonto müssen verschieden sein.")
        return self


class DatevExport(DatevAuswahl):
    profil: DatevProfil
    stand: str = Field(pattern=r"^[0-9a-f]{64}$")
    auslassungen_bestaetigt: bool = False


class DatevPosten(BaseModel):
    datum: date
    referenz: str
    text: str
    gruppe: str
    betrag: Decimal


class DatevPrueffall(BaseModel):
    datum: date
    referenz: str
    grund: str
    betrag: Decimal | None


class DatevVorschau(BaseModel):
    von: date
    bis: date
    bankbewegungen: int
    bank_summe: Decimal
    eingaenge: Decimal
    ausgaenge: Decimal
    ausgelassen: Decimal
    gruppen: dict[str, str]
    posten: list[DatevPosten]
    prueffaelle: list[DatevPrueffall]
    stand: str
