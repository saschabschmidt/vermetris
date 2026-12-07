"""Benutzerverwaltung für die Admin-Rolle."""
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import security
from app.api.auth import admin_aenderung, aktuelle_sitzung
from app.db import get_db
from app.models_auth import Benutzer, BenutzerEigentuemer
from app.models_extensions import Eigentuemer
from app.services import benutzer
from app.services.audit import sicherheit_protokollieren

from app.zugriff import nur_admin

router = APIRouter(prefix="/benutzer", tags=["benutzer"])


class BenutzerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login: str = Field(min_length=1, max_length=128)
    anzeigename: str = Field(min_length=1, max_length=128)


class RollenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rolle: Literal["admin", "eigentuemer"]


class BenutzerAnlegenIn(BenutzerIn):
    rolle: Literal["admin", "eigentuemer"] = "admin"


class ZuordnungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eigentuemer_id: int
    gueltig_ab: date
    gueltig_bis: date | None = None
    daten_ab: date | None = None
    daten_bis: date | None = None

    @model_validator(mode="after")
    def zeitraeume_pruefen(self):
        if self.gueltig_bis is not None and self.gueltig_bis < self.gueltig_ab:
            raise ValueError("Die Gültigkeit endet vor ihrem Beginn.")
        if self.daten_bis is not None and self.daten_ab is not None and self.daten_bis < self.daten_ab:
            raise ValueError("Der Datenzeitraum endet vor seinem Beginn.")
        return self


