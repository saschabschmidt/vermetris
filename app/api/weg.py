"""WEG-Jahresabrechnung je Einheit."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db, sqlite_schreibsperre
from app.schemas_weg import BuchenIn, WegAbrechnungIn, WegAbrechnungRead, WirtschaftsplanIn, WirtschaftsplanRead
from app.services import weg_abrechnung as service
from app.services import weg_buchungen
from app.services import wirtschaftsplan as plaene
from app.services.audit import protokollieren
from app.zugriff import nur_admin

router = APIRouter(tags=["weg"])


@router.get("/weg-abrechnungen", dependencies=[nur_admin], response_model=list[WegAbrechnungRead])
def liste(einheit_id: Annotated[list[int], Query()], db: Session = Depends(get_db)):
    if not 1 <= len(einheit_id) <= 50:
        raise HTTPException(status_code=422, detail="Bitte eine bis 50 Einheiten angeben.")
    return [service.lesen(db, a) for a in service.liste(db, einheit_id)]


@router.get("/weg-abrechnungen/{abrechnung_id}", dependencies=[nur_admin], response_model=WegAbrechnungRead)
def lesen(abrechnung_id: int, db: Session = Depends(get_db)):
    return service.lesen(db, service.laden(db, abrechnung_id))


@router.post("/weg-abrechnungen", dependencies=[nur_admin], response_model=WegAbrechnungRead, status_code=201)
def anlegen(payload: WegAbrechnungIn, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = service.speichern(db, payload)
    db.commit()
    db.refresh(a)
    return service.lesen(db, a)


@router.put("/weg-abrechnungen/{abrechnung_id}", dependencies=[nur_admin], response_model=WegAbrechnungRead)
def aendern(abrechnung_id: int, payload: WegAbrechnungIn, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = service.laden(db, abrechnung_id)
    protokollieren(db, a, "korrigiert", "WEG-Jahresabrechnung geändert", payload.model_dump(mode="json"))
    service.speichern(db, payload, a)
    db.commit()
    db.refresh(a)
    return service.lesen(db, a)


@router.delete("/weg-abrechnungen/{abrechnung_id}", dependencies=[nur_admin], status_code=204)
def loeschen(abrechnung_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    a = service.laden(db, abrechnung_id)
    protokollieren(db, a, "geloescht", "WEG-Jahresabrechnung gelöscht")
    db.delete(a)
    db.commit()


@router.get("/wirtschaftsplaene", dependencies=[nur_admin], response_model=list[WirtschaftsplanRead])
def plaene_liste(einheit_id: Annotated[list[int], Query()], db: Session = Depends(get_db)):
    if not 1 <= len(einheit_id) <= 50:
        raise HTTPException(status_code=422, detail="Bitte eine bis 50 Einheiten angeben.")
    return [plaene.lesen(db, p) for p in plaene.liste(db, einheit_id)]


@router.get("/wirtschaftsplaene/{plan_id}", dependencies=[nur_admin], response_model=WirtschaftsplanRead)
def plan_lesen(plan_id: int, db: Session = Depends(get_db)):
    return plaene.lesen(db, plaene.laden(db, plan_id))


@router.post("/wirtschaftsplaene", dependencies=[nur_admin], response_model=WirtschaftsplanRead, status_code=201)
def plan_anlegen(payload: WirtschaftsplanIn, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    p = plaene.anlegen(db, payload)
    db.commit()
    db.refresh(p)
    return plaene.lesen(db, p)


@router.put("/wirtschaftsplaene/{plan_id}", dependencies=[nur_admin], response_model=WirtschaftsplanRead)
def plan_aendern(plan_id: int, payload: WirtschaftsplanIn, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    p = plaene.laden(db, plan_id)
    protokollieren(db, p, "korrigiert", "Wirtschaftsplan geändert", payload.model_dump(mode="json"))
    plaene.aendern(db, p, payload)
    db.commit()
    db.refresh(p)
    return plaene.lesen(db, p)


@router.delete("/wirtschaftsplaene/{plan_id}", dependencies=[nur_admin], status_code=204)
def plan_loeschen(plan_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    p = plaene.laden(db, plan_id)
    protokollieren(db, p, "geloescht", "Wirtschaftsplan gelöscht")
    plaene.loeschen(db, p)
    db.commit()


@router.post("/weg-abrechnungen/{abrechnung_id}/spitze-buchen", dependencies=[nur_admin], response_model=WegAbrechnungRead)
def spitze_buchen(abrechnung_id: int, payload: BuchenIn, db: Session = Depends(get_db)):
    """Abrechnungsspitze als Ausgabe (Nachzahlung oder Erstattung an die WEG) anlegen."""
    sqlite_schreibsperre(db)
    a = service.laden(db, abrechnung_id)
    weg_buchungen.spitze_buchen(db, a, payload.datum)
    db.commit()
    db.refresh(a)
    return service.lesen(db, a)


@router.post("/wirtschaftsplaene/{plan_id}/ausgleich-buchen", dependencies=[nur_admin], response_model=WirtschaftsplanRead)
def ausgleich_buchen(plan_id: int, payload: BuchenIn, db: Session = Depends(get_db)):
    """Ausgleich für die zum alten Betrag erfassten Monate als Ausgabe anlegen."""
    sqlite_schreibsperre(db)
    p = plaene.laden(db, plan_id)
    weg_buchungen.ausgleich_buchen(db, p, payload.datum)
    db.commit()
    db.refresh(p)
    return plaene.lesen(db, p)


@router.post("/wirtschaftsplaene/{plan_id}/serie-wiederherstellen", dependencies=[nur_admin], response_model=WirtschaftsplanRead)
def serie_wiederherstellen(plan_id: int, db: Session = Depends(get_db)):
    """Gelöschte Hausgeld-Serie aus dem Plan neu anlegen; erfasste Raten gehören danach wieder zu ihr."""
    sqlite_schreibsperre(db)
    p = plaene.laden(db, plan_id)
    protokollieren(db, p, "korrigiert", "Hausgeld-Serie wiederhergestellt")
    plaene.serie_wiederherstellen(db, p)
    db.commit()
    db.refresh(p)
    return plaene.lesen(db, p)
