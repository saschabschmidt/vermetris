"""Korrekturjournal – unveränderliche Buchungssnapshots."""
import json

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.models_extensions import AuditEreignis

from app.zugriff import nur_admin

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/ereignisse", dependencies=[nur_admin])
def ereignisse(quelle: str | None = None, quelle_id: int | None = None,
               db: Session = Depends(get_db)):
    q = db.query(AuditEreignis)
    if quelle is not None:
        q = q.filter_by(quelle=quelle)
    if quelle_id is not None:
        q = q.filter_by(quelle_id=quelle_id)
    return [{"id": e.id, "quelle": e.quelle, "quelle_id": e.quelle_id,
             "aktion": e.aktion, "zeitpunkt": e.zeitpunkt,
             "vorher": json.loads(e.vorher_json),
             "nachher": json.loads(e.nachher_json) if e.nachher_json else None,
             "begruendung": e.begruendung, "akteur_benutzer_id": e.akteur_benutzer_id}
            for e in q.order_by(AuditEreignis.zeitpunkt, AuditEreignis.id)]
