"""Versionsgebundene Vorschläge und Bestätigungen für Objekte und gemeinsame Finanzierungen."""

import json
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app import security
from app.api.auth import aktuelle_sitzung
from app.crud.immobilie import get_immobilie
from app.db import get_db
from app.models import Darlehen, Erwerb
from app.models_auth import ObjektAenderung, ObjektAenderungBestaetigung
from app.models_extensions import Dokument, Eigentuemer
from app.schemas import (
    DarlehensAbloesung, DarlehensAuszahlungen, DarlehensAuszahlungVorschlag, DarlehensErstzuordnung, DarlehensErwerbswechsel,
    DarlehensKonditionenUpdate, DarlehensZinsperiodeVorschlag,
    GemeinsamesDarlehenCreate, ImmobilieUpdate,
)
from app.services import benutzer, dokumente, objektaenderungen as service
from app.zugriff import eigentuemer_lesen, eigentuemer_vorschlag, nur_admin
from app.zugriff_auszahlungen import bearbeitbare_auszahlungen, darlehensfenster, gemeinsames_einheitsfenster, tag_im_fenster
from app.zugriff_bestand import aktuell_eigene_einheiten, aktuelle_objekte
from app.zugriff_dokumente import dokument_bytes, sichtbare_dokumente
from app.zugriff_finanzierung import laufende_darlehen, objektuebergreifender_erwerb
from app.zugriff_objektaenderungen import sichtbare_objektaenderungen
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(tags=["objektaenderungen"])
Version = Annotated[str, StringConstraints(pattern="^[0-9a-f]{32}$")]


class ObjektVorschlagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    beleg_id: int
    eigentuemer_id: int | None = None
    daten: ImmobilieUpdate


class OriginalbelegFreigabeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grundlage: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    personen: list[int]
    inhalt_geprueft: Literal[True]


class DarlehensVorschlagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    beleg_id: int
    eigentuemer_id: int | None = None
    originalbeleg: OriginalbelegFreigabeIn | None = None
    daten: DarlehensKonditionenUpdate | DarlehensErwerbswechsel | DarlehensAbloesung | DarlehensErstzuordnung | DarlehensAuszahlungen


class WiedervorlageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Version
    originalbeleg: OriginalbelegFreigabeIn


class DarlehensNeuanlageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    beleg_id: int
    eigentuemer_id: int | None = None
    anfrage_id: UUID
    daten: GemeinsamesDarlehenCreate


class ObjektBestaetigungIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eigentuemer_id: int
    version: Version


class BestaetigendePerson(BaseModel):
    id: int
    name: str


