from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.crud.immobilie import get_immobilie
from app.db import get_db
from app.models_auth import ObjektAenderung
from app.reports.report_bank import generate_bank_report, generate_eigentuemer_bank_report

from app.zugriff import eigentuemer_lesen
from app.zugriff_ausgaben import ausgaben_kennzahlen
from app.zugriff_bestand import aktuelle_objekte
from app.zugriff_miete import mietkonto_kennzahlen
from app.zugriff_objektaenderungen import sichtbare_objektaenderungen
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/immobilien/{immobilie_id}/bank", dependencies=[eigentuemer_lesen], response_class=StreamingResponse)
def report_bank(immobilie_id: int, request: Request, db: Session = Depends(get_db)):
    benutzer_id = eigentuemer_benutzer_id(request)
    if benutzer_id is None:
        try:
            pdf_bytes = generate_bank_report(db, immobilie_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="Immobilie nicht gefunden.")
        dateiname = f"immobilie_{immobilie_id}_bankreport.pdf"
    else:
        objekt = get_immobilie(db, immobilie_id, sichtbare_objekte=aktuelle_objekte(request))
        if objekt is None:
            raise HTTPException(404, "Immobilie nicht gefunden.")
        offene_aenderungen = sichtbare_objektaenderungen(db, request).filter(
            ObjektAenderung.immobilie_id == immobilie_id, ObjektAenderung.status == "offen",
        )
        unbestaetigt = db.scalar(select(offene_aenderungen.exists()))
        stichtag = zeitbasis.heute()
        von, bis = date(stichtag.year - 1, 1, 1), date(stichtag.year - 1, 12, 31)
        miete = mietkonto_kennzahlen(db, benutzer_id, von, bis, immobilie_id=immobilie_id)
        ausgaben = ausgaben_kennzahlen(db, benutzer_id, von, bis, immobilie_id=immobilie_id)
        pdf_bytes = generate_eigentuemer_bank_report(
            name=objekt.name, adresse=objekt.adresse, stichtag=stichtag, jahr=von.year,
            unbestaetigt=bool(unbestaetigt), miete=miete, ausgaben=ausgaben,
        )
        dateiname = "vermetris_objektbericht.pdf"

    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={dateiname}"},
    )
