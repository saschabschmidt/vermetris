"""Gemeinsame Leseregel für Objektänderungen und ihre Statusanzeige."""


from fastapi import Request
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models import Darlehen
from app.models_auth import DokumentFreigabe, ObjektAenderung, ObjektAenderungBestaetigung
from app.models_extensions import Dokument
from app.services import objektaenderungen as service
from app.zugriff_bestand import aktuelle_objekte
from app.zugriff_dokumente import sichtbare_dokumente
from app.zugriff_zeit import eigentuemer_benutzer_id


def sichtbare_objektaenderungen(db: Session, request: Request, *, beleg_pruefen: bool = True):
    q = db.query(ObjektAenderung)
    lesescope = aktuelle_objekte(request)
    if lesescope is None:
        return q
    benutzer_id = eigentuemer_benutzer_id(request)
    darlehen = service.objektweite_darlehen().where(
        Darlehen.id == ObjektAenderung.darlehen_id, Darlehen.immobilie_id == ObjektAenderung.immobilie_id,
    ).correlate(ObjektAenderung)
    neuanlage = and_(
        ObjektAenderung.ziel_typ == "darlehen_anlegen",
        or_(ObjektAenderung.darlehen_id.is_(None), darlehen.exists()),
    )
    ziel_darlehen = select(Darlehen.id).where(
        Darlehen.id == ObjektAenderung.darlehen_id, Darlehen.immobilie_id == ObjektAenderung.immobilie_id,
    ).correlate(ObjektAenderung)
    erstzuordnung = service.erstzuordnung_im_vorschlag(db)
    bestaetigung = ObjektAenderungBestaetigung
    betroffen = select(bestaetigung.aenderung_id).where(
        bestaetigung.aenderung_id == ObjektAenderung.id,
        bestaetigung.eigentuemer_id.in_(service.personenauswahl(benutzer_id, zeitbasis.heute())),
    ).exists()
    erstzuordnung_sichtbar = and_(
        erstzuordnung.is_not(None), betroffen,
        service.erstzuordnung_einheiten_unveraendert(db) if beleg_pruefen else ziel_darlehen.exists(),
    )
    bestehend = and_(ObjektAenderung.ziel_typ == "darlehen", or_(
        and_(erstzuordnung.is_(None), darlehen.exists()), erstzuordnung_sichtbar,
    ))
    if beleg_pruefen:
        erwerb_id = service.erwerbswechsel_ziel(db)
        bestehend = and_(bestehend, or_(
            erwerb_id.is_(None), service.erwerb_im_objekt(ObjektAenderung.immobilie_id, erwerb_id),
        ))
        neuanlage = and_(neuanlage, service.neuanlage_einheiten_unveraendert(db))
    q = q.filter(
        ObjektAenderung.immobilie_id.in_(lesescope),
        or_(ObjektAenderung.ziel_typ == "stammdaten", bestehend, neuanlage),
    )
    if beleg_pruefen:
        beleg_ids = sichtbare_dokumente(db, benutzer_id).with_entities(Dokument.id)
        q = q.join(DokumentFreigabe, DokumentFreigabe.id == ObjektAenderung.beleg_freigabe_id).filter(
            DokumentFreigabe.widerrufen_am.is_(None),
            or_(
                and_(DokumentFreigabe.nur_aenderung.is_(False), DokumentFreigabe.dokument_id.in_(beleg_ids.statement)),
                and_(DokumentFreigabe.nur_aenderung.is_(True), ObjektAenderung.ziel_typ == "darlehen", betroffen),
            ),
        )
    return q
