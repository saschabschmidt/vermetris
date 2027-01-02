"""Dokumente zu Verträgen, Objekten, Einheiten und Darlehen (Plan-Schritt 2.6)."""
from datetime import date, datetime
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import admin_aenderung
from app.db import get_db
from app import zugriff_dokumente
from app.models import AusgabeGruppe, Grundsteuerbescheid
from app.models_auth import DokumentFreigabe
from app.models_extensions import Dokument
from app.schemas import AblageStatusRead, DokumentRead, DokumentUpdate, PruefsummeRead
from app.services import dokumente as service

from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(prefix="/dokumente", tags=["dokumente"])


class EigenesDokument(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    objekt_typ: str
    objekt_id: int
    kategorie: str
    dateiname: str
    mime_typ: str | None
    dokument_datum: date | None


class FreigabeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    von: date
    bis: date
    grundlage: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    weitere_einheiten: set[int] = Field(default_factory=set, max_length=100)
    nur_erstfreigabe: bool = False
    objektweiter_inhalt_geprueft: bool = Field(
        False, description="Admin bestätigt, dass Inhalt und Dateiname für den Objekt-Lesescope geeignet sind und keine gesondert geschützten Daten enthalten.",
    )


class FreigabeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    von: date
    bis: date
    erstellt_am: datetime


def _sichtbares_dokument(db: Session, benutzer_id: int | None, dokument_id: int) -> Dokument:
    dok = zugriff_dokumente.sichtbare_dokumente(db, benutzer_id).filter(Dokument.id == dokument_id).one_or_none()
    if dok is None:
        raise HTTPException(404, "Dokument nicht gefunden.")
    return dok


@router.get("/eigene", dependencies=[eigentuemer_lesen], response_model=list[EigenesDokument])
def eigene_liste(
    request: Request, objekt_typ: str | None = None, objekt_id: int | None = None,
    db: Session = Depends(get_db),
):
    q = zugriff_dokumente.sichtbare_dokumente(db, eigentuemer_benutzer_id(request))
    if objekt_typ is not None:
        q = q.filter(Dokument.objekt_typ == objekt_typ)
    if objekt_id is not None:
        q = q.filter(Dokument.objekt_id == objekt_id)
    return q.order_by(Dokument.dokument_datum.desc().nullslast(), Dokument.id.desc()).all()


@router.get("/eigene/{dokument_id}", dependencies=[eigentuemer_lesen], response_model=EigenesDokument)
def eigenes_dokument(dokument_id: int, request: Request, db: Session = Depends(get_db)):
    return _sichtbares_dokument(db, eigentuemer_benutzer_id(request), dokument_id)


@router.get("/ablage", dependencies=[nur_admin], response_model=AblageStatusRead)
def ablage_status():
    """Nur Erreichbarkeit der Ablage; keine Host-/NAS-Pfade an den Browser geben."""
    status = service.ablage_pruefen()
    # Der absolute Server-/NAS-Pfad bleibt im Serverprotokoll.
    # Der Browser braucht nur den Erreichbarkeitsstatus.
    return {
        "eigener_ort": status.eigener_ort,
        "verfuegbar": status.verfuegbar,
        "meldung": ("Dokumentenablage ist bereit." if status.verfuegbar else
                    "Der konfigurierte Ablageort existiert nicht oder ist nicht beschreibbar. Serverprotokoll und Mount prüfen."),
    }


@router.get("/kategorien", dependencies=[nur_admin], response_model=dict[str, str])
def kategorien():
    return service.KATEGORIEN


@router.get("", dependencies=[nur_admin], response_model=List[DokumentRead])
def liste(
    objekt_typ: Optional[str] = Query(None, description="mietvertrag, immobilie, einheit oder darlehen"),
    objekt_id: Optional[int] = None,
    papierkorb: bool = Query(False, description="true = nur gelöschte Dokumente"),
    db: Session = Depends(get_db),
):
    q = db.query(Dokument)
    q = q.filter(Dokument.geloescht_am.isnot(None)) if papierkorb else q.filter(Dokument.geloescht_am.is_(None))
    if objekt_typ is not None:
        q = q.filter(Dokument.objekt_typ == objekt_typ)
    if objekt_id is not None:
        q = q.filter(Dokument.objekt_id == objekt_id)
    return q.order_by(Dokument.dokument_datum.desc().nullslast(), Dokument.id.desc()).all()


@router.post("", dependencies=[nur_admin], response_model=DokumentRead, status_code=201)
def hochladen(
    datei: UploadFile = File(...),
    objekt_typ: str = Form(...),
    objekt_id: int = Form(...),
    kategorie: str = Form("sonstiges"),
    dokument_datum: Optional[date] = Form(None),
    beschreibung: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """PDF, JPG oder PNG bis 25 MB hochladen. Dieselbe Datei zweimal ergibt 409."""
    return service.speichern(
        db, datei.file, datei.filename or "", objekt_typ, objekt_id, kategorie, dokument_datum, (beschreibung or "").strip() or None
    )


@router.get("/{dokument_id}", dependencies=[nur_admin], response_model=DokumentRead)
def lesen(dokument_id: int, db: Session = Depends(get_db)):
    return service.dokument_oder_404(db, dokument_id, auch_geloeschte=True)


@router.get("/{dokument_id}/datei", dependencies=[eigentuemer_lesen], response_class=FileResponse)
def datei(dokument_id: int, request: Request, download: bool = False, db: Session = Depends(get_db)):
    """Datei ansehen (im Browser) oder mit ?download=true herunterladen."""
    benutzer_id = eigentuemer_benutzer_id(request)
    if benutzer_id is not None:
        dok = _sichtbares_dokument(db, benutzer_id, dokument_id)
        inhalt = zugriff_dokumente.dokument_bytes(dok)
        disposition = "attachment" if download else "inline"
        endung = service.DATEITYPEN[dok.mime_typ][1]
        return Response(inhalt, media_type=dok.mime_typ, headers={
            "Content-Disposition": f'{disposition}; filename="dokument_{dok.id}{endung}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })
    dok = service.dokument_oder_404(db, dokument_id, auch_geloeschte=True)
    pfad = service.datei_pfad(dok)
    return FileResponse(
        pfad,
        media_type=dok.mime_typ or "application/octet-stream",
        filename=dok.dateiname,
        content_disposition_type="attachment" if download else "inline",
        # Nur geprüfte PDF/JPG/PNG werden ausgeliefert; nosniff verhindert Umdeutung des Inhalts.
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/{dokument_id}/vorschau", dependencies=[eigentuemer_lesen], response_class=Response)
def vorschau(dokument_id: int, request: Request, breite: int = 480, db: Session = Depends(get_db)):
    """Verkleinerte Vorschau eines Bildes als JPEG (Breite 64–1600 Pixel)."""
    benutzer_id = eigentuemer_benutzer_id(request)
    if benutzer_id is None:
        dok = service.dokument_oder_404(db, dokument_id, auch_geloeschte=True)
        inhalt = None
        cache = "private, max-age=3600"
    else:
        dok = _sichtbares_dokument(db, benutzer_id, dokument_id)
        inhalt = zugriff_dokumente.dokument_bytes(dok)
        cache = "private, no-store"
    return Response(content=service.vorschau(dok, breite, inhalt=inhalt), media_type="image/jpeg",
                    headers={"Cache-Control": cache, "X-Content-Type-Options": "nosniff"})


@router.post("/{dokument_id}/freigabe", dependencies=[nur_admin], response_model=FreigabeOut, status_code=201)
def freigeben(dokument_id: int, payload: FreigabeIn, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    dok = service.dokument_oder_404(db, dokument_id)
    if payload.nur_erstfreigabe and db.scalar(select(DokumentFreigabe.id).where(
        DokumentFreigabe.dokument_id == dokument_id, DokumentFreigabe.widerrufen_am.is_(None),
        DokumentFreigabe.nur_aenderung.is_(False),
    ).limit(1)) is not None:
        raise HTTPException(409, "Für den Beleg besteht bereits eine Freigabe. Bitte die Auswahl neu laden.")
    freigabe = zugriff_dokumente.freigeben(db, dok, **payload.model_dump(exclude={"nur_erstfreigabe"}), akteur=akteur)
    antwort = FreigabeOut.model_validate(freigabe)
    db.commit()
    return antwort


@router.post("/{dokument_id}/freigabe/widerrufen", dependencies=[nur_admin], status_code=204)
def widerrufen(dokument_id: int, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    service.dokument_oder_404(db, dokument_id)
    zugriff_dokumente.widerrufen(db, dokument_id, akteur)
    db.commit()


@router.post("/{dokument_id}/pruefen", dependencies=[nur_admin], response_model=PruefsummeRead)
def pruefen(dokument_id: int, db: Session = Depends(get_db)):
    """Vergleicht die Datei mit der beim Hochladen gespeicherten SHA-256-Prüfsumme."""
    return service.pruefsumme_pruefen(service.dokument_oder_404(db, dokument_id, auch_geloeschte=True))


@router.patch("/{dokument_id}", dependencies=[nur_admin], response_model=DokumentRead)
def aendern(dokument_id: int, payload: DokumentUpdate, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    dok = service.dokument_oder_404(db, dokument_id)
    daten = payload.model_dump(exclude_unset=True)
    if "kategorie" in daten and daten["kategorie"] not in service.KATEGORIEN:
        raise HTTPException(status_code=422, detail=f"Unbekannte Kategorie „{daten['kategorie']}“.")
    if any(getattr(dok, feld) != wert for feld, wert in daten.items()):
        zugriff_dokumente.widerrufen(db, dokument_id, akteur)
    for feld, wert in daten.items():
        setattr(dok, feld, wert)
    db.commit()
    db.refresh(dok)
    return dok


@router.delete("/{dokument_id}", dependencies=[nur_admin], status_code=204)
def loeschen(dokument_id: int, request: Request, db: Session = Depends(get_db)):
    """Verschiebt das Dokument in den Papierkorb (Datei und Eintrag bleiben erhalten)."""
    in_papierkorb_legen(db, dokument_id, admin_aenderung(db, request))


def in_papierkorb_legen(db: Session, dokument_id: int, akteur: int | None) -> None:
    """Löscht ein Dokument; 409, solange es anderswo als Beleg dient."""
    dok = service.dokument_oder_404(db, dokument_id)
    from app.services import anschaffungspruefung, betriebskosten, uebergabe

    db.query(Dokument.id).filter_by(id=dokument_id).with_for_update().scalar()
    if betriebskosten.beleg_in_verwendung(db, dokument_id):
        raise HTTPException(409, "Der Beleg gehört zur Historie einer Betriebskostenabrechnung.")
    if uebergabe.dokument_verwendet(db, dokument_id):
        raise HTTPException(409, "Das Dokument gehört zu einem Übergabeprotokoll.")
    if db.scalar(select(Grundsteuerbescheid.vorlage_id).where(
        Grundsteuerbescheid.dokument_id == dokument_id,
    ).limit(1)) is not None:
        raise HTTPException(409, "Der Beleg ist mit einem Grundsteuerbescheid verknüpft.")
    if db.scalar(select(AusgabeGruppe.id).where(AusgabeGruppe.dokument_id == dokument_id).limit(1)) is not None:
        raise HTTPException(409, "Bitte den Beleg zuerst aus den Ausgabengruppen und Vorlagengruppen entfernen.")
    if service.partei_beleg_in_verwendung(db, dokument_id):
        raise HTTPException(409, "Der Beleg ist einer Vertragspartei zugeordnet (Ein-/Austritt). Bitte zuerst dort entfernen.")
    if service.kautionsanteil_beleg_in_verwendung(db, dokument_id):
        raise HTTPException(409, "Der Beleg ist einer Kautionsabtretung zugeordnet (Kautionsanteil). Bitte zuerst dort entfernen.")
    if anschaffungspruefung.beleg_in_verwendung(db, dokument_id):
        raise HTTPException(409, "Der Beleg wird für eine 15-%-Prüfung verwendet.")
    from app.services import weg_abrechnung
    if weg_abrechnung.beleg_in_verwendung(db, dokument_id):
        raise HTTPException(409, "Der Beleg ist mit einer WEG-Jahresabrechnung verknüpft.")
    from app.services import wirtschaftsplan
    if wirtschaftsplan.beleg_in_verwendung(db, dokument_id):
        raise HTTPException(409, "Der Beleg ist mit einem Wirtschaftsplan verknüpft.")
    zugriff_dokumente.widerrufen(db, dokument_id, akteur)
    service.in_papierkorb(db, dok)


@router.post("/{dokument_id}/wiederherstellen", dependencies=[nur_admin], response_model=DokumentRead)
def wiederherstellen(dokument_id: int, db: Session = Depends(get_db)):
    dok = service.dokument_oder_404(db, dokument_id, auch_geloeschte=True)
    if dok.geloescht_am is None:
        return dok
    return service.wiederherstellen(db, dok)
