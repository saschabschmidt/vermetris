"""Steuerliche Aufstellung je Objekt oder Aktenzeichen und Jahr: JSON, CSV und PDF."""
import csv
import io
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.models import Immobilie
from app.reports.report_steuer import pdf
from app.schemas import Steueraufstellung, SteueraufstellungAktenzeichen, UntervermietungAufstellung
from app.services.csv_export import csv_text as _csv_text
from app.services.anlage_v import vordruck_kurz
from app.services.steuer import aufstellung
from app.services.steuer_aktenzeichen import aufstellung_je_aktenzeichen, hinweise_je_objekt

from app.zugriff import nur_admin

router = APIRouter(prefix="/steuer", tags=["steuer"])


Schluessel = Literal["flaeche", "kaufpreis"]


def _laden(db: Session, immobilie_id: Optional[int], jahr: Optional[int], eigentuemer_id: Optional[int] = None,
           aktenzeichen: Optional[str] = None, schluessel: str = "flaeche", posten: Optional[list] = None) -> dict:
    jahr = jahr or zeitbasis.heute().year - 1
    if immobilie_id is None:
        if aktenzeichen is None:
            raise HTTPException(status_code=422, detail="Bitte ein Objekt oder Aktenzeichen wählen.")
        try:
            return aufstellung_je_aktenzeichen(db, jahr, aktenzeichen, schluessel, eigentuemer_id, posten=posten)
        except ValueError as f:
            raise HTTPException(status_code=422, detail=str(f)) from f

    immobilie = db.get(Immobilie, immobilie_id)
    if immobilie is None:
        raise HTTPException(status_code=404, detail="Objekt nicht gefunden")
    from app.models import Einheit
    from app.services.q5 import alt_hinweis
    from app.services.steuer import az

    gruppe = None
    if aktenzeichen is not None:
        gruppe = {x.id for x in db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id) if az(x) == aktenzeichen.strip()}
    gesperrt, hinweis = alt_hinweis(db, immobilie_id, jahr, gruppe)
    if gesperrt:
        raise HTTPException(status_code=422, detail=hinweis)
    try:
        a = aufstellung(db, immobilie, jahr, aktenzeichen, schluessel, posten=posten)
    except ValueError as f:
        raise HTTPException(status_code=422, detail=str(f))
    if aktenzeichen is not None:
        a["name"] = f"{a['name']} · Aktenzeichen {aktenzeichen.strip() or 'nicht erfasst'}"
    if hinweis:
        a["hinweise"].append(hinweis)
    zeichen = {aktenzeichen.strip()} if aktenzeichen is not None else {z["aktenzeichen"] for z in a["aktenzeichen"]}
    a["hinweise"].extend(hinweise_je_objekt(db, immobilie, zeichen))
    if eigentuemer_id is None:
        return a
    from app.models_extensions import Eigentuemer
    from app.services.eigentum import anteile_im_jahr, steuer_anteilig
    e = db.get(Eigentuemer, eigentuemer_id)
    anteil = anteile_im_jahr(db, immobilie_id, jahr, gruppe).get(eigentuemer_id)
    if e is None or not anteil:
        raise HTTPException(status_code=422, detail="Dieser Eigentümer ist im gewählten Jahr nicht an dem Objekt beteiligt.")
    return steuer_anteilig(a, anteil, e.name)


def _umfang(db: Session, immobilie_id: Optional[int], aktenzeichen: Optional[str]):
    """Objekte und Einheiten des Pakets (für Bescheinigungen); ohne Aktenzeichen alle Einheiten des Objekts."""
    from app.models import Einheit
    from app.reports.steuerpaket_anlagen import Umfang
    from app.services.steuer import az
    from app.services.steuer_aktenzeichen import _gruppen

    if immobilie_id is not None:
        if aktenzeichen is None:
            return Umfang({immobilie_id})
        return Umfang({immobilie_id}, {e.id for e in db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id)
                                       if az(e) == aktenzeichen.strip()})
    gruppe = _gruppen(db, {(aktenzeichen or "").strip()}).get((aktenzeichen or "").strip(), {})
    return Umfang({o.id for o in gruppe}, {e for ids in gruppe.values() for e in ids})


def _dateiname(a: dict, endung: str) -> str:
    name = "".join(c if c.isalnum() and ord(c) <= 255 else "_" for c in a["name"]).strip("_") or "objekt"
    return f"anlage_v_{a['jahr']}_{name}.{endung}"


@router.get("/aufstellung", dependencies=[nur_admin], response_model=Steueraufstellung | SteueraufstellungAktenzeichen)
def lesen(immobilie_id: Optional[int] = None, jahr: Optional[int] = None, eigentuemer_id: Optional[int] = None, db: Session = Depends(get_db), aktenzeichen: Optional[str] = None, schluessel: Schluessel = "flaeche"):
    return _laden(db, immobilie_id, jahr, eigentuemer_id, aktenzeichen, schluessel)


@router.get("/untervermietung", dependencies=[nur_admin], response_model=UntervermietungAufstellung)
def untervermietung_lesen(jahr: Optional[int] = None, db: Session = Depends(get_db)):
    """Aufstellung Untervermietung angemieteter Einheiten (Anlage V-Sonstige) je Hauptmietvertrag (Punkt 11)."""
    from app.services import untervermietung
    return untervermietung.aufstellung(db, jahr or zeitbasis.heute().year - 1)


