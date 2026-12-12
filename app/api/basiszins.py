"""Basiszinssätze lesen, pflegen und bei der Deutschen Bundesbank abrufen."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas_mahnwesen import BasiszinsAbruf, BasiszinsAnsicht, BasiszinsEingabe
from app.services import basiszins
from app.zugriff import nur_admin

router = APIRouter(prefix="/zinsen/basiszins", tags=["basiszins"])


@router.get("", dependencies=[nur_admin], response_model=list[BasiszinsAnsicht])
def basiszinssaetze(db: Session = Depends(get_db)):
    return basiszins.liste(db)


@router.post("", dependencies=[nur_admin], response_model=BasiszinsAnsicht)
def basiszinssatz_speichern(eingabe: BasiszinsEingabe, db: Session = Depends(get_db)):
    try:
        return basiszins.manuell_speichern(db, eingabe.gueltig_ab, eingabe.satz)
    except basiszins.BasiszinsFehler as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/{gueltig_ab}", dependencies=[nur_admin], status_code=204)
def basiszinssatz_loeschen(gueltig_ab: date, db: Session = Depends(get_db)):
    try:
        basiszins.manuell_loeschen(db, gueltig_ab)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except basiszins.BasiszinsFehler as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/abrufen", dependencies=[nur_admin], response_model=BasiszinsAbruf)
def basiszinssaetze_abrufen(db: Session = Depends(get_db)):
    try:
        return basiszins.abrufen(db)
    except basiszins.BundesbankFehler as exc:
        raise HTTPException(502, str(exc)) from exc
