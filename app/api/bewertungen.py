"""Bewertungen je Objekt oder Einheit (5.1, 23.11.2026): Grundlage für Wertbasis und Beleihung."""
from datetime import date
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.models import Einheit, Immobilie
from app.models_extensions import Bewertung
from app.schemas import BewertungIn, BewertungMethode, BewertungRead

from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_bestand import aktuelle_objekte
from app.zugriff_bewertungen import sichtbare_bewertungen
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(prefix="/bewertungen", tags=["bewertungen"])


def _pruefen(db: Session, payload: BewertungIn) -> None:
    if db.get(Immobilie, payload.immobilie_id) is None:
        raise HTTPException(status_code=422, detail="Objekt nicht gefunden")
    if payload.einheit_id is not None:
        e = db.get(Einheit, payload.einheit_id)
        if e is None or e.immobilie_id != payload.immobilie_id:
            raise HTTPException(status_code=422, detail="Die Einheit gehört nicht zu diesem Objekt.")


def _hole(db: Session, bewertung_id: int) -> Bewertung:
    b = db.get(Bewertung, bewertung_id)
    if b is None:
        raise HTTPException(status_code=404, detail="Bewertung nicht gefunden")
    return b


class EigeneBewertung(BaseModel):
    id: int
    immobilie_id: int
    einheit_id: int | None
    objekt: str | None
    einheit: str | None
    datum: date
    methode: BewertungMethode | None
    betrag: Decimal


@router.get("/eigene", dependencies=[eigentuemer_lesen], response_model=list[EigeneBewertung])
def eigene_bewertungen(
    request: Request, von: date, bis: date, immobilie_id: int | None = None, einheit_id: int | None = None,
    db: Session = Depends(get_db),
):
    if von > bis or bis > zeitbasis.heute():
        raise HTTPException(422, "Der Zeitraum muss geordnet sein und spätestens heute enden.")
    q = sichtbare_bewertungen(db, eigentuemer_benutzer_id(request), aktuelle_objekte(request), von, bis)
    if immobilie_id is not None:
        q = q.where(Bewertung.immobilie_id == immobilie_id)
    if einheit_id is not None:
        q = q.where(Bewertung.einheit_id == einheit_id)
    return db.execute(q.order_by(Bewertung.datum.desc(), Bewertung.id.desc())).mappings().all()


@router.get("", dependencies=[nur_admin], response_model=List[BewertungRead])
def liste(immobilie_id: Optional[int] = None, einheit_id: Optional[int] = None, db: Session = Depends(get_db)):
    q = db.query(Bewertung)
    if immobilie_id is not None:
        q = q.filter(Bewertung.immobilie_id == immobilie_id)
    if einheit_id is not None:
        q = q.filter(Bewertung.einheit_id == einheit_id)
    return q.order_by(Bewertung.datum.desc(), Bewertung.id.desc()).all()


@router.post("", dependencies=[nur_admin], response_model=BewertungRead, status_code=201)
def anlegen(payload: BewertungIn, db: Session = Depends(get_db)):
    _pruefen(db, payload)
    b = Bewertung(**payload.model_dump())
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


@router.put("/{bewertung_id}", dependencies=[nur_admin], response_model=BewertungRead)
def aendern(bewertung_id: int, payload: BewertungIn, db: Session = Depends(get_db)):
    b = _hole(db, bewertung_id)
    _pruefen(db, payload)
    for k, v in payload.model_dump().items():
        setattr(b, k, v)
    db.commit()
    db.refresh(b)
    return b


@router.delete("/{bewertung_id}", dependencies=[nur_admin], status_code=204)
def loeschen(bewertung_id: int, db: Session = Depends(get_db)):
    db.delete(_hole(db, bewertung_id))
    db.commit()
