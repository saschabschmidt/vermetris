"""Vertraglich vorgesehenes Empfangskonto der Miete mit Gültigkeit (Banktabelle 2, 30.11.2026).

Die Banktabelle nimmt ausschließlich dieses Konto. Vermetris leitet es nicht aus Bankumsätzen,
Kontoinhabern oder dem zuletzt genutzten Konto ab.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.auth import admin_aenderung
from app.db import get_db
from app.models import Mietvertrag
from app.models_extensions import Bankkonto, MietvertragEmpfangskonto
from app.zugriff import nur_admin

router = APIRouter(prefix="/miete/vertraege/{vertrag_id}/empfangskonten", tags=["miete"], dependencies=[nur_admin])


class EmpfangskontoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bankkonto_id: int
    gueltig_ab: date
    gueltig_bis: date | None = None

    @model_validator(mode="after")
    def zeitraum(self) -> "EmpfangskontoIn":
        if self.gueltig_bis is not None and self.gueltig_bis < self.gueltig_ab:
            raise ValueError("Das Ende liegt vor dem Beginn.")
        return self


class EmpfangskontoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    bankkonto_id: int
    bankkonto_name: str
    gueltig_ab: date
    gueltig_bis: date | None


def _ausgabe(z: MietvertragEmpfangskonto) -> EmpfangskontoOut:
    return EmpfangskontoOut(id=z.id, bankkonto_id=z.bankkonto_id, bankkonto_name=z.bankkonto.name,
                            gueltig_ab=z.gueltig_ab, gueltig_bis=z.gueltig_bis)


def _vertrag(db: Session, vertrag_id: int) -> Mietvertrag:
    vertrag = db.get(Mietvertrag, vertrag_id)
    if vertrag is None:
        raise HTTPException(404, "Mietvertrag nicht gefunden.")
    return vertrag


def _pruefen(db: Session, vertrag: Mietvertrag, payload: EmpfangskontoIn, ausser: int | None = None) -> None:
    if db.get(Bankkonto, payload.bankkonto_id) is None:
        raise HTTPException(422, "Bankkonto nicht gefunden.")
    if payload.gueltig_ab < vertrag.startdatum or (
        vertrag.enddatum is not None and (payload.gueltig_ab > vertrag.enddatum
                                          or (payload.gueltig_bis is not None and payload.gueltig_bis > vertrag.enddatum))
    ):
        raise HTTPException(422, "Der Zeitraum muss innerhalb der Vertragslaufzeit liegen.")
    ende = payload.gueltig_bis or date.max
    q = select(MietvertragEmpfangskonto.id).where(
        MietvertragEmpfangskonto.mietvertrag_id == vertrag.id,
        MietvertragEmpfangskonto.gueltig_ab <= ende,
        or_(MietvertragEmpfangskonto.gueltig_bis.is_(None), MietvertragEmpfangskonto.gueltig_bis >= payload.gueltig_ab),
    )
    if ausser is not None:
        q = q.where(MietvertragEmpfangskonto.id != ausser)
    if db.scalar(q.limit(1)) is not None:
        raise HTTPException(409, "Für diesen Zeitraum ist bereits ein Empfangskonto hinterlegt.")


def empfangskonto_am(db: Session, vertrag_id: int, tag: date) -> Bankkonto | None:
    z = db.scalar(select(MietvertragEmpfangskonto).where(
        MietvertragEmpfangskonto.mietvertrag_id == vertrag_id,
        MietvertragEmpfangskonto.gueltig_ab <= tag,
        or_(MietvertragEmpfangskonto.gueltig_bis.is_(None), MietvertragEmpfangskonto.gueltig_bis >= tag),
    ))
    return z.bankkonto if z is not None else None


@router.get("", response_model=list[EmpfangskontoOut])
def liste(vertrag_id: int, db: Session = Depends(get_db)):
    _vertrag(db, vertrag_id)
    zeilen = db.scalars(select(MietvertragEmpfangskonto).where(MietvertragEmpfangskonto.mietvertrag_id == vertrag_id)
                        .order_by(MietvertragEmpfangskonto.gueltig_ab))
    return [_ausgabe(z) for z in zeilen]


@router.post("", response_model=EmpfangskontoOut, status_code=201)
def anlegen(vertrag_id: int, payload: EmpfangskontoIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    vertrag = _vertrag(db, vertrag_id)
    _pruefen(db, vertrag, payload)
    z = MietvertragEmpfangskonto(mietvertrag_id=vertrag_id, **payload.model_dump())
    db.add(z)
    db.commit()
    db.refresh(z)
    return _ausgabe(z)


def _eintrag(db: Session, vertrag_id: int, eintrag_id: int) -> MietvertragEmpfangskonto:
    z = db.get(MietvertragEmpfangskonto, eintrag_id)
    if z is None or z.mietvertrag_id != vertrag_id:
        raise HTTPException(404, "Empfangskonto nicht gefunden.")
    return z


@router.put("/{eintrag_id}", response_model=EmpfangskontoOut)
def aendern(vertrag_id: int, eintrag_id: int, payload: EmpfangskontoIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    vertrag = _vertrag(db, vertrag_id)
    z = _eintrag(db, vertrag_id, eintrag_id)
    _pruefen(db, vertrag, payload, ausser=z.id)
    z.bankkonto_id, z.gueltig_ab, z.gueltig_bis = payload.bankkonto_id, payload.gueltig_ab, payload.gueltig_bis
    db.commit()
    db.refresh(z)
    return _ausgabe(z)


@router.delete("/{eintrag_id}", status_code=204)
def loeschen(vertrag_id: int, eintrag_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    db.delete(_eintrag(db, vertrag_id, eintrag_id))
    db.commit()
