"""Kaufpreisaufteilung eines Erwerbs: Gebäudeanteil je Einheit und Arbeitshilfe des BMF."""
import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import zeitbasis
from app.api.auth import admin_aenderung
from app.db import get_db
from app.geld import auf_cent
from app.models import Einheit, Erwerb
from app.models_extensions import EinheitGebaeudeanteil
from app.schemas_kaufpreisaufteilung import (ArbeitshilfeFassung, AufteilungBerechnung, AufteilungEingaben, AufteilungEinheit, AufteilungErgebnis,
                                             KaufpreisaufteilungRead, AufteilungUebernahme, AufteilungVorschlag, AufteilungZelle)
from app.services import kaufpreisaufteilung as ka
from app.services import steuer
from app.zugriff import nur_admin

router = APIRouter(prefix="/erwerbe/{erwerb_id}/kaufpreisaufteilung", tags=["erwerbe"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _erwerb(db: Session, erwerb_id: int) -> Erwerb:
    erwerb = db.get(Erwerb, erwerb_id)
    if erwerb is None:
        raise HTTPException(404, "Erwerb nicht gefunden")
    return erwerb


def _einheiten(erwerb: Erwerb, ids: list[int]) -> list[Einheit]:
    gewaehlt = [e for e in erwerb.einheiten if e.id in ids]
    if not gewaehlt or len(gewaehlt) != len(set(ids)):
        raise HTTPException(422, "Die Einheiten gehören nicht zu diesem Erwerb.")
    return gewaehlt


def _eingaben(erwerb: Erwerb, text: str) -> AufteilungEingaben:
    try:
        eingaben = AufteilungEingaben.model_validate_json(text)
    except ValidationError:
        raise HTTPException(422, "Die Angaben zur Arbeitshilfe sind ungültig.")
    _einheiten(erwerb, eingaben.einheit_ids)
    return eingaben


def _datei(datei: UploadFile) -> bytes:
    roh = datei.file.read(ka.MAX_BYTES + 1)
    if len(roh) > ka.MAX_BYTES:
        raise HTTPException(413, f"Die Datei ist zu groß (höchstens {ka.MAX_BYTES // (1024 * 1024)} MiB).")
    return roh


def _stand(erwerb: Erwerb) -> KaufpreisaufteilungRead:
    einheiten = []
    for e in sorted(erwerb.einheiten, key=lambda x: (x.immobilie_id, x.id)):
        eigener = e.eigener_gebaeudeanteil
        einheiten.append(AufteilungEinheit.model_validate({
            "einheit_id": e.id, "name": ka.einheitname(e), "typ": e.typ, "objekt": e.immobilie.name,
            "gebaeudeanteil": steuer.gebaeudeanteil_einheit(erwerb, e), "eigener": eigener is not None,
            "methode": eigener.methode if eigener is not None else erwerb.gebaeudeanteil_methode}))
    gesamt = steuer.gebaeudeanteil_gesamt(erwerb)
    return KaufpreisaufteilungRead(
        einheiten=einheiten, gebaeudeanteil=None if gesamt is None else round(float(gesamt), 2), fehlt=steuer.afa_fehlt(erwerb),
        rechtshinweis=steuer.aufteilung_hinweis(erwerb), arbeitshilfe_url=ka.URL, grundstuecksarten=list(ka.GRUNDSTUECKSARTEN),
        fassungen=[ArbeitshilfeFassung(name=f.name, gueltig_bis=f.gueltig_bis) for f in ka.FASSUNGEN.values()])


@router.get("", dependencies=[nur_admin], response_model=KaufpreisaufteilungRead)
def lesen(erwerb_id: int, db: Session = Depends(get_db)):
    return _stand(_erwerb(db, erwerb_id))


@router.put("", dependencies=[nur_admin], response_model=KaufpreisaufteilungRead)
def uebernehmen(erwerb_id: int, payload: AufteilungUebernahme, request: Request, db: Session = Depends(get_db)):
    """Gebäudeanteil setzen: für alle Einheiten am Erwerb, sonst als eigener Wert der gewählten Einheiten."""
    admin_aenderung(db, request)
    erwerb = _erwerb(db, erwerb_id)
    gewaehlt = _einheiten(erwerb, payload.einheit_ids)
    prozent = auf_cent(payload.gebaeudeanteil)
    if prozent is None or len(gewaehlt) == len(erwerb.einheiten):
        for e in gewaehlt:
            e.gebaeudeanteil_eintrag = None
        if prozent is not None:
            erwerb.gebaeudeanteil = prozent
            erwerb.gebaeudeanteil_methode = payload.methode
    else:
        for e in gewaehlt:
            eintrag = e.gebaeudeanteil_eintrag
            if eintrag is None:
                eintrag = e.gebaeudeanteil_eintrag = EinheitGebaeudeanteil()
            eintrag.erwerb_id, eintrag.gebaeudeanteil, eintrag.methode = erwerb.id, prozent, payload.methode
    if payload.methode == "arbeitshilfe" and prozent is not None:
        erwerb.arbeitshilfe = json.dumps((json.loads(erwerb.arbeitshilfe) if erwerb.arbeitshilfe else {})
                                         | {"ergebnis_vom": zeitbasis.heute().isoformat()}, ensure_ascii=False)
    db.commit()
    db.refresh(erwerb)
    return _stand(erwerb)


@router.get("/arbeitshilfe", dependencies=[nur_admin], response_model=AufteilungVorschlag)
def arbeitshilfe_vorschlag(erwerb_id: int, einheit_ids: list[int] = Query(...), db: Session = Depends(get_db)):
    erwerb = _erwerb(db, erwerb_id)
    eingaben, gespeichert, hinweise = ka.vorschlag(db, erwerb, _einheiten(erwerb, einheit_ids))
    return AufteilungVorschlag(eingaben=eingaben, gespeichert=gespeichert, hinweise=hinweise)


@router.post("/arbeitshilfe/berechnung", dependencies=[nur_admin], response_model=AufteilungBerechnung)
def arbeitshilfe_berechnung(erwerb_id: int, payload: AufteilungEingaben, db: Session = Depends(get_db)):
    """Werte je Zelle der Arbeitshilfe und Rechenweg der Flächen; speichert nichts."""
    erwerb = _erwerb(db, erwerb_id)
    _einheiten(erwerb, payload.einheit_ids)
    b = ka.berechnen(erwerb, payload)
    return AufteilungBerechnung(
        zellen=[AufteilungZelle(zelle=z, bezeichnung=ka.ZELLEN[z], wert=ka.anzeige(z, w)) for z, w in b.werte.items()],
        rechenweg=b.rechenweg, hinweise=b.hinweise, fehlend=b.fehlend)


@router.post("/arbeitshilfe/ausgefuellt", dependencies=[nur_admin], response_class=Response,
             responses={200: {"content": {XLSX: {"schema": {"type": "string", "format": "binary"}}}}})
def arbeitshilfe_ausfuellen(erwerb_id: int, request: Request, datei: UploadFile | None = File(None), eingaben: str = Form(...),
                            db: Session = Depends(get_db)):
    """Originaldatei ausgefüllt zurückgeben und die Angaben am Erwerb merken. Ohne Datei ruft Vermetris sie beim BMF ab.
    Die Datei selbst wird nicht gespeichert."""
    erwerb = _erwerb(db, erwerb_id)
    angaben = _eingaben(erwerb, eingaben)
    b = ka.berechnen(erwerb, angaben)
    if b.fehlend:
        raise HTTPException(422, "Es fehlen noch Angaben: " + ", ".join(b.fehlend) + ".")
    db.rollback()  # während des Abrufs keine Transaktion offen halten
    try:
        roh = ka.herunterladen() if datei is None else _datei(datei)
        ka.fassung_pruefen(roh, zeitbasis.heute(), abgerufen=datei is None)
        ausgefuellt = ka.ausfuellen(roh, b.werte)
    except ka.AbrufFehler as fehler:
        raise HTTPException(502, str(fehler))
    except ka.DateiFehler as fehler:
        raise HTTPException(422, str(fehler))
    admin_aenderung(db, request)
    erwerb = _erwerb(db, erwerb_id)
    _einheiten(erwerb, angaben.einheit_ids)
    ka.merken(erwerb, angaben)
    db.commit()
    return Response(ausgefuellt, media_type=XLSX, headers={
        "Content-Disposition": f'attachment; filename="kaufpreisaufteilung_erwerb_{erwerb.id}.xlsx"', "Cache-Control": "no-store"})


@router.post("/arbeitshilfe/ergebnis", dependencies=[nur_admin], response_model=AufteilungErgebnis)
def arbeitshilfe_ergebnis(erwerb_id: int, datei: UploadFile = File(...), eingaben: str = Form(...), db: Session = Depends(get_db)):
    """Gebäudeanteil aus der gespeicherten Datei lesen; übernommen wird er erst danach ausdrücklich."""
    erwerb = _erwerb(db, erwerb_id)
    angaben = _eingaben(erwerb, eingaben)
    try:
        return ka.ergebnis_lesen(_datei(datei), ka.berechnen(erwerb, angaben).werte)
    except ka.DateiFehler as fehler:
        raise HTTPException(422, str(fehler))
