"""WEG-Jahresabrechnung je Einheit (15.12.2026)."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db, sqlite_schreibsperre
from app.schemas_weg import WegAbrechnungIn, WegAbrechnungRead
from app.services import weg_abrechnung as service
from app.services.audit import protokollieren
from app.zugriff import nur_admin

router = APIRouter(tags=["weg"])


@router.get("/weg-abrechnungen", dependencies=[nur_admin], response_model=list[WegAbrechnungRead])
def liste(einheit_id: Annotated[list[int], Query()], db: Session = Depends(get_db)):
    if not 1 <= len(einheit_id) <= 50:
        raise HTTPException(status_code=422, detail="Bitte eine bis 50 Einheiten angeben.")
    return [service.lesen(a) for a in service.liste(db, einheit_id)]


@router.get("/weg-abrechnungen/{abrechnung_id}", dependencies=[nur_admin], response_model=WegAbrechnungRead)
def lesen(abrechnung_id: int, db: Session = Depends(get_db)):
    return service.lesen(service.laden(db, abrechnung_id))


@router.post("/weg-abrechnungen", dependencies=[nur_admin], response_model=WegAbrechnungRead, status_code=201)
def anlegen(payload: WegAbrechnungIn, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = service.speichern(db, payload)
    db.commit()
    db.refresh(a)
    return service.lesen(a)


@router.put("/weg-abrechnungen/{abrechnung_id}", dependencies=[nur_admin], response_model=WegAbrechnungRead)
def aendern(abrechnung_id: int, payload: WegAbrechnungIn, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = service.laden(db, abrechnung_id)
    protokollieren(db, a, "korrigiert", "WEG-Jahresabrechnung geändert", payload.model_dump(mode="json"))
    service.speichern(db, payload, a)
    db.commit()
    db.refresh(a)
    return service.lesen(a)


@router.delete("/weg-abrechnungen/{abrechnung_id}", dependencies=[nur_admin], status_code=204)
def loeschen(abrechnung_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = service.laden(db, abrechnung_id)
    protokollieren(db, a, "geloescht", "WEG-Jahresabrechnung gelöscht")
    db.delete(a)
    db.commit()
