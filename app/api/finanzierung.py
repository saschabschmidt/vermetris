from __future__ import annotations

from datetime import date
from decimal import Decimal
from io import BytesIO
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from typing import List, Optional

from app import zeitbasis
from app.api.auth import admin_aenderung
from app.db import get_db
from app.geld import auf_cent
from app.models import Ausgabe, Darlehen, Erwerb, Immobilie
from app.models_extensions import Auszahlung, DarlehensBelastung
from app.reports import report_zinsbescheinigung
from app.schemas import BelastungIn, BelastungRead, DokumentRead, EinheitBeleihungRead, ErwerbsFinanzierungSpeichern, PortfolioKpis, ZinsbescheinigungRead
from app.services import anschaffungspruefung, dokumente as dokumente_service, erwerbsstand, objektaenderungen
from app.services import zinsbescheinigung as zinsbescheinigung_service
from app.services.audit import sicherheit_protokollieren
from app.services.erwerbe import positionen_darlehen_zuordnen
from app.crud import finanzierung as crud
from app.schemas import (
    DarlehenRead as DarlehenSchema,
    DarlehenCreate,
    DarlehenUpdate,
    Zinsperiode as ZinsperiodeSchema,
    ZinsperiodeCreate,
    ZinsperiodeUpdate,
    Ratenaenderung as RatenaenderungSchema,
    RatenaenderungCreate,
    RatenaenderungUpdate,
    RatenaenderungVorschau,
    Sondertilgung as SondertilgungSchema,
    SondertilgungCreate,
    SondertilgungUpdate,
    Auszahlung as AuszahlungSchema,
    AuszahlungCreate,
    AuszahlungHistorisch,
    AuszahlungUpdate,
)

from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_auszahlungen import bestaetigte_auszahlungen, darlehensfenster
from app.zugriff_bestand import aktuell_eigene_einheiten
from app.zugriff_finanzierung import laufende_darlehen
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(prefix="/finanzierung", tags=["finanzierung"])


def _auszahlungen_bestaetigung_noetig(db: Session, darlehen: Darlehen) -> bool:
    return (objektaenderungen.darlehen_bestaetigung_noetig(db, darlehen)
            or (not darlehen.einheit_ids and objektaenderungen.eigentum_erfasst(db, darlehen.immobilie_id)))


def _mit_plan(d) -> dict:
    """Darlehen mit aktueller Restschuld und Rate aus dem Plan."""
    from app.schemas import Darlehen as DarlehenBasis
    from app.services import darlehensplan

    daten = DarlehenBasis.model_validate(d).model_dump()
    heute = zeitbasis.heute()
    plan = darlehensplan.berechnen(d, bis=heute)
    rest = darlehensplan.stichtagssaldo(d, heute, plan)
    from sqlalchemy.orm import object_session

    from app.services.finanzierung import darlehen_einheiten, darlehen_hinweise, objekt_anteile, objekt_anteile_text, ungeteilte_zinsen

    db = object_session(d)
    assert db is not None  # das Darlehen kommt hier immer aus einer Sitzung
    from app.services.bankzuordnung import bank_summe_auszahlungen, bank_zuordnungen_auszahlungen

    laut_bank = bank_summe_auszahlungen(db, d.id)
    daten.update(restschuld_aktuell=float(rest) if rest is not None else None,
                 rate_aktuell=float(rate) if (rate := darlehensplan.rate_am(d, heute, plan)) is not None else None, plan_quelle=plan.quelle,
                 auszahlungen_direkt_bearbeitbar=not _auszahlungen_bestaetigung_noetig(db, d),
                 einheit_ids_wirksam=[e.id for e in darlehen_einheiten(db, d)],
                 immobilie_ids=list(objekt_anteile(d)), objekt_aufteilung=objekt_anteile_text(db, d),
                 ungeteilte_zinsen=sorted({(a.bezahlt_am or a.datum).year for a in ungeteilte_zinsen(db, d)}),
                 ausgezahlt_laut_bank=float(laut_bank),
                 auszahlungen_laut_bank=bank_zuordnungen_auszahlungen(db, d.id),
                 hinweise=darlehen_hinweise(db, d))
    if laut_bank and auf_cent(laut_bank) != auf_cent(d.ursprungsbetrag):
        daten["hinweise"].append(f"Ausgezahlt laut Bank: {laut_bank:.2f} €, Darlehensbetrag: {float(d.ursprungsbetrag):.2f} €. "
                                 "Der Rest wurde ggf. direkt an den Verkäufer oder über ein Notaranderkonto gezahlt.")
    return daten


# -------------------------
# Darlehen
# -------------------------

class Darlehensbasisdaten(BaseModel):
    id: int
    immobilie_id: int
    objekt: str
    zinssatz_basis: float | None
    rate_basis: Decimal | None
    end_zinsbindung: date | None
    laufzeitende: date | None


@router.get("/eigene-darlehen", dependencies=[eigentuemer_lesen], response_model=list[Darlehensbasisdaten])
def eigene_darlehen(request: Request, immobilie_id: int | None = None, db: Session = Depends(get_db)):
    q = laufende_darlehen(aktuell_eigene_einheiten(request), zeitbasis.heute())
    if immobilie_id is not None:
        q = q.where(Darlehen.immobilie_id == immobilie_id)
    return db.execute(q.order_by(Darlehen.immobilie_id, Darlehen.id)).mappings().all()


