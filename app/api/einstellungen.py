"""Einstellungen: Datensicherung und Systeminformationen (23.11.2026).

Zugangsdaten werden nur entgegengenommen, nie zurückgegeben. Das Notfallblatt (mit Sicherungspasswort)
gibt es nur nach erneuter Eingabe des Anmeldepassworts.
"""
from __future__ import annotations

import shutil
import threading
import time
from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import zeitbasis
from app.api.auth import aktuelle_sitzung
from app import security
from app.config import get_data_dir, get_sqlite_path
from app.db import SessionLocal, get_db
from app.models_extensions import KennzahlEinstellung, SicherungLauf, SicherungZiel
from app.reports.report_notfallblatt import notfallblatt
from app.schemas import (KennzahlEinstellungenIn, KennzahlEinstellungenRead, PasswortBestaetigung, SicherungEinrichtenIn, SicherungEinstellungIn, SicherungLaufRead, SicherungMeldung,
                         SicherungStatus, SicherungZielIn, SicherungZielRead, SystemInfo)
from app.services import geheim
from app.services import sicherung as s

from app.zugriff import eigenes_konto, nur_admin

router = APIRouter(prefix="/einstellungen", tags=["einstellungen"])


@router.get("/kennzahlen", dependencies=[eigenes_konto], response_model=KennzahlEinstellungenRead)
def kennzahlen_lesen(db: Session = Depends(get_db)):
    """Kennzahl-Einstellungen (03.12.2026): Wertbasis für den LTV; lesbar für alle angemeldeten Nutzer."""
    e = db.get(KennzahlEinstellung, 1)
    if e is None:
        e = KennzahlEinstellung(id=1, ltv_wertbasis="bewertung")
    return e


@router.put("/kennzahlen", dependencies=[nur_admin], response_model=KennzahlEinstellungenRead)
def kennzahlen_speichern(payload: KennzahlEinstellungenIn, db: Session = Depends(get_db)):
    e = db.get(KennzahlEinstellung, 1)
    if e is None:
        e = KennzahlEinstellung(id=1)
        db.add(e)
    e.ltv_wertbasis = payload.ltv_wertbasis
    e.geaendert_am = zeitbasis.jetzt()
    db.commit()
    db.refresh(e)
    return e


def _geheim_oder_409() -> None:
    if not geheim.eingerichtet():
        raise HTTPException(status_code=409, detail=f"Bitte zuerst {geheim.SCHLUESSEL_ENV} setzen (bei Docker in der .env, "
                                                    "mindestens 32 zufällige Zeichen) und Vermetris neu starten.")


def _fehler(exc: Exception) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


def _ziel_read(z: SicherungZiel) -> dict:
    key = _ziel_passwort_key(z.art)
    try:
        hinterlegt = bool(key and geheim.holen("sicherung", "ziele", str(z.id), key)) if geheim.eingerichtet() else False
    except geheim.GeheimFehler:
        hinterlegt = False
    return {"id": z.id, "name": z.name, "art": z.art, "pfad": z.pfad, "url": z.url, "benutzer": z.benutzer, "anbieter": z.anbieter,
            "http_erlaubt": z.http_erlaubt, "port": z.port, "freigabe": z.freigabe, "smb_domaene": z.smb_domaene,
            "aktiv": z.aktiv, "angelegt_am": z.angelegt_am, "verbunden_am": z.verbunden_am,
            "anzeige": s.ziel_anzeige(z), "passwort_hinterlegt": hinterlegt, "gleicher_datentraeger": s.gleicher_datentraeger(z),
            "hinweis": s.ziel_hinweis(z)}


def _ziel_pruefen(payload: SicherungZielIn) -> None:
    s.ziel_pruefen(payload.art, payload.pfad.strip(), payload.url, bool(payload.http_erlaubt),
                   port=payload.port, freigabe=payload.freigabe, domaene=payload.smb_domaene, benutzer=payload.benutzer)


def _ziel_passwort_key(art: str) -> Optional[str]:
    return {"webdav": "webdav_passwort", "smb": "smb_passwort"}.get(art)


