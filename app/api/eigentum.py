from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from typing import List, Optional

from app.db import get_db
from app.api.auth import admin_aenderung
from app.schemas import (
    Eigentuemer as EigentuemerSchema,
    EigentuemerCreate, EigentuemerUpdate,
    EigentumsAnteil as AnteilSchema,
    EigentumsAnteilCreate, EigentumsAnteilUpdate,
    EigentuemerAuswertung,
    EigentuemerAbrechnung,
    ErwerbsEigentumSpeichern,
)
from app.crud import eigentum as crud
from app.crud._common import commit_or_rollback
from app.models import Einheit as EinheitModel
from app.models_extensions import EigentumsAnteil as AnteilModel
from app.services import anschaffungspruefung, erwerb_eigentum
from app.services.eigentum import Regelverstoss, anteil_hinzufuegen, anteil_lesen

from app.zugriff import nur_admin

router = APIRouter(prefix="/eigentum", tags=["eigentum"])


# --- Eigentümer ---

@router.get("/eigentuemer", dependencies=[nur_admin], response_model=List[EigentuemerSchema])
def list_eigentuemer(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return crud.get_eigentuemer(db, skip=skip, limit=limit)


@router.post("/eigentuemer", dependencies=[nur_admin], response_model=EigentuemerSchema)
def create_eigentuemer(payload: EigentuemerCreate, db: Session = Depends(get_db)):
    return crud.create_eigentuemer(db, payload)


@router.get("/eigentuemer/{eigentuemer_id}", dependencies=[nur_admin], response_model=EigentuemerSchema)
def get_eigentuemer(eigentuemer_id: int, db: Session = Depends(get_db)):
    obj = crud.get_eigentuemer_by_id(db, eigentuemer_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Eigentümer nicht gefunden.")
    return obj


@router.patch("/eigentuemer/{eigentuemer_id}", dependencies=[nur_admin], response_model=EigentuemerSchema)
def update_eigentuemer(eigentuemer_id: int, payload: EigentuemerUpdate, db: Session = Depends(get_db)):
    obj = crud.get_eigentuemer_by_id(db, eigentuemer_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Eigentümer nicht gefunden.")
    return crud.update_eigentuemer(db, obj, payload)


@router.delete("/eigentuemer/{eigentuemer_id}", dependencies=[nur_admin], status_code=204)
def delete_eigentuemer(eigentuemer_id: int, db: Session = Depends(get_db)):
    obj = crud.get_eigentuemer_by_id(db, eigentuemer_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Eigentümer nicht gefunden.")
    crud.remove_eigentuemer(db, obj)


# --- Eigentumsanteile je Einheit ---

def _bruch(text: str):
    from app.services.eigentum import Regelverstoss, bruch_parsen

    try:
        return bruch_parsen(text)
    except Regelverstoss as fehler:
        raise HTTPException(status_code=422, detail=str(fehler))


def _regeln(db: Session, einheit_id: int, eigentuemer_id: int, z: int, n: int, ab, bis, ignorieren=None) -> None:
    from app.services.eigentum import Regelverstoss, pruefen

    try:
        pruefen(db, einheit_id, eigentuemer_id, z, n, ab, bis, ignorieren)
    except Regelverstoss as fehler:
        raise HTTPException(status_code=422, detail=str(fehler))


@router.get("/immobilien/{immobilie_id}/anteile", dependencies=[nur_admin], response_model=List[AnteilSchema])
def anteile_objekt(immobilie_id: int, db: Session = Depends(get_db)):
    """Eigentumsanteile aller Einheiten eines Objekts."""
    anteile = (db.query(AnteilModel).join(EinheitModel, EinheitModel.id == AnteilModel.einheit_id)
               .filter(EinheitModel.immobilie_id == immobilie_id).order_by(AnteilModel.einheit_id, AnteilModel.gueltig_ab, AnteilModel.id).all())
    return [anteil_lesen(a) for a in anteile]


@router.post("/erwerbe/{erwerb_id}/anteile", dependencies=[nur_admin], response_model=list[AnteilSchema])
def erwerbsanteile_speichern(erwerb_id: int, payload: ErwerbsEigentumSpeichern, request: Request,
                             db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    erwerb = anschaffungspruefung.erwerb_lesen(db, erwerb_id, sperren=True)
    try:
        anteile = erwerb_eigentum.speichern(db, erwerb, payload)
    except Regelverstoss as fehler:
        raise HTTPException(422, str(fehler)) from fehler
    commit_or_rollback(db)
    return [anteil_lesen(a) for a in anteile]


@router.post("/anteile", dependencies=[nur_admin], response_model=List[AnteilSchema], status_code=201)
def anteile_anlegen(payload: EigentumsAnteilCreate, request: Request, db: Session = Depends(get_db)):
    """Legt für jede ausgewählte Einheit einen Anteil an; alle oder keiner (Prüfung je Einheit)."""
    admin_aenderung(db, request)
    f = _bruch(payload.anteil)
    try:
        neu = [anteil_hinzufuegen(db, einheit_id, payload.eigentuemer_id, f,
                                 payload.gueltig_ab, payload.gueltig_bis, payload.erwerb_id)
               for einheit_id in dict.fromkeys(payload.einheit_ids)]
    except Regelverstoss as fehler:
        raise HTTPException(422, str(fehler)) from fehler
    commit_or_rollback(db)
    return [anteil_lesen(a) for a in neu]


@router.patch("/anteile/{anteil_id}", dependencies=[nur_admin], response_model=AnteilSchema)
def anteil_aendern(anteil_id: int, payload: EigentumsAnteilUpdate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    a = db.get(AnteilModel, anteil_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Eigentumsanteil nicht gefunden")
    daten = payload.model_dump(exclude_unset=True)
    z, n = a.zaehler, a.nenner
    if daten.get("anteil") is not None:
        f = _bruch(daten["anteil"])
        z, n = f.numerator, f.denominator
    ab = daten.get("gueltig_ab") or a.gueltig_ab
    bis = daten["gueltig_bis"] if "gueltig_bis" in daten else a.gueltig_bis
    _regeln(db, a.einheit_id, a.eigentuemer_id, z, n, ab, bis, ignorieren=a.id)
    a.zaehler, a.nenner, a.gueltig_ab, a.gueltig_bis = z, n, ab, bis
    commit_or_rollback(db)
    return anteil_lesen(a)


@router.delete("/anteile/{anteil_id}", dependencies=[nur_admin], status_code=204)
def anteil_loeschen(anteil_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    a = db.get(AnteilModel, anteil_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Eigentumsanteil nicht gefunden")
    db.delete(a)
    commit_or_rollback(db)


@router.get("/eigentuemer-auswertung", dependencies=[nur_admin], response_model=EigentuemerAuswertung, tags=["eigentum"])
def eigentuemer_auswertung(jahr: Optional[int] = None, db: Session = Depends(get_db)):
    """Einnahmen, Ausgaben, Cashflow und steuerliches Ergebnis je Eigentümer, anteilig und taggenau."""
    from datetime import date

    from app.services.eigentum import auswertung

    heute = date.today()
    return auswertung(db, jahr or heute.year, heute)


@router.get("/abrechnung", dependencies=[nur_admin], response_model=EigentuemerAbrechnung, tags=["eigentum"])
def eigentuemer_abrechnung(jahr: Optional[int] = None, db: Session = Depends(get_db)):
    """Wirtschaftliche Abrechnung je Eigentümer nach Leistungszeitraum: Mieten nach Leistungsmonat,
    Kosten mit Einheitsbezug an die Eigentümer der Einheit, sonst nach MEA. Rein lesend."""
    from datetime import date

    from app.services.abrechnung import abrechnung

    return abrechnung(db, jahr or date.today().year)
