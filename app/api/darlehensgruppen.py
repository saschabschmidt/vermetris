"""Darlehensgruppe: ein Bankdarlehen für mehrere Objekte, verteilt nach Mittelverwendung."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import admin_aenderung
from app.db import get_db
from app.models_darlehensgruppe import Darlehensgruppe
from app.schemas_darlehensgruppe import (
    AufteilungRead,
    DarlehensgruppeRead,
    DarlehensgruppeUpdate,
    DarlehensgruppeZusammenfassen,
    GruppenabloesungIn,
    GruppenabloesungRead,
    GruppendarlehenCreate,
    GruppenrateIn,
    GruppensondertilgungIn,
    GruppenvorschlagRead,
)
from app.services import darlehensgruppen as dg
from app.zugriff import nur_admin

router = APIRouter(prefix="/finanzierung/darlehensgruppen", tags=["finanzierung"])


def _mitglieder(payload) -> list[tuple[int, Decimal | None]]:
    return [(m.darlehen_id, m.mittelverwendung) for m in payload]


@router.get("", dependencies=[nur_admin], response_model=list[DarlehensgruppeRead])
def liste(db: Session = Depends(get_db)):
    return [dg.uebersicht(db, g) for g in db.scalars(select(Darlehensgruppe).order_by(Darlehensgruppe.bezeichnung, Darlehensgruppe.id))]


@router.get("/vorschlaege", dependencies=[nur_admin], response_model=list[GruppenvorschlagRead])
def vorschlaege(db: Session = Depends(get_db)):
    """Vorhandene Darlehen, die vermutlich zu einem Vertrag gehören (Bestandsumzug ohne Neueingabe)."""
    return dg.vorschlaege(db)


@router.post("", dependencies=[nur_admin], response_model=DarlehensgruppeRead, status_code=201)
def zusammenfassen(payload: DarlehensgruppeZusammenfassen, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    gruppe = dg.zusammenfassen(db, bezeichnung=payload.bezeichnung, kreditgeber=payload.kreditgeber, notiz=payload.notiz,
                               mitglieder=_mitglieder(payload.mitglieder), dokument_id=payload.dokument_id)
    db.commit()
    return dg.uebersicht(db, gruppe)


@router.post("/neu", dependencies=[nur_admin], response_model=DarlehensgruppeRead, status_code=201)
def neu_anlegen(payload: GruppendarlehenCreate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    basis = payload.model_dump(exclude={"bezeichnung", "notiz", "verwendungen", "dokument_id"})
    verwendungen = [dg.Verwendung(immobilie_id=v.immobilie_id, mittelverwendung=v.mittelverwendung, einheit_ids=v.einheit_ids,
                                  erwerb_id=v.erwerb_id) for v in payload.verwendungen]
    gruppe = dg.neu_anlegen(db, bezeichnung=payload.bezeichnung, notiz=payload.notiz, basis=basis, verwendungen=verwendungen,
                            dokument_id=payload.dokument_id)
    db.commit()
    return dg.uebersicht(db, gruppe)


@router.get("/{gruppe_id}", dependencies=[nur_admin], response_model=DarlehensgruppeRead)
def lesen(gruppe_id: int, db: Session = Depends(get_db)):
    return dg.uebersicht(db, dg.lesen(db, gruppe_id))


@router.patch("/{gruppe_id}", dependencies=[nur_admin], response_model=DarlehensgruppeRead)
def aendern(gruppe_id: int, payload: DarlehensgruppeUpdate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    gruppe = dg.lesen(db, gruppe_id, sperren=True)
    gesetzt = payload.model_fields_set
    dg.aendern(db, gruppe, bezeichnung=payload.bezeichnung, kreditgeber=payload.kreditgeber, notiz=payload.notiz,
               notiz_gesetzt="notiz" in gesetzt,
               mitglieder=_mitglieder(payload.mitglieder) if payload.mitglieder is not None else None,
               dokument_id=payload.dokument_id, dokument_gesetzt="dokument_id" in gesetzt)
    db.commit()
    return dg.uebersicht(db, gruppe)


@router.delete("/{gruppe_id}", dependencies=[nur_admin], status_code=204)
def aufloesen(gruppe_id: int, request: Request, db: Session = Depends(get_db)):
    """Gruppe auflösen; Teildarlehen und alle Buchungen bleiben erhalten."""
    admin_aenderung(db, request)
    dg.aufloesen(db, dg.lesen(db, gruppe_id, sperren=True))
    db.commit()


@router.post("/{gruppe_id}/raten", dependencies=[nur_admin], response_model=AufteilungRead, status_code=201)
def rate_erfassen(gruppe_id: int, payload: GruppenrateIn, request: Request, db: Session = Depends(get_db)):
    """Rate von Hand erfassen; Vermetris legt je Teildarlehen eine Ist-Zahlung an."""
    admin_aenderung(db, request)
    gruppe = dg.lesen(db, gruppe_id, sperren=True)
    zahlungen, aufteilung = dg.rate_erfassen(db, gruppe, datum=payload.datum, betrag=payload.betrag,
                                              ratenmonat=payload.ratenmonat, notiz=payload.notiz)
    db.commit()
    return {"grundlage": aufteilung.grundlage, "hinweise": aufteilung.hinweise,
            "teile": [{"darlehen_id": z.darlehen_id, "betrag": float(z.betrag), "id": z.id} for z in zahlungen]}


@router.get("/{gruppe_id}/raten/vorschau", dependencies=[nur_admin], response_model=AufteilungRead)
def rate_vorschau(gruppe_id: int, datum: date, betrag: Decimal = Query(gt=0, max_digits=12, decimal_places=2),
                  ratenmonat: Optional[date] = None, db: Session = Depends(get_db)):
    """Aufteilung einer Rate zeigen, ohne zu speichern (auch für den Bankabgleich)."""
    aufteilung = dg.rate_aufteilen(dg.lesen(db, gruppe_id), betrag, datum, ratenmonat)
    return {"grundlage": aufteilung.grundlage, "hinweise": aufteilung.hinweise,
            "teile": [{"darlehen_id": k, "betrag": float(v)} for k, v in aufteilung.teile.items()]}


@router.post("/{gruppe_id}/sondertilgungen", dependencies=[nur_admin], response_model=AufteilungRead, status_code=201)
def sondertilgung_erfassen(gruppe_id: int, payload: GruppensondertilgungIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    gruppe = dg.lesen(db, gruppe_id, sperren=True)
    neu = dg.sondertilgung_erfassen(db, gruppe, datum=payload.datum, betrag=payload.betrag, quelle=payload.quelle)
    db.commit()
    return {"grundlage": "quote", "teile": [{"darlehen_id": s.darlehen_id, "betrag": float(s.betrag), "id": s.id} for s in neu]}


@router.post("/{gruppe_id}/abloesung/vorschau", dependencies=[nur_admin], response_model=GruppenabloesungRead)
def abloesung_vorschau(gruppe_id: int, payload: GruppenabloesungIn, db: Session = Depends(get_db)):
    return dg.abloesung_vorschau(dg.lesen(db, gruppe_id), datum=payload.datum, bankbetrag=payload.bankbetrag)


@router.post("/{gruppe_id}/abloesung", dependencies=[nur_admin], response_model=GruppenabloesungRead, status_code=201)
def abloesung_buchen(gruppe_id: int, payload: GruppenabloesungIn, request: Request, db: Session = Depends(get_db)):
    """Ablösung: je Teildarlehen die Restschuld laut Plan als Sondertilgung zum Datum."""
    admin_aenderung(db, request)
    gruppe = dg.lesen(db, gruppe_id, sperren=True)
    _, vorschau = dg.abloesung_buchen(db, gruppe, datum=payload.datum, bankbetrag=payload.bankbetrag, quelle=payload.quelle)
    db.commit()
    return {**vorschau, "gebucht": True}