def _zahl(d) -> str:
    return "" if d is None else f"{Decimal(str(d)):.2f}".replace(".", ",")


def _csv_zeile(writer: csv.writer, werte: list[str]) -> None:
    writer.writerow([_csv_text(w) if i < 3 else w for i, w in enumerate(werte)])


def aufstellung_csv(a: dict) -> bytes:
    """Aufstellung als CSV (Semikolon, BOM für Excel)."""
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    kopf = ["Bereich", "Gruppe", "Posten", "Betrag (EUR)"]
    mit_vordruck = a.get("formularjahr") is not None
    if mit_vordruck:
        kopf.append(f"Zeile/Kz. Anlage V {a['formularjahr']}")

    def zeile(werte: list[str], x: Optional[dict] = None) -> None:
        if mit_vordruck:
            werte = werte + [vordruck_kurz(x.get("vordruck")) if x else ""]
        _csv_zeile(w, werte)

    _csv_zeile(w, kopf)
    for x in a["einnahmen"]:
        zeile(["Einnahmen", "", x["zeile"], _zahl(x["betrag"])], x)
    zeile(["Einnahmen", "", "Summe", _zahl(a["einnahmen_summe"])])
    for g in a["werbungskosten"]:
        for p in g["posten"]:
            zeile(["Werbungskosten", g["gruppe"], p["zeile"], _zahl(p["betrag"])], p)
    for z in a["afa"]:
        zeile(["Werbungskosten", "AfA", z["bezeichnung"], _zahl(z["betrag"])], z)
    zeile(["Werbungskosten", "", "Summe einschließlich AfA", _zahl(a["werbungskosten_gesamt"])])
    for x in a["nicht_abziehbar"]:
        zeile(["Nicht abgezogen", "", x["zeile"], _zahl(x["betrag"])])
    zeile(["Ergebnis", "", "Überschuss (+) / Verlust (−)", _zahl(a["ergebnis"])])
    for h in a["hinweise"]:
        zeile(["Hinweis", "", h, ""])
    return ("﻿" + puffer.getvalue()).encode("utf-8")  # BOM, damit Excel UTF-8 erkennt


@router.get("/aufstellung/csv", dependencies=[nur_admin], response_class=Response)
def als_csv(immobilie_id: Optional[int] = None, jahr: Optional[int] = None, eigentuemer_id: Optional[int] = None, db: Session = Depends(get_db), aktenzeichen: Optional[str] = None, schluessel: Schluessel = "flaeche"):
    a = _laden(db, immobilie_id, jahr, eigentuemer_id, aktenzeichen, schluessel)
    return Response(aufstellung_csv(a), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{_dateiname(a, "csv")}"'})


@router.get("/aufstellung/pdf", dependencies=[nur_admin], response_class=Response)
def als_pdf(immobilie_id: Optional[int] = None, jahr: Optional[int] = None, eigentuemer_id: Optional[int] = None, db: Session = Depends(get_db), aktenzeichen: Optional[str] = None, schluessel: Schluessel = "flaeche"):
    a = _laden(db, immobilie_id, jahr, eigentuemer_id, aktenzeichen, schluessel)
    return Response(pdf(a), media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{_dateiname(a, "pdf")}"'})


@router.get("/anlage-v/pdf", dependencies=[nur_admin], response_class=Response)
def anlage_v_pdf(immobilie_id: Optional[int] = None, jahr: Optional[int] = None, eigentuemer_id: Optional[int] = None,
                 db: Session = Depends(get_db), aktenzeichen: Optional[str] = None, schluessel: Schluessel = "flaeche"):
    """Werte für die Anlage V in der Reihenfolge des amtlichen Vordrucks (Formularjahre ab 2024)."""
    from app.reports import report_anlage_v

    a = _laden(db, immobilie_id, jahr, eigentuemer_id, aktenzeichen, schluessel)
    try:
        inhalt = report_anlage_v.pdf(a)
    except ValueError as f:
        raise HTTPException(status_code=422, detail=str(f)) from f
    name = _dateiname(a, "pdf").replace("anlage_v_", "werte_anlage_v_", 1)
    return Response(inhalt, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


@router.get("/paket.zip", dependencies=[nur_admin], response_class=StreamingResponse,
            responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}})
def uebergabepaket(immobilie_id: Optional[int] = None, jahr: Optional[int] = None, aktenzeichen: Optional[str] = None,
                   schluessel: Schluessel = "flaeche", db: Session = Depends(get_db)):
    """Übergabepaket für die Steuerberatung: Aufstellung, Einzelposten mit Belegnummern, AfA-Verzeichnis, Belege,
    Bescheinigungen des Jahres und Auszug der zugeordneten Bankumsätze."""
    from app.reports.steuerpaket import paket

    posten: list = []
    a = _laden(db, immobilie_id, jahr, None, aktenzeichen, schluessel, posten=posten)
    from app.reports import report_anlage_v

    werte_pdf = report_anlage_v.pdf(a) if a.get("formularjahr") is not None else None
    datei = paket(db, a, posten, pdf(a), aufstellung_csv(a), umfang=_umfang(db, immobilie_id, aktenzeichen),
                  werte_anlage_v_pdf=werte_pdf)
    name = _dateiname(a, "zip").replace("anlage_v_", "uebergabe_", 1)
    return StreamingResponse(datei, media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
