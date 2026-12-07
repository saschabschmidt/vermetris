"""Anmietung zur Untervermietung: Hauptmietverträge über
Einheiten, die der Nutzer nicht besitzt und weitervermietet. Nur Admin."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import Anmietung, AnmietungEinheit, Einheit
from app.schemas import AnmietungIn, AnmietungRead
from app.services import anmietung as svc
from app.zugriff import nur_admin

router = APIRouter(prefix="/anmietungen", tags=["anmietungen"])


def _hole(db: Session, anmietung_id: int) -> Anmietung:
    a = db.get(Anmietung, anmietung_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Anmietung nicht gefunden.")
    return a


@router.get("", dependencies=[nur_admin], response_model=List[AnmietungRead])
def liste(einheit_id: Optional[int] = None, immobilie_id: Optional[int] = None, db: Session = Depends(get_db)):
    q = db.query(Anmietung).options(selectinload(Anmietung.einheiten).selectinload(AnmietungEinheit.einheit).selectinload(Einheit.erwerb))
    if einheit_id is not None:
        q = q.filter(Anmietung.einheiten.any(AnmietungEinheit.einheit_id == einheit_id))
    if immobilie_id is not None:
        q = q.filter(Anmietung.einheiten.any(AnmietungEinheit.einheit.has(Einheit.immobilie_id == immobilie_id)))
    return [svc.lesen(a) for a in q.order_by(Anmietung.beginn.desc(), Anmietung.id.desc())]


def _speichern(db: Session, a: Anmietung, payload: AnmietungIn) -> dict:
    try:
        svc.speichern(db, a, payload.model_dump(exclude={"einheiten"}),
                      [(x.einheit_id, x.ende) for x in payload.einheiten])
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(a)
    return svc.lesen(a)


@router.post("", dependencies=[nur_admin], response_model=AnmietungRead, status_code=201)
def anlegen(payload: AnmietungIn, db: Session = Depends(get_db)):
    return _speichern(db, Anmietung(), payload)


@router.put("/{anmietung_id}", dependencies=[nur_admin], response_model=AnmietungRead)
def aendern(anmietung_id: int, payload: AnmietungIn, db: Session = Depends(get_db)):
    return _speichern(db, _hole(db, anmietung_id), payload)


@router.delete("/{anmietung_id}", dependencies=[nur_admin], status_code=204)
def loeschen(anmietung_id: int, db: Session = Depends(get_db)):
    db.delete(_hole(db, anmietung_id))
    db.commit()
