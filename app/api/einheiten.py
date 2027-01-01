from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from typing import List

from app import zeitbasis
from app.db import get_db
from app.services import dokumente as dokumente_service
from app.services import offene_eingaben
from app.services import uebergabe
from app.schemas import Einheit as EinheitSchema, EinheitCreate, EinheitUpdate
from app.schemas_eingaben import EinheitEingaben
from app.schemas_uebergabe import EinheitZaehlerIn, EinheitZaehlerRead
from app.crud import einheit as crud
from app.models import Einheit, Ruecklage, RuecklageBewegung
from app.models_uebergabe import EinheitZaehler
from app.api.auth import admin_aenderung

from app.zugriff import bestand_lesen, nur_admin
from app.zugriff_bestand import aktuelle_objekte, einheitsfelder

router = APIRouter(prefix="/einheiten", tags=["einheiten"])


def _mea_pruefen(zaehler, nenner) -> None:
    """MEA nur vollständig (Zähler und Nenner), höchstens das Ganze, höchstens sechs Nachkommastellen."""
    for wert in (zaehler, nenner):
        if wert is not None and Decimal(str(wert)) != Decimal(str(wert)).quantize(Decimal("0.000001")):
            raise HTTPException(status_code=422, detail="Miteigentumsanteil: höchstens sechs Nachkommastellen.")
    if (zaehler is None) != (nenner is None):
        raise HTTPException(status_code=422, detail="Miteigentumsanteil bitte vollständig angeben, z. B. 125/1000.")
    if zaehler is not None and zaehler > nenner:
        raise HTTPException(status_code=422, detail="Der Miteigentumsanteil kann nicht größer als das Ganze sein.")


@router.get("/", dependencies=[bestand_lesen], response_model=List[EinheitSchema])
def list_all(request: Request, immobilie_id: int | None = None, db: Session = Depends(get_db)):
    scope = aktuelle_objekte(request)
    einheiten = crud.list_einheiten(db, immobilie_id=immobilie_id, sichtbare_objekte=scope)
    return einheiten if scope is None else [einheitsfelder(einheit) for einheit in einheiten]


@router.post("/", dependencies=[nur_admin], response_model=EinheitSchema, status_code=201)
def create(payload: EinheitCreate, db: Session = Depends(get_db)):
    _mea_pruefen(payload.mea_zaehler, payload.mea_nenner)
    return crud.create_einheit(db, payload)


# Vor „/{einheit_id}“, damit der Pfad nicht als ID gelesen wird.
@router.get("/offene-eingaben", dependencies=[nur_admin], response_model=List[EinheitEingaben])
def eingaben(einheit_id: int | None = None, db: Session = Depends(get_db)):
    """Fehlende Angaben je Einheit für Mietkonto, WEG-Abrechnung und Kanzleipaket; ohne Auswahl für alle Einheiten."""
    einheiten = db.query(Einheit).order_by(Einheit.id)
    if einheit_id is not None:
        einheiten = einheiten.filter(Einheit.id == einheit_id)
        if einheiten.first() is None:
            raise HTTPException(status_code=404, detail="Einheit nicht gefunden.")
    return offene_eingaben.ermitteln(db, einheiten.all(), zeitbasis.heute())


@router.get("/{einheit_id}", dependencies=[bestand_lesen], response_model=EinheitSchema)
def get(einheit_id: int, request: Request, db: Session = Depends(get_db)):
    scope = aktuelle_objekte(request)
    obj = crud.get_einheit(db, einheit_id, sichtbare_objekte=scope)
    if not obj:
        raise HTTPException(status_code=404, detail="Einheit nicht gefunden.")
    return obj if scope is None else einheitsfelder(obj)