class Vorschlagsbeleg(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    dateiname: str
    dokument_datum: date


class OriginalbelegOptionen(BaseModel):
    belege: list[Vorschlagsbeleg]
    personen: list[BestaetigendePerson]


class Vorschlagsdarlehen(BaseModel):
    id: int
    zinssatz: float | None
    rate: float | None
    laufzeitende: date | None
    end_zinsbindung: date | None
    zinsperioden: list[DarlehensZinsperiodeVorschlag] | None
    auszahlungen: list[DarlehensAuszahlungVorschlag]


class Vorschlagseinheit(BaseModel):
    id: int
    bezeichnung: str


class Vorschlagsaltdarlehen(Vorschlagsdarlehen):
    finanzierbare_einheiten: list[Vorschlagseinheit]


class Vorschlagsoptionen(BaseModel):
    berechtigt: bool
    vollstaendiges_eigentum: bool
    personen: list[BestaetigendePerson]
    belege: list[Vorschlagsbeleg]
    einheit_ids: list[int]
    erwerb_ids: list[int]
    darlehen: list[Vorschlagsdarlehen]
    altdarlehen: list[Vorschlagsaltdarlehen] = []


class ObjektAenderungOut(BaseModel):
    id: int
    immobilie_id: int | None
    beleg_id: int | None
    originalbeleg: bool = False
    wiedervorlage_personen: list[BestaetigendePerson] | None = None
    ziel_typ: Literal["stammdaten", "darlehen", "darlehen_anlegen"]
    darlehen_id: int | None
    version: Version
    status: Literal["offen", "wirksam", "veraltet", "widerrufen"]
    bisher: ImmobilieUpdate | DarlehensKonditionenUpdate | DarlehensErwerbswechsel | DarlehensErstzuordnung | DarlehensAuszahlungen | None
    vorschlag: (ImmobilieUpdate | DarlehensKonditionenUpdate | GemeinsamesDarlehenCreate
                | DarlehensErwerbswechsel | DarlehensAbloesung | DarlehensErstzuordnung | DarlehensAuszahlungen)
    eigene_offene_bestaetigungen: list[int]
    eigene_bestaetigende_personen: list[BestaetigendePerson] | None = None
    darf_widerrufen: bool = False
    erforderliche_bestaetigungen: int | None = None
    bestaetigt: int | None = None
    erfasst_am: datetime
    erledigt_am: datetime | None


def _aktion_starten(db: Session, request: Request) -> tuple[int, bool]:
    benutzer.schreibsperre(db)
    _, konto = aktuelle_sitzung(request, db)
    rollen = security.aktive_rollen(db, konto.id)
    request.state.benutzer_rollen = rollen
    request.state.benutzer_id = konto.id
    return konto.id, "admin" in rollen


def _widerruf_berechtigt(aenderung: ObjektAenderung, benutzer_id: int | None, personen: set[int]) -> bool:
    return benutzer_id is None or (aenderung.erfasst_von == benutzer_id and aenderung.erfasst_fuer in personen)


def _personen(db: Session, ids) -> list[BestaetigendePerson]:
    return [BestaetigendePerson(id=ident, name=name) for ident, name in db.execute(
        select(Eigentuemer.id, Eigentuemer.name).where(Eigentuemer.id.in_(ids)).order_by(Eigentuemer.name, Eigentuemer.id),
    )]


def _ausgabe(
    db: Session, aenderung: ObjektAenderung, benutzer_id: int | None, *, mit_personennamen: bool = False,
) -> ObjektAenderungOut:
    bestaetigungen = service.bestaetigungen(db, aenderung)
    bisher, vorschlag = json.loads(aenderung.bisher), json.loads(aenderung.vorschlag)
    if aenderung.ziel_typ == "darlehen" and "erwerb_id" in vorschlag:
        vorschlag = DarlehensErwerbswechsel.model_validate(vorschlag)
        alt = bisher["erwerb_id"]
        bisher = DarlehensErwerbswechsel(erwerb_id=alt) if benutzer_id is None and alt is not None else None
    elif aenderung.ziel_typ == "darlehen" and "abgeloest_am" in vorschlag:
        bisher = None
        vorschlag = DarlehensAbloesung.model_validate(vorschlag)
    elif aenderung.ziel_typ == "darlehen" and "auszahlungen" in vorschlag:
        erstzuordnung = "einheit_ids" in vorschlag
        aenderungsstaende: tuple[DarlehensAuszahlungen, DarlehensAuszahlungen]
        if erstzuordnung:
            aenderungsstaende = (
                DarlehensErstzuordnung.model_validate({feld: bisher[feld] for feld in ("einheit_ids", "auszahlungen")}),
                DarlehensErstzuordnung.model_validate(vorschlag),
            )
        else:
            aenderungsstaende = (DarlehensAuszahlungen(auszahlungen=bisher["auszahlungen"]),
                                 DarlehensAuszahlungen.model_validate(vorschlag))
        if benutzer_id is not None:
            darlehen = db.get(Darlehen, aenderung.darlehen_id)
            if erstzuordnung and aenderung.status != "wirksam":
                erwerb_im_selben_objekt = darlehen is not None and (
                    darlehen.erwerb_id is None or not db.scalar(select(
                        objektuebergreifender_erwerb(darlehen.erwerb_id, darlehen.immobilie_id),
                    ))
                )
                fenster = gemeinsames_einheitsfenster(db, vorschlag["einheit_ids"], benutzer_id) if erwerb_im_selben_objekt else []
            else:
                fenster = darlehensfenster(db, darlehen, benutzer_id) if darlehen else []
            for stand in aenderungsstaende:
                stand.auszahlungen = [z.model_copy(update={"notiz": None}) for z in stand.auszahlungen
                                       if tag_im_fenster(z.datum, fenster)]
        bisher, vorschlag = aenderungsstaende
    elif aenderung.ziel_typ == "darlehen":
        if "zinsperioden" in bisher:
            ids = set(bisher["bearbeitbare_zinsperioden"])
            bisher["zinsperioden"] = [periode for periode in bisher["zinsperioden"] if periode["id"] in ids]
        if benutzer_id is not None:
            heute = zeitbasis.heute().isoformat()
            for stand in (bisher, vorschlag):
                if "zinsperioden" in stand:
                    stand["zinsperioden"] = [periode for periode in stand["zinsperioden"] if periode["ende"] >= heute]
        bisher = DarlehensKonditionenUpdate.model_validate({k: v for k, v in bisher.items() if k in service.KONDITIONEN})
        vorschlag = DarlehensKonditionenUpdate.model_validate(vorschlag)
    elif aenderung.ziel_typ == "darlehen_anlegen":
        bisher = None
        vorschlag = GemeinsamesDarlehenCreate.model_validate(vorschlag)
    beleg = service.freigabe_der_aenderung(db, aenderung)
    antwort = ObjektAenderungOut(
        id=aenderung.id, immobilie_id=aenderung.immobilie_id,
        beleg_id=beleg.dokument_id if benutzer_id is None or not beleg.nur_aenderung or aenderung.status == "offen" else None,
        ziel_typ=aenderung.ziel_typ, darlehen_id=aenderung.darlehen_id,
        version=aenderung.version, status=aenderung.status, bisher=bisher, vorschlag=vorschlag,
        eigene_offene_bestaetigungen=[], erfasst_am=aenderung.erfasst_am, erledigt_am=aenderung.erledigt_am,
    )
    if beleg.nur_aenderung:
        antwort.originalbeleg = True
    personen = set()
    if benutzer_id is None:
        antwort.erforderliche_bestaetigungen = len(bestaetigungen)
        antwort.bestaetigt = sum(z.bestaetigt_am is not None for z in bestaetigungen)
        if (mit_personennamen and isinstance(vorschlag, DarlehensAuszahlungen) and bestaetigungen
                and aenderung.status == "offen" and beleg.dokument_id is not None and not beleg.nur_aenderung):
            antwort.wiedervorlage_personen = _personen(db, [z.eigentuemer_id for z in bestaetigungen])
    elif aenderung.status == "offen":
        personen = set(db.scalars(service.personenauswahl(benutzer_id, zeitbasis.heute())))
        antwort.eigene_offene_bestaetigungen = [
            z.eigentuemer_id for z in bestaetigungen
            if z.bestaetigt_am is None and z.eigentuemer_id in personen
        ]
        if mit_personennamen and antwort.eigene_offene_bestaetigungen:
            antwort.eigene_bestaetigende_personen = _personen(db, antwort.eigene_offene_bestaetigungen)
    antwort.darf_widerrufen = aenderung.status == "offen" and _widerruf_berechtigt(aenderung, benutzer_id, personen)
    return antwort


@router.get("/objektaenderungen", dependencies=[eigentuemer_lesen], response_model=list[ObjektAenderungOut],
            response_model_exclude_unset=True)
def liste(
    request: Request, offen: bool = True, immobilie_id: int | None = None, nur_eigene_bestaetigungen: bool = False,
    skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200), db: Session = Depends(get_db),
):
    q = sichtbare_objektaenderungen(db, request)
    benutzer_id = eigentuemer_benutzer_id(request)
    if offen or nur_eigene_bestaetigungen:
        q = q.filter(ObjektAenderung.status == "offen")
    if immobilie_id is not None:
        q = q.filter(ObjektAenderung.immobilie_id == immobilie_id)
    if nur_eigene_bestaetigungen:
        if benutzer_id is None:
            return []
        b = ObjektAenderungBestaetigung
        q = q.filter(select(b.aenderung_id).where(
            b.aenderung_id == ObjektAenderung.id, b.bestaetigt_am.is_(None),
            b.eigentuemer_id.in_(service.personenauswahl(benutzer_id, zeitbasis.heute())),
        ).exists())
    return [_ausgabe(db, a, benutzer_id) for a in q.order_by(ObjektAenderung.id.desc()).offset(skip).limit(limit)]


