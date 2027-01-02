"""Übergabeprotokolle am Mietvertrag: vorbereiten, ausdrucken, nachtragen und abschließen."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis, zugriff_dokumente
from app.api.auth import admin_aenderung
from app.api.dokumente import in_papierkorb_legen
from app.db import get_db
from app.models_extensions import Dokument
from app.models_uebergabe import Uebergabe, UebergabeFoto, UebergabeNachtrag
from app.schemas_uebergabe import (
    FotoIn, FotoRaumIn, UebergabeFristIn, NachtragIn, ScanIn, UebergabeFrist, UebergabeIn, UebergabeInhalt, UebergabeNeu, UebergabeRead,
)
from app.services import uebergabe as service
from app.services.audit import protokollieren
from app.services.dokumente import dokument_oder_404
from app.services.konditionen import vertrag_oder_404
from app.zugriff import nur_admin

router = APIRouter(prefix="/miete", tags=["miete"], dependencies=[nur_admin])

GESPERRT = "Das Protokoll ist abgeschlossen. Halte Ergänzungen als Nachtrag fest."


def _uebergabe(db: Session, uebergabe_id: int) -> Uebergabe:
    u = db.get(Uebergabe, uebergabe_id)
    if u is None:
        raise HTTPException(404, "Übergabe nicht gefunden.")
    return u


def _entwurf(db: Session, uebergabe_id: int) -> Uebergabe:
    u = _uebergabe(db, uebergabe_id)
    if u.status != "entwurf":
        raise HTTPException(409, GESPERRT)
    return u


def _speichern(db: Session, u: Uebergabe) -> UebergabeRead:
    u.geaendert_am = zeitbasis.jetzt()
    db.commit()
    db.refresh(u)
    return service.lesen(db, u)


def _dokument_des_vertrags(db: Session, u: Uebergabe, dokument_id: int) -> Dokument:
    dok = dokument_oder_404(db, dokument_id)
    if (dok.objekt_typ, dok.objekt_id) != ("mietvertrag", u.mietvertrag_id):
        raise HTTPException(422, "Das Dokument gehört nicht zu diesem Mietvertrag.")
    return dok


def _raum_pruefen(u: Uebergabe, raum_id: str | None) -> None:
    if raum_id is not None and raum_id not in {r.id for r in UebergabeInhalt.model_validate(u.inhalt).raeume}:
        raise HTTPException(422, "Diesen Raum gibt es im Protokoll nicht.")


def _foto(u: Uebergabe, foto_id: int) -> UebergabeFoto:
    foto = next((f for f in u.fotos if f.id == foto_id), None)
    if foto is None:
        raise HTTPException(404, "Foto nicht gefunden.")
    return foto


def _foto_beschreibung(u: Uebergabe, raum_id: str | None) -> str:
    """Beschreibung, die das Foto beim Hochladen in den Dokumenten bekommt."""
    raum = next((r.name for r in UebergabeInhalt.model_validate(u.inhalt).raeume if r.id == raum_id), "Allgemein")
    return f"Übergabe zum {'Auszug' if u.art == 'auszug' else 'Einzug'}, {raum}"


@router.get("/uebergabe-fristen", response_model=list[UebergabeFrist])
def fristen(db: Session = Depends(get_db)):
    return service.ablaufende_fristen(db)


@router.get("/vertraege/{vertrag_id}/uebergaben", response_model=list[UebergabeRead])
def liste(vertrag_id: int, db: Session = Depends(get_db)):
    vertrag_oder_404(db, vertrag_id)
    return [service.lesen(db, u) for u in db.scalars(
        select(Uebergabe).where(Uebergabe.mietvertrag_id == vertrag_id).order_by(Uebergabe.id.desc()))]


@router.post("/vertraege/{vertrag_id}/uebergaben", response_model=UebergabeRead, status_code=201)
def anlegen(vertrag_id: int, payload: UebergabeNeu, request: Request, db: Session = Depends(get_db)):
    """Legt einen Entwurf mit Räumen, Schlüsseln, Zählern und Beteiligten passend zu Vertrag und Einheit an."""
    admin_aenderung(db, request)
    u = service.vorschlag(db, vertrag_oder_404(db, vertrag_id), payload.art, nachgetragen=payload.nachgetragen)
    db.add(u)
    return _speichern(db, u)


@router.put("/uebergaben/{uebergabe_id}", response_model=UebergabeRead)
def aendern(uebergabe_id: int, payload: UebergabeIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    u = _entwurf(db, uebergabe_id)
    service.inhalt_pruefen(u, payload.inhalt)
    for feld, wert in payload.model_dump(exclude={"inhalt"}).items():
        setattr(u, feld, wert or None if feld in ("notiz", "unterschrift_notiz") else wert)
    u.inhalt = payload.inhalt.model_dump(mode="json")
    # Fotos zu einem entfernten Raum bleiben erhalten und gelten als allgemeine Fotos.
    raeume = {r.id for r in payload.inhalt.raeume}
    for foto in u.fotos:
        if foto.raum_id not in raeume:
            foto.raum_id = None
    return _speichern(db, u)


@router.post("/uebergaben/{uebergabe_id}/abschliessen", response_model=UebergabeRead)
def abschliessen(uebergabe_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    u = _entwurf(db, uebergabe_id)
    offen = service.offene_angaben(u, UebergabeInhalt.model_validate(u.inhalt), service.einzug_zu(db, u))
    if offen:
        raise HTTPException(422, " ".join(offen))
    u.status = "abgeschlossen"
    u.abgeschlossen_am = zeitbasis.jetzt()
    db.flush()
    service.zaehlernummern_uebernehmen(db, u)
    return _speichern(db, u)


@router.delete("/uebergaben/{uebergabe_id}", status_code=204)
def loeschen(uebergabe_id: int, request: Request, grund: str = "", db: Session = Depends(get_db)):
    """Löscht die Übergabe; Scan und Fotos bleiben in den Dokumenten des Vertrags. Abgeschlossene nur mit Begründung."""
    admin_aenderung(db, request)
    u = _uebergabe(db, uebergabe_id)
    if u.status == "abgeschlossen":
        if len(grund.strip()) < 5:
            raise HTTPException(422, "Ein abgeschlossenes Protokoll lässt sich nur mit Begründung löschen (mindestens 5 Zeichen).")
        for eintrag in (*u.fotos, *u.nachtraege, u):
            protokollieren(db, eintrag, "geloescht", grund)
    db.delete(u)
    db.commit()


@router.post("/uebergaben/{uebergabe_id}/nachtraege", response_model=UebergabeRead, status_code=201)
def nachtrag_anlegen(uebergabe_id: int, payload: NachtragIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    u = _uebergabe(db, uebergabe_id)
    if u.status != "abgeschlossen":
        raise HTTPException(409, "Das Protokoll ist noch ein Entwurf und lässt sich direkt ändern.")
    u.nachtraege.append(UebergabeNachtrag(text=payload.text))
    return _speichern(db, u)


@router.put("/uebergaben/{uebergabe_id}/scan", response_model=UebergabeRead)
def scan_setzen(uebergabe_id: int, payload: ScanIn, request: Request, db: Session = Depends(get_db)):
    """Hinterlegt das unterschriebene Protokoll; nach dem Abschließen nur noch, wenn bisher keines hinterlegt ist."""
    admin_aenderung(db, request)
    u = _uebergabe(db, uebergabe_id)
    if u.status == "abgeschlossen" and u.protokoll_dokument_id is not None:
        raise HTTPException(409, GESPERRT)
    u.protokoll_dokument_id = None if payload.dokument_id is None else _dokument_des_vertrags(db, u, payload.dokument_id).id
    return _speichern(db, u)


@router.post("/uebergaben/{uebergabe_id}/fotos", response_model=UebergabeRead, status_code=201)
def foto_anlegen(uebergabe_id: int, payload: FotoIn, request: Request, db: Session = Depends(get_db)):
    """Ordnet ein Foto zu, auch noch nach dem Abschließen."""
    admin_aenderung(db, request)
    u = _uebergabe(db, uebergabe_id)
    dok = _dokument_des_vertrags(db, u, payload.dokument_id)
    if not (dok.mime_typ or "").startswith("image/"):
        raise HTTPException(422, "Als Foto gehen nur Bilder (JPG oder PNG).")
    _raum_pruefen(u, payload.raum_id)
    if any(f.dokument_id == dok.id for f in u.fotos):
        raise HTTPException(409, "Das Foto ist diesem Protokoll schon zugeordnet.")
    u.fotos.append(UebergabeFoto(dokument_id=dok.id, raum_id=payload.raum_id))
    return _speichern(db, u)


@router.put("/uebergaben/{uebergabe_id}/fotos/{foto_id}", response_model=UebergabeRead)
def foto_umordnen(uebergabe_id: int, foto_id: int, payload: FotoRaumIn, request: Request, db: Session = Depends(get_db)):
    """Ordnet ein Foto einem anderen Raum zu, auch noch nach dem Abschließen; das steht dann im Änderungsprotokoll."""
    akteur = admin_aenderung(db, request)
    u = _uebergabe(db, uebergabe_id)
    foto = _foto(u, foto_id)
    _raum_pruefen(u, payload.raum_id)
    if foto.raum_id == payload.raum_id:
        return service.lesen(db, u)
    if u.status == "abgeschlossen":
        protokollieren(db, foto, "geaendert", "Foto einem anderen Raum zugeordnet", {"raum_id": payload.raum_id})
    # Eine selbst geänderte Beschreibung bleibt stehen.
    if foto.dokument.beschreibung == _foto_beschreibung(u, foto.raum_id):
        foto.dokument.beschreibung = _foto_beschreibung(u, payload.raum_id)
        zugriff_dokumente.widerrufen(db, foto.dokument_id, akteur)
    foto.raum_id = payload.raum_id
    return _speichern(db, u)


@router.delete("/uebergaben/{uebergabe_id}/fotos/{foto_id}", response_model=UebergabeRead)
def foto_loeschen(uebergabe_id: int, foto_id: int, request: Request, grund: str = "", db: Session = Depends(get_db)):
    """Nimmt das Foto aus dem Protokoll und legt es in den Papierkorb. Nach dem Abschließen nur mit Begründung."""
    akteur = admin_aenderung(db, request)
    u = _uebergabe(db, uebergabe_id)
    foto = _foto(u, foto_id)
    if u.status == "abgeschlossen":
        if len(grund.strip()) < 5:
            raise HTTPException(422, "Aus einem abgeschlossenen Protokoll lässt sich ein Foto nur mit Begründung löschen (mindestens 5 Zeichen).")
        protokollieren(db, foto, "geloescht", grund)
    dokument_id = foto.dokument_id
    u.fotos.remove(foto)
    db.flush()
    try:
        in_papierkorb_legen(db, dokument_id, akteur)
    except HTTPException as fehler:
        # Dient das Bild noch anderswo als Beleg oder liegt es schon im Papierkorb, endet nur die Zuordnung.
        if fehler.status_code not in (404, 409):
            raise
    return _speichern(db, u)


@router.put("/uebergaben/{uebergabe_id}/frist", response_model=UebergabeRead)
def frist_abhaken(uebergabe_id: int, payload: UebergabeFristIn, request: Request, db: Session = Depends(get_db)):
    """Beendet die Erinnerung an die Verjährung, etwa weil keine Ansprüche bestehen, oder schaltet sie wieder ein."""
    admin_aenderung(db, request)
    u = _uebergabe(db, uebergabe_id)
    if service.frist_bis(u) is None:
        raise HTTPException(409, "Die Frist gibt es nur beim abgeschlossenen Auszug.")
    u.frist_erledigt_am = zeitbasis.heute() if payload.erledigt else None
    return _speichern(db, u)


@router.get("/uebergaben/{uebergabe_id}/protokoll.pdf", response_class=Response,
            responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}})
def protokoll_pdf(uebergabe_id: int, zum_ausfuellen: bool = False, db: Session = Depends(get_db)):
    """Protokoll mit den erfassten Angaben oder, solange es ein Entwurf ist, mit leeren Feldern zum Ausfüllen vor Ort."""
    from app.reports import report_uebergabe

    u = _entwurf(db, uebergabe_id) if zum_ausfuellen else _uebergabe(db, uebergabe_id)
    return Response(report_uebergabe.pdf(service.lesen(db, u), leer=zum_ausfuellen), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="uebergabeprotokoll_{u.art}_vertrag_{u.mietvertrag_id}.pdf"',
    })
