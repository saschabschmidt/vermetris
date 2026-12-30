"""Unterlagen für die Bank: Tabellen, Mietaufstellung und Bericht zur Auswahl, Vorschau und Download."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.reports.banktabellen import csv_bytes, xlsx_bytes
from app.services.banktabellen import Ergebnis, berechnen
from app.zugriff import nur_admin

router = APIRouter(prefix="/banktabellen", tags=["banktabellen"], dependencies=[nur_admin])


class FinanzierungZeile(BaseModel):
    kuerzel: str | None
    erwerb_id: int | None = None  # nur je Erwerb
    erwerb: str | None = None
    einheit_ids: list[int]
    marktwert: Decimal | None
    faktor: Decimal | None
    wohnflaeche: Decimal | None
    darlehen_gesamt: Decimal
    restschuld: Decimal | None
    ltv: Decimal | None  # Verschuldungsgrad nach der eingestellten LTV-Wertbasis
    ltv_quelle: str | None  # ertragswert | gutachten | bewertung | kaufpreis | None
    ltv_details: dict
    zinsbindung: list[str]
    monatsrate: Decimal | None
    jahresnettokaltmiete: Decimal | None
    miete_geschaetzt: bool
    darlehen_anteilig: bool
    besonderheit: str | None


class EigentumZeile(BaseModel):
    kuerzel: str | None
    einheit_id: int
    erwerb: str | None = None
    eigentuemer: str | None
    wohnflaeche: Decimal | None
    iban: str | None
    kaltmiete: Decimal | None
    warmmiete: Decimal | None
    stellplatz: Decimal | None
    besonderheit: str | None


class AdressZeile(BaseModel):
    kuerzel: str | None
    einheit_id: int
    erwerb: str | None = None
    adresse: str
    mieter: str | None


class Auswahleinheit(BaseModel):
    id: int
    kuerzel: str | None
    typ: str
    objekt_id: int
    objekt: str
    erwerb_id: int | None
    erwerb: str | None
    eigentuemer: str | None
    gemeinsam_vermietet_mit: int | None  # Haupteinheit des laufenden Vertrags, auch wenn sie nicht ausgewählt ist
    mitvermietet_bei: int | None  # dieselbe, wenn beide ausgewählt sind
    ausgewaehlt: bool


class Bankvorschau(BaseModel):
    stichtag: date
    faktor_einheitlich: Decimal | None
    finanzierung: list[FinanzierungZeile]
    eigentum: list[EigentumZeile]
    adressen: list[AdressZeile]
    fehler: list[str]
    hinweise: list[str]
    einheiten: list[Auswahleinheit]
    je_erwerb: bool = False


def _stichtag(stichtag: date | None) -> date:
    tag = stichtag or zeitbasis.heute()
    if tag > zeitbasis.heute():
        raise HTTPException(422, "Der Berichtsstichtag darf höchstens bis heute reichen.")
    return tag


def _ergebnis(db: Session, stichtag: date | None, einheit_ids: list[int] | None, haeuser: list[int] | None,
              iban_voll: bool, je_erwerb: bool = False) -> Ergebnis:
    return berechnen(db, _stichtag(stichtag), einheit_ids, haeuser, iban_voll, je_erwerb=je_erwerb)


def _exportierbar(e: Ergebnis) -> Ergebnis:
    if e.fehler:
        raise HTTPException(422, "Bitte zuerst die Kürzel korrigieren: " + " ".join(e.fehler))
    if not e.finanzierung:
        raise HTTPException(422, "Es ist keine Einheit ausgewählt.")
    return e


Einheiten = Annotated[list[int] | None, Query(description="Ausgewählte Einheiten; leer = alle")]
Haeuser = Annotated[list[int] | None, Query(description="Objekte, die in Tabelle 1 als ein Haus erscheinen")]
JeErwerb = Annotated[bool, Query(description="Tabelle 1 je Erwerb statt je Einheit/Haus; Tabellen 2 und 3 mit Spalte Erwerb")]


@router.get("/vorschau", response_model=Bankvorschau)
def vorschau(response: Response, stichtag: date | None = None, einheit_ids: Einheiten = None, haeuser: Haeuser = None,
             iban_voll: bool = False, je_erwerb: JeErwerb = False, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    e = _ergebnis(db, stichtag, einheit_ids, haeuser, iban_voll, je_erwerb)
    return Bankvorschau(**e.__dict__)


@router.get("/export.csv", response_class=Response,
            responses={200: {"content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}}}})
def export_csv(tabelle: Annotated[int, Query(ge=1, le=3)], stichtag: date | None = None, einheit_ids: Einheiten = None,
               haeuser: Haeuser = None, iban_voll: bool = False, je_erwerb: JeErwerb = False, db: Session = Depends(get_db)):
    e = _exportierbar(_ergebnis(db, stichtag, einheit_ids, haeuser, iban_voll, je_erwerb))
    return Response(csv_bytes(e, tabelle), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="banktabelle_{tabelle}_{e.stichtag.isoformat()}.csv"',
        "Cache-Control": "no-store",
    })


@router.get("/export.xlsx", response_class=Response, responses={200: {"content": {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {"schema": {"type": "string", "format": "binary"}}}}})
def export_xlsx(stichtag: date | None = None, einheit_ids: Einheiten = None, haeuser: Haeuser = None,
                iban_voll: bool = False, je_erwerb: JeErwerb = False, db: Session = Depends(get_db)):
    e = _exportierbar(_ergebnis(db, stichtag, einheit_ids, haeuser, iban_voll, je_erwerb))
    return Response(xlsx_bytes(e), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={
        "Content-Disposition": f'attachment; filename="banktabellen_{e.stichtag.isoformat()}.xlsx"',
        "Cache-Control": "no-store",
    })


@router.get("/bericht.pdf", response_class=Response,
            responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}})
def bankbericht(stichtag: date | None = None, einheit_ids: Einheiten = None, haeuser: Haeuser = None,
                je_erwerb: JeErwerb = False, db: Session = Depends(get_db)):
    """Bankbericht über die gewählten Einheiten, auch aus mehreren Objekten."""
    from app.reports.report_bankauswahl import bankbericht_auswahl
    from app.services.bankauswahl import KeineEinheit

    tag = _stichtag(stichtag)
    try:
        inhalt = bankbericht_auswahl(db, tag, einheit_ids, haeuser, je_erwerb)
    except KeineEinheit as fehler:
        raise HTTPException(422, str(fehler)) from fehler
    return Response(inhalt, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="bankbericht_{tag.isoformat()}.pdf"', "Cache-Control": "no-store",
    })


# --- Mietaufstellung zum Stichtag -------------------------------------------------------------

class MietaufstellungZeile(BaseModel):
    kuerzel: str
    einheit_id: int
    objekt: str
    typ: str
    wohnflaeche: Decimal | None
    mietpartei: str | None
    mietbeginn: date | None
    vertragsende: str | None
    mietart: str | None
    kaltmiete: Decimal | None
    kaltmiete_je_qm: Decimal | None
    nk_vorauszahlung: Decimal | None
    stellplatz: Decimal | None
    letzte_mietaenderung: date | None
    rueckstand: Decimal | None
    leerstand: bool
    besonderheit: str | None


class MietaufstellungSumme(BaseModel):
    einheiten: int
    vermietet: int
    leerstand: int
    wohnflaeche: Decimal | None
    kaltmiete: Decimal
    jahresnettokaltmiete: Decimal
    nk_vorauszahlung: Decimal
    stellplatz: Decimal
    rueckstand: Decimal
    leerstandsquote: Decimal | None


class Mietaufstellung(BaseModel):
    stichtag: date
    mieter_namen: bool
    zeilen: list[MietaufstellungZeile]
    summe: MietaufstellungSumme
    hinweise: list[str]


def _mietaufstellung(db: Session, stichtag: date | None, einheit_ids: list[int] | None, mieter_namen: bool):
    from app.services import mietaufstellung

    return mietaufstellung.berechnen(db, _stichtag(stichtag), einheit_ids, mieter_namen)


def _mietaufstellung_export(db: Session, stichtag: date | None, einheit_ids: list[int] | None, mieter_namen: bool):
    e = _mietaufstellung(db, stichtag, einheit_ids, mieter_namen)
    if not e.zeilen:
        raise HTTPException(422, "Es ist keine Einheit ausgewählt.")
    return e


@router.get("/mietaufstellung", response_model=Mietaufstellung)
def mietaufstellung_vorschau(response: Response, stichtag: date | None = None, einheit_ids: Einheiten = None,
                             mieter_namen: bool = False, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return Mietaufstellung(**_mietaufstellung(db, stichtag, einheit_ids, mieter_namen).__dict__)


@router.get("/mietaufstellung.xlsx", response_class=Response, responses={200: {"content": {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {"schema": {"type": "string", "format": "binary"}}}}})
def mietaufstellung_xlsx(stichtag: date | None = None, einheit_ids: Einheiten = None, mieter_namen: bool = False,
                         db: Session = Depends(get_db)):
    from app.reports.mietaufstellung import xlsx_bytes as mietaufstellung_xlsx_bytes

    e = _mietaufstellung_export(db, stichtag, einheit_ids, mieter_namen)
    return Response(mietaufstellung_xlsx_bytes(e), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="mietaufstellung_{e.stichtag.isoformat()}.xlsx"',
                             "Cache-Control": "no-store"})


@router.get("/mietaufstellung.pdf", response_class=Response,
            responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}})
def mietaufstellung_pdf(stichtag: date | None = None, einheit_ids: Einheiten = None, mieter_namen: bool = False,
                        db: Session = Depends(get_db)):
    from app.reports.mietaufstellung import pdf_bytes

    e = _mietaufstellung_export(db, stichtag, einheit_ids, mieter_namen)
    return Response(pdf_bytes(e), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="mietaufstellung_{e.stichtag.isoformat()}.pdf"',
                             "Cache-Control": "no-store"})


# --- Immobilienaufstellung zum Stichtag -------------------------------------------------------

class AufstellungDarlehen(BaseModel):
    darlehen_id: int
    kreditgeber: str
    anteil: Decimal  # Anteil der Position; 1 = ganzes Darlehen
    gesamt: Decimal
    auch_andere: bool  # finanziert auch Einheiten außerhalb der Aufstellung, siehe Fußnote ¹
    ursprung: Decimal
    restschuld: Decimal | None
    rate: Decimal | None
    zinssatz: Decimal | None
    zinsbindung: date | None
    grundschuld: Decimal | None


class AufstellungZeile(BaseModel):
    name: str
    einheit_ids: list[int]
    anschrift: str
    eigentuemer: str
    objektart: str
    baujahr: str | None
    wohnflaeche: Decimal | None
    grundstueck: Decimal | None
    verkehrswert: Decimal | None
    wert_quelle: str | None
    kaltmiete: Decimal | None  # je Monat
    miete_geschaetzt: bool
    kosten: Decimal | None
    darlehen: list[AufstellungDarlehen]
    restschuld: Decimal | None
    rate: Decimal | None
    grundschuld: Decimal | None
    bemerkung: str | None


class AufstellungSumme(BaseModel):
    """Eine Summe ist leer, solange bei einer Position die Angabe fehlt."""
    wohnflaeche: Decimal | None
    verkehrswert: Decimal | None
    kaltmiete: Decimal | None
    kosten: Decimal | None
    restschuld: Decimal | None
    rate: Decimal | None
    grundschuld: Decimal | None
    jahresnettokaltmiete: Decimal | None


class FehlendeAngabe(BaseModel):
    feld: str
    name: str
    ziel: Literal["objekt", "einheit", "darlehen"]
    ziel_id: int


class Immobilienaufstellung(BaseModel):
    stichtag: date
    auszug: bool
    einheiten: int
    einheiten_gesamt: int
    kosten_jahr: int | None
    zeilen: list[AufstellungZeile]
    summe: AufstellungSumme
    offen: list[FehlendeAngabe]
    hinweise: list[str]
    fussnoten: list[str]


AUFSTELLUNG_FORMATE = {
    "pdf": "application/pdf", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "csv": "text/csv; charset=utf-8",
}
MitKosten = Annotated[bool, Query(description="Spalte mit den nicht umlegbaren Kosten des Vorjahres")]


def _immobilienaufstellung(db: Session, stichtag: date | None, einheit_ids: list[int] | None, haeuser: list[int] | None,
                           je_erwerb: bool, mit_kosten: bool):
    from app.services import immobilienaufstellung

    try:
        return immobilienaufstellung.berechnen(db, _stichtag(stichtag), einheit_ids, haeuser, je_erwerb, mit_kosten)
    except immobilienaufstellung.KeineEinheit as fehler:
        raise HTTPException(422, str(fehler)) from fehler


@router.get("/immobilienaufstellung", response_model=Immobilienaufstellung)
def immobilienaufstellung_vorschau(response: Response, stichtag: date | None = None, einheit_ids: Einheiten = None, haeuser: Haeuser = None,
                                   je_erwerb: JeErwerb = False, mit_kosten: MitKosten = False, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return Immobilienaufstellung.model_validate(_immobilienaufstellung(db, stichtag, einheit_ids, haeuser, je_erwerb, mit_kosten), from_attributes=True)


@router.get("/immobilienaufstellung/export", response_class=Response, responses={200: {"content": {
    art.split(";")[0]: {"schema": {"type": "string", "format": "binary"}} for art in AUFSTELLUNG_FORMATE.values()}}})
def immobilienaufstellung_export(format: Literal["pdf", "xlsx", "csv"], stichtag: date | None = None, einheit_ids: Einheiten = None,
                                 haeuser: Haeuser = None, je_erwerb: JeErwerb = False, mit_kosten: MitKosten = False, db: Session = Depends(get_db)):
    from app.reports import immobilienaufstellung as ausgabe

    e = _immobilienaufstellung(db, stichtag, einheit_ids, haeuser, je_erwerb, mit_kosten)
    inhalt = {"pdf": ausgabe.pdf_bytes, "xlsx": ausgabe.xlsx_bytes, "csv": ausgabe.csv_bytes}[format](e)
    zusatz = "_auszug" if e.auszug else ""
    return Response(inhalt, media_type=AUFSTELLUNG_FORMATE[format], headers={
        "Content-Disposition": f'attachment; filename="immobilienaufstellung{zusatz}_{e.stichtag.isoformat()}.{format}"', "Cache-Control": "no-store",
    })
