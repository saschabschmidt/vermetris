"""Checkliste der Unterlagen für die Bank und Energieausweis am Haus."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import admin_aenderung
from app.api.banktabellen import Einheiten, _stichtag
from app.db import get_db
from app.models import Einheit, Erwerb, Immobilie
from app.models_bankunterlagen import Energieausweis, UnterlageAbwahl, UnterlageFrist
from app.services import bankcheckliste
from app.zugriff import nur_admin

router = APIRouter(tags=["banktabellen"], dependencies=[nur_admin])

Zieltyp = Literal["immobilie", "erwerb", "einheit"]
MODELLE: dict[str, type[Immobilie] | type[Erwerb] | type[Einheit]] = {"immobilie": Immobilie, "erwerb": Erwerb, "einheit": Einheit}


class ChecklistenDokument(BaseModel):
    id: int
    dateiname: str
    datum: date | None


class Ablageort(BaseModel):
    typ: Literal["immobilie", "erwerb", "einheit", "mietvertrag"]
    id: int
    name: str


class ChecklistenZeile(BaseModel):
    art: str
    titel: str
    ort_typ: Zieltyp
    ort_id: int
    ort: str
    immobilie_id: int
    objekt: str
    status: Literal["vorhanden", "veraltet", "fehlt"]
    aktiv: bool  # False = als nicht benötigt abgewählt
    datum: date | None
    text: str | None
    personenbezogen: bool
    kategorie: str | None
    frist_monate: int | None
    dokumente: list[ChecklistenDokument]
    ablageorte: list[Ablageort]


class Unterlagencheckliste(BaseModel):
    stichtag: date
    fristen: dict[str, int]
    zeilen: list[ChecklistenZeile]
    hinweise: list[str]


@router.get("/bankunterlagen/checkliste", response_model=Unterlagencheckliste)
def checkliste(response: Response, stichtag: Annotated[date | None, Query()] = None, einheit_ids: Einheiten = None, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return Unterlagencheckliste.model_validate(bankcheckliste.berechnen(db, _stichtag(stichtag), einheit_ids), from_attributes=True)


class BedarfIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    art: str
    ort_typ: Zieltyp
    ort_id: int
    benoetigt: bool


@router.put("/bankunterlagen/bedarf", status_code=204)
def bedarf_setzen(payload: BedarfIn, request: Request, db: Session = Depends(get_db)):
    """Eine Unterlage für ein Haus, einen Erwerb oder eine Einheit ab- oder wieder anwählen."""
    admin_aenderung(db, request)
    if payload.art not in bankcheckliste.ARTEN:
        raise HTTPException(422, "Unbekannte Unterlage.")
    if db.get(MODELLE[payload.ort_typ], payload.ort_id) is None:
        raise HTTPException(404, "Objekt, Erwerb oder Einheit nicht gefunden.")
    ziel = {f"{payload.ort_typ}_id": payload.ort_id}
    vorhanden = db.scalar(select(UnterlageAbwahl).filter_by(art=payload.art, **ziel))
    if payload.benoetigt and vorhanden is not None:
        db.delete(vorhanden)
    elif not payload.benoetigt and vorhanden is None:
        db.add(UnterlageAbwahl(art=payload.art, **ziel))
    db.commit()


class FristIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monate: int = Field(ge=1, le=120)


@router.put("/bankunterlagen/fristen/{art}", status_code=204)
def frist_setzen(art: str, payload: FristIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    if art not in bankcheckliste.MIT_FRIST:
        raise HTTPException(404, "Für diese Unterlage gibt es keine Frist.")
    db.merge(UnterlageFrist(art=art, monate=payload.monate))
    db.commit()


Klasse = Literal["A+", "A", "B", "C", "D", "E", "F", "G", "H"]


class EnergieausweisDaten(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    art: Literal["bedarf", "verbrauch"] | None = None
    kennwert: Decimal | None = Field(default=None, gt=0, le=9999, decimal_places=2, description="Endenergie in kWh/(m²·a)")
    klasse: Klasse | None = None
    energietraeger: str | None = Field(default=None, max_length=100)
    ausgestellt_am: date | None = None
    gueltig_bis: date | None = None

    @model_validator(mode="after")
    def _zeitraum(self):
        if self.ausgestellt_am and self.gueltig_bis and self.gueltig_bis < self.ausgestellt_am:
            raise ValueError("„Gültig bis“ liegt vor dem Ausstellungsdatum.")
        return self


def _haus(db: Session, immobilie_id: int) -> None:
    if db.get(Immobilie, immobilie_id) is None:
        raise HTTPException(404, "Immobilie nicht gefunden.")


@router.get("/immobilien/{immobilie_id}/energieausweis", response_model=EnergieausweisDaten)
def energieausweis_lesen(immobilie_id: int, db: Session = Depends(get_db)):
    _haus(db, immobilie_id)
    return db.get(Energieausweis, immobilie_id) or EnergieausweisDaten()


@router.put("/immobilien/{immobilie_id}/energieausweis", response_model=EnergieausweisDaten)
def energieausweis_speichern(immobilie_id: int, payload: EnergieausweisDaten, request: Request, db: Session = Depends(get_db)):
    """Ersetzt die Angaben; sind alle leer, gibt es keinen Eintrag mehr."""
    admin_aenderung(db, request)
    _haus(db, immobilie_id)
    daten = payload.model_dump()
    daten["energietraeger"] = (daten["energietraeger"] or "").strip() or None
    vorhanden = db.get(Energieausweis, immobilie_id)
    if any(w is not None for w in daten.values()):
        vorhanden = db.merge(Energieausweis(immobilie_id=immobilie_id, **daten))
    elif vorhanden is not None:
        db.delete(vorhanden)
        vorhanden = None
    db.commit()
    return vorhanden or EnergieausweisDaten()
