"""Datensparsamer Mietkontoauszug und vertraglich belegte Nachläufe."""

import csv
from datetime import date, datetime
from io import StringIO
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import security
from app.api.auth import admin_aenderung
from app.db import get_db
from app.models import Forderung, Zahlung, ZahlungZuordnung
from app.models_auth import MietNachlaufFreigabe
from app.models_extensions import Dokument, EigentumsAnteil
from app.services.audit import sicherheit_protokollieren
from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_miete import belegte_mietkonten, mietkonto_auszug
from app.zugriff_zeit import eigentuemer_benutzer_id, zeitraum_pruefen

router = APIRouter(prefix="/miete", tags=["miete"])


class MietkontoVerweis(BaseModel):
    mietvertrag_id: int
    einheit_id: int


class ForderungAuszug(BaseModel):
    id: int
    einheit_id: int
    von: date
    bis: date
    faellig_am: date
    typ: str
    betrag: Decimal
    erlassen: Decimal
    abgeloest: Decimal
    offen: Decimal


class ZahlungAuszug(BaseModel):
    id: int
    forderung_id: int
    datum: date
    betrag: Decimal
    bestaetigter_nachlauf: bool


class MietkontoAuszug(BaseModel):
    mietvertrag_id: int
    stichtag: date
    forderungen: list[ForderungAuszug]
    zahlungen: list[ZahlungAuszug]
    sichtbare_forderungen_summe: Decimal
    sichtbare_zahlungen_summe: Decimal


class NachlaufIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eigentuemer_id: int
    beleg_id: int
    betrag: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class NachlaufOut(NachlaufIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    erstellt_am: datetime
    widerrufen_am: datetime | None


@router.get("/eigene-mietkonten", dependencies=[eigentuemer_lesen], response_model=list[MietkontoVerweis])
def eigene_mietkonten(request: Request, db: Session = Depends(get_db)):
    return belegte_mietkonten(db, eigentuemer_benutzer_id(request))


def _eigener_auszug(db: Session, request: Request, vertrag_id: int, von: date | None, bis: date | None) -> dict:
    zeitraum = None
    if von is not None or bis is not None:
        if von is None or bis is None:
            raise HTTPException(422, "Für einen Zeitraum bitte Von und Bis angeben.")
        zeitraum_pruefen(von, bis)
        zeitraum = (von, bis)
    auszug = mietkonto_auszug(db, eigentuemer_benutzer_id(request), vertrag_id, zeitraum=zeitraum)
    if auszug is None:
        raise HTTPException(404, "Mietkonto nicht gefunden.")
    return auszug


@router.get("/eigene-mietkonten/{vertrag_id}", dependencies=[eigentuemer_lesen], response_model=MietkontoAuszug)
def eigener_mietkontoauszug(
    vertrag_id: int, request: Request, von: date | None = None, bis: date | None = None, db: Session = Depends(get_db),
):
    return _eigener_auszug(db, request, vertrag_id, von, bis)


@router.get("/eigene-mietkonten/{vertrag_id}/csv", dependencies=[eigentuemer_lesen], response_class=Response)
def eigener_mietkontoexport(
    vertrag_id: int, request: Request, von: date | None = None, bis: date | None = None, db: Session = Depends(get_db),
):
    auszug = _eigener_auszug(db, request, vertrag_id, von, bis)
    puffer = StringIO()
    writer = csv.writer(puffer, delimiter=";")
    writer.writerow(["Eintrag", "Forderung", "Von", "Bis", "Datum", "Betrag (EUR)",
                     "Erlassen (EUR)", "Abgelöst (EUR)", "Offen im Auszug (EUR)"])
    for forderung in auszug["forderungen"]:
        writer.writerow(["Forderung", forderung["id"], forderung["von"], forderung["bis"],
                         forderung["faellig_am"],
                         *(str(forderung[feld]).replace(".", ",") for feld in ("betrag", "erlassen", "abgeloest", "offen"))])
    for zahlung in auszug["zahlungen"]:
        art = "Bestätigter Nachlauf" if zahlung["bestaetigter_nachlauf"] else "Zahlung"
        writer.writerow([art, zahlung["forderung_id"], "", "", zahlung["datum"],
                         str(zahlung["betrag"]).replace(".", ","), "", "", ""])
    return Response(puffer.getvalue().encode("utf-8-sig"), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="mietkonto_{vertrag_id}.csv"',
        "Cache-Control": "private, no-store",
    })


