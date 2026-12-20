"""Digitale Grundrisse je Einheit: prüfen, importieren, anzeigen.

Vermetris bindet kein KI-Werkzeug ein. Der Grundriss entsteht außerhalb (KI-Werkzeug nach Wahl
mit dem Prompt zum Kopieren, oder von Hand) und wird hier als JSON eingefügt oder hochgeladen.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.models import Einheit
from app.models_grundriss import Grundriss
from app.schemas_grundriss import (
    VERSION, GrundrissCreate, GrundrissKurz, GrundrissModell, GrundrissPruefen, GrundrissRead, GrundrissUpdate,
    Pruefbericht, json_schema,
)
from app.services import grundriss as dienst
from app.zugriff import nur_admin

router = APIRouter(tags=["grundrisse"], dependencies=[nur_admin])

PROMPT = Path(__file__).resolve().parents[1] / "daten" / "grundriss_prompt.txt"


class GrundrissPrompt(BaseModel):
    prompt: str


def _einheit(db: Session, einheit_id: int) -> Einheit:
    einheit = db.get(Einheit, einheit_id)
    if einheit is None:
        raise HTTPException(status_code=404, detail="Einheit nicht gefunden.")
    return einheit


def _fassung(db: Session, einheit_id: int, grundriss_id: int) -> Grundriss:
    fassung = db.get(Grundriss, grundriss_id)
    if fassung is None or fassung.einheit_id != einheit_id:
        raise HTTPException(status_code=404, detail="Grundriss nicht gefunden.")
    return fassung


def _faktor(wert: Decimal | str) -> str:
    return "0.5" if Decimal(str(wert)) == Decimal("0.5") else "0.25"


def _pruefen(einheit: Einheit, inhalt: str | dict, faktor: str) -> dienst.Ergebnis:
    return dienst.pruefen(inhalt, faktor, stammdaten_flaeche=einheit.flaeche, stammdaten_zimmer=einheit.zimmeranzahl)


def _kurz(f: Grundriss) -> GrundrissKurz:
    return GrundrissKurz(
        id=f.id, einheit_id=f.einheit_id, gueltig_ab=f.gueltig_ab, bezeichnung=f.bezeichnung, status=f.status,  # type: ignore[arg-type]
        format_version=f.format_version, faktor_aussenflaechen=_faktor(f.faktor_aussenflaechen),  # type: ignore[arg-type]
        wohnflaeche_berechnet=f.wohnflaeche_berechnet, erstellt_am=f.erstellt_am, geaendert_am=f.geaendert_am,
    )


def _lesen(db: Session, f: Grundriss) -> GrundrissRead:
    ergebnis = _pruefen(_einheit(db, f.einheit_id), f.modell, _faktor(f.faktor_aussenflaechen))
    return GrundrissRead(**_kurz(f).model_dump(), modell=f.modell, pruefbericht=ergebnis.bericht)


def _fehlertext(bericht: Pruefbericht) -> str:
    fehler = [b.meldung for b in bericht.befunde if b.stufe == "fehler"]
    rest = f" (und {len(fehler) - 3} weitere)" if len(fehler) > 3 else ""
    return "Der Grundriss enthält Fehler: " + "; ".join(fehler[:3]) + rest


def _speichern(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Für dieses Datum gibt es schon eine Fassung des Grundrisses.")


@router.get("/grundrisse/schema", response_model=dict)
def schema_herunterladen():
    """JSON Schema des Formats vermetris-grundriss für KI-Werkzeuge."""
    return json_schema()


@router.get("/einheiten/{einheit_id}/grundrisse/prompt", response_model=GrundrissPrompt)
def prompt(einheit_id: int, faktor_aussenflaechen: str = "0.25", db: Session = Depends(get_db)):
    """Prompt zum Kopieren, mit den bekannten Angaben aus den Stammdaten und der letzten Fassung."""
    einheit = _einheit(db, einheit_id)
    angaben: list[str] = []
    if einheit.flaeche:
        angaben.append(f"- Wohnfläche laut Unterlagen: {einheit.flaeche:.2f} m²".replace(".", ","))
    if einheit.zimmeranzahl:
        angaben.append(f"- Zimmer: {einheit.zimmeranzahl:g}".replace(".", ","))
    letzte = db.scalars(select(Grundriss).where(Grundriss.einheit_id == einheit_id)
                        .order_by(Grundriss.gueltig_ab.desc())).first()
    if letzte is not None:
        namen = [r.get("name", "") for g in letzte.modell.get("geschosse", []) for r in g.get("raeume", [])]
        if namen:
            angaben.append("- Räume: " + ", ".join(n for n in namen if n))
    if not angaben:
        angaben.append("- (keine bekannt; Wohnfläche und Räume aus dem Plan lesen)")
    anteil = "zur Hälfte" if _faktor(faktor_aussenflaechen) == "0.5" else "zu einem Viertel"
    text = PROMPT.read_text(encoding="utf-8").replace("{bekannte_angaben}", "\n".join(angaben)).replace("{aussenanteil}", anteil)
    return GrundrissPrompt(prompt=text)


@router.post("/einheiten/{einheit_id}/grundrisse/pruefen", response_model=Pruefbericht)
def pruefen(einheit_id: int, payload: GrundrissPruefen, db: Session = Depends(get_db)):
    """Grundriss prüfen und die Flächen berechnen, ohne zu speichern."""
    return _pruefen(_einheit(db, einheit_id), payload.inhalt, payload.faktor_aussenflaechen).bericht


@router.get("/einheiten/{einheit_id}/grundrisse", response_model=list[GrundrissKurz])
def liste(einheit_id: int, db: Session = Depends(get_db)):
    _einheit(db, einheit_id)
    fassungen = db.scalars(select(Grundriss).where(Grundriss.einheit_id == einheit_id)
                           .order_by(Grundriss.gueltig_ab.desc(), Grundriss.id.desc())).all()
    return [_kurz(f) for f in fassungen]


@router.post("/einheiten/{einheit_id}/grundrisse", response_model=GrundrissRead, status_code=201)
def anlegen(einheit_id: int, payload: GrundrissCreate, db: Session = Depends(get_db)):
    einheit = _einheit(db, einheit_id)
    ergebnis = _pruefen(einheit, payload.inhalt, payload.faktor_aussenflaechen)
    if not ergebnis.bericht.gueltig or ergebnis.modell is None or ergebnis.bericht.berechnung is None:
        raise HTTPException(status_code=422, detail=_fehlertext(ergebnis.bericht))
    jetzt = zeitbasis.jetzt()
    fassung = Grundriss(
        einheit_id=einheit_id, gueltig_ab=payload.gueltig_ab,
        bezeichnung=(payload.bezeichnung or "").strip() or ergebnis.modell.bezeichnung,
        modell=ergebnis.normalisiert, format_version=VERSION,
        faktor_aussenflaechen=Decimal(payload.faktor_aussenflaechen),
        wohnflaeche_berechnet=ergebnis.bericht.berechnung.wohnflaeche,
        status="entwurf", erstellt_am=jetzt, geaendert_am=jetzt,
    )
    db.add(fassung)
    _speichern(db)
    db.refresh(fassung)
    return _lesen(db, fassung)


@router.get("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", response_model=GrundrissRead)
def lesen(einheit_id: int, grundriss_id: int, db: Session = Depends(get_db)):
    return _lesen(db, _fassung(db, einheit_id, grundriss_id))


@router.patch("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", response_model=GrundrissRead)
def aendern(einheit_id: int, grundriss_id: int, payload: GrundrissUpdate, db: Session = Depends(get_db)):
    fassung = _fassung(db, einheit_id, grundriss_id)
    daten = payload.model_dump(exclude_unset=True)
    if "gueltig_ab" in daten:
        if daten["gueltig_ab"] is None:
            raise HTTPException(status_code=422, detail="Bitte ein Datum für „gültig ab“ angeben.")
        fassung.gueltig_ab = daten["gueltig_ab"]
    if "bezeichnung" in daten:
        fassung.bezeichnung = (daten["bezeichnung"] or "").strip() or None
    if daten.get("status") is not None:
        fassung.status = daten["status"]
    if daten.get("faktor_aussenflaechen") is not None:
        fassung.faktor_aussenflaechen = Decimal(daten["faktor_aussenflaechen"])
    if daten.get("inhalt") is not None:
        ergebnis = _pruefen(_einheit(db, einheit_id), daten["inhalt"], _faktor(fassung.faktor_aussenflaechen))
        if not ergebnis.bericht.gueltig or ergebnis.modell is None:
            raise HTTPException(status_code=422, detail=_fehlertext(ergebnis.bericht))
        fassung.modell = ergebnis.normalisiert
        fassung.format_version = VERSION
        # Inhaltliche Änderung: Die Fassung muss erneut geprüft werden.
        if daten.get("status") is None:
            fassung.status = "entwurf"
    modell = GrundrissModell.model_validate(fassung.modell)
    fassung.wohnflaeche_berechnet = dienst.berechnen(modell, _faktor(fassung.faktor_aussenflaechen)).wohnflaeche
    fassung.geaendert_am = zeitbasis.jetzt()
    _speichern(db)
    db.refresh(fassung)
    return _lesen(db, fassung)


@router.delete("/einheiten/{einheit_id}/grundrisse/{grundriss_id}", status_code=204)
def loeschen(einheit_id: int, grundriss_id: int, db: Session = Depends(get_db)):
    db.delete(_fassung(db, einheit_id, grundriss_id))
    db.commit()

