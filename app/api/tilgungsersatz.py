"""Tilgungsersatz am Darlehen: Verträge, Zahlungen und Vertragswerte."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.api.auth import admin_aenderung
from app.db import get_db
from app.geld import auf_cent
from app.models import Darlehen
from app.models_extensions import BankZuordnung
from app.models_tilgungsersatz import Tilgungsersatz, TilgungsersatzWert, TilgungsersatzZahlung
from app.schemas_tilgungsersatz import (
    BeitraegeNachgetragen,
    BeitraegeNachtragen,
    TilgungsersatzIn,
    TilgungsersatzRead,
    TilgungsersatzWertIn,
    TilgungsersatzZahlungIn,
)
from app.services import tilgungsersatz as te
from app.services.audit import protokollieren
from app.services.bankzuordnung import loeschen_verhindern
from app.zugriff import nur_admin

router = APIRouter(prefix="/finanzierung", tags=["finanzierung"], dependencies=[nur_admin])


def _vertrag(db: Session, vertrag_id: int) -> Tilgungsersatz:
    t = db.get(Tilgungsersatz, vertrag_id)
    if t is None:
        raise HTTPException(404, "Tilgungsersatz nicht gefunden.")
    return t


def _lesen(db: Session, vertraege: list[Tilgungsersatz]) -> list[dict]:
    ids = [z.id for t in vertraege for z in t.zahlungen]
    aus_bank = {z: u for z, u in db.query(BankZuordnung.tilgungsersatz_zahlung_id, BankZuordnung.bankumsatz_id).filter(
        BankZuordnung.tilgungsersatz_zahlung_id.in_(ids), BankZuordnung.status == "bestaetigt") if z is not None}
    return [te.lesen(t, aus_bank) for t in vertraege]


def _speichern(db: Session, t: Tilgungsersatz) -> dict:
    db.commit()
    db.expire(t)
    return _lesen(db, [t])[0]


@router.get("/tilgungsersatz", response_model=list[TilgungsersatzRead])
def liste(darlehen_id: int | None = None, db: Session = Depends(get_db)):
    q = select(Tilgungsersatz).options(selectinload(Tilgungsersatz.zahlungen), selectinload(Tilgungsersatz.werte),
                                       selectinload(Tilgungsersatz.darlehen)).order_by(Tilgungsersatz.id)
    if darlehen_id is not None:
        q = q.where(Tilgungsersatz.darlehen_id == darlehen_id)
    return _lesen(db, list(db.scalars(q)))


@router.post("/darlehen/{darlehen_id}/tilgungsersatz", response_model=TilgungsersatzRead, status_code=201)
def anlegen(darlehen_id: int, payload: TilgungsersatzIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    if db.get(Darlehen, darlehen_id) is None:
        raise HTTPException(404, "Darlehen nicht gefunden.")
    t = Tilgungsersatz(darlehen_id=darlehen_id, **payload.model_dump())
    db.add(t)
    return _speichern(db, t)


@router.put("/tilgungsersatz/{vertrag_id}", response_model=TilgungsersatzRead)
def aendern(vertrag_id: int, payload: TilgungsersatzIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    t = _vertrag(db, vertrag_id)
    for feld, wert in payload.model_dump().items():
        setattr(t, feld, wert)
    return _speichern(db, t)


@router.delete("/tilgungsersatz/{vertrag_id}", status_code=204)
def loeschen(vertrag_id: int, request: Request, db: Session = Depends(get_db)):
    """Löscht den Vertrag mit Zahlungen und Werten; aus der Bank gebuchte Zahlungen müssen vorher storniert sein."""
    admin_aenderung(db, request)
    t = _vertrag(db, vertrag_id)
    for z in t.zahlungen:
        loeschen_verhindern(db, tilgungsersatz_zahlung_id=z.id)
    for eintrag in (*t.zahlungen, *t.werte, t):
        protokollieren(db, eintrag, "geloescht", "Tilgungsersatz gelöscht")
    db.delete(t)
    db.commit()


@router.post("/tilgungsersatz/{vertrag_id}/zahlungen", response_model=TilgungsersatzRead, status_code=201)
def zahlung_anlegen(vertrag_id: int, payload: TilgungsersatzZahlungIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    t = _vertrag(db, vertrag_id)
    if payload.datum > zeitbasis.heute():
        raise HTTPException(422, "Bitte nur geleistete Zahlungen erfassen; künftige Beiträge ergeben sich aus dem Vertrag.")
    t.zahlungen.append(TilgungsersatzZahlung(**payload.model_dump()))
    return _speichern(db, t)


@router.post("/tilgungsersatz/{vertrag_id}/beitraege-nachtragen", response_model=BeitraegeNachgetragen)
def beitraege_nachtragen(vertrag_id: int, payload: BeitraegeNachtragen, request: Request, db: Session = Depends(get_db)):
    """Legt für vereinbarte Termine bis heute die Beiträge an, zu denen keine Zahlung erfasst ist."""
    admin_aenderung(db, request)
    t = _vertrag(db, vertrag_id)
    termine = te.fehlende_beitraege(t, payload.ab, zeitbasis.heute())
    t.zahlungen += [TilgungsersatzZahlung(datum=termin, art="beitrag", betrag=t.beitrag, notiz="Laut Vertrag nachgetragen") for termin in termine]
    summe = auf_cent(t.beitrag) * len(termine) if termine else Decimal(0)
    db.commit()
    return {"angelegt": len(termine), "summe": float(summe)}


@router.delete("/tilgungsersatz/zahlungen/{zahlung_id}", status_code=204)
def zahlung_loeschen(zahlung_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    z = db.get(TilgungsersatzZahlung, zahlung_id)
    if z is None:
        raise HTTPException(404, "Zahlung nicht gefunden.")
    loeschen_verhindern(db, tilgungsersatz_zahlung_id=z.id)
    protokollieren(db, z, "geloescht", "Zahlung zum Tilgungsersatz gelöscht")
    db.delete(z)
    db.commit()


@router.post("/tilgungsersatz/{vertrag_id}/werte", response_model=TilgungsersatzRead, status_code=201)
def wert_setzen(vertrag_id: int, payload: TilgungsersatzWertIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    t = _vertrag(db, vertrag_id)
    if payload.datum > zeitbasis.heute():
        raise HTTPException(422, "Der Stichtag des Vertragswerts liegt in der Zukunft.")
    vorhanden = next((w for w in t.werte if w.datum == payload.datum), None)
    if vorhanden is None:
        t.werte.append(TilgungsersatzWert(**payload.model_dump()))
    else:
        protokollieren(db, vorhanden, "korrigiert", "Vertragswert ersetzt", {"wert": str(payload.wert)})
        vorhanden.wert, vorhanden.notiz = payload.wert, payload.notiz
    return _speichern(db, t)


@router.delete("/tilgungsersatz/werte/{wert_id}", status_code=204)
def wert_loeschen(wert_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    w = db.get(TilgungsersatzWert, wert_id)
    if w is None:
        raise HTTPException(404, "Vertragswert nicht gefunden.")
    protokollieren(db, w, "geloescht", "Vertragswert gelöscht")
    db.delete(w)
    db.commit()
