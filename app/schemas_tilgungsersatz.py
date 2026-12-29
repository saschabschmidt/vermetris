"""Schemas zum Tilgungsersatz am Darlehen."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

TilgungsersatzArt = Literal["rentenversicherung", "lebensversicherung", "sonstiges"]
Beitragsturnus = Literal["monatlich", "vierteljaehrlich", "halbjaehrlich", "jaehrlich"]
ZahlungsArt = Literal["beitrag", "erstattung", "auszahlung"]


class TilgungsersatzIn(BaseModel):
    """Vertrag, aus dem das Darlehen am Ende abgelöst wird."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    art: TilgungsersatzArt = "rentenversicherung"
    anbieter: str = Field(min_length=1, max_length=200)
    vertragsnummer: Optional[str] = Field(None, max_length=100)
    beitrag: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    turnus: Beitragsturnus = "monatlich"
    beitrag_ab: date = Field(description="Tag des ersten Beitrags")
    beitrag_bis: Optional[date] = Field(None, description="Tag des letzten Beitrags; leer = bis zur Auszahlung")
    eingezahlt_vorher: Decimal = Field(Decimal("0.00"), ge=0, max_digits=12, decimal_places=2,
                                       description="Summe der Beiträge, die nicht einzeln erfasst sind")
    auszahlung_am: Optional[date] = None
    erwartete_auszahlung: Optional[Decimal] = Field(None, gt=0, max_digits=12, decimal_places=2)
    notiz: Optional[str] = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _zeitraum(self):
        if self.beitrag_bis is not None and self.beitrag_bis < self.beitrag_ab:
            raise ValueError("Der letzte Beitrag liegt vor dem ersten.")
        if self.auszahlung_am is not None and self.auszahlung_am < self.beitrag_ab:
            raise ValueError("Die Auszahlung liegt vor dem ersten Beitrag.")
        return self


class TilgungsersatzZahlungIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    datum: date
    art: ZahlungsArt = "beitrag"
    betrag: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    notiz: Optional[str] = Field(None, max_length=500)


class TilgungsersatzZahlungRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    datum: date
    art: ZahlungsArt
    betrag: float
    notiz: Optional[str] = None
    bankumsatz_id: Optional[int] = Field(None, description="Aus diesem Bankumsatz gebucht")


class TilgungsersatzWertIn(BaseModel):
    """Vertragswert laut Standmitteilung; ein vorhandener Wert desselben Tages wird ersetzt."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    datum: date
    wert: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    notiz: Optional[str] = Field(None, max_length=500)


class TilgungsersatzWertRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    datum: date
    wert: float
    notiz: Optional[str] = None


class TilgungsersatzRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    darlehen_id: int
    kreditgeber: str
    art: TilgungsersatzArt
    anbieter: str
    vertragsnummer: Optional[str] = None
    beitrag: float
    turnus: Beitragsturnus
    beitrag_ab: date
    beitrag_bis: Optional[date] = None
    eingezahlt_vorher: float
    auszahlung_am: Optional[date] = None
    erwartete_auszahlung: Optional[float] = None
    notiz: Optional[str] = None
    eingezahlt: float = Field(description="Frühere und erfasste Beiträge abzüglich Erstattungen")
    ausgezahlt: float
    wert: Optional[float] = Field(None, description="Neuester Vertragswert bis heute; nach der Auszahlung 0")
    wert_am: Optional[date] = None
    zahlungen: list[TilgungsersatzZahlungRead]
    werte: list[TilgungsersatzWertRead]


class BeitraegeNachtragen(BaseModel):
    """Vereinbarte Beiträge ohne erfasste Zahlung nachtragen."""
    model_config = ConfigDict(extra="forbid")
    ab: date


class BeitraegeNachgetragen(BaseModel):
    angelegt: int
    summe: float
