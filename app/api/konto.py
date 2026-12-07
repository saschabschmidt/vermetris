"""Eigenes Konto: benutzerspezifische Einstellungen (z. B. Block-Anordnung der Seiten, 03.12.2026).

Jeder sieht und ändert nur die eigenen Einstellungen; die Zugriffsregel entspricht „Mein Konto“.
"""
from __future__ import annotations

import json
import re
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import security
from app.api.auth import aktuelle_sitzung
from app.db import get_db
from app.models_auth import BenutzerEinstellung
from app.zugriff import eigenes_konto

router = APIRouter(prefix="/konto", tags=["konto"])

SCHLUESSEL_MUSTER = re.compile(r"^seite\.[a-z0-9-]+\.bloecke$")
MAX_WERT_BYTES = 10 * 1024
MAX_EINTRAEGE = 50
MAX_EINTRAG_ZEICHEN = 60


class BloeckeEinstellung(BaseModel):
    """Wert eines Schluessels „seite.<name>.bloecke“: Reihenfolge und eingeklappte Blöcke."""
    model_config = ConfigDict(extra="forbid")
    reihenfolge: Annotated[list[Annotated[str, Field(max_length=MAX_EINTRAG_ZEICHEN)]], Field(min_length=0, max_length=MAX_EINTRAEGE)]
    eingeklappt: Annotated[list[Annotated[str, Field(max_length=MAX_EINTRAG_ZEICHEN)]], Field(min_length=0, max_length=MAX_EINTRAEGE)]


class EinstellungOut(BaseModel):
    schluessel: str
    wert: BloeckeEinstellung


def _schluessel_pruefen(schluessel: str) -> None:
    if len(schluessel) > 100 or not SCHLUESSEL_MUSTER.match(schluessel):
        raise HTTPException(422, "Erlaubte Schlüssel folgen dem Muster „seite.<name>.bloecke“.")


def _eintrag_lesen(db: Session, benutzer_id: int, schluessel: str) -> Optional[BenutzerEinstellung]:
    return db.scalar(select(BenutzerEinstellung).where(
        BenutzerEinstellung.benutzer_id == benutzer_id,
        BenutzerEinstellung.schluessel == schluessel,
    ))


def _ausgabe(e: BenutzerEinstellung) -> EinstellungOut:
    return EinstellungOut(schluessel=e.schluessel, wert=BloeckeEinstellung(**json.loads(e.wert)))


@router.get("/einstellungen/{schluessel}", dependencies=[eigenes_konto], response_model=Optional[EinstellungOut])
def einstellung_lesen(schluessel: str, request: Request, db: Session = Depends(get_db)):
    """Gespeicherte Einstellung des eigenen Kontos; null, wenn nicht gesetzt."""
    _schluessel_pruefen(schluessel)
    _, konto = aktuelle_sitzung(request, db)
    e = _eintrag_lesen(db, konto.id, schluessel)
    return _ausgabe(e) if e is not None else None


@router.put("/einstellungen/{schluessel}", dependencies=[eigenes_konto], response_model=EinstellungOut)
def einstellung_speichern(schluessel: str, payload: BloeckeEinstellung, request: Request, db: Session = Depends(get_db)):
    _schluessel_pruefen(schluessel)
    text = json.dumps(payload.model_dump(), ensure_ascii=False)
    if len(text.encode("utf-8")) > MAX_WERT_BYTES:
        raise HTTPException(422, f"Der Wert darf höchstens {MAX_WERT_BYTES // 1024} KB groß sein.")
    _, konto = aktuelle_sitzung(request, db)
    e = _eintrag_lesen(db, konto.id, schluessel)
    if e is None:
        e = BenutzerEinstellung(benutzer_id=konto.id, schluessel=schluessel)
        db.add(e)
    e.wert = text
    e.aktualisiert_am = security.utc_now()
    try:
        db.commit()
    except IntegrityError:
        # Gleichzeitige Erstanlage (z. B. zwei Tabs): Unique-Verletzung abfangen und als Update wiederholen.
        db.rollback()
        e = _eintrag_lesen(db, konto.id, schluessel)
        if e is None:
            raise
        e.wert = text
        e.aktualisiert_am = security.utc_now()
        db.commit()
    db.refresh(e)
    return _ausgabe(e)
