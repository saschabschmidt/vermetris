from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from typing import List

from app.api.auth import admin_aenderung
from app.db import get_db
from app.services import dokumente as dokumente_service, objektaenderungen
from app.schemas import Immobilie as ImmobilieSchema, ImmobilieCreate, ImmobilieUpdate
from app.crud import immobilie as crud
from app.models import Immobilie as ImmobilieModel

from app.zugriff import bestand_lesen, nur_admin
from app.zugriff_bestand import aktuelle_objekte, objektfelder

router = APIRouter(prefix="/immobilien", tags=["immobilien"])


@router.get("/", dependencies=[bestand_lesen], response_model=List[ImmobilieSchema])
def list_immobilien(request: Request, skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    scope = aktuelle_objekte(request)
    objekte = crud.get_immobilien(db, skip=skip, limit=limit, sichtbare_objekte=scope)
    return objekte if scope is None else [objektfelder(objekt) for objekt in objekte]


@router.post("/", dependencies=[nur_admin], response_model=ImmobilieSchema, status_code=201)
def create_immobilie(payload: ImmobilieCreate, db: Session = Depends(get_db)):
    return crud.create_immobilie(db, payload)


@router.get("/{immobilie_id}", dependencies=[bestand_lesen], response_model=ImmobilieSchema)
def get_immobilie(immobilie_id: int, request: Request, db: Session = Depends(get_db)):
    scope = aktuelle_objekte(request)
    obj = crud.get_immobilie(db, immobilie_id, sichtbare_objekte=scope)
    if not obj:
        raise HTTPException(status_code=404, detail="Immobilie nicht gefunden.")
    return obj if scope is None else objektfelder(obj)


@router.patch("/{immobilie_id}", dependencies=[nur_admin], response_model=ImmobilieSchema)
def update_immobilie(immobilie_id: int, payload: ImmobilieUpdate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    obj = crud.get_immobilie(db, immobilie_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Immobilie nicht gefunden.")
    daten = payload.model_dump(exclude_unset=True)
    if not objektaenderungen.direkt_pflegbar(db, obj, daten):
        raise HTTPException(409, "Objektweite Stammdatenänderung mit einem freigegebenen Beleg zur Bestätigung einreichen.")
    if "titelbild_dokument_id" in daten:
        dokumente_service.titelbild_pruefen(db, "immobilie", immobilie_id, payload.titelbild_dokument_id)
    return crud.update_immobilie(db, obj, payload)


@router.delete("/{immobilie_id}", dependencies=[nur_admin], status_code=204)
def delete_immobilie(immobilie_id: int, db: Session = Depends(get_db)):
    obj = crud.get_immobilie(db, immobilie_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Immobilie nicht gefunden.")
    dokumente_service.loeschen_verhindern_wenn_dokumente(db, "immobilie", immobilie_id)
    crud.remove_immobilie(db, obj)
