"""Zeitlich belegte Kontoinhaber und lesender Zugriff auf deren Buchungstage."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app import security
from app.api.auth import admin_aenderung
from app.db import get_db
from app.models_auth import BankkontoInhaberschaft
from app.models_extensions import Bankkonto, BankUmsatz, BankZuordnung, Eigentuemer
from app.services.audit import sicherheit_protokollieren
from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_bank import bankkonto_sichtbar, sichtbare_umsaetze
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(tags=["bank"])


class KontoinhaberschaftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eigentuemer_id: int
    von: date
    bis: date | None = None
    grundlage: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class KontoinhaberschaftOut(KontoinhaberschaftIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    erstellt_am: datetime
    widerrufen_am: datetime | None


class EigenesBankkonto(BaseModel):
    id: int
    name: str | None
    umsaetze: int
    offen: int
    letzter_buchungstag: date | None


class EigenerBankumsatz(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    bankkonto_id: int
    buchungstag: date
    valuta: date | None
    betrag: Decimal
    saldo: Decimal | None
    waehrung: str
    gegenpartei: str | None
    gegen_iban: str | None
    verwendungszweck: str | None
    status: str


class EigeneBankzuordnung(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    ziel: str
    betrag: Decimal
    status: str


class EigenerBankumsatzDetail(EigenerBankumsatz):
    zuordnungen: list[EigeneBankzuordnung]


@router.get("/bankkonten/eigene", dependencies=[eigentuemer_lesen], response_model=list[EigenesBankkonto])
def eigene_bankkonten(request: Request, db: Session = Depends(get_db)):
    benutzer_id = eigentuemer_benutzer_id(request)
    summen = (
        sichtbare_umsaetze(db, benutzer_id)
        .with_entities(
            BankUmsatz.bankkonto_id,
            func.count(BankUmsatz.id).label("umsaetze"),
            func.sum(case((BankUmsatz.status == "offen", 1), else_=0)).label("offen"),
            func.max(BankUmsatz.buchungstag).label("letzter_buchungstag"),
        )
        .group_by(BankUmsatz.bankkonto_id).subquery()
    )
    q = select(
        Bankkonto.id,
        func.coalesce(summen.c.umsaetze, 0).label("umsaetze"),
        func.coalesce(summen.c.offen, 0).label("offen"),
        summen.c.letzter_buchungstag,
    ).outerjoin(summen, summen.c.bankkonto_id == Bankkonto.id)
    if benutzer_id is None:
        q = q.add_columns(Bankkonto.name)
    else:
        heute = bankkonto_sichtbar(benutzer_id, Bankkonto.id, zeitbasis.heute())
        q = q.where(or_(heute, summen.c.bankkonto_id.is_not(None))).add_columns(
            case((heute, Bankkonto.name), else_=None).label("name"),
        )
    return db.execute(q.order_by(Bankkonto.id)).mappings().all()


@router.get("/bankumsaetze/eigene", dependencies=[eigentuemer_lesen], response_model=list[EigenerBankumsatz])
def eigene_bankumsaetze(
    request: Request, bankkonto_id: int | None = None, von: date | None = None, bis: date | None = None,
    limit: int = Query(500, ge=1, le=5000), skip: int = Query(0, ge=0, le=2_147_483_647),
    db: Session = Depends(get_db),
):
    q = sichtbare_umsaetze(db, eigentuemer_benutzer_id(request))
    if bankkonto_id is not None:
        q = q.filter(BankUmsatz.bankkonto_id == bankkonto_id)
    if von is not None:
        q = q.filter(BankUmsatz.buchungstag >= von)
    if bis is not None:
        q = q.filter(BankUmsatz.buchungstag <= bis)
    return q.order_by(BankUmsatz.buchungstag.desc(), BankUmsatz.id.desc()).offset(skip).limit(limit).all()


@router.get("/bankumsaetze/eigene/{umsatz_id}", dependencies=[eigentuemer_lesen],
            response_model=EigenerBankumsatzDetail)
def eigener_bankumsatz(umsatz_id: int, request: Request, db: Session = Depends(get_db)):
    q = sichtbare_umsaetze(db, eigentuemer_benutzer_id(request))
    umsatz = q.filter(BankUmsatz.id == umsatz_id).one_or_none()
    if umsatz is None:
        raise HTTPException(404, "Bankumsatz nicht gefunden")
    zuordnungen = db.scalars(select(BankZuordnung).where(
        BankZuordnung.bankumsatz_id == umsatz.id,
    ).order_by(BankZuordnung.id)).all()
    return {**EigenerBankumsatz.model_validate(umsatz).model_dump(), "zuordnungen": zuordnungen}


@router.get("/bankkonten/{bankkonto_id}/inhaberschaften", dependencies=[nur_admin],
            response_model=list[KontoinhaberschaftOut])
def inhaberschaften(bankkonto_id: int, db: Session = Depends(get_db)):
    if db.get(Bankkonto, bankkonto_id) is None:
        raise HTTPException(404, "Bankkonto nicht gefunden")
    return db.scalars(select(BankkontoInhaberschaft).where(
        BankkontoInhaberschaft.bankkonto_id == bankkonto_id,
    ).order_by(BankkontoInhaberschaft.von, BankkontoInhaberschaft.id)).all()


@router.post("/bankkonten/{bankkonto_id}/inhaberschaften", dependencies=[nur_admin],
             response_model=KontoinhaberschaftOut, status_code=201)
def inhaberschaft_erfassen(
    bankkonto_id: int, payload: KontoinhaberschaftIn, request: Request, db: Session = Depends(get_db),
):
    akteur = admin_aenderung(db, request)
    if db.get(Bankkonto, bankkonto_id) is None:
        raise HTTPException(404, "Bankkonto nicht gefunden")
    if db.get(Eigentuemer, payload.eigentuemer_id) is None:
        raise HTTPException(422, "Unbekannter Kontoinhaber.")
    if payload.bis is not None and payload.bis < payload.von:
        raise HTTPException(422, "Das Ende der Kontoinhaberschaft liegt vor dem Beginn.")
    inhaber = BankkontoInhaberschaft(
        bankkonto_id=bankkonto_id, **payload.model_dump(), erteilt_von=akteur, erstellt_am=security.utc_now(),
    )
    db.add(inhaber)
    db.flush()
    sicherheit_protokollieren(db, "kontoinhaberschaft_erfasst", ziel=inhaber.id, akteur=akteur)
    antwort = KontoinhaberschaftOut.model_validate(inhaber)
    db.commit()
    return antwort


@router.post("/bankkonten/{bankkonto_id}/inhaberschaften/{inhaberschaft_id}/widerrufen",
             dependencies=[nur_admin], status_code=204)
def inhaberschaft_widerrufen(
    bankkonto_id: int, inhaberschaft_id: int, request: Request, db: Session = Depends(get_db),
):
    akteur = admin_aenderung(db, request)
    inhaber = db.get(BankkontoInhaberschaft, inhaberschaft_id)
    if inhaber is None or inhaber.bankkonto_id != bankkonto_id:
        raise HTTPException(404, "Kontoinhaberschaft nicht gefunden.")
    if inhaber.widerrufen_am is None:
        inhaber.widerrufen_am = security.utc_now()
        sicherheit_protokollieren(db, "kontoinhaberschaft_widerrufen", ziel=inhaber.id, akteur=akteur)
    db.commit()