@router.get("/objektaenderungen/{aenderung_id}", dependencies=[eigentuemer_lesen],
            response_model=ObjektAenderungOut, response_model_exclude_unset=True)
def lesen(aenderung_id: int, request: Request, db: Session = Depends(get_db)):
    aenderung = sichtbare_objektaenderungen(db, request).filter(ObjektAenderung.id == aenderung_id).one_or_none()
    if aenderung is None:
        raise HTTPException(404, "Objektänderung nicht gefunden.")
    return _ausgabe(db, aenderung, eigentuemer_benutzer_id(request), mit_personennamen=True)


@router.get("/objektaenderungen/{aenderung_id}/originalbeleg", dependencies=[eigentuemer_lesen], response_class=Response)
def originalbeleg_anzeigen(aenderung_id: int, version: Version, request: Request, db: Session = Depends(get_db)):
    aenderung = sichtbare_objektaenderungen(db, request).filter(
        ObjektAenderung.id == aenderung_id, ObjektAenderung.version == version,
    ).one_or_none()
    if aenderung is None:
        raise HTTPException(404, "Originalbeleg nicht gefunden.")
    freigabe = service.freigabe_der_aenderung(db, aenderung)
    beleg = service.originalbeleg_lesen(db, aenderung, freigabe)
    if beleg is None:
        raise HTTPException(404, "Originalbeleg nicht gefunden.")
    endung = dokumente.DATEITYPEN[beleg.mime_typ][1]
    return Response(dokument_bytes(beleg), media_type=beleg.mime_typ, headers={
        "Content-Disposition": f'inline; filename="originalbeleg{endung}"',
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    })