class ZuordnungOut(ZuordnungIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    benutzer_id: int
    widerrufen_am: datetime | None


class BenutzerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    login: str
    anzeigename: str
    aktiv: bool
    muss_passwort_aendern: bool
    gesperrt_bis: datetime | None
    letzter_login: datetime | None
    rollen: list[str]


class RuecksetzungOut(BaseModel):
    benutzer_id: int
    token: str
    gueltig_bis: datetime


def _konto(db: Session, benutzer_id: int) -> Benutzer:
    konto = db.get(Benutzer, benutzer_id)
    if konto is None:
        raise HTTPException(404, "Benutzerkonto nicht gefunden.")
    return konto


def _ausgabe(db: Session, konto: Benutzer) -> BenutzerOut:
    feldwerte = {feld: getattr(konto, feld) for feld in BenutzerOut.model_fields if feld != "rollen"}
    return BenutzerOut(**feldwerte, rollen=sorted(security.aktive_rollen(db, konto.id)))


@router.get("", dependencies=[nur_admin], response_model=list[BenutzerOut])
def liste(request: Request, db: Session = Depends(get_db)):
    aktuelle_sitzung(request, db)
    return [_ausgabe(db, konto) for konto in db.scalars(select(Benutzer).order_by(Benutzer.login_schluessel))]


@router.post("", dependencies=[nur_admin], status_code=201, response_model=RuecksetzungOut)
def anlegen(payload: BenutzerAnlegenIn, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    try:
        konto = benutzer.anlegen(db, payload.login, payload.anzeigename, rolle=payload.rolle)
    except benutzer.BenutzerKonflikt as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    sicherheit_protokollieren(db, "konto_angelegt", ziel=konto.id, akteur=akteur)
    sicherheit_protokollieren(db, f"rolle_{payload.rolle}_zugeordnet", ziel=konto.id, akteur=akteur)
    token, ablauf = benutzer.ruecksetzung_erteilen(db, konto, akteur)
    antwort = RuecksetzungOut(benutzer_id=konto.id, token=token, gueltig_bis=ablauf)
    db.commit()
    return antwort


@router.put("/{benutzer_id}", dependencies=[nur_admin], response_model=BenutzerOut)
def aendern(benutzer_id: int, payload: BenutzerIn, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    konto = _konto(db, benutzer_id)
    try:
        schluessel = security.login_validieren(payload.login)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    name = payload.anzeigename.strip()
    if not name:
        raise HTTPException(422, "Der Anzeigename darf nicht leer sein.")
    belegt = db.scalar(select(Benutzer.id).where(Benutzer.login_schluessel == schluessel, Benutzer.id != konto.id))
    if belegt is not None:
        raise HTTPException(409, "Dieser Benutzername ist bereits vergeben.")
    if konto.login != payload.login.strip():
        benutzer.entsperren(db, konto)
        benutzer.widerrufen(db, benutzer_id=konto.id)
    konto.login = payload.login.strip()
    konto.login_schluessel = schluessel
    konto.anzeigename = name
    konto.geaendert_am = security.utc_now()
    sicherheit_protokollieren(db, "konto_geaendert", ziel=konto.id, akteur=akteur)
    antwort = _ausgabe(db, konto)
    db.commit()
    return antwort


@router.post("/{benutzer_id}/deaktivieren", dependencies=[nur_admin], status_code=204)
def deaktivieren(benutzer_id: int, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    try:
        benutzer.deaktivieren(db, _konto(db, benutzer_id), akteur)
    except benutzer.BenutzerKonflikt as exc:
        raise HTTPException(409, str(exc)) from None
    db.commit()


@router.post("/{benutzer_id}/entsperren", dependencies=[nur_admin], status_code=204)
def entsperren(benutzer_id: int, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    benutzer.entsperren(db, _konto(db, benutzer_id))
    sicherheit_protokollieren(db, "konto_entsperrt", ziel=benutzer_id, akteur=akteur)
    db.commit()


@router.post("/{benutzer_id}/ruecksetzung", dependencies=[nur_admin], response_model=RuecksetzungOut)
def ruecksetzen(benutzer_id: int, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    if akteur == benutzer_id:
        raise HTTPException(409, "Eigenes Passwort ändern oder den CLI-Notfallweg verwenden.")
    try:
        token, ablauf = benutzer.ruecksetzung_erteilen(db, _konto(db, benutzer_id), akteur)
    except benutzer.BenutzerKonflikt as exc:
        raise HTTPException(409, str(exc)) from None
    db.commit()
    return RuecksetzungOut(benutzer_id=benutzer_id, token=token, gueltig_bis=ablauf)


@router.post("/{benutzer_id}/sitzungen/beenden", dependencies=[nur_admin], status_code=204)
def sitzungen_beenden(benutzer_id: int, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    konto = _konto(db, benutzer_id)
    benutzer.widerrufen(db, benutzer_id=konto.id)
    sicherheit_protokollieren(db, "sitzungen_widerrufen", ziel=konto.id, akteur=akteur)
    db.commit()


@router.put("/{benutzer_id}/rolle", dependencies=[nur_admin], status_code=204)
def rolle_setzen(benutzer_id: int, payload: RollenIn, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    try:
        benutzer.rolle_setzen(db, _konto(db, benutzer_id), payload.rolle, akteur)
    except benutzer.BenutzerKonflikt as exc:
        raise HTTPException(409, str(exc)) from None
    db.commit()


@router.get("/{benutzer_id}/eigentuemer", dependencies=[nur_admin], response_model=list[ZuordnungOut])
def zuordnungen(benutzer_id: int, db: Session = Depends(get_db)):
    _konto(db, benutzer_id)
    return db.scalars(select(BenutzerEigentuemer).where(
        BenutzerEigentuemer.benutzer_id == benutzer_id,
    ).order_by(BenutzerEigentuemer.id)).all()


@router.post("/{benutzer_id}/eigentuemer", dependencies=[nur_admin], status_code=201, response_model=ZuordnungOut)
def zuordnung_anlegen(benutzer_id: int, payload: ZuordnungIn, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    konto = _konto(db, benutzer_id)
    if not konto.aktiv or "eigentuemer" not in security.aktive_rollen(db, benutzer_id):
        raise HTTPException(409, "Das Konto benötigt die aktive Eigentümerrolle.")
    if db.get(Eigentuemer, payload.eigentuemer_id) is None:
        raise HTTPException(404, "Eigentümer nicht gefunden.")
    zuordnung = BenutzerEigentuemer(benutzer_id=benutzer_id, **payload.model_dump())
    db.add(zuordnung)
    benutzer.widerrufen(db, benutzer_id=benutzer_id)
    sicherheit_protokollieren(db, "eigentuemer_zugeordnet", ziel=benutzer_id, akteur=akteur)
    db.flush()
    antwort = ZuordnungOut.model_validate(zuordnung)
    db.commit()
    return antwort


@router.post("/{benutzer_id}/eigentuemer/{zuordnung_id}/widerrufen", dependencies=[nur_admin], status_code=204)
def zuordnung_widerrufen(benutzer_id: int, zuordnung_id: int, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    zuordnung = db.scalar(select(BenutzerEigentuemer).where(
        BenutzerEigentuemer.id == zuordnung_id, BenutzerEigentuemer.benutzer_id == benutzer_id,
    ))
    if zuordnung is None:
        raise HTTPException(404, "Eigentümerzuordnung nicht gefunden.")
    if zuordnung.widerrufen_am is None:
        zuordnung.widerrufen_am = security.utc_now()
        benutzer.widerrufen(db, benutzer_id=benutzer_id)
        sicherheit_protokollieren(db, "eigentuemer_widerrufen", ziel=benutzer_id, akteur=akteur)
    db.commit()