@router.get("/zuordnungen/{zuordnung_id}/nachlaeufe", dependencies=[nur_admin], response_model=list[NachlaufOut])
def nachlaeufe(zuordnung_id: int, db: Session = Depends(get_db)):
    if db.get(ZahlungZuordnung, zuordnung_id) is None:
        raise HTTPException(404, "Zahlungszuordnung nicht gefunden.")
    return db.scalars(select(MietNachlaufFreigabe).where(
        MietNachlaufFreigabe.zuordnung_id == zuordnung_id,
        MietNachlaufFreigabe.beleg_id.is_not(None),
    ).order_by(MietNachlaufFreigabe.id)).all()


@router.post("/zuordnungen/{zuordnung_id}/nachlaeufe", dependencies=[nur_admin], response_model=NachlaufOut, status_code=201)
def nachlauf_bestaetigen(zuordnung_id: int, payload: NachlaufIn, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    zeile = db.execute(
        select(ZahlungZuordnung, Forderung, Zahlung)
        .join(Forderung, ZahlungZuordnung.forderung_id == Forderung.id)
        .join(Zahlung, ZahlungZuordnung.zahlung_id == Zahlung.id)
        .where(ZahlungZuordnung.id == zuordnung_id)
    ).one_or_none()
    if zeile is None:
        raise HTTPException(404, "Zahlungszuordnung nicht gefunden.")
    zuordnung, forderung, zahlung = zeile
    if zahlung.art != "miete" or forderung.einheit_id is None or zahlung.datum <= forderung.bis:
        raise HTTPException(422, "Die Zuordnung ist keine belegbare nachlaufende Mietzahlung.")
    anteil = db.scalar(select(EigentumsAnteil.id).where(
        EigentumsAnteil.einheit_id == forderung.einheit_id,
        EigentumsAnteil.eigentuemer_id == payload.eigentuemer_id,
        EigentumsAnteil.zaehler > 0, EigentumsAnteil.nenner > 0,
        EigentumsAnteil.gueltig_ab <= forderung.von,
        EigentumsAnteil.gueltig_bis >= forderung.bis,
        EigentumsAnteil.gueltig_bis < zahlung.datum,
    ).limit(1))
    if anteil is None:
        raise HTTPException(422, "Der frühere Eigentumszeitraum deckt die Forderung nicht ab.")
    beleg = db.get(Dokument, payload.beleg_id)
    if beleg is None or beleg.geloescht_am is not None or beleg.objekt_typ != "mietvertrag" or beleg.objekt_id != forderung.mietvertrag_id:
        raise HTTPException(422, "Der Beleg muss dem betreffenden Mietvertrag zugeordnet sein.")

    bestaetigt = db.scalar(select(func.sum(MietNachlaufFreigabe.betrag)).where(
        MietNachlaufFreigabe.zuordnung_id == zuordnung_id,
        MietNachlaufFreigabe.widerrufen_am.is_(None),
    )) or Decimal(0)
    if bestaetigt + payload.betrag > zuordnung.betrag:
        raise HTTPException(409, "Die bestätigten Teilbeträge übersteigen den zugeordneten Betrag.")
    freigabe = MietNachlaufFreigabe(
        zuordnung_id=zuordnung_id, **payload.model_dump(), erteilt_von=akteur, erstellt_am=security.utc_now(),
    )
    db.add(freigabe)
    db.flush()
    sicherheit_protokollieren(db, "mietnachlauf_bestaetigt", ziel=freigabe.id, akteur=akteur)
    antwort = NachlaufOut.model_validate(freigabe)
    db.commit()
    return antwort


@router.post("/nachlaeufe/{freigabe_id}/widerrufen", dependencies=[nur_admin], status_code=204)
def nachlauf_widerrufen(freigabe_id: int, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    freigabe = db.get(MietNachlaufFreigabe, freigabe_id)
    if freigabe is None:
        raise HTTPException(404, "Nachlauffreigabe nicht gefunden.")
    if freigabe.widerrufen_am is None:
        freigabe.widerrufen_am = security.utc_now()
        sicherheit_protokollieren(db, "mietnachlauf_widerrufen", ziel=freigabe.id, akteur=akteur)
    db.commit()