@router.get("/eigene-darlehen/{darlehen_id}", dependencies=[eigentuemer_lesen], response_model=Darlehensbasisdaten)
def eigenes_darlehen(darlehen_id: int, request: Request, db: Session = Depends(get_db)):
    q = laufende_darlehen(aktuell_eigene_einheiten(request), zeitbasis.heute()).where(Darlehen.id == darlehen_id)
    zeile = db.execute(q).mappings().one_or_none()
    if zeile is None:
        raise HTTPException(404, "Darlehen nicht gefunden.")
    return zeile


@router.get("/kreditgeber", dependencies=[nur_admin], response_model=List[str])
def kreditgeber(db: Session = Depends(get_db)):
    """Bisher verwendete Kreditgeber zur Auswahl."""
    namen = {(d.kreditgeber or "").strip() for d in db.query(Darlehen).all()}
    return sorted((n for n in namen if n), key=str.casefold)


@router.get("/darlehen", dependencies=[nur_admin], response_model=List[DarlehenSchema])
def list_darlehen(
    immobilie_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    return [_mit_plan(d) for d in crud.list_darlehen(db, immobilie_id=immobilie_id)]


@router.post("/darlehen", dependencies=[nur_admin], response_model=DarlehenSchema, status_code=201)
def create_darlehen(payload: DarlehenCreate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    if (objektaenderungen.eigentum_erfasst(db, payload.immobilie_id)
            and objektaenderungen.gemeinsame_zuordnung(db, payload.immobilie_id, payload.einheit_ids, payload.erwerb_id)):
        raise HTTPException(409, "Die Neuanlage eines gemeinsamen Darlehens braucht einen belegten Vorschlag.")
    return _mit_plan(crud.create_darlehen(db, payload))


@router.post("/erwerbe/{erwerb_id}/assistent", dependencies=[nur_admin], status_code=204)
def erwerbsfinanzierung_speichern(erwerb_id: int, payload: ErwerbsFinanzierungSpeichern, request: Request,
                                  db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    erwerb = anschaffungspruefung.erwerb_lesen(db, erwerb_id)
    objekte = {e.immobilie_id for e in erwerb.einheiten}
    vorher = list(db.scalars(select(Darlehen).where(Darlehen.erwerb_id == erwerb.id)))
    ausgewaehlt = set(payload.darlehen_ids)
    if len({d.anfrage_id for d in payload.darlehen_neu}) != len(payload.darlehen_neu):
        raise HTTPException(422, "Neue Darlehensanfragen müssen eindeutig sein.")

    neue_ids = []
    for neu in payload.darlehen_neu:
        if neu.erwerb_id not in (None, erwerb.id) or neu.immobilie_id not in objekte:
            raise HTTPException(422, "Das neue Darlehen muss zu einem Objekt dieses Erwerbs gehören.")
        darlehen = db.scalar(select(Darlehen).where(Darlehen.assistent_anfrage_id == neu.anfrage_id))
        if darlehen and (darlehen.erwerb_id != erwerb.id or darlehen.immobilie_id != neu.immobilie_id):
            raise HTTPException(409, "Die Darlehensanfrage gehört zu einem anderen Erwerb oder Objekt.")
        if darlehen is None:
            gemeinsam = objektaenderungen.gemeinsame_zuordnung(db, neu.immobilie_id, neu.einheit_ids, erwerb.id)
            if (gemeinsam and objektaenderungen.eigentum_erfasst(db, neu.immobilie_id)
                    and not _alleineigentum_erwerb(db, erwerb, neu.immobilie_id)):
                raise HTTPException(409, "Die Neuanlage eines gemeinsamen Darlehens braucht einen belegten Vorschlag in der Finanzierung.")
            daten = neu.model_dump(exclude={"anfrage_id"})
            daten.update(erwerb_id=erwerb.id, kreditgeber=neu.kreditgeber.strip())
            darlehen = crud.darlehen_anlegen(db, DarlehenCreate.model_validate(daten))
            darlehen.assistent_anfrage_id = neu.anfrage_id
            db.flush()
        neue_ids.append(darlehen.id)

    ausgewaehlt.update(neue_ids)
    for darlehen_id in ausgewaehlt:
        darlehen = db.get(Darlehen, darlehen_id)
        if darlehen is None or darlehen.immobilie_id not in objekte:
            raise HTTPException(422, "Das Darlehen muss zu einem Objekt dieses Erwerbs gehören.")
        _erwerbsbezug_setzen(db, darlehen, erwerb.id)
    for darlehen in vorher:
        if darlehen.id not in ausgewaehlt:
            _erwerbsbezug_setzen(db, darlehen, None)

    positionen = {p.id: p for p in erwerb.nebenkosten_positionen}
    if len({z.id for z in payload.zuordnungen}) != len(payload.zuordnungen):
        raise HTTPException(422, "Jede Nebenkostenposition kann nur einmal zugeordnet werden.")
    for zuordnung in payload.zuordnungen:
        p = positionen.get(zuordnung.id)
        if p is None:
            raise HTTPException(409, "Die Nebenkosten wurden geändert. Bitte den Erwerb neu laden.")
        daten = zuordnung.model_dump() | {"art": p.art, "bezeichnung": p.bezeichnung, "steuer": p.steuer}
        [geprueft] = positionen_darlehen_zuordnen([daten], neue_ids, ausgewaehlt)
        p.darlehen_id = geprueft.get("darlehen_id")
    abgewahlt = {d.id for d in vorher} - ausgewaehlt
    for p in positionen.values():
        if p.darlehen_id in abgewahlt:
            raise HTTPException(409, "Bitte zuerst die Finanzierungskosten des abgewählten Darlehens neu zuordnen.")
    db.commit()


def _alleineigentum_erwerb(db: Session, erwerb: Erwerb, immobilie_id: int) -> bool:
    # Wie bei der bisherigen Ersterfassung darf ein neues Darlehen unmittelbar
    # angelegt werden, wenn das erworbene Objekt nur einer Person gehört.
    ids = {e.id for e in erwerb.einheiten if e.immobilie_id == immobilie_id}
    anteile = [a for a in erwerbsstand.eigentum_am_stichtag(db, erwerb, max(zeitbasis.heute(), erwerb.datum))
               if a.einheit_id in ids]
    return (
        {a.einheit_id for a in anteile} == ids and len({a.eigentuemer_id for a in anteile}) == 1
        and all(a.erwerb_id == erwerb.id and a.zaehler == a.nenner for a in anteile)
    )


def _erwerbsbezug_setzen(db: Session, darlehen: Darlehen, erwerb_id: int | None) -> None:
    if darlehen.erwerb_id == erwerb_id:
        return
    if not objektaenderungen.darlehen_direkt_pflegbar(db, darlehen, DarlehenUpdate(erwerb_id=erwerb_id)):
        raise HTTPException(409, "Der Erwerbsbezug eines gemeinsamen Darlehens braucht einen belegten Änderungsvorschlag.")
    darlehen.erwerb_id = erwerb_id


@router.get("/darlehen/{darlehen_id}", dependencies=[nur_admin], response_model=DarlehenSchema)
def get_darlehen(darlehen_id: int, db: Session = Depends(get_db)):
    obj = crud.get_darlehen(db, darlehen_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return _mit_plan(obj)


@router.patch("/darlehen/{darlehen_id}", dependencies=[nur_admin], response_model=DarlehenSchema)
def update_darlehen(darlehen_id: int, payload: DarlehenUpdate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    obj = crud.get_darlehen(db, darlehen_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    if not objektaenderungen.darlehen_direkt_pflegbar(db, obj, payload):
        raise HTTPException(409, "Gemeinsame Darlehenskonditionen brauchen einen belegten Änderungsvorschlag. Die Finanzierungszuordnung kann hier nicht geändert werden.")
    return _mit_plan(crud.update_darlehen(db, darlehen_id, payload))


@router.delete("/darlehen/{darlehen_id}", dependencies=[nur_admin], status_code=204)
def delete_darlehen(darlehen_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    obj = crud.get_darlehen(db, darlehen_id)
    if obj is not None and objektaenderungen.darlehen_bestaetigung_noetig(db, obj):
        raise HTTPException(409, "Gemeinsame Darlehen mit erfasstem Eigentum können hier nicht gelöscht werden.")
    from app.services.darlehensgruppen import gruppe_von
    if (gruppe := gruppe_von(db, darlehen_id)) is not None:
        raise HTTPException(409, f"Das Darlehen gehört zur Darlehensgruppe „{gruppe.bezeichnung}“. "
                                 "Bitte es zuerst aus der Gruppe nehmen oder die Gruppe auflösen.")
    dokumente_service.loeschen_verhindern_wenn_dokumente(db, "darlehen", darlehen_id)
    from app.models import Tilgungsplan
    if db.query(Tilgungsplan).filter(Tilgungsplan.darlehen_id == darlehen_id).first():
        raise HTTPException(status_code=409, detail="Zu diesem Darlehen ist ein Tilgungsplan der Bank importiert. Bitte zuerst den Bankplan entfernen.")
    from app.models_extensions import DarlehensZahlung
    if db.query(DarlehensZahlung).filter(DarlehensZahlung.darlehen_id == darlehen_id).first():
        raise HTTPException(status_code=409, detail="Zu diesem Darlehen sind tatsächlich gezahlte Raten erfasst. Bitte diese zuerst entfernen.")
    if db.query(DarlehensBelastung).filter(DarlehensBelastung.darlehen_id == darlehen_id).first():
        raise HTTPException(status_code=409, detail="Zu diesem Darlehen sind Belastungen am Darlehenskonto erfasst. Bitte diese zuerst löschen.")
    if obj is not None and obj.tilgungsersatz:
        raise HTTPException(status_code=409, detail="Zu diesem Darlehen ist ein Tilgungsersatz erfasst. Bitte diesen zuerst löschen.")
    if db.query(Ausgabe).filter(Ausgabe.darlehen_id == darlehen_id).first():
        raise HTTPException(status_code=409, detail="Zu diesem Darlehen sind Zinsen als Ausgaben übernommen. Bitte diese zuerst löschen.")
    ok = crud.delete_darlehen(db, darlehen_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return None


# -------------------------
# Zinsbescheinigung (private Darlehen)
# -------------------------

def _darlehen_oder_404(db: Session, darlehen_id: int) -> Darlehen:
    obj = crud.get_darlehen(db, darlehen_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return obj


@router.get("/darlehen/{darlehen_id}/zinsbescheinigung", dependencies=[nur_admin], response_model=ZinsbescheinigungRead)
def zinsbescheinigung(darlehen_id: int, jahr: int, db: Session = Depends(get_db)):
    """Auswertung und Hinweise zur Zinsbescheinigung (nur private Darlehen, sonst 422)."""
    return zinsbescheinigung_service.auswertung(db, _darlehen_oder_404(db, darlehen_id), jahr)


@router.get("/darlehen/{darlehen_id}/zinsbescheinigung.pdf", dependencies=[nur_admin], response_class=StreamingResponse)
def zinsbescheinigung_pdf(darlehen_id: int, jahr: int, darlehensnehmer: Optional[str] = Query(default=None),
                          db: Session = Depends(get_db)):
    """PDF der Zinsbescheinigung; `darlehensnehmer` überschreibt den Eigentümer aus der Zuordnung."""
    d = _darlehen_oder_404(db, darlehen_id)
    daten = zinsbescheinigung_service.auswertung(db, d, jahr, darlehensnehmer)
    pdf_bytes = report_zinsbescheinigung.pdf(daten, zeitbasis.heute())
    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="zinsbescheinigung_{d.id}_{jahr}.pdf"'},
    )


@router.post("/darlehen/{darlehen_id}/zinsbescheinigung/ablegen", dependencies=[nur_admin],
             response_model=DokumentRead, status_code=201)
def zinsbescheinigung_ablegen(darlehen_id: int, jahr: int, request: Request,
                              darlehensnehmer: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    """Erzeugt das PDF und legt es als Dokument am Darlehen ab (mit Audit-Eintrag).

    `darlehensnehmer` wie beim PDF-Download, damit das abgelegte Dokument dem heruntergeladenen entspricht.
    """
    admin_id = admin_aenderung(db, request)
    d = _darlehen_oder_404(db, darlehen_id)
    daten = zinsbescheinigung_service.auswertung(db, d, jahr, darlehensnehmer)
    heute = zeitbasis.heute()
    pdf_bytes = report_zinsbescheinigung.pdf(daten, heute)
    with dokumente_service.datei_ablegen(
        db, BytesIO(pdf_bytes), f"Zinsbescheinigung {jahr}.pdf", "darlehen", d.id, "zinsbescheinigung",
        min(date(jahr, 12, 31), heute), f"Zinsbescheinigung {jahr} an {d.kreditgeber}",
    ) as dok:
        sicherheit_protokollieren(db, "zinsbescheinigung_abgelegt", ziel=d.id, akteur=admin_id, quelle="darlehen",
                                  details=f"Zinsbescheinigung {jahr} als Dokument {dok.id} abgelegt")
        db.commit()
    db.refresh(dok)
    return dok


# -------------------------
# Zinsperioden
# -------------------------

def _zinsperioden_direkt_pruefen(db: Session, darlehen_id: int, *enden: date) -> None:
    if max(enden) < zeitbasis.heute():
        return
    darlehen = crud.get_darlehen(db, darlehen_id)
    if darlehen is not None and objektaenderungen.darlehen_bestaetigung_noetig(db, darlehen):
        raise HTTPException(409, "Laufende und künftige Zinsperioden brauchen einen belegten Änderungsvorschlag.")


@router.get("/darlehen/{darlehen_id}/zinsperioden", dependencies=[nur_admin], response_model=List[ZinsperiodeSchema])
def list_zinsperioden(darlehen_id: int, db: Session = Depends(get_db)):
    if not crud.get_darlehen(db, darlehen_id):
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return crud.list_zinsperioden(db, darlehen_id)


@router.post("/darlehen/{darlehen_id}/zinsperioden", dependencies=[nur_admin], response_model=ZinsperiodeSchema, status_code=201)
def create_zinsperiode(darlehen_id: int, payload: ZinsperiodeCreate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    if darlehen_id != payload.darlehen_id:
        raise HTTPException(status_code=400, detail="Die Darlehens-ID stimmt nicht mit dem Datensatz überein.")
    if not crud.get_darlehen(db, darlehen_id):
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    _zinsperioden_direkt_pruefen(db, darlehen_id, payload.ende)
    return crud.create_zinsperiode(db, payload)


@router.patch("/zinsperioden/{zinsperiode_id}", dependencies=[nur_admin], response_model=ZinsperiodeSchema)
def update_zinsperiode(zinsperiode_id: int, payload: ZinsperiodeUpdate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    obj = crud.get_zinsperiode(db, zinsperiode_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Zinsperiode nicht gefunden.")
    daten = payload.model_dump(exclude_unset=True)
    if any(getattr(obj, feld) != wert for feld, wert in daten.items()):
        _zinsperioden_direkt_pruefen(db, obj.darlehen_id, obj.ende, payload.ende or obj.ende)
    return crud.update_zinsperiode(db, zinsperiode_id, payload)


@router.delete("/zinsperioden/{zinsperiode_id}", dependencies=[nur_admin], status_code=204)
def delete_zinsperiode(zinsperiode_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    obj = crud.get_zinsperiode(db, zinsperiode_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Zinsperiode nicht gefunden.")
    _zinsperioden_direkt_pruefen(db, obj.darlehen_id, obj.ende)
    crud.delete_zinsperiode(db, zinsperiode_id)


# -------------------------
# Sondertilgungen
# -------------------------

@router.get("/darlehen/{darlehen_id}/sondertilgungen", dependencies=[nur_admin], response_model=List[SondertilgungSchema])
def list_sondertilgungen(darlehen_id: int, db: Session = Depends(get_db)):
    if not crud.get_darlehen(db, darlehen_id):
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return crud.list_sondertilgungen(db, darlehen_id)


@router.post("/darlehen/{darlehen_id}/sondertilgungen", dependencies=[nur_admin], response_model=SondertilgungSchema, status_code=201)
def create_sondertilgung(darlehen_id: int, payload: SondertilgungCreate, db: Session = Depends(get_db)):
    if darlehen_id != payload.darlehen_id:
        raise HTTPException(status_code=400, detail="Die Darlehens-ID stimmt nicht mit dem Datensatz überein.")
    if not crud.get_darlehen(db, darlehen_id):
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return crud.create_sondertilgung(db, payload)


# -------------------------
# Ratenänderungen
# -------------------------

@router.get("/darlehen/{darlehen_id}/ratenaenderungen", dependencies=[nur_admin], response_model=List[RatenaenderungSchema])
def list_ratenaenderungen(darlehen_id: int, db: Session = Depends(get_db)):
    if not crud.get_darlehen(db, darlehen_id):
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return crud.list_ratenaenderungen(db, darlehen_id)


@router.post("/darlehen/{darlehen_id}/ratenaenderungen", dependencies=[nur_admin], response_model=RatenaenderungSchema, status_code=201)
def create_ratenaenderung(darlehen_id: int, payload: RatenaenderungCreate, request: Request, db: Session = Depends(get_db)):
    admin_id = admin_aenderung(db, request)
    if darlehen_id != payload.darlehen_id:
        raise HTTPException(status_code=400, detail="Die Darlehens-ID stimmt nicht mit dem Datensatz überein.")
    if not crud.get_darlehen(db, darlehen_id):
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    obj = crud.create_ratenaenderung(db, payload)
    sicherheit_protokollieren(db, "ratenaenderung_angelegt", ziel=obj.id, akteur=admin_id, quelle="darlehen",
                              details=f"Darlehen {darlehen_id}: {obj.art} ab {obj.ab:%d.%m.%Y}"
                                      + (f" bis {obj.bis:%d.%m.%Y}" if obj.bis else "")
                                      + (f", Rate {obj.rate:.2f} EUR" if obj.rate is not None else ""))
    db.commit()
    db.refresh(obj)
    return obj


@router.post("/darlehen/{darlehen_id}/ratenaenderungen/vorschau", dependencies=[nur_admin], response_model=RatenaenderungVorschau)
def ratenaenderung_vorschau(darlehen_id: int, payload: RatenaenderungCreate, db: Session = Depends(get_db)):
    """Vorschau: Plan mit der Ratenänderung berechnen, ohne zu speichern."""
    from app.services import darlehensplan
    from app.models_extensions import DarlehenRatenaenderung

    if darlehen_id != payload.darlehen_id:
        raise HTTPException(status_code=400, detail="Die Darlehens-ID stimmt nicht mit dem Datensatz überein.")
    d = _darlehen_oder_404(db, darlehen_id)
    crud.validiere_ratenaenderung(db, darlehen_id, payload.art, payload.ab, payload.bis, payload.rate, payload.dokument_id)
    zusatz = DarlehenRatenaenderung(darlehen_id=darlehen_id, art=payload.art, ab=payload.ab, bis=payload.bis,
                                    rate=payload.rate, notiz=payload.notiz, dokument_id=payload.dokument_id)
    plan = darlehensplan.berechnen(d, zusatz=zusatz)
    zugeschlagen = sum((z.zinsen for z in plan.zeilen if z.art == "aussetzung"), Decimal(0))
    return {"rate_danach": float(plan.rate) if plan.rate is not None else None,
            "laufzeitende_neu": darlehensplan.getilgt_am(d, plan),
            "zugeschlagene_zinsen": float(zugeschlagen),
            "hinweise": plan.hinweise}


@router.patch("/ratenaenderungen/{ratenaenderung_id}", dependencies=[nur_admin], response_model=RatenaenderungSchema)
def update_ratenaenderung(ratenaenderung_id: int, payload: RatenaenderungUpdate, request: Request, db: Session = Depends(get_db)):
    admin_id = admin_aenderung(db, request)
    obj = crud.get_ratenaenderung(db, ratenaenderung_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Ratenänderung nicht gefunden.")
    obj = crud.update_ratenaenderung(db, ratenaenderung_id, payload)
    sicherheit_protokollieren(db, "ratenaenderung_geaendert", ziel=obj.id, akteur=admin_id, quelle="darlehen",
                              details=f"Darlehen {obj.darlehen_id}: {obj.art} ab {obj.ab:%d.%m.%Y}")
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/ratenaenderungen/{ratenaenderung_id}", dependencies=[nur_admin], status_code=204)
def delete_ratenaenderung(ratenaenderung_id: int, request: Request, db: Session = Depends(get_db)):
    admin_id = admin_aenderung(db, request)
    obj = crud.get_ratenaenderung(db, ratenaenderung_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Ratenänderung nicht gefunden.")
    darlehen_id, art, ab = obj.darlehen_id, obj.art, obj.ab
    if not crud.delete_ratenaenderung(db, ratenaenderung_id):
        raise HTTPException(status_code=404, detail="Ratenänderung nicht gefunden.")
    sicherheit_protokollieren(db, "ratenaenderung_geloescht", ziel=ratenaenderung_id, akteur=admin_id, quelle="darlehen",
                              details=f"Darlehen {darlehen_id}: {art} ab {ab:%d.%m.%Y} gelöscht")
    db.commit()
    return None


# -------------------------
# Belastungen am Darlehenskonto
# -------------------------

def _belastung_lesen(db: Session, b: DarlehensBelastung) -> BelastungRead:
    """Bei einem Darlehen über mehrere Objekte mit dem Objekt dieses Anteils."""
    from app.services.finanzierung import objekt_anteile

    gelesen = BelastungRead.model_validate(b)
    ausgabe = db.get(Ausgabe, b.ausgabe_id) if b.ausgabe_id is not None else None
    if ausgabe is not None and len(objekt_anteile(b.darlehen)) > 1:
        objekt = db.get(Immobilie, ausgabe.immobilie_id)
        gelesen.objekt = objekt.name if objekt is not None else None
    return gelesen


@router.get("/darlehen/{darlehen_id}/belastungen", dependencies=[nur_admin], response_model=List[BelastungRead])
def list_belastungen(darlehen_id: int, db: Session = Depends(get_db)):
    if not crud.get_darlehen(db, darlehen_id):
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return [_belastung_lesen(db, b) for b in crud.list_belastungen(db, darlehen_id)]


@router.post("/darlehen/{darlehen_id}/belastungen", dependencies=[nur_admin], response_model=BelastungRead, status_code=201)
def create_belastung(darlehen_id: int, payload: BelastungIn, request: Request, db: Session = Depends(get_db)):
    """Belastung (z. B. Bereitstellungszinsen) mit Finanzierungskosten-Ausgabe anlegen."""
    admin_aenderung(db, request)
    darlehen = crud.get_darlehen(db, darlehen_id)
    if darlehen is None:
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden.")
    return _belastung_lesen(db, crud.create_belastung(db, darlehen, payload))


@router.put("/belastungen/{belastung_id}", dependencies=[nur_admin], response_model=BelastungRead)
def update_belastung(belastung_id: int, payload: BelastungIn, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    b = crud.update_belastung(db, belastung_id, payload)
    if b is None:
        raise HTTPException(status_code=404, detail="Belastung nicht gefunden.")
    return _belastung_lesen(db, b)


@router.delete("/belastungen/{belastung_id}", dependencies=[nur_admin], status_code=204)
def delete_belastung(belastung_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    if not crud.delete_belastung(db, belastung_id):
        raise HTTPException(status_code=404, detail="Belastung nicht gefunden.")


@router.patch("/sondertilgungen/{sondertilgung_id}", dependencies=[nur_admin], response_model=SondertilgungSchema)
def update_sondertilgung(sondertilgung_id: int, payload: SondertilgungUpdate, db: Session = Depends(get_db)):
    obj = crud.update_sondertilgung(db, sondertilgung_id, payload)
    if not obj:
        raise HTTPException(status_code=404, detail="Sondertilgung nicht gefunden.")
    return obj


@router.delete("/sondertilgungen/{sondertilgung_id}", dependencies=[nur_admin], status_code=204)
def delete_sondertilgung(sondertilgung_id: int, db: Session = Depends(get_db)):
    ok = crud.delete_sondertilgung(db, sondertilgung_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Sondertilgung nicht gefunden.")
    return None


# -------------------------
# Auszahlungen (Teilauszahlungen)
# -------------------------

@router.get("/darlehen/{darlehen_id}/auszahlungen", dependencies=[eigentuemer_lesen],
            response_model=list[AuszahlungSchema | AuszahlungHistorisch])
def list_auszahlungen(darlehen_id: int, request: Request, db: Session = Depends(get_db)):
    darlehen = crud.get_darlehen(db, darlehen_id)
    if darlehen is None:
        raise HTTPException(404, "Darlehen nicht gefunden.")
    benutzer_id = eigentuemer_benutzer_id(request)
    if benutzer_id is None:
        return crud.list_auszahlungen(db, darlehen_id)
    fenster = darlehensfenster(db, darlehen, benutzer_id)
    if not fenster:
        raise HTTPException(404, "Darlehen nicht gefunden.")
    auszahlungen = bestaetigte_auszahlungen(db, darlehen, fenster)
    if not auszahlungen and db.execute(
        laufende_darlehen(aktuell_eigene_einheiten(request), zeitbasis.heute()).where(Darlehen.id == darlehen_id),
    ).first() is None:
        raise HTTPException(404, "Darlehen nicht gefunden.")
    return auszahlungen


def _auszahlungen_direkt_pruefen(db: Session, darlehen: Darlehen) -> None:
    if darlehen.abgeloest_am is not None:
        raise HTTPException(409, "Das Darlehen ist bereits abgelöst.")
    if _auszahlungen_bestaetigung_noetig(db, darlehen):
        raise HTTPException(409, "Änderungen der Auszahlungen erfordern einen belegten Darlehensvorschlag.")


def _auszahlung_eltern_darlehen(db: Session, auszahlung_id: int) -> Darlehen:
    darlehen = db.scalar(select(Darlehen).join(Auszahlung).where(Auszahlung.id == auszahlung_id))
    if darlehen is None:
        raise HTTPException(404, "Auszahlung nicht gefunden.")
    return darlehen


@router.post("/darlehen/{darlehen_id}/auszahlungen", dependencies=[nur_admin], response_model=AuszahlungSchema, status_code=201)
def create_auszahlung(darlehen_id: int, payload: AuszahlungCreate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    if darlehen_id != payload.darlehen_id:
        raise HTTPException(status_code=400, detail="Die Darlehens-ID stimmt nicht mit dem Datensatz überein.")
    darlehen = crud.get_darlehen(db, darlehen_id)
    if darlehen is None:
        raise HTTPException(404, "Darlehen nicht gefunden.")
    _auszahlungen_direkt_pruefen(db, darlehen)
    return crud.create_auszahlung(db, payload)


@router.patch("/auszahlungen/{auszahlung_id}", dependencies=[nur_admin], response_model=AuszahlungSchema)
def update_auszahlung(auszahlung_id: int, payload: AuszahlungUpdate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    _auszahlungen_direkt_pruefen(db, _auszahlung_eltern_darlehen(db, auszahlung_id))
    return crud.update_auszahlung(db, auszahlung_id, payload)


@router.delete("/auszahlungen/{auszahlung_id}", dependencies=[nur_admin], status_code=204)
def delete_auszahlung(auszahlung_id: int, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    _auszahlungen_direkt_pruefen(db, _auszahlung_eltern_darlehen(db, auszahlung_id))
    crud.delete_auszahlung(db, auszahlung_id)


# -------------------------
# Portfolio-KPIs (MVP)
# -------------------------

@router.get("/kpis/einheiten", dependencies=[nur_admin], response_model=List[EinheitBeleihungRead])
def einheiten_kpis(db: Session = Depends(get_db)):
    """Restschuld und Beleihung je Einheit."""
    from app.services.finanzierung import beleihung_je_einheit

    return [{
        "einheit_id": b.einheit_id,
        "immobilie_id": b.immobilie_id,
        "summe_ursprungsdarlehen": float(b.ursprung),
        "restschuld": float(b.restschuld) if b.restschuld_vollstaendig else None,
        "wert_basis": float(b.wert_basis) if b.wert_basis is not None else None,
        "quelle": b.quelle,
        "ltv": b.ltv,
        "ltv_basis": float(b.ltv_basis) if b.ltv_basis is not None else None,
        "ltv_quelle": b.ltv_quelle,
        "ltv_details": b.ltv_details,
        "darlehen": b.darlehen,
        "anteilig": b.anteilig,
        "hinweise": b.hinweise,
    } for b in beleihung_je_einheit(db)]


@router.get("/kpis/portfolio", dependencies=[nur_admin], response_model=PortfolioKpis)
def portfolio_kpis(db: Session = Depends(get_db)):
    """Beleihung gesamt und je Objekt (gemeinsame Funktion mit dem Bankbericht).

    Wertbasis: neueste Bewertung bis heute, sonst Kaufpreis aus den Erwerben.
    """
    from app.models import Immobilie
    from app.services.erwerbe import kauf_je_objekt
    from app.services.finanzierung import beleihung

    kaeufe = kauf_je_objekt(db)
    per_objekt = []
    total_ursprung = total_rest = total_wert = total_ltv_basis = 0.0
    restschuld_vollstaendig = True
    quellen: list[str] = []
    for immo in db.query(Immobilie).order_by(Immobilie.id.asc()).all():
        b = beleihung(db, immo.id, kaeufe=kaeufe)
        per_objekt.append({
            "immobilie_id": immo.id,
            "immobilie_name": immo.name,
            "summe_ursprungsdarlehen": float(b.ursprung),
            "restschuld": float(b.restschuld_anzeige) if b.restschuld_anzeige is not None else None,
            "wert_basis": float(b.wert_basis),
            "ltv": b.ltv,
            "ltv_basis": float(b.ltv_basis) if b.ltv_basis is not None else None,
            "ltv_quelle": b.ltv_quelle,
            "ltv_details": b.ltv_details,
            "bewertung_datum": b.bewertung.datum.isoformat() if b.bewertung else None,
            "bewertung_methode": b.bewertung.methode if b.bewertung else None,
            "kaufpreis_summe": float(b.kaufpreis) if b.kaufpreis is not None else None,
            "erstes_kaufdatum": b.erstes_kaufdatum.isoformat() if b.erstes_kaufdatum else None,
            "hinweise": b.hinweise,
        })
        total_ursprung += float(b.ursprung)
        total_rest += float(b.restschuld)
        restschuld_vollstaendig &= b.restschuld_vollstaendig
        total_wert += float(b.wert_basis)
        total_ltv_basis += float(b.ltv_basis or 0)
        if b.ltv_quelle:
            quellen.append(b.ltv_quelle)
    return {
        "portfolio": {
            "summe_ursprungsdarlehen": total_ursprung,
            "restschuld": total_rest if restschuld_vollstaendig else None,
            "wert_basis_summe": total_wert,
            "ltv": (total_rest / total_ltv_basis) if total_ltv_basis > 0 and restschuld_vollstaendig else None,
            "ltv_basis_summe": total_ltv_basis if total_ltv_basis > 0 else None,
            "ltv_quelle": quellen[0] if len(set(quellen)) == 1 else None,
            "objekte": len(per_objekt),
        },
        "pro_objekt": per_objekt,
    }


# --- Zinsszenarien zum Ende der Zinsbindung -----------------------------------------------------

class ZinsszenarioRate(BaseModel):
    zinssatz: Decimal
    rate: Decimal
    differenz: Optional[Decimal] = None


class ZinsszenarioDarlehen(BaseModel):
    darlehen_id: int
    immobilie_id: int
    immobilie_ids: List[int]
    bezeichnung: str
    end_zinsbindung: Optional[date] = None
    zinssatz: Optional[Decimal] = None
    rate_heute: Optional[Decimal] = None
    restschuld_zinsbindungsende: Optional[Decimal] = None
    im_szenario: bool
    szenarien: List[ZinsszenarioRate]
    hinweise: List[str]


class ZinsszenarioDeckung(BaseModel):
    zinssatz: Decimal
    kapitaldienst: Optional[Decimal] = None
    dscr_zahlungsfluss: Optional[Decimal] = None
    dscr_kaltmiete: Optional[Decimal] = None


class ZinsszenarioKapitaldienst(BaseModel):
    immobilie_id: Optional[int] = None
    name: str
    kapitaldienst_heute: Optional[Decimal] = None
    ertrag_zahlungsfluss: Optional[Decimal] = None
    ertrag_kaltmiete: Optional[Decimal] = None
    dscr_zahlungsfluss_heute: Optional[Decimal] = None
    dscr_kaltmiete_heute: Optional[Decimal] = None
    szenarien: List[ZinsszenarioDeckung]
    hinweise: List[str]


class Zinsszenario(BaseModel):
    stichtag: date
    zinssaetze: List[Decimal]
    tilgung: Decimal
    basisjahr: int
    darlehen: List[ZinsszenarioDarlehen]
    objekte: List[ZinsszenarioKapitaldienst]
    portfolio: Optional[ZinsszenarioKapitaldienst] = None
    hinweise: List[str]


def _zinsszenario(db: Session, immobilie_id: Optional[int], zinssaetze: Optional[List[Decimal]], tilgung: Decimal):
    from app.models import Immobilie
    from app.services import zinsszenario

    if immobilie_id is not None and db.get(Immobilie, immobilie_id) is None:
        raise HTTPException(status_code=404, detail="Objekt nicht gefunden.")
    if zinssaetze is not None:
        if not 1 <= len(zinssaetze) <= 6:
            raise HTTPException(status_code=422, detail="Bitte einen bis sechs Zinssätze angeben.")
        if any(z < 0 or z > 20 for z in zinssaetze):
            raise HTTPException(status_code=422, detail="Zinssätze müssen zwischen 0 und 20 % liegen.")
    return zinsszenario.berechnen(db, immobilie_id=immobilie_id, zinssaetze=zinssaetze, tilgung=tilgung)


@router.get("/zinsszenario", dependencies=[nur_admin], response_model=Zinsszenario)
def zinsszenario_lesen(immobilie_id: Optional[int] = None,
                       zinssaetze: Optional[List[Decimal]] = Query(None, description="Anschlusszinsen in % p. a."),
                       tilgung: Decimal = Query(Decimal(2), ge=0, le=10, description="Anfängliche Tilgung in % p. a."),
                       db: Session = Depends(get_db)):
    """Anschlussraten und Kapitaldienstdeckung bei angenommenen Zinssätzen zum Ende der Zinsbindung."""
    return _zinsszenario(db, immobilie_id, zinssaetze, tilgung).__dict__


@router.get("/zinsszenario.pdf", dependencies=[nur_admin], response_class=StreamingResponse,
            responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}})
def zinsszenario_pdf(immobilie_id: Optional[int] = None,
                     zinssaetze: Optional[List[Decimal]] = Query(None, description="Anschlusszinsen in % p. a."),
                     tilgung: Decimal = Query(Decimal(2), ge=0, le=10, description="Anfängliche Tilgung in % p. a."),
                     db: Session = Depends(get_db)):
    from app.reports.zinsszenario import pdf_bytes

    e = _zinsszenario(db, immobilie_id, zinssaetze, tilgung)
    return StreamingResponse(BytesIO(pdf_bytes(e)), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="zinsszenario_{e.stichtag.isoformat()}.pdf"', "Cache-Control": "no-store"})
