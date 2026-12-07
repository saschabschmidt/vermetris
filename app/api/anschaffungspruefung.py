"""Admin-Prüfansicht am Erwerb, ohne Buchungswirkung."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.auth import admin_aenderung
from app.db import get_db
from app.schemas_anschaffungspruefung import (
    AnschaffungsgrundlageIn, AnschaffungspositionIn, AnschaffungspruefungRead, AnschaffungseinheitRead,
)
from app.services import anschaffungspruefung as service
from app.services.audit import protokollieren
from app.zugriff import nur_admin

router = APIRouter(prefix="/erwerbe/{erwerb_id}/anschaffungspruefung", tags=["anschaffungspruefung"])


@router.get("", dependencies=[nur_admin], response_model=list[AnschaffungseinheitRead])
def anschaffungseinheiten(erwerb_id: int, db: Session = Depends(get_db)):
    return service.einheiten(db, service.erwerb_lesen(db, erwerb_id))


@router.get("/{einheit_id}", dependencies=[nur_admin], response_model=AnschaffungspruefungRead)
def anschaffungspruefung_lesen(erwerb_id: int, einheit_id: int, db: Session = Depends(get_db)):
    return service.lesen(db, *service.kontext(db, erwerb_id, einheit_id))


@router.put("/{einheit_id}", dependencies=[nur_admin], response_model=AnschaffungspruefungRead)
def anschaffungsgrundlage_speichern(erwerb_id: int, einheit_id: int, payload: AnschaffungsgrundlageIn,
                                  request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    erwerb, einheit, pruefung = service.kontext(db, erwerb_id, einheit_id, schreiben=True)
    service.grundlage_speichern(db, erwerb, einheit, pruefung, payload)
    db.commit()
    return service.lesen(db, erwerb, einheit, pruefung)


@router.post("/{einheit_id}/positionen", dependencies=[nur_admin], response_model=AnschaffungspruefungRead, status_code=201)
def anschaffungsposition_anlegen(erwerb_id: int, einheit_id: int, payload: AnschaffungspositionIn,
                                request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    erwerb, einheit, pruefung = service.kontext(db, erwerb_id, einheit_id, schreiben=True)
    service.position_speichern(db, erwerb, einheit, pruefung, payload)
    db.commit()
    return service.lesen(db, erwerb, einheit, pruefung)


@router.put("/{einheit_id}/positionen/{position_id}", dependencies=[nur_admin], response_model=AnschaffungspruefungRead)
def anschaffungsposition_aendern(erwerb_id: int, einheit_id: int, position_id: int, payload: AnschaffungspositionIn,
                                request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    erwerb, einheit, pruefung = service.kontext(db, erwerb_id, einheit_id, schreiben=True)
    position = service.position_lesen(pruefung, position_id)
    service.position_speichern(db, erwerb, einheit, pruefung, payload, bisher=position)
    db.commit()
    return service.lesen(db, erwerb, einheit, pruefung)


@router.delete("/{einheit_id}/positionen/{position_id}", dependencies=[nur_admin], status_code=204)
def anschaffungsposition_entfernen(erwerb_id: int, einheit_id: int, position_id: int, request: Request,
                                  db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    _, _, pruefung = service.kontext(db, erwerb_id, einheit_id, schreiben=True)
    position = service.position_lesen(pruefung, position_id)
    protokollieren(db, position, "entfernt", "Position aus der 15-%-Prüfung entfernt.")
    db.delete(position)
    db.commit()