@router.patch("/{einheit_id}", dependencies=[nur_admin], response_model=EinheitSchema)
@router.put("/{einheit_id}", dependencies=[nur_admin], response_model=EinheitSchema)
def update(einheit_id: int, payload: EinheitUpdate, db: Session = Depends(get_db)):
    obj = crud.get_einheit(db, einheit_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Einheit nicht gefunden.")
    daten = payload.model_dump(exclude_unset=True)
    if daten.get("immobilie_id") is not None and daten["immobilie_id"] != obj.immobilie_id:
        # Ein Objektwechsel würde den Rücklagenbezug ins Leere zeigen (die Zuführung des
        # Topfs würde auf 0 sinken); daher nur ohne gebundenen Topf zulassen.
        if db.query(Ruecklage.id).filter(Ruecklage.einheit_id == einheit_id).first() is not None:
            raise HTTPException(status_code=409, detail="An diese Einheit ist eine Rücklage gebunden. Bitte zuerst die Rücklage löschen oder einer Einheit des neuen Objekts zuordnen.")
    _mea_pruefen(daten.get("mea_zaehler", obj.mea_zaehler), daten.get("mea_nenner", obj.mea_nenner))
    if "titelbild_dokument_id" in daten:
        dokumente_service.titelbild_pruefen(db, "einheit", einheit_id, daten["titelbild_dokument_id"])
    return crud.update_einheit(db, obj, payload)


def _einheit(db: Session, einheit_id: int) -> Einheit:
    obj = db.get(Einheit, einheit_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="Einheit nicht gefunden.")
    return obj


@router.get("/{einheit_id}/zaehler", dependencies=[nur_admin], response_model=EinheitZaehlerRead)
def zaehler(einheit_id: int, db: Session = Depends(get_db)):
    """Zähler der Einheit als Vorlage für Übergabeprotokolle."""
    return uebergabe.zaehler_lesen(db, _einheit(db, einheit_id))


@router.put("/{einheit_id}/zaehler", dependencies=[nur_admin], response_model=EinheitZaehlerRead)
def zaehler_setzen(einheit_id: int, payload: EinheitZaehlerIn, request: Request, db: Session = Depends(get_db)):
    """Ersetzt die Liste. Vorhandene Protokolle ändern sich nicht."""
    admin_aenderung(db, request)
    einheit = _einheit(db, einheit_id)
    db.merge(EinheitZaehler(einheit_id=einheit.id, zaehler=[z.model_dump() for z in payload.zaehler]))
    db.commit()
    return uebergabe.zaehler_lesen(db, einheit)


@router.delete("/{einheit_id}", dependencies=[nur_admin], status_code=204)
def delete(einheit_id: int, db: Session = Depends(get_db)):
    obj = crud.get_einheit(db, einheit_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Einheit nicht gefunden.")
    dokumente_service.loeschen_verhindern_wenn_dokumente(db, "einheit", einheit_id)
    # Rücklagen-Bezüge dürfen nicht verloren gehen: sonst würde die historische
    # Sichtbarkeit der Bewegungen erweitert (ursprungseinheit_id ist RESTRICT).
    if db.query(Ruecklage.id).filter(Ruecklage.einheit_id == einheit_id).first() is not None:
        raise HTTPException(status_code=409, detail="An diese Einheit ist eine Rücklage gebunden. Bitte zuerst die Rücklage löschen oder einer anderen Einheit zuordnen.")
    if db.query(RuecklageBewegung.id).filter(RuecklageBewegung.ursprungseinheit_id == einheit_id).first() is not None:
        raise HTTPException(status_code=409, detail="Es gibt Rücklagenbewegungen mit historischem Bezug zu dieser Einheit. Die Einheit kann nicht gelöscht werden.")
    from app.services import weg_abrechnung
    from app.services import wirtschaftsplan
    if weg_abrechnung.einheit_hat_abrechnungen(db, einheit_id) or wirtschaftsplan.einheit_hat_plaene(db, einheit_id):
        raise HTTPException(status_code=409, detail="Für diese Einheit sind WEG-Jahresabrechnungen oder Wirtschaftspläne erfasst. Bitte zuerst diese löschen.")
    from app.models import AnmietungEinheit
    if db.query(AnmietungEinheit.id).filter(AnmietungEinheit.einheit_id == einheit_id).first() is not None:
        raise HTTPException(status_code=409, detail="Die Einheit ist als angemietet erfasst. Bitte zuerst die Anmietung ändern oder löschen.")
    crud.remove_einheit(db, obj)