@router.get("/finanzierung/darlehen/{darlehen_id}/originalbelege", dependencies=[nur_admin], response_model=OriginalbelegOptionen)
def originalbeleg_optionen(darlehen_id: int, erstzuordnung: bool = False, db: Session = Depends(get_db)):
    umfang = service.implizit_zugeordnete_darlehen() if erstzuordnung else service.objektweite_darlehen()
    darlehen = db.scalar(select(Darlehen).where(Darlehen.id == darlehen_id, Darlehen.id.in_(umfang), Darlehen.abgeloest_am.is_(None)))
    if darlehen is None:
        raise HTTPException(404, "Darlehen nicht gefunden.")
    ids = service.bestaetigende_personen(db, darlehen, erstzuordnung=erstzuordnung)
    belege = db.scalars(service.originalbelege(darlehen).order_by(Dokument.dokument_datum.desc(), Dokument.id.desc()))
    return OriginalbelegOptionen(belege=[Vorschlagsbeleg.model_validate(b) for b in belege], personen=_personen(db, ids))


@router.get("/immobilien/{immobilie_id}/aenderungsoptionen", dependencies=[eigentuemer_lesen], response_model=Vorschlagsoptionen)
def vorschlagsoptionen(immobilie_id: int, request: Request, db: Session = Depends(get_db)):
    objekt = get_immobilie(db, immobilie_id, sichtbare_objekte=aktuelle_objekte(request))
    if objekt is None:
        raise HTTPException(404, "Immobilie nicht gefunden.")
    heute = zeitbasis.heute()
    benutzer_id = eigentuemer_benutzer_id(request)
    anteile = service.beteiligung(db, immobilie_id, heute)
    optionen = Vorschlagsoptionen(
        berechtigt=benutzer_id is None, vollstaendiges_eigentum=False, personen=[], belege=[],
        einheit_ids=[], erwerb_ids=[], darlehen=[],
    )
    if benutzer_id is not None:
        ids = service.vorschlagsberechtigte_personen(db, benutzer_id, anteile, heute)
        if not ids:
            return optionen
        optionen.berechtigt = True
        optionen.personen = [BestaetigendePerson(id=ident, name=name) for ident, name in db.execute(
            select(Eigentuemer.id, Eigentuemer.name).where(Eigentuemer.id.in_(ids)).order_by(Eigentuemer.name, Eigentuemer.id),
        )]
    optionen.einheit_ids = list(anteile)
    optionen.vollstaendiges_eigentum = bool(anteile) and all(anteile.values())
    belege = service.freigegebene_objektbelege(immobilie_id)
    umfang = Darlehen.id.in_(service.objektweite_darlehen())
    if benutzer_id is None:
        umfang = or_(umfang, Darlehen.id.in_(service.implizit_zugeordnete_darlehen()))
    darlehen = select(Darlehen).options(
        selectinload(Darlehen.einheiten), selectinload(Darlehen.zinsperioden), selectinload(Darlehen.auszahlungen),
    ).where(Darlehen.immobilie_id == immobilie_id, Darlehen.abgeloest_am.is_(None), umfang)
    if benutzer_id is not None:
        sichtbar = sichtbare_dokumente(db, benutzer_id).with_entities(Dokument.id).statement
        belege = belege.where(Dokument.id.in_(sichtbar))
        laufend = laufende_darlehen(aktuell_eigene_einheiten(request), heute).with_only_columns(Darlehen.id)
        darlehen = darlehen.where(Darlehen.id.in_(laufend))
    optionen.belege = list({dok.id: Vorschlagsbeleg.model_validate(dok) for _, dok in db.execute(
        belege.order_by(Dokument.dokument_datum.desc(), Dokument.id.desc()),
    )}.values())
    optionen.erwerb_ids = list(db.scalars(select(Erwerb.id).where(service.erwerb_im_objekt(immobilie_id, Erwerb.id))
                                         .order_by(Erwerb.id)))
    for d in db.scalars(darlehen.order_by(Darlehen.id)):
        try:
            perioden = [DarlehensZinsperiodeVorschlag.model_validate(p) for p in
                         sorted(d.zinsperioden, key=lambda z: (z.beginn, z.id)) if p.ende >= heute]
        except ValidationError:
            perioden = None
        auszahlungen = d.auszahlungen if benutzer_id is None else bearbeitbare_auszahlungen(
            db, d, darlehensfenster(db, d, benutzer_id),
        )
        vorschlag = Vorschlagsdarlehen(
            id=d.id, zinssatz=d.zinssatz, rate=d.rate, laufzeitende=d.laufzeitende,
            end_zinsbindung=d.end_zinsbindung, zinsperioden=perioden,
            auszahlungen=[DarlehensAuszahlungVorschlag.model_validate(z).model_copy(update={"notiz": None})
                          if benutzer_id is not None else DarlehensAuszahlungVorschlag.model_validate(z)
                          for z in auszahlungen],
        )
        if d.einheit_ids:
            optionen.darlehen.append(vorschlag)
        else:
            einheiten = sorted(service.finanzierbare_alteinheiten(d), key=lambda e: e.id)
            if einheiten and all(anteile.get(e.id) for e in einheiten):
                optionen.altdarlehen.append(Vorschlagsaltdarlehen(
                    **vorschlag.model_dump(),
                    finanzierbare_einheiten=[Vorschlagseinheit(id=e.id, bezeichnung=e.bezeichnung or f"Einheit #{e.id}")
                                             for e in einheiten],
                ))
    return optionen