@router.get("/sicherung", dependencies=[nur_admin], response_model=SicherungStatus)
def status(db: Session = Depends(get_db)):
    e = s.einstellung_lesen(db)  # GET schreibt nicht
    ziele = db.query(SicherungZiel).order_by(SicherungZiel.id).all()
    laeufe = db.query(SicherungLauf).order_by(SicherungLauf.gestartet_am.desc(), SicherungLauf.id.desc()).limit(30).all()
    geheim_fehler = None
    pw = False
    if geheim.eingerichtet():
        try:
            pw = bool(s.passwort())
        except geheim.GeheimFehler as exc:
            geheim_fehler = str(exc)
    ok = (db.query(SicherungLauf).filter(SicherungLauf.art == "sicherung", SicherungLauf.status == "ok")
          .order_by(SicherungLauf.gestartet_am.desc()).first())
    pr = (db.query(SicherungLauf).filter(SicherungLauf.art == "pruefung", SicherungLauf.status == "ok")
          .order_by(SicherungLauf.gestartet_am.desc()).first())
    hinweise: list[str] = []
    jetzt = zeitbasis.jetzt()
    if not geheim.eingerichtet():
        hinweise.append(f"{geheim.SCHLUESSEL_ENV} ist nicht gesetzt. Ohne diesen Schlüssel kann Vermetris keine Zugangsdaten speichern.")
    if pw and e.notfallblatt_am is None:
        hinweise.append("Das Notfallblatt wurde noch nicht abgerufen. Ohne das Sicherungspasswort ist keine Wiederherstellung möglich.")
    verbunden = [z for z in ziele if z.aktiv and z.verbunden_am]
    if e.aktiv and not verbunden:
        hinweise.append("Der Zeitplan ist eingeschaltet, aber kein aktives Ziel ist verbunden.")
    if verbunden and all(s.gleicher_datentraeger(z) for z in verbunden):
        hinweise.append("Alle Ziele liegen auf demselben Datenträger wie die Daten. Das schützt nicht vor Ausfall oder Verlust des Rechners, auf dem Vermetris läuft.")
    if laeufe and laeufe[0].art == "sicherung" and laeufe[0].status == "fehler":
        hinweise.append("Die letzte Sicherung ist fehlgeschlagen. Details im Protokoll.")
    if e.aktiv and ok is not None and ok.gestartet_am < jetzt - timedelta(days=9 if e.rhythmus == "woechentlich" else 2):
        hinweise.append("Seit mehr als einem Sicherungsintervall gab es keine erfolgreiche Sicherung.")
    if e.aktiv and e.pruefen_tage and (pr is None or pr.gestartet_am < jetzt - timedelta(days=e.pruefen_tage + 7)):
        hinweise.append("Die Sicherung wurde länger nicht geprüft (Probe-Wiederherstellung).")
    return {"geheim_eingerichtet": geheim.eingerichtet(), "geheim_fehler": geheim_fehler, "passwort_vorhanden": pw,
            "werkzeuge": s.werkzeuge(), "einstellung": e, "ziele": [_ziel_read(z) for z in ziele], "laeufe": laeufe,
            "laeuft": s.laeuft(), "naechster_termin": s.naechster_termin(e, jetzt) if e.aktiv else None,
            "letzte_erfolgreiche": ok.gestartet_am if ok else None, "letzte_pruefung": pr.gestartet_am if pr else None,
            "hinweise": hinweise}


@router.put("/sicherung", dependencies=[nur_admin], response_model=SicherungStatus)
def einstellung_speichern(payload: SicherungEinstellungIn, db: Session = Depends(get_db)):
    if payload.aktiv and not geheim.eingerichtet():
        _geheim_oder_409()
    e = s.einstellung(db)
    for k, v in payload.model_dump().items():
        setattr(e, k, v)
    e.geaendert_am = zeitbasis.jetzt()
    db.commit()
    return status(db)


@router.post("/sicherung/einrichten", dependencies=[nur_admin], response_model=SicherungMeldung)
def einrichten(payload: Optional[SicherungEinrichtenIn] = None, db: Session = Depends(get_db)):
    _geheim_oder_409()
    vorhandenes = payload.vorhandenes_passwort if payload else None
    try:
        neu = s.einrichten(db, vorhandenes)
    except (geheim.GeheimFehler, s.SicherungsFehler) as exc:
        raise _fehler(exc) from exc
    db.commit()
    if not neu:
        return {"ok": True, "meldung": "Die Datensicherung ist bereits eingerichtet."}
    if vorhandenes:
        return {"ok": True, "meldung": "Passwort übernommen. Beim Verbinden eines vorhandenen Ziels prüft Vermetris, ob es passt."}
    return {"ok": True, "meldung": "Sicherungspasswort erzeugt. Bitte jetzt das Notfallblatt herunterladen und ausdrucken."}


