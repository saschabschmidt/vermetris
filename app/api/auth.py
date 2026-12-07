"""Anmeldung, Passwortwechsel und Übersicht eigener Sitzungen."""
from __future__ import annotations

import ipaddress
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import betrieb, security
from app.db import get_db
from app.models_auth import Benutzer
from app.models_extensions import AuthSitzung
from app.services import benutzer, geheim, totp
from app.services.audit import sicherheit_protokollieren

from app.zugriff import eigenes_konto, oeffentlich, ruecksetzen_mit_token, totp_vorstufe

router = APIRouter(prefix="/auth", tags=["auth"])
Passwort = Annotated[str, Field(min_length=1, max_length=security.MAX_PASSWORD_LENGTH)]


def _client_ip(request: Request) -> str:
    """Verwende genau einen gültigen X-Real-IP-Wert vom konfigurierten Proxy."""
    peer = request.client.host if request.client else "unknown"
    if not betrieb.proxy_vertrauenswuerdig(peer):
        return peer
    werte = request.headers.getlist("x-real-ip")
    if len(werte) != 1 or "%" in werte[0]:
        return peer
    try:
        return str(ipaddress.ip_address(werte[0]))
    except ValueError:
        return peer


class LoginIn(BaseModel):
    benutzername: str = Field(min_length=1, max_length=128)
    passwort: Passwort
    zweiter_faktor: str | None = Field(None, max_length=64)


class TotpStatusOut(BaseModel):
    aktiv: bool
    einrichtung_moeglich: bool
    verfuegbare_codes: int


class TotpEinrichtungOut(BaseModel):
    schluessel: str
    gueltig_bis: datetime


class TotpEinrichtungIn(BaseModel):
    passwort: Passwort


class TotpBestaetigungIn(BaseModel):
    code: Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class TotpCodesIn(TotpBestaetigungIn):
    passwort: Passwort


class TotpCodesOut(BaseModel):
    wiederherstellungscodes: list[str]


class TotpBestaetigungOut(TotpCodesOut):
    csrf_token: str


class AuthStatusOut(BaseModel):
    enabled: bool
    authenticated: bool
    benutzername: str | None
    csrf_token: str | None
    ist_admin: bool


class TotpVorstufeOut(TotpEinrichtungOut):
    token: str
    ersatz: bool


class TotpVorstufeIn(TotpBestaetigungIn):
    token: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]


class TotpNeueAnmeldungOut(BaseModel):
    status: AuthStatusOut
    wiederherstellungscodes: list[str]


class PasswortIn(BaseModel):
    bisheriges_passwort: Passwort
    neues_passwort: Passwort
    # Pflicht, sobald für das Konto ein zweiter Faktor aktiv ist (frischer Faktor beim Passwortwechsel).
    zweiter_faktor: Annotated[str, Field(pattern=r"^[0-9]{6}$")] | None = None