@router.post("/immobilien/{immobilie_id}/aenderungen", dependencies=[eigentuemer_vorschlag], status_code=201,
             response_model=ObjektAenderungOut, response_model_exclude_unset=True)
def vorschlagen(immobilie_id: int, payload: ObjektVorschlagIn, request: Request, db: Session = Depends(get_db)):
    konto, ist_admin = _aktion_starten(db, request)
    objekt = get_immobilie(db, immobilie_id, sichtbare_objekte=aktuelle_objekte(request))
    if objekt is None:
        if ist_admin:
            raise HTTPException(404, "Immobilie nicht gefunden.")
        raise HTTPException(403, "Für diese Objektänderung fehlt die Berechtigung.")
    aenderung = service.anlegen(
        db, objekt, payload.daten, payload.beleg_id, konto,
        ist_admin=ist_admin, erfasst_fuer=payload.eigentuemer_id,
    )
    ausgabe = _ausgabe(db, aenderung, None if ist_admin else konto)
    db.commit()
    return ausgabe


@router.post("/finanzierung/darlehen/vorschlaege", dependencies=[eigentuemer_vorschlag], status_code=201,
             response_model=ObjektAenderungOut, response_model_exclude_unset=True)
def darlehen_vorschlagen(payload: DarlehensNeuanlageIn, request: Request, db: Session = Depends(get_db)):
    konto, ist_admin = _aktion_starten(db, request)
    objekt = get_immobilie(db, payload.daten.immobilie_id, sichtbare_objekte=aktuelle_objekte(request))
    if objekt is None:
        if ist_admin:
            raise HTTPException(404, "Immobilie nicht gefunden.")
        raise HTTPException(403, "Für diesen Darlehensvorschlag fehlt die Berechtigung.")
    aenderung = service.anlegen(
        db, objekt, payload.daten, payload.beleg_id, konto,
        ist_admin=ist_admin, erfasst_fuer=payload.eigentuemer_id, anfrage_id=payload.anfrage_id,
    )
    ausgabe = _ausgabe(db, aenderung, None if ist_admin else konto)
    db.commit()
    return ausgabe