@router.post("/sicherung/notfallblatt", dependencies=[nur_admin])
def notfallblatt_abrufen(payload: PasswortBestaetigung, request: Request, db: Session = Depends(get_db)):
    """PDF mit Sicherungspasswort; nach erneuter Eingabe des eigenen Anmeldepassworts."""
    _geheim_oder_409()
    _, konto = aktuelle_sitzung(request, db)
    if not security.password_pruefen(payload.passwort, konto.passwort_hash):
        time.sleep(1)  # bremst Rateversuche
        raise HTTPException(status_code=403, detail="Das Anmeldepasswort stimmt nicht.")
    pw = s.passwort()
    if not pw:
        raise HTTPException(status_code=409, detail="Die Datensicherung ist noch nicht eingerichtet.")
    pdf = notfallblatt(pw, db.query(SicherungZiel).order_by(SicherungZiel.id).all())
    s.einstellung(db).notfallblatt_am = zeitbasis.jetzt()
    db.commit()
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="vermetris-notfallblatt.pdf"', "Cache-Control": "no-store"})


def _ziel_setzen(z: SicherungZiel, payload: SicherungZielIn) -> None:
    z.name, z.art = payload.name.strip(), payload.art
    z.pfad = payload.pfad.strip()
    if payload.art == "webdav":
        z.url, z.benutzer = (payload.url or "").strip(), (payload.benutzer or "").strip() or None
        z.anbieter = payload.anbieter or "nextcloud"
        z.http_erlaubt = bool(payload.http_erlaubt)
        z.port = z.freigabe = z.smb_domaene = None
    elif payload.art == "smb":
        z.url = (payload.url or "").strip()  # Server (Hostname oder IP)
        z.benutzer = (payload.benutzer or "").strip() or None
        z.port = payload.port or s.SMB_PORT_STANDARD
        z.freigabe = (payload.freigabe or "").strip()
        z.smb_domaene = (payload.smb_domaene or "").strip() or None
        z.anbieter = None
        z.http_erlaubt = False
    else:
        z.url = z.benutzer = z.anbieter = None
        z.port = z.freigabe = z.smb_domaene = None
        z.http_erlaubt = False
    if payload.aktiv is not None:
        z.aktiv = payload.aktiv


@router.post("/sicherung/ziele", dependencies=[nur_admin], response_model=SicherungZielRead, status_code=201)
def ziel_anlegen(payload: SicherungZielIn, db: Session = Depends(get_db)):
    _geheim_oder_409()
    try:
        _ziel_pruefen(payload)
    except s.SicherungsFehler as exc:
        raise _fehler(exc) from exc
    z = SicherungZiel(angelegt_am=zeitbasis.jetzt(), aktiv=True)
    _ziel_setzen(z, payload)
    db.add(z)
    db.flush()
    try:
        key = _ziel_passwort_key(payload.art)
        pw = payload.webdav_passwort if payload.art == "webdav" else payload.smb_passwort
        if key and pw:
            geheim.setzen(pw, "sicherung", "ziele", str(z.id), key)
    except geheim.GeheimFehler as exc:
        db.rollback()
        raise _fehler(exc) from exc
    db.commit()
    return _ziel_read(z)


