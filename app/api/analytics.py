"""Analysen: lesende Auswertungen für Diagramme; siehe app/services/analytics.py."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.models import Einheit, Erwerb, Immobilie, Mietvertrag
from app.schemas import Cashflow, EinnahmenAusgaben, ForderungsAlter, MieteMonate, Mietentwicklung, FinanzierungsAnalyse, FinanzierungsVerlauf
from app.services import analytics, cashflow as cashflow_service, mietentwicklung as mietentwicklung_service, finanzierung_auswahl, finanzierungsanalyse
from app.services import vertragsparteien

from app.zugriff import nur_admin

router = APIRouter(prefix="/analytics", tags=["analysen"])


@router.get("/miete-monate", dependencies=[nur_admin], response_model=MieteMonate)
def miete_monate(bis: Optional[date] = Query(None, description="Letzter angezeigter Monat."), monate: int = Query(12, ge=1, le=60), immobilie_id: Optional[int] = None,
                 db: Session = Depends(get_db)):
    """Soll, Erfüllung und aktuell offene Beträge je Leistungsmonat, Zufluss je Eingangsmonat."""
    return analytics.miete_monate(db, (bis or zeitbasis.heute()).replace(day=1), monate, immobilie_id)


@router.get("/forderungen-alter", dependencies=[nur_admin], response_model=ForderungsAlter)
def forderungen_alter(stichtag: Optional[date] = None, immobilie_id: Optional[int] = None, db: Session = Depends(get_db)):
    """Offene fällige Forderungen nach Alter; dazu die Verträge mit den höchsten offenen Beträgen."""
    tag = stichtag or zeitbasis.heute()
    erg = analytics.forderungen_alter(db, tag, immobilie_id)
    for v in erg["vertraege"][:20]:
        vertrag = db.get(Mietvertrag, v["mietvertrag_id"])
        e = db.get(Einheit, vertrag.einheit_id) if vertrag else None
        v["mieter"] = vertragsparteien.namen_vertrag(vertrag, tag) if vertrag else ""  # alle Parteien am Stichtag
        v["einheit"] = (e.bezeichnung or e.typ) if e else ""
    erg["vertraege"] = erg["vertraege"][:20]
    return erg


@router.get("/einnahmen-ausgaben", dependencies=[nur_admin], response_model=EinnahmenAusgaben)
def einnahmen_ausgaben(von: date, bis: date, immobilie_id: Optional[int] = None,
                     raster: Literal["monat", "jahr"] = "monat", db: Session = Depends(get_db)):
    """Zahlungsfluss, kein steuerliches Ergebnis; von und bis sind inklusive Monate."""
    try:
        analytics.anzahl_monate(von, bis)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return analytics.einnahmen_ausgaben(db, von, bis, immobilie_id, raster)


@router.get("/cashflow", dependencies=[nur_admin], response_model=Cashflow)
def cashflow(von: date, ebene: Literal["portfolio", "objekt", "einheit"] = "portfolio",
             immobilie_id: Optional[int] = None, einheit_id: Optional[int] = None,
             prognose_jahre: int = Query(0, ge=0, le=30),
             inflation: Decimal = Query(Decimal("0"), ge=-99, le=100),
             kostensteigerung: Decimal = Query(Decimal("0"), ge=-99, le=100),
             anschlusszins: Optional[Decimal] = Query(None, ge=0, le=100), planersatz: bool = False,
             db: Session = Depends(get_db)):
    """Erfasster Cashflow und bedingte Modellprognose, keine Steuerrechnung."""
    try:
        return cashflow_service.berechnen(db, von, ebene, immobilie_id, einheit_id, prognose_jahre,
                                         inflation, kostensteigerung, anschlusszins, planersatz=planersatz)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/mietentwicklung", dependencies=[nur_admin], response_model=Mietentwicklung)
def mietentwicklung(von: date, bis: date, immobilie_id: Optional[int] = None,
                    einheit_id: Optional[int] = None, db: Session = Depends(get_db)):
    """Vertragliche Kaltmiete am Monatsende und Vergleich mit dem erfassten VPI."""
    try:
        return mietentwicklung_service.mietentwicklung(db, von, bis, immobilie_id, einheit_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/finanzierung", dependencies=[nur_admin], response_model=FinanzierungsAnalyse)
def finanzierung(immobilie_id: Optional[int] = None, db: Session = Depends(get_db)):
    """Restschuld, Zinsbindungen, LTV und vorläufige Ist-Kapitaldienstdeckung."""
    if immobilie_id is not None and db.get(Immobilie, immobilie_id) is None:
        raise HTTPException(status_code=404, detail="Objekt nicht gefunden.")
    return finanzierungsanalyse.berechnen(db, immobilie_id)


@router.get("/finanzierung-verlauf", dependencies=[nur_admin], response_model=FinanzierungsVerlauf)
def finanzierung_verlauf(immobilie_id: Optional[int] = None, einheit_id: Optional[int] = None, erwerb_id: Optional[int] = None,
                         db: Session = Depends(get_db)):
    """Restschuld, Zinsbindungen und Kapitaldienstdeckung für genau ein Objekt, eine Einheit oder einen Erwerb."""
    if sum(x is not None for x in (immobilie_id, einheit_id, erwerb_id)) != 1:
        raise HTTPException(status_code=422, detail="Bitte genau ein Objekt, eine Einheit oder einen Erwerb angeben.")
    if immobilie_id is not None:
        if (immobilie := db.get(Immobilie, immobilie_id)) is None:
            raise HTTPException(status_code=404, detail="Objekt nicht gefunden.")
        return finanzierung_auswahl.je_objekt(db, immobilie)
    if einheit_id is not None:
        if (einheit := db.get(Einheit, einheit_id)) is None:
            raise HTTPException(status_code=404, detail="Einheit nicht gefunden.")
        return finanzierung_auswahl.je_auswahl(db, [einheit])
    if (erwerb := db.get(Erwerb, erwerb_id)) is None:
        raise HTTPException(status_code=404, detail="Erwerb nicht gefunden.")
    return finanzierung_auswahl.je_auswahl(db, list(erwerb.einheiten), erwerb)