@router.post("/finanzierung/darlehen/{darlehen_id}/aenderungen", dependencies=[eigentuemer_vorschlag], status_code=201,
             response_model=ObjektAenderungOut, response_model_exclude_unset=True)
def darlehenskonditionen_vorschlagen(
    darlehen_id: int, payload: DarlehensVorschlagIn, request: Request, db: Session = Depends(get_db),
):
    konto, ist_admin = _aktion_starten(db, request)
    erstzuordnung = isinstance(payload.daten, DarlehensErstzuordnung)
    if payload.originalbeleg is not None and not ist_admin:
        raise HTTPException(403, "Nur der Admin kann einen Originalbeleg freigeben.")
    if erstzuordnung and not ist_admin:
        raise HTTPException(403, "Nur der Admin kann die Erstzuordnung vorschlagen.")
    umfang = service.implizit_zugeordnete_darlehen() if erstzuordnung else service.objektweite_darlehen()
    q = select(Darlehen).where(Darlehen.id == darlehen_id, Darlehen.id.in_(umfang))
    lesescope = aktuelle_objekte(request)
    if lesescope is not None:
        q = q.where(Darlehen.immobilie_id.in_(lesescope))
    darlehen = db.scalar(q)
    if darlehen is None:
        if ist_admin:
            if erstzuordnung:
                raise HTTPException(422, "Für dieses Darlehen ist keine Erstzuordnung möglich.")
            raise HTTPException(422, "Für den Vorschlag muss das Darlehen ausdrücklich allen Einheiten des Objekts zugeordnet sein.")
        raise HTTPException(403, "Für diese Darlehensänderung fehlt die Berechtigung.")
    aenderung = service.anlegen(
        db, darlehen.immobilie, payload.daten, payload.beleg_id, konto,
        ist_admin=ist_admin, erfasst_fuer=payload.eigentuemer_id, darlehen=darlehen,
        originalbeleg_grundlage=payload.originalbeleg.grundlage if payload.originalbeleg else None,
        originalbeleg_personen=set(payload.originalbeleg.personen) if payload.originalbeleg else None,
    )
    ausgabe = _ausgabe(db, aenderung, None if ist_admin else konto)
    db.commit()
    return ausgabe


@router.post("/objektaenderungen/{aenderung_id}/erneut-vorlegen", dependencies=[nur_admin], status_code=201,
             response_model=ObjektAenderungOut, response_model_exclude_unset=True)