def _ziel_oder_404(db: Session, ziel_id: int) -> SicherungZiel:
    z = db.get(SicherungZiel, ziel_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Sicherungsziel nicht gefunden")
    return z


@router.put("/sicherung/ziele/{ziel_id}", dependencies=[nur_admin], response_model=SicherungZielRead)
def ziel_aendern(ziel_id: int, payload: SicherungZielIn, db: Session = Depends(get_db)):
    _geheim_oder_409()
    z = _ziel_oder_404(db, ziel_id)
    try:
        _ziel_pruefen(payload)
    except s.SicherungsFehler as exc:
        raise _fehler(exc) from exc
    ort_alt = (z.art, z.pfad, z.url, z.benutzer, z.port, z.freigabe, z.smb_domaene)
    art_geaendert = z.art != payload.art
    pw_neu = payload.webdav_passwort if payload.art == "webdav" else payload.smb_passwort
    _ziel_setzen(z, payload)
    if (z.art, z.pfad, z.url, z.benutzer, z.port, z.freigabe, z.smb_domaene) != ort_alt or pw_neu:
        z.verbunden_am = None  # neuer Ort oder neue Zugangsdaten: erneut verbinden
    try:
        if art_geaendert:
            geheim.setzen(None, "sicherung", "ziele", str(z.id))  # Passwort der alten Zielart entfernen
        key = _ziel_passwort_key(payload.art)
        if key and pw_neu:
            geheim.setzen(pw_neu, "sicherung", "ziele", str(z.id), key)
        elif not key:
            geheim.setzen(None, "sicherung", "ziele", str(z.id))
    except geheim.GeheimFehler as exc:
        db.rollback()
        raise _fehler(exc) from exc
    db.commit()
    return _ziel_read(z)


@router.delete("/sicherung/ziele/{ziel_id}", dependencies=[nur_admin], status_code=204)
def ziel_loeschen(ziel_id: int, db: Session = Depends(get_db)):
    """Entfernt nur die Einstellung; die Sicherungen am Ziel selbst bleiben unangetastet."""
    z = _ziel_oder_404(db, ziel_id)
    if s.laeuft():
        raise HTTPException(status_code=409, detail="Während einer laufenden Sicherung nicht möglich.")
    if geheim.eingerichtet():
        try:
            geheim.setzen(None, "sicherung", "ziele", str(z.id))
        except geheim.GeheimFehler as exc:
            raise _fehler(exc) from exc
    db.delete(z)
    db.commit()


@router.post("/sicherung/ziele/{ziel_id}/verbinden", dependencies=[nur_admin], response_model=SicherungMeldung)
def ziel_verbinden(ziel_id: int, db: Session = Depends(get_db)):
    _geheim_oder_409()
    z = _ziel_oder_404(db, ziel_id)
    lauf = SicherungLauf(art="verbindung", ausloeser="hand", ziel_id=z.id, ziel_name=z.name, gestartet_am=zeitbasis.jetzt(), status="laeuft")
    db.add(lauf)
    db.commit()
    try:
        meldung = s.verbinden(db, z)
    except (s.SicherungsFehler, geheim.GeheimFehler) as exc:
        lauf.status, lauf.meldung, lauf.beendet_am = "fehler", str(exc)[:4000], zeitbasis.jetzt()
        db.commit()
        return {"ok": False, "meldung": str(exc)}
    lauf.status, lauf.meldung, lauf.beendet_am = "ok", meldung, zeitbasis.jetzt()
    db.commit()
    return {"ok": True, "meldung": meldung}


def _im_hintergrund(art: str) -> None:
    def lauf() -> None:
        with SessionLocal() as db:
            try:
                (s.sichern if art == "sicherung" else s.pruefen)(db, "hand")
            except s.SicherungsFehler:
                pass  # parallel gestartet; der andere Lauf schreibt das Protokoll
            except Exception:  # noqa: BLE001
                s.log.exception("Datensicherung: unerwarteter Fehler")

    threading.Thread(target=lauf, name=f"vermetris-{art}", daemon=True).start()


@router.post("/sicherung/jetzt", dependencies=[nur_admin], response_model=SicherungMeldung, status_code=202)
def jetzt_sichern():
    _geheim_oder_409()
    if s.laeuft():
        raise HTTPException(status_code=409, detail="Es läuft bereits eine Sicherung oder Prüfung.")
    _im_hintergrund("sicherung")
    return {"ok": True, "meldung": "Sicherung gestartet. Änderungen sind dabei für wenige Sekunden gesperrt."}


@router.post("/sicherung/pruefen", dependencies=[nur_admin], response_model=SicherungMeldung, status_code=202)
def jetzt_pruefen():
    _geheim_oder_409()
    if s.laeuft():
        raise HTTPException(status_code=409, detail="Es läuft bereits eine Sicherung oder Prüfung.")
    _im_hintergrund("pruefung")
    return {"ok": True, "meldung": "Prüfung mit Probe-Wiederherstellung gestartet."}


@router.get("/sicherung/laeufe", dependencies=[nur_admin], response_model=List[SicherungLaufRead])
def laeufe(limit: int = 100, db: Session = Depends(get_db)):
    return db.query(SicherungLauf).order_by(SicherungLauf.gestartet_am.desc(), SicherungLauf.id.desc()).limit(min(max(limit, 1), 500)).all()


@router.get("/system", dependencies=[nur_admin], response_model=SystemInfo)
def system(db: Session = Depends(get_db)):
    try:
        revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001
        db.rollback()
        revision = None
    db_pfad = get_sqlite_path()
    daten = get_data_dir()
    try:
        platz = shutil.disk_usage(daten)
        frei, gesamt = platz.free, platz.total
    except OSError:
        frei = gesamt = None
    from importlib.metadata import PackageNotFoundError, version as paket_version
    try:
        v = paket_version("vermetris")
    except PackageNotFoundError:
        v = None
    import os
    return {"version": os.environ.get("VERMETRIS_VERSION") or v, "commit": os.environ.get("VERMETRIS_COMMIT"),
            "alembic_revision": revision,
            "datenbank_bytes": db_pfad.stat().st_size if db_pfad and db_pfad.exists() else None, "datenordner": str(daten),
            "frei_bytes": frei, "gesamt_bytes": gesamt, "werkzeuge": s.werkzeuge()}
