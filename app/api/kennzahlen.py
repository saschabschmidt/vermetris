"""Bestandszahlen und -export sowie Rendite-Kennzahlen und Portfolio-Bankbericht."""
import csv
import io
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.schemas import Kennzahlen
from app.services import kennzahlen
from app.services.csv_export import csv_text

from app.zugriff import bestand_lesen, eigentuemer_lesen, nur_admin
from app.zugriff_ausgaben import ausgaben_kennzahlen
from app.zugriff_bestand import aktuelle_objekte, bestandszeilen
from app.zugriff_miete import mietkonto_kennzahlen
from app.zugriff_zeit import eigentuemer_benutzer_id, zeitraum_pruefen

router = APIRouter(tags=["kennzahlen"])


class Bestandszahlen(BaseModel):
    objekte: int
    einheiten: int


@router.get("/kennzahlen/bestand", dependencies=[bestand_lesen], response_model=Bestandszahlen)
def bestand(request: Request, db: Session = Depends(get_db)):
    zeilen = bestandszeilen(aktuelle_objekte(request)).subquery()
    return db.execute(select(
        func.count(distinct(zeilen.c.objekt_id)).label("objekte"),
        func.count(zeilen.c.einheit_id).label("einheiten"),
    )).mappings().one()


@router.get("/reports/bestand.csv", dependencies=[bestand_lesen], response_class=Response, tags=["reports"],
            responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
def bestand_csv(request: Request, db: Session = Depends(get_db)):
    scope = aktuelle_objekte(request)
    umfang = "Gesamtbestand" if scope is None else "Freigegebener Bestand"
    abfrage = bestandszeilen(scope).order_by("objekt_id", "einheit_id")
    puffer = io.StringIO(newline="")
    writer = csv.writer(puffer, delimiter=";")
    writer.writerow(["Objekt-ID", "Objekt", "Adresse", "Einheit-ID", "Einheit", "Typ", "Umfang"])
    for objekt_id, objekt, adresse, einheit_id, einheit, typ in db.execute(abfrage):
        writer.writerow([
            objekt_id, csv_text(objekt), csv_text(adresse), einheit_id,
            csv_text(einheit or ""), csv_text(typ or ""), umfang,
        ])
    return Response(puffer.getvalue().encode("utf-8-sig"), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="vermetris_bestand.csv"',
    })


class Mietkennzahlen(BaseModel):
    von: date
    bis: date
    umfang: str
    forderungen_anzahl: int
    forderungen_summe: Decimal | None
    zahlungsanteile_anzahl: int
    zahlungsanteile_summe: Decimal | None


def _eigene_miete(db: Session, request: Request, von: date, bis: date) -> dict:
    zeitraum_pruefen(von, bis)
    return mietkonto_kennzahlen(db, eigentuemer_benutzer_id(request), von, bis)


@router.get("/kennzahlen/eigene-miete", dependencies=[eigentuemer_lesen], response_model=Mietkennzahlen)
def eigene_miete(request: Request, von: date, bis: date, db: Session = Depends(get_db)):
    return _eigene_miete(db, request, von, bis)


@router.get("/reports/eigene-miete.csv", dependencies=[eigentuemer_lesen], response_class=Response, tags=["reports"],
            responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
def eigene_miete_csv(request: Request, von: date, bis: date, db: Session = Depends(get_db)):
    auswertung = _eigene_miete(db, request, von, bis)
    puffer = io.StringIO(newline="")
    writer = csv.writer(puffer, delimiter=";")
    writer.writerow(["Kennzahl", "Von", "Bis", "Anzahl", "Betrag (EUR)", "Umfang"])
    for art, titel in (("forderungen", "Mietforderungen nach Leistungszeitraum"),
                       ("zahlungsanteile", "Zahlungsanteile nach Buchungstag")):
        summe = auswertung[f"{art}_summe"]
        writer.writerow([
            titel, auswertung["von"], auswertung["bis"], auswertung[f"{art}_anzahl"],
            "" if summe is None else format(summe, ".2f").replace(".", ","), auswertung["umfang"],
        ])
    return Response(puffer.getvalue().encode("utf-8-sig"), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="vermetris_mietauswertung.csv"',
    })


class Ausgabenkennzahlen(BaseModel):
    von: date
    bis: date
    umfang: str
    ausgaben_anzahl: int
    ausgaben_summe: Decimal | None


def _eigene_ausgaben(db: Session, request: Request, von: date, bis: date) -> dict:
    zeitraum_pruefen(von, bis)
    return ausgaben_kennzahlen(db, eigentuemer_benutzer_id(request), von, bis)


@router.get("/kennzahlen/eigene-ausgaben", dependencies=[eigentuemer_lesen], response_model=Ausgabenkennzahlen)
def eigene_ausgaben(request: Request, von: date, bis: date, db: Session = Depends(get_db)):
    return _eigene_ausgaben(db, request, von, bis)


@router.get("/reports/eigene-ausgaben.csv", dependencies=[eigentuemer_lesen], response_class=Response, tags=["reports"],
            responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
def eigene_ausgaben_csv(request: Request, von: date, bis: date, db: Session = Depends(get_db)):
    bericht = _eigene_ausgaben(db, request, von, bis)
    summe = bericht["ausgaben_summe"]
    puffer = io.StringIO(newline="")
    writer = csv.writer(puffer, delimiter=";")
    writer.writerow(["Kennzahl", "Von", "Bis", "Anzahl", "Betrag (EUR)", "Umfang"])
    writer.writerow([
        "Bezahlte Ausgabenpositionen nach Zahlungsdatum", bericht["von"], bericht["bis"], bericht["ausgaben_anzahl"],
        "" if summe is None else format(summe, ".2f").replace(".", ","), bericht["umfang"],
    ])
    return Response(puffer.getvalue().encode("utf-8-sig"), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="vermetris_ausgabenauswertung.csv"',
    })


@router.get("/kennzahlen", dependencies=[nur_admin], response_model=Kennzahlen)
def lesen(jahr: Optional[int] = None, basis: Literal["anschaffung", "wert"] = "anschaffung", db: Session = Depends(get_db)):
    heute = zeitbasis.heute()
    return kennzahlen.portfolio(db, jahr or heute.year - 1, heute, basis, mit_einheiten=True)


@router.get("/reports/portfolio/bank", dependencies=[nur_admin], response_class=Response, tags=["reports"])
def portfolio_bericht(jahr: Optional[int] = None, stichtag: Optional[date] = None,
                      einheit_ids: Annotated[Optional[list[int]], Query(description="Ausgewählte Einheiten; leer = ganzer Bestand")] = None,
                      db: Session = Depends(get_db)):
    from app.reports.report_portfolio import portfolio_pdf
    from app.services.bankauswahl import KeineEinheit

    tag = stichtag or zeitbasis.heute()
    if tag > zeitbasis.heute():
        raise HTTPException(422, "Der Berichtsstichtag darf höchstens bis heute reichen.")
    jahr = jahr or tag.year - 1
    try:
        inhalt = portfolio_pdf(db, jahr, tag, einheit_ids)
    except KeineEinheit as fehler:
        raise HTTPException(422, str(fehler)) from fehler
    return Response(inhalt, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="vermetris_portfolio_{jahr}.pdf"'})
