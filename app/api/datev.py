"""Vorschau und Download eines DATEV-Buchungsstapels für Admins."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.reports.datev import BETRAG_GRENZE, DatevFormatFehler, buchungsstapel, dateiname
from app.schemas_datev import DatevAuswahl, DatevExport, DatevVorschau
from app.services.datev import vorschau
from app.zugriff import nur_admin

router = APIRouter(prefix="/datev", tags=["datev"], dependencies=[nur_admin])


@router.get("/vorschau", response_model=DatevVorschau)
def vorschau_lesen(
    auswahl: Annotated[DatevAuswahl, Query()], response: Response, db: Session = Depends(get_db)
):
    response.headers["Cache-Control"] = "no-store"
    return vorschau(db, auswahl)


@router.post(
    "/buchungsstapel",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}}}},
)
def herunterladen(payload: DatevExport, db: Session = Depends(get_db)):
    stapel = vorschau(db, payload)
    if stapel.stand != payload.stand:
        raise HTTPException(409, "Die Bankdaten haben sich geändert. Bitte die Vorschau neu laden.")
    if not stapel.posten:
        raise HTTPException(422, "Für diesen Monat gibt es keine exportierbaren Buchungen.")
    if stapel.prueffaelle and not payload.auslassungen_bestaetigt:
        raise HTTPException(422, "Bitte die ausgelassenen Bankanteile in der Vorschau prüfen und bestätigen.")

    fehlen = stapel.gruppen.keys() - payload.profil.gegenkonten.keys()
    if fehlen:
        bezeichnungen = ", ".join(stapel.gruppen[g] for g in sorted(fehlen))
        raise HTTPException(422, f"Bitte Gegenkonten ergänzen: {bezeichnungen}.")
    if any(not b.betrag or abs(b.betrag) >= BETRAG_GRENZE for b in stapel.posten):
        raise HTTPException(422, "Mindestens ein Buchungsbetrag liegt außerhalb des DATEV-Formats.")

    beispiel = payload.bankkonto_id is None
    try:
        inhalt = buchungsstapel(stapel, payload.profil, zeitbasis.ortszeit(), beispiel=beispiel)
    except DatevFormatFehler as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(
        inhalt,
        headers={
            "Content-Type": "text/csv; charset=windows-1252",
            "Content-Disposition": f'attachment; filename="{dateiname(stapel, beispiel)}"',
            "Cache-Control": "no-store",
        },
    )
