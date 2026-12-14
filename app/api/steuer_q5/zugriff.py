"""Persönliche Auszüge der steuerlichen Zuordnung und ausdrückliche Freigaben je Abschlussfeld."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app import security, zugriff_q5
from app.api.auth import admin_aenderung
from app.api.steuer import _zahl
from app.db import get_db
from app.models_auth import Benutzer, Q5FeldFreigabe
from app.models_q5 import SteuerJahresabschluss, SteuerZurechnungskreis
from app.reports.report_q5 import FELDER, csv_bytes, pdf_bytes
from app.services.audit import sicherheit_protokollieren
from app.services.q5.regeln import HINWEIS
from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_q5 import GEMEINSAME_FELDER, Q5Feld
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(prefix="/steuer/q5", tags=["steuer-q5"])
Jahr = Annotated[int, Query(ge=1900, le=2200)]
Begruendung = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Kreisjahr(BaseModel):
    kreis_id: int
    jahr: int


class FreigegebenerAnteil(BaseModel):
    eigentuemer_id: int
    werte: dict[Q5Feld, Decimal]


class EigenerAnteil(FreigegebenerAnteil):
    orientierung: str
    ergebnis: Decimal
    pool_rundung: Decimal | None


class PersoenlicherAuszug(Kreisjahr):
    bestaetigt_am: datetime
    eigene_anteile: list[EigenerAnteil]
    gemeinsame_felder: dict[Q5Feld, Decimal]
    weitere_anteile: list[FreigegebenerAnteil]


class FeldAuswahl(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eigentuemer_id: int | None = None
    feld: Q5Feld


class FreigabeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    benutzer_id: int
    abschluss_id: int | None = Field(default=None, gt=0)
    felder: list[FeldAuswahl] = Field(min_length=1, max_length=100)
    zweck: Begruendung
    grundlage: Begruendung
    gueltig_ab: date = Field(default_factory=zeitbasis.heute)
    gueltig_bis: date | None = None


class FeldFreigabeOut(FeldAuswahl):
    model_config = ConfigDict(from_attributes=True)
    id: int
    abschluss_id: int
    benutzer_id: int
    zweck: str
    grundlage: str
    gueltig_ab: date
    gueltig_bis: date | None
    erstellt_am: datetime
    widerrufen_am: datetime | None


def _auszug(db: Session, request: Request, kreis_id: int, jahr: int) -> PersoenlicherAuszug:
    benutzer_id = eigentuemer_benutzer_id(request)
    zugriff = zugriff_q5.jahreszugriff(db, benutzer_id, kreis_id, jahr)
    if zugriff is None:
        raise HTTPException(404, "Bestätigter Steuerabschluss nicht gefunden.")
    return PersoenlicherAuszug.model_validate(zugriff_q5.auszug(db, benutzer_id, zugriff))


@router.get("/eigene-kreise", dependencies=[eigentuemer_lesen], response_model=list[Kreisjahr])
def eigene_kreise(jahr: Jahr, request: Request, db: Session = Depends(get_db)):
    return zugriff_q5.sichtbare_kreisjahre(db, eigentuemer_benutzer_id(request), jahr)


@router.get("/eigene-kreise/{kreis_id}", dependencies=[eigentuemer_lesen], response_model=PersoenlicherAuszug)
def persoenlicher_auszug(kreis_id: int, jahr: Jahr, request: Request, db: Session = Depends(get_db)):
    return _auszug(db, request, kreis_id, jahr)


def _auszugszeilen(auszug: PersoenlicherAuszug) -> list[list[str]]:
    zeilen = [
        ["Metadaten", "", "", "", "", "Steuerjahr", str(auszug.jahr), ""],
        ["Metadaten", "", "", "", "", "Zurechnungskreis", str(auszug.kreis_id), ""],
        ["Metadaten", "", "", "", "", "Bestätigt am", auszug.bestaetigt_am.date().isoformat(), ""],
        ["Hinweis", "", "", "", "", "", HINWEIS, ""],
    ]
    for anteil in auszug.eigene_anteile:
        person = str(anteil.eigentuemer_id)
        zeilen.append(["Orientierung", person, "", "", "", "", anteil.orientierung, ""])
        werte = {**anteil.werte, "ergebnis": anteil.ergebnis}
        for feld, betrag in werte.items():
            zeilen.append(["Eigener Anteil", person, "", "", "", FELDER[feld], "", _zahl(betrag)])
        if anteil.pool_rundung is not None:
            zeilen.append(["Eigener Anteil", person, "", "", "", "Jahrespool-Rundungsdifferenz", "", _zahl(anteil.pool_rundung)])
    for feld, betrag in auszug.gemeinsame_felder.items():
        zeilen.append(["Gemeinsam freigegeben", "", "", "", "", FELDER[feld], "", _zahl(betrag)])
    for anteil in auszug.weitere_anteile:
        for feld, betrag in anteil.werte.items():
            zeilen.append(["Weiterer freigegebener Anteil", str(anteil.eigentuemer_id), "", "", "", FELDER[feld], "", _zahl(betrag)])
    return zeilen


@router.get("/eigene-kreise/{kreis_id}/csv", dependencies=[eigentuemer_lesen], response_class=Response)
def persoenlicher_csv(kreis_id: int, jahr: Jahr, request: Request, db: Session = Depends(get_db)):
    zeilen = _auszugszeilen(_auszug(db, request, kreis_id, jahr))
    return Response(csv_bytes(zeilen), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="q5_auszug_{kreis_id}_{jahr}.csv"',
    })


@router.get("/eigene-kreise/{kreis_id}/pdf", dependencies=[eigentuemer_lesen], response_class=Response)
def persoenlicher_pdf(kreis_id: int, jahr: Jahr, request: Request, db: Session = Depends(get_db)):
    zeilen = _auszugszeilen(_auszug(db, request, kreis_id, jahr))
    return Response(pdf_bytes(zeilen), media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="q5_auszug_{kreis_id}_{jahr}.pdf"',
    })


@router.get("/kreise/{kreis_id}/freigaben", dependencies=[nur_admin], response_model=list[FeldFreigabeOut])
def feldfreigaben(kreis_id: int, jahr: Jahr, db: Session = Depends(get_db)):
    if db.get(SteuerZurechnungskreis, kreis_id) is None:
        raise HTTPException(404, "Zurechnungskreis nicht gefunden.")
    return db.scalars(
        select(Q5FeldFreigabe).join(SteuerJahresabschluss)
        .where(SteuerJahresabschluss.kreis_id == kreis_id, SteuerJahresabschluss.jahr == jahr)
        .order_by(Q5FeldFreigabe.id),
    ).all()


@router.post("/kreise/{kreis_id}/freigaben", dependencies=[nur_admin],
             response_model=list[FeldFreigabeOut], status_code=201)
def felder_freigeben(kreis_id: int, jahr: Jahr, payload: FreigabeIn, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    empfaenger = db.get(Benutzer, payload.benutzer_id)
    if empfaenger is None or not empfaenger.aktiv or "eigentuemer" not in security.aktive_rollen(db, empfaenger.id):
        raise HTTPException(422, "Der Empfänger benötigt ein aktives Eigentümerkonto.")
    if payload.gueltig_bis is not None and payload.gueltig_bis < payload.gueltig_ab:
        raise HTTPException(422, "Das Ende der Freigabe liegt vor ihrem Beginn.")
    zugriff = zugriff_q5.jahreszugriff(db, empfaenger.id, kreis_id, jahr)
    if zugriff is None:
        raise HTTPException(422, "Der Empfänger benötigt einen belegten persönlichen Anteil an diesem Kreisjahr.")
    if payload.abschluss_id is not None and payload.abschluss_id != zugriff.abschluss.id:
        raise HTTPException(409, "Der bestätigte Steuerabschluss hat sich geändert. Bitte den Abschluss neu laden.")
    beteiligte = {p["eigentuemer_id"] for p in zugriff.auswertung["beteiligte"]}
    freigabefelder = dict.fromkeys((feld.eigentuemer_id, feld.feld) for feld in payload.felder)
    for person, feld in freigabefelder:
        if person is None and feld not in GEMEINSAME_FELDER:
            raise HTTPException(422, "Persönliche Felder brauchen einen ausdrücklich benannten Beteiligten.")
        if person is not None and person not in beteiligte:
            raise HTTPException(422, "Die Person ist in diesem Abschluss nicht zugeordnet.")

    f = Q5FeldFreigabe
    vorhandene = {}
    for freigabe in db.scalars(select(f).where(
        f.abschluss_id == zugriff.abschluss.id, f.benutzer_id == empfaenger.id,
        f.widerrufen_am.is_(None), f.zweck == payload.zweck, f.grundlage == payload.grundlage,
        f.gueltig_ab == payload.gueltig_ab, f.gueltig_bis == payload.gueltig_bis,
    ).order_by(f.id)):
        vorhandene.setdefault((freigabe.eigentuemer_id, freigabe.feld), freigabe)

    zeilen, neue = [], []
    jetzt = security.utc_now()
    for person, feld in freigabefelder:
        freigabe = vorhandene.get((person, feld))
        if freigabe is None:
            freigabe = Q5FeldFreigabe(
                abschluss_id=zugriff.abschluss.id, benutzer_id=empfaenger.id, eigentuemer_id=person, feld=feld,
                zweck=payload.zweck, grundlage=payload.grundlage, gueltig_ab=payload.gueltig_ab,
                gueltig_bis=payload.gueltig_bis, erteilt_von=akteur, erstellt_am=jetzt,
            )
            neue.append(freigabe)
        zeilen.append(freigabe)
    db.add_all(neue)
    db.flush()
    for freigabe in neue:
        sicherheit_protokollieren(db, "q5_feld_freigegeben", ziel=freigabe.id, akteur=akteur)
    antwort = [FeldFreigabeOut.model_validate(freigabe) for freigabe in zeilen]
    db.commit()
    return antwort


@router.post("/freigaben/{freigabe_id}/widerrufen", dependencies=[nur_admin], status_code=204)
def feldfreigabe_widerrufen(freigabe_id: int, request: Request, db: Session = Depends(get_db)):
    akteur = admin_aenderung(db, request)
    freigabe = db.get(Q5FeldFreigabe, freigabe_id)
    if freigabe is None:
        raise HTTPException(404, "Feldfreigabe nicht gefunden.")
    if freigabe.widerrufen_am is None:
        freigabe.widerrufen_am = security.utc_now()
        sicherheit_protokollieren(db, "q5_feldfreigabe_widerrufen", ziel=freigabe.id, akteur=akteur)
    db.commit()