def mit_originalbeleg_erneut_vorlegen(aenderung_id: int, payload: WiedervorlageIn, request: Request, db: Session = Depends(get_db)):
    konto, ist_admin = _aktion_starten(db, request)
    if not ist_admin:
        raise HTTPException(403, "Für diese Aktion fehlt die Berechtigung.")
    aenderung = db.get(ObjektAenderung, aenderung_id)
    if aenderung is None:
        raise HTTPException(404, "Objektänderung nicht gefunden.")
    if aenderung.status != "offen" or aenderung.version != payload.version or aenderung.ziel_typ != "darlehen":
        raise HTTPException(409, "Der Vorschlag steht in dieser Version nicht zur Wiedervorlage bereit.")
    daten = json.loads(aenderung.vorschlag)
    if "auszahlungen" not in daten:
        raise HTTPException(422, "Ein Originalbeleg ist nur für Auszahlungsvorschläge zulässig.")
    erstzuordnung = "einheit_ids" in daten
    umfang = service.implizit_zugeordnete_darlehen() if erstzuordnung else service.objektweite_darlehen()
    darlehen = db.scalar(select(Darlehen).where(
        Darlehen.id == aenderung.darlehen_id, Darlehen.immobilie_id == aenderung.immobilie_id, Darlehen.id.in_(umfang),
    ))
    freigabe = service.freigabe_der_aenderung(db, aenderung)
    if darlehen is None or freigabe.nur_aenderung or freigabe.widerrufen_am is not None:
        raise HTTPException(409, "Der ursprüngliche Vorschlag ist nicht mehr zur Wiedervorlage verfügbar.")
    beleg = db.scalar(service.originalbelege(darlehen).where(Dokument.id == freigabe.dokument_id, Dokument.sha256 == freigabe.sha256))
    if beleg is None:
        raise HTTPException(409, "Der ursprüngliche Beleg ist nicht mehr verfügbar.")
    modell = DarlehensErstzuordnung if erstzuordnung else DarlehensAuszahlungen
    neu = service.anlegen(
        db, darlehen.immobilie, modell.model_validate(daten), beleg.id, konto,
        ist_admin=True, erfasst_fuer=None, darlehen=darlehen, ersetzt=aenderung,
        originalbeleg_grundlage=payload.originalbeleg.grundlage, originalbeleg_personen=set(payload.originalbeleg.personen),
    )
    ausgabe = _ausgabe(db, neu, None)
    db.commit()
    return ausgabe


@router.post("/objektaenderungen/{aenderung_id}/bestaetigen", dependencies=[eigentuemer_vorschlag],
             response_model=ObjektAenderungOut, response_model_exclude_unset=True)
def bestaetigen(aenderung_id: int, payload: ObjektBestaetigungIn, request: Request, db: Session = Depends(get_db)):
    konto, ist_admin = _aktion_starten(db, request)
    if ist_admin:
        raise HTTPException(403, "Bestätigungen erfordern ein berechtigtes Eigentümerkonto.")
    aenderung = sichtbare_objektaenderungen(db, request, beleg_pruefen=False).filter(ObjektAenderung.id == aenderung_id).one_or_none()
    if aenderung is None:
        raise HTTPException(403, "Für diese Bestätigung fehlt die Berechtigung.")
    objekt = get_immobilie(db, aenderung.immobilie_id)
    if objekt is None:
        raise HTTPException(403, "Für diese Bestätigung fehlt die Berechtigung.")
    service.bestaetigen(db, aenderung, objekt, version=payload.version, person=payload.eigentuemer_id, akteur=konto)
    ausgabe = _ausgabe(db, aenderung, konto)
    db.commit()
    return ausgabe


@router.post("/objektaenderungen/{aenderung_id}/widerrufen", dependencies=[eigentuemer_vorschlag], status_code=204)
def widerrufen(aenderung_id: int, request: Request, db: Session = Depends(get_db)):
    konto, ist_admin = _aktion_starten(db, request)
    aenderung = sichtbare_objektaenderungen(db, request, beleg_pruefen=False).filter(ObjektAenderung.id == aenderung_id).one_or_none()
    personen = set() if ist_admin else set(db.scalars(service.personenauswahl(konto, zeitbasis.heute())))
    if aenderung is None or not _widerruf_berechtigt(aenderung, None if ist_admin else konto, personen):
        raise HTTPException(403, "Für diesen Widerruf fehlt die Berechtigung.")
    if aenderung.status == "widerrufen":
        return
    if aenderung.status != "offen":
        raise HTTPException(409, "Der Vorschlag ist abgeschlossen.")
    service.beenden(db, aenderung, "widerrufen", konto)
    db.commit()
