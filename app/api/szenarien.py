"""Szenarien: Prognose von Überschuss, Restschuld und Wert unter drei Sätzen von Annahmen."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas_szenarien import Szenarien, SzenarienAnfrage, SzenarienAnnahmen
from app.services import szenarien
from app.zugriff import nur_admin

router = APIRouter(prefix="/szenarien", tags=["szenarien"])


@router.get("/vorgaben", dependencies=[nur_admin], response_model=SzenarienAnnahmen)
def vorgaben_lesen():
    """Vorgabewerte aller Annahmen."""
    return szenarien.vorgaben()


@router.post("/berechnen", dependencies=[nur_admin], response_model=Szenarien)
def berechnen(anfrage: SzenarienAnfrage, db: Session = Depends(get_db)):
    """Rechnet die drei Szenarien; speichert nichts."""
    try:
        return szenarien.berechnen(db, jahre=anfrage.jahre, immobilie_id=anfrage.immobilie_id, einheit_id=anfrage.einheit_id,
                                   annahmen=anfrage.annahmen)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
