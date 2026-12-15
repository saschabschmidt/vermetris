"""Jahresbescheide mit explizitem Ratenplan."""


from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app import zeitbasis
from app.db import get_db
from app.models import Grundsteuerbescheid
from app.schemas_grundsteuer import (
    GrundsteuerAnlagevorschau, GrundsteuerbescheidAenderung, GrundsteuerbescheidAnlage, GrundsteuerbescheidDetail,
    GrundsteuerbescheidIn, GrundsteuerbescheidRead,
)
from app.services import grundsteuer
from app.zugriff import nur_admin

router = APIRouter(prefix="/grundsteuerbescheide", dependencies=[nur_admin], tags=["grundsteuer"])


@router.get("", response_model=list[GrundsteuerbescheidRead])
def liste(db: Session = Depends(get_db)):
    q = select(Grundsteuerbescheid).options(joinedload(Grundsteuerbescheid.vorlage)).order_by(
        Grundsteuerbescheid.leistung_von.desc(), Grundsteuerbescheid.vorlage_id.desc(),
    )
    return [grundsteuer.lesen(b) for b in db.scalars(q)]


@router.post("/vorschau", response_model=GrundsteuerAnlagevorschau)
def vorschau(payload: GrundsteuerbescheidIn, db: Session = Depends(get_db)):
    return grundsteuer.vorschau(db, payload)


@router.post("", response_model=GrundsteuerbescheidDetail, status_code=201)
def anlegen(payload: GrundsteuerbescheidAnlage, db: Session = Depends(get_db)):
    b = grundsteuer.anlegen(db, payload)
    ergebnis = grundsteuer.detail(db, b, zeitbasis.heute())
    db.commit()
    return ergebnis


@router.get("/{bescheid_id}", response_model=GrundsteuerbescheidDetail)
def detail(bescheid_id: int, db: Session = Depends(get_db)):
    b = db.get(Grundsteuerbescheid, bescheid_id)
    if b is None:
        raise HTTPException(404, "Grundsteuerbescheid nicht gefunden.")
    return grundsteuer.detail(db, b, zeitbasis.heute())


@router.put("/{bescheid_id}", response_model=GrundsteuerbescheidDetail)
def aendern(bescheid_id: int, payload: GrundsteuerbescheidAenderung, db: Session = Depends(get_db)):
    b = db.get(Grundsteuerbescheid, bescheid_id)
    if b is None:
        raise HTTPException(404, "Grundsteuerbescheid nicht gefunden.")
    grundsteuer.aendern(db, b, payload)
    ergebnis = grundsteuer.detail(db, b, zeitbasis.heute())
    db.commit()
    return ergebnis


@router.delete("/{bescheid_id}", status_code=204)
def loeschen(bescheid_id: int, db: Session = Depends(get_db)):
    b = db.get(Grundsteuerbescheid, bescheid_id)
    if b is None:
        raise HTTPException(404, "Grundsteuerbescheid nicht gefunden.")
    grundsteuer.loeschen(db, b)
    db.commit()
