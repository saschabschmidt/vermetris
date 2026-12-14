"""Interne Annahmen und Vorschau für die Bewertung nach Miete."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import zeitbasis
from app.api.auth import admin_aenderung
from app.db import get_db
from app.models import Einheit, Immobilie
from app.models_extensions import EinheitBankangaben, MietwertObjekt, MietwertOrt
from app.services.mietwert import schaetzung, schaetzung_einheit
from app.zugriff import nur_admin

router = APIRouter(prefix="/mietwert", tags=["bewertungen"], dependencies=[nur_admin])


class Ansatz(BaseModel):
    art: Literal["faktor", "rendite"]
    wert: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=6, allow_inf_nan=False)]


# Geschätzte Marktmiete für Leerstand in EUR je m² Wohnfläche und Monat (30.11.2026)
Marktmiete = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2, allow_inf_nan=False)]


class OrtIn(Ansatz):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    marktmiete_qm: Marktmiete | None = None


class Ort(OrtIn):
    id: int


class ObjektEinstellung(BaseModel):
    ort_id: int | None
    ansatz: Ansatz | None
    marktmiete_qm: Marktmiete | None = None


class EinheitEinstellung(BaseModel):
    ansatz: Ansatz | None
    marktmiete_qm: Marktmiete | None = None


class MietwertVorschau(BaseModel):
    einstellung: ObjektEinstellung
    quelle: Literal["objekt", "ort"] | None
    stichtag: date
    jahresnettokaltmiete: Decimal | None
    miete_geschaetzt: bool = False
    marktwert: Decimal | None
    restschuld: Decimal | None
    verschuldungsgrad: Decimal | None
    faktor: Decimal | None
    rendite_prozent: Decimal | None
    hinweise: list[str]


class EinheitVorschau(BaseModel):
    einstellung: EinheitEinstellung
    quelle_ansatz: Literal["einheit", "objekt", "ort"] | None
    marktmiete_qm: Decimal | None
    quelle_marktmiete: Literal["einheit", "objekt", "ort"] | None
    stichtag: date
    jahresnettokaltmiete: Decimal | None
    miete_geschaetzt: bool
    leerstand: bool
    marktwert: Decimal | None
    restschuld: Decimal | None
    restschuld_anteilig: bool
    verschuldungsgrad: Decimal | None
    faktor: Decimal | None
    rendite_prozent: Decimal | None
    hinweise: list[str]


def _stichtag(stichtag: date | None) -> date:
    tag = stichtag or zeitbasis.heute()
    if tag > zeitbasis.heute():
        raise HTTPException(422, "Der Bewertungsstichtag darf höchstens bis heute reichen.")
    return tag


def _objekt_pruefen(db: Session, immobilie_id: int) -> None:
    if db.get(Immobilie, immobilie_id) is None:
        raise HTTPException(404, "Objekt nicht gefunden.")


def _einstellung(e: MietwertObjekt | None) -> ObjektEinstellung:
    return ObjektEinstellung(
        ort_id=e.ort_id if e else None,
        ansatz=Ansatz(art=e.art, wert=e.wert) if e and e.art is not None else None,
        marktmiete_qm=e.marktmiete_qm if e else None,
    )


def _commit(db: Session, meldung: str) -> None:
    try:
        db.commit()
    except IntegrityError as fehler:
        db.rollback()
        raise HTTPException(409, meldung) from fehler


@router.get("/orte", response_model=list[Ort])
def orte(db: Session = Depends(get_db)):
    return db.query(MietwertOrt).order_by(MietwertOrt.name).all()


@router.post("/orte", response_model=Ort, status_code=201)
def ort_anlegen(payload: OrtIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    ort = MietwertOrt(**payload.model_dump())
    db.add(ort)
    _commit(db, "Ein Bewertungsort mit diesem Namen ist bereits erfasst.")
    return ort


@router.put("/orte/{ort_id}", response_model=Ort)
def ort_aendern(ort_id: int, payload: OrtIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    ort = db.get(MietwertOrt, ort_id)
    if ort is None:
        raise HTTPException(404, "Bewertungsort nicht gefunden.")
    ort.name, ort.art, ort.wert, ort.marktmiete_qm = payload.name, payload.art, payload.wert, payload.marktmiete_qm
    _commit(db, "Der Name ist bereits einem anderen Bewertungsort zugeordnet.")
    return ort


@router.put("/objekte/{immobilie_id}", response_model=ObjektEinstellung)
def objekt_einstellen(immobilie_id: int, payload: ObjektEinstellung, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    _objekt_pruefen(db, immobilie_id)
    if payload.ort_id is not None and db.get(MietwertOrt, payload.ort_id) is None:
        raise HTTPException(422, "Bewertungsort nicht gefunden.")
    e = db.get(MietwertObjekt, immobilie_id)
    if payload.ort_id is None and payload.ansatz is None and payload.marktmiete_qm is None:
        if e is not None:
            db.delete(e)
    else:
        if e is None:
            e = MietwertObjekt(immobilie_id=immobilie_id)
            db.add(e)
        e.ort_id = payload.ort_id
        e.art = payload.ansatz.art if payload.ansatz else None
        e.wert = payload.ansatz.wert if payload.ansatz else None
        e.marktmiete_qm = payload.marktmiete_qm
    _commit(db, "Die Einstellung hat sich gleichzeitig geändert. Bitte neu laden und erneut speichern.")
    return payload


@router.get("/objekte/{immobilie_id}", response_model=MietwertVorschau)
def objekt_vorschau(immobilie_id: int, stichtag: date | None = None, db: Session = Depends(get_db)):
    _objekt_pruefen(db, immobilie_id)
    tag = _stichtag(stichtag)
    einstellung = _einstellung(db.get(MietwertObjekt, immobilie_id))
    ansatz = einstellung.ansatz
    quelle = "objekt" if ansatz else None
    if ansatz is None and einstellung.ort_id is not None:
        ort = db.get(MietwertOrt, einstellung.ort_id)
        ansatz = Ansatz(art=ort.art, wert=ort.wert)
        quelle = "ort"
    return MietwertVorschau(
        einstellung=einstellung, quelle=quelle,
        **schaetzung(db, immobilie_id, tag, ansatz.art if ansatz else None, ansatz.wert if ansatz else None),
    )


def _einheit(db: Session, einheit_id: int) -> Einheit:
    einheit = db.get(Einheit, einheit_id)
    if einheit is None:
        raise HTTPException(404, "Einheit nicht gefunden.")
    return einheit


def _einheit_einstellung(e: EinheitBankangaben | None) -> EinheitEinstellung:
    return EinheitEinstellung(
        ansatz=Ansatz(art=e.art, wert=e.wert) if e and e.art is not None else None,
        marktmiete_qm=e.marktmiete_qm if e else None,
    )


@router.put("/einheiten/{einheit_id}", response_model=EinheitEinstellung)
def einheit_einstellen(einheit_id: int, payload: EinheitEinstellung, request: Request, db: Session = Depends(get_db)):
    """Abweichender Ansatz oder Marktmiete der Einheit; leer = vom Objekt bzw. Bewertungsort übernehmen."""
    admin_aenderung(db, request)
    _einheit(db, einheit_id)
    e = db.get(EinheitBankangaben, einheit_id)
    neu = e is None
    if neu:
        e = EinheitBankangaben(einheit_id=einheit_id)
    e.art = payload.ansatz.art if payload.ansatz else None
    e.wert = payload.ansatz.wert if payload.ansatz else None
    e.marktmiete_qm = payload.marktmiete_qm
    # Die Besonderheit gehört derselben Zeile; nur eine ganz leere Zeile entfällt.
    if e.leer():
        if not neu:
            db.delete(e)
    elif neu:
        db.add(e)
    _commit(db, "Die Einstellung hat sich gleichzeitig geändert. Bitte neu laden und erneut speichern.")
    return payload


@router.get("/einheiten/{einheit_id}", response_model=EinheitVorschau)
def einheit_vorschau(einheit_id: int, stichtag: date | None = None, db: Session = Depends(get_db)):
    einheit = _einheit(db, einheit_id)
    tag = _stichtag(stichtag)
    return EinheitVorschau(
        einstellung=_einheit_einstellung(db.get(EinheitBankangaben, einheit_id)),
        **schaetzung_einheit(db, einheit, tag),
    )