class RuecksetzenIn(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    neues_passwort: Passwort


class SitzungOut(BaseModel):
    referenz: str
    erstellt_am: datetime
    zuletzt_aktiv: datetime
    gueltig_bis: datetime
    leerlauf_bis: datetime
    browser: str | None
    aktuell: bool


def aktuelle_sitzung(request: Request, db: Session):
    ergebnis = security.sitzung_lesen(db, request.cookies.get(security.COOKIE_NAME))
    if ergebnis is None:
        raise HTTPException(401, "Anmeldung erforderlich.")
    return ergebnis


def admin_aenderung(db: Session, request: Request) -> int:
    """Prüft die aktuelle Admin-Rolle unter der Auth-Schreibsperre."""
    benutzer.schreibsperre(db)
    _, konto = aktuelle_sitzung(request, db)
    if "admin" not in security.aktive_rollen(db, konto.id):
        raise HTTPException(403, "Für diese Aktion fehlt die Berechtigung.")
    return konto.id


def _cookie_setzen(response: Response, token: str, fristen: security.Sitzungsfristen) -> None:
    response.set_cookie(
        key=security.COOKIE_NAME, value=token, max_age=security.SESSION_HOURS * 3600,
        httponly=True, secure=security.cookie_secure(), samesite="strict", path="/",
    )
    response.headers.update(fristen.header())


def _cookie_loeschen(response: Response) -> None:
    response.delete_cookie(security.COOKIE_NAME, path="/", samesite="strict",
                           httponly=True, secure=security.cookie_secure())


@router.get("/status", dependencies=[eigenes_konto], response_model=AuthStatusOut)
def status(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get(security.COOKIE_NAME)
    ergebnis = security.sitzung_lesen(db, token)
    return {
        "enabled": True,
        "authenticated": ergebnis is not None,
        "benutzername": ergebnis[1].login if ergebnis else None,
        "csrf_token": security.csrf_fuer(token) if ergebnis else None,
        "ist_admin": ergebnis is not None and "admin" in security.aktive_rollen(db, ergebnis[1].id),
    }


def _auth_status(token: str, loginname: str, ist_admin: bool) -> AuthStatusOut:
    return AuthStatusOut(enabled=True, authenticated=True, benutzername=loginname,
                         csrf_token=security.csrf_fuer(token), ist_admin=ist_admin)


@router.post("/login", dependencies=[oeffentlich], response_model=AuthStatusOut,
             responses={202: {"model": TotpVorstufeOut}})
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    schluessel = security.login_normalisieren(payload.benutzername)
    if not benutzer.anmeldeversuch_beginnen(db, schluessel, _client_ip(request)):
        raise HTTPException(429, "Zu viele Anmeldeversuche. Erneut später versuchen.")
    try:
        ergebnis = benutzer.login(
            db, schluessel, payload.passwort, request.cookies.get(security.COOKIE_NAME),
            request.headers.get("user-agent", ""), payload.zweiter_faktor,
        )
    except (geheim.GeheimFehler, OSError, ValueError):
        raise HTTPException(503, "Die Geheimnisablage ist nicht verfügbar.") from None
    if ergebnis is None:
        raise HTTPException(401, "Benutzername oder Passwort ungültig.")
    if isinstance(ergebnis, benutzer.EinrichtungsfreigabeFehlt):
        raise HTTPException(403, "Für die Einrichtung des zweiten Faktors ist ein Einmalcode aus der Benutzerverwaltung nötig. "
                                 "Bitte damit zuerst das Passwort festlegen.")
    if isinstance(ergebnis, totp.Vorstufe):
        vor = TotpVorstufeOut(token=ergebnis.token, schluessel=ergebnis.schluessel,
                              gueltig_bis=ergebnis.gueltig_bis, ersatz=ergebnis.ersatz)
        antwort = JSONResponse(vor.model_dump(mode="json"), status_code=202)
        if request.cookies.get(security.COOKIE_NAME):
            _cookie_loeschen(antwort)
        return antwort
    token, fristen, loginname, ist_admin = ergebnis
    _cookie_setzen(response, token, fristen)
    return _auth_status(token, loginname, ist_admin)


@router.get("/totp", dependencies=[eigenes_konto], response_model=TotpStatusOut)
def totp_status(request: Request, db: Session = Depends(get_db)):
    _, konto = aktuelle_sitzung(request, db)
    faktor = totp.faktor(db, konto.id)
    aktiv = faktor is not None and faktor.aktiviert_am is not None
    return TotpStatusOut(aktiv=aktiv, einrichtung_moeglich=not aktiv and geheim.eingerichtet(),
                         verfuegbare_codes=totp.verfuegbare_codes(db, konto.id) if aktiv else 0)


def _faktorversuch(request: Request, db: Session) -> tuple[int, str | None]:
    _, konto = aktuelle_sitzung(request, db)
    konto_id, passwort_hash = konto.id, konto.passwort_hash
    if not benutzer.faktorversuch_beginnen(db, konto_id, _client_ip(request)):
        raise HTTPException(429, "Zu viele Versuche. Erneut später versuchen.")
    return konto_id, passwort_hash


def _faktorpasswort(request: Request, db: Session, passwort: str) -> tuple[AuthSitzung, Benutzer]:
    konto_id, alter_hash = _faktorversuch(request, db)
    passwort_ok = security.password_pruefen(passwort, alter_hash)
    benutzer.schreibsperre(db)
    sitzung, konto = aktuelle_sitzung(request, db)
    if not passwort_ok or konto.id != konto_id or konto.passwort_hash != alter_hash:
        raise HTTPException(403, "Das bisherige Passwort stimmt nicht.")
    return sitzung, konto


@router.post("/totp/einrichtung", dependencies=[eigenes_konto], response_model=TotpEinrichtungOut, status_code=201)
def totp_einrichtung(payload: TotpEinrichtungIn, request: Request, db: Session = Depends(get_db)):
    sitzung, konto = _faktorpasswort(request, db, payload.passwort)
    try:
        schluessel, bis = totp.einrichtung_beginnen(db, konto.id, sitzung.token_digest)
    except totp.FaktorKonflikt as fehler:
        raise HTTPException(409, str(fehler)) from None
    except (geheim.GeheimFehler, OSError, ValueError):
        raise HTTPException(503, "Die Geheimnisablage ist nicht verfügbar.") from None
    db.commit()
    return TotpEinrichtungOut(schluessel=schluessel, gueltig_bis=bis)


@router.post("/totp/bestaetigung", dependencies=[eigenes_konto], response_model=TotpBestaetigungOut)
def totp_bestaetigung(payload: TotpBestaetigungIn, request: Request, response: Response, db: Session = Depends(get_db)):
    _faktorversuch(request, db)
    benutzer.schreibsperre(db)
    sitzung, konto = aktuelle_sitzung(request, db)
    try:
        codes = totp.einrichtung_bestaetigen(db, konto.id, sitzung.token_digest, payload.code)
    except (geheim.GeheimFehler, OSError, ValueError):
        raise HTTPException(503, "Die Geheimnisablage ist nicht verfügbar.") from None
    if codes is None:
        raise HTTPException(422, "Der Code oder die Einrichtung ist ungültig oder abgelaufen.")
    benutzer.widerrufen(db, benutzer_id=konto.id)
    token, fristen = security.sitzung_anlegen(db, konto.id, request.headers.get("user-agent", ""), mit_faktor=True)
    sicherheit_protokollieren(db, "zweiter_faktor_aktiviert", ziel=konto.id, akteur=konto.id)
    db.commit()
    _cookie_setzen(response, token, fristen)
    return TotpBestaetigungOut(wiederherstellungscodes=codes, csrf_token=security.csrf_fuer(token))


@router.post("/totp/wiederherstellungscodes", dependencies=[eigenes_konto], response_model=TotpCodesOut)
def totp_wiederherstellungscodes(payload: TotpCodesIn, request: Request, db: Session = Depends(get_db)):
    _, konto = _faktorpasswort(request, db, payload.passwort)
    try:
        codes = totp.wiederherstellungscodes_erneuern(db, konto.id, payload.code)
    except (geheim.GeheimFehler, OSError, ValueError):
        raise HTTPException(503, "Die Geheimnisablage ist nicht verfügbar.") from None
    if codes is None:
        raise HTTPException(422, "Der Zeitcode ist ungültig oder wurde bereits verwendet.")
    sicherheit_protokollieren(db, "wiederherstellungscodes_erneuert", ziel=konto.id, akteur=konto.id)
    db.commit()
    return TotpCodesOut(wiederherstellungscodes=codes)


@router.post("/totp/anmeldung-bestaetigen", dependencies=[totp_vorstufe], response_model=TotpNeueAnmeldungOut)
def totp_anmeldung_bestaetigen(payload: TotpVorstufeIn, request: Request, response: Response, db: Session = Depends(get_db)):
    vor = totp.vorstufe_lesen(db, payload.token)
    if vor is None:
        raise HTTPException(401, "Die Einrichtung ist ungültig oder abgelaufen.")
    if not benutzer.faktorversuch_beginnen(db, vor.benutzer_id, _client_ip(request)):
        raise HTTPException(429, "Zu viele Versuche. Erneut später versuchen.")
    benutzer.schreibsperre(db)
    vor = totp.vorstufe_lesen(db, payload.token)
    konto = db.get(Benutzer, vor.benutzer_id) if vor else None
    if not (konto and konto.aktiv and not konto.muss_passwort_aendern):
        raise HTTPException(401, "Die Einrichtung ist ungültig oder abgelaufen.")
    rollen = security.aktive_rollen(db, konto.id)
    if not rollen:
        raise HTTPException(401, "Die Einrichtung ist ungültig oder abgelaufen.")
    try:
        codes = totp.vorstufe_aktivieren(db, vor, payload.code)
    except (geheim.GeheimFehler, OSError, ValueError):
        raise HTTPException(503, "Die Geheimnisablage ist nicht verfügbar.") from None
    if codes is None:
        raise HTTPException(422, "Der Code oder die Einrichtung ist ungültig oder abgelaufen.")
    benutzer.widerrufen(db, benutzer_id=konto.id)
    token, fristen = security.sitzung_anlegen(db, konto.id, request.headers.get("user-agent", ""), mit_faktor=True)
    konto.letzter_login = security.utc_now()
    sicherheit_protokollieren(db, "zweiter_faktor_ersetzt" if vor.ersatz else "zweiter_faktor_aktiviert",
                             ziel=konto.id, akteur=konto.id)
    sicherheit_protokollieren(db, "anmeldung_erfolgreich", ziel=konto.id, akteur=konto.id)
    status = _auth_status(token, konto.login, "admin" in rollen)
    db.commit()
    _cookie_setzen(response, token, fristen)
    return TotpNeueAnmeldungOut(wiederherstellungscodes=codes, status=status)


@router.post("/logout", dependencies=[eigenes_konto], status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    benutzer.schreibsperre(db)
    sitzung, konto = aktuelle_sitzung(request, db)
    benutzer.widerrufen(db, benutzer_id=konto.id, referenz=sitzung.referenz)
    sicherheit_protokollieren(db, "sitzung_widerrufen", ziel=konto.id, akteur=konto.id)
    db.commit()
    _cookie_loeschen(response)


@router.get("/sitzungen", dependencies=[eigenes_konto], response_model=list[SitzungOut])
def sitzungen(request: Request, db: Session = Depends(get_db)):
    aktuell, konto = aktuelle_sitzung(request, db)
    jetzt = security.utc_now()
    zeilen = db.scalars(select(AuthSitzung).where(
        AuthSitzung.benutzer_id == konto.id,
        AuthSitzung.widerrufen_am.is_(None),
        AuthSitzung.gueltig_bis > jetzt,
        AuthSitzung.leerlauf_bis > jetzt,
    ).order_by(AuthSitzung.erstellt_am.desc()))
    return [SitzungOut(
        referenz=s.referenz, erstellt_am=s.erstellt_am, zuletzt_aktiv=s.zuletzt_aktiv,
        gueltig_bis=s.gueltig_bis, leerlauf_bis=s.leerlauf_bis, browser=s.browser,
        aktuell=s.referenz == aktuell.referenz,
    ) for s in zeilen]


@router.delete("/sitzungen/{referenz}", dependencies=[eigenes_konto], status_code=204)
def sitzung_beenden(referenz: str, request: Request, response: Response, db: Session = Depends(get_db)):
    benutzer.schreibsperre(db)
    aktuell, konto = aktuelle_sitzung(request, db)
    if benutzer.widerrufen(db, benutzer_id=konto.id, referenz=referenz) != 1:
        raise HTTPException(404, "Sitzung nicht gefunden.")
    sicherheit_protokollieren(db, "sitzung_widerrufen", ziel=konto.id, akteur=konto.id)
    if referenz == aktuell.referenz:
        _cookie_loeschen(response)
    db.commit()


@router.post("/passwort", dependencies=[eigenes_konto], status_code=204)
def passwort_aendern(payload: PasswortIn, request: Request, response: Response, db: Session = Depends(get_db)):
    _, konto = aktuelle_sitzung(request, db)
    konto_id, alter_hash = konto.id, konto.passwort_hash
    db.commit()
    if not benutzer.passwortversuch_beginnen(db, konto_id, _client_ip(request)):
        raise HTTPException(429, "Zu viele Versuche. Erneut später versuchen.")
    if not security.password_pruefen(payload.bisheriges_passwort, alter_hash):
        raise HTTPException(403, "Das bisherige Passwort stimmt nicht.")
    try:
        security.neues_passwort_validieren(payload.neues_passwort)
        neuer_hash = security.password_hash(payload.neues_passwort)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    benutzer.schreibsperre(db)
    _, konto = aktuelle_sitzung(request, db)
    if konto.id != konto_id or konto.passwort_hash != alter_hash:
        raise HTTPException(409, "Das Passwort wurde inzwischen geändert.")
    faktor = totp.faktor(db, konto.id)
    if faktor is not None and faktor.aktiviert_am is not None:
        try:
            art = totp.pruefen(db, konto.id, payload.zweiter_faktor, security.utc_now())
        except (geheim.GeheimFehler, OSError, ValueError):
            raise HTTPException(503, "Die Geheimnisablage ist nicht verfügbar.") from None
        if art != "totp":
            raise HTTPException(403, "Bitte den aktuellen Einmalcode aus der Authenticator-App angeben.")
    benutzer.neues_passwort_setzen(db, konto, neuer_hash, "passwort_geaendert", konto.id)
    db.commit()
    _cookie_loeschen(response)


@router.post("/ruecksetzung", dependencies=[ruecksetzen_mit_token], status_code=204)
def ruecksetzung(payload: RuecksetzenIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not benutzer.ruecksetzversuch_beginnen(db, _client_ip(request)):
        raise HTTPException(429, "Zu viele Rücksetzversuche. Erneut später versuchen.")
    try:
        erfolgreich = benutzer.ruecksetzung_einloesen(db, payload.token, payload.neues_passwort)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if not erfolgreich:
        raise HTTPException(400, "Das Rücksetz-Token ist ungültig oder abgelaufen.")
    _cookie_loeschen(response)
