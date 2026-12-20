"""Wiederkehrende Kosten und Maßnahmen."""
from datetime import date
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.api.ausgaben import _positionen
from app.api.grundsteuer import router as grundsteuer_router
from app.db import get_db, sqlite_schreibsperre
from app.geld import auf_cent
from app.models import Ausgabe, AusgabeGruppe, Einheit, Immobilie, KostenVorlage, KostenVorlagePosition, Massnahme, MassnahmeAngebot
from app.schemas import AngebotIn, AngebotRead, MassnahmeIn, MassnahmeRead, MassnahmeUpdate, VorlageIn, VorlageRead, VorlageTermin, SerienErfassenIn, SerienPlan
from app.schemas_grundriss import MassnahmeRaeumeSetzen
from app.services import dokumente as dokumente_service, kostenserien, massnahme_raeume
from app.services.mietkonto import fmt_euro

from app.zugriff import nur_admin

router = APIRouter(tags=["bewirtschaftung"])
router.include_router(grundsteuer_router)


def _objekt_einheit_pruefen(db: Session, immobilie_id: int, einheit_id: Optional[int]) -> None:
    if db.get(Immobilie, immobilie_id) is None:
        raise HTTPException(status_code=422, detail="Objekt nicht gefunden.")
    if einheit_id is not None:
        e = db.get(Einheit, einheit_id)
        if e is None or e.immobilie_id != immobilie_id:
            raise HTTPException(status_code=422, detail="Die Einheit gehört nicht zu diesem Objekt.")


def _vorlage_lesen(v: KostenVorlage) -> dict:
    return {**{k: getattr(v, k) for k in ("id", "bezeichnung", "immobilie_id", "einheit_id", "bankkonto_id", "lieferant", "turnus", "erster_termin", "letzter_termin")},
            "summe": float(sum((auf_cent(p.betrag) for p in v.positionen), auf_cent(0))), "positionen": v.positionen}


# --- Wiederkehrende Kosten ---
@router.get("/vorlagen", dependencies=[nur_admin], response_model=List[VorlageRead])
def vorlagen(immobilie_id: Optional[int] = None, db: Session = Depends(get_db)):
    q = db.query(KostenVorlage).options(selectinload(KostenVorlage.positionen)).filter(
        KostenVorlage.gruppe_id.is_(None), KostenVorlage.turnus != "individuell",
    )
    if immobilie_id is not None:
        q = q.filter(KostenVorlage.immobilie_id == immobilie_id)
    return [_vorlage_lesen(v) for v in q.order_by(KostenVorlage.bezeichnung).all()]


def _vorlage_setzen(db: Session, v: KostenVorlage, payload: VorlageIn) -> None:
    _objekt_einheit_pruefen(db, payload.immobilie_id, payload.einheit_id)
    daten = payload.model_dump(exclude={"positionen"})
    if "bankkonto_id" not in payload.model_fields_set:
        daten.pop("bankkonto_id")
    konto_id = daten.get("bankkonto_id", v.bankkonto_id)
    if konto_id is not None:
        kostenserien.konto_pruefen(db, konto_id, {payload.einheit_id} if payload.einheit_id else set(),
                                  payload.immobilie_id)
    if payload.letzter_termin and payload.letzter_termin < payload.erster_termin:
        raise HTTPException(status_code=422, detail="Der letzte Termin liegt vor dem ersten.")
    for k, w in daten.items():
        setattr(v, k, w)
    v.positionen = [KostenVorlagePosition(kategorie=p.kategorie, eigene_kategorie_id=p.eigene_kategorie_id, betrag=p.betrag, umlagefaehig=p.umlagefaehig, text=p.text)
                    for p in _positionen(db, payload.positionen)]


@router.post("/vorlagen", dependencies=[nur_admin], response_model=VorlageRead, status_code=201)
def vorlage_anlegen(payload: VorlageIn, anlage_id: UUID | None = None, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    if anlage_id:
        bestand = db.query(KostenVorlage).filter_by(anlage_id=str(anlage_id)).one_or_none()
        if bestand is not None:
            if bestand.turnus == "individuell":
                raise HTTPException(409, "Diese Anlage-ID gehört zu einem Grundsteuerbescheid.")
            daten = _vorlage_lesen(bestand)
            db.commit()
            return daten
    v = KostenVorlage(anlage_id=str(anlage_id) if anlage_id else None)
    _vorlage_setzen(db, v, payload)
    db.add(v)
    db.commit()
    db.refresh(v)
    return _vorlage_lesen(v)


@router.put("/vorlagen/{vorlage_id}", dependencies=[nur_admin], response_model=VorlageRead)
def vorlage_aendern(vorlage_id: int, payload: VorlageIn, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    v = db.get(KostenVorlage, vorlage_id, with_for_update=True)
    if v is None:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")
    if v.turnus == "individuell":
        raise HTTPException(422, "Diese Vorlage gehört zu einem Grundsteuerbescheid.")
    if v.gruppe_id is not None:
        raise HTTPException(422, "Bitte die Vorlagengruppe gemeinsam bearbeiten.")
    _vorlage_setzen(db, v, payload)
    db.commit()
    db.refresh(v)
    return _vorlage_lesen(v)


@router.delete("/vorlagen/{vorlage_id}", dependencies=[nur_admin], status_code=204)
def vorlage_loeschen(vorlage_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    v = db.get(KostenVorlage, vorlage_id, with_for_update=True)
    if v is None:
        raise HTTPException(status_code=404, detail="Vorlage nicht gefunden")
    if v.turnus == "individuell":
        raise HTTPException(422, "Diese Vorlage gehört zu einem Grundsteuerbescheid.")
    if v.gruppe_id is not None:
        raise HTTPException(422, "Bitte die Vorlagengruppe gemeinsam bearbeiten.")
    for a in db.query(Ausgabe).filter(Ausgabe.vorlage_id == vorlage_id).all():
        a.vorlage_id = None  # erfasste Ausgaben bleiben, nur die Verknüpfung entfällt
    db.delete(v)
    db.commit()


@router.get("/vorlagen/termine", dependencies=[nur_admin], response_model=List[VorlageTermin])
def vorlagen_termine(bis: Optional[date] = None, von: Optional[date] = None, immobilie_id: Optional[int] = None, db: Session = Depends(get_db)):
    """Erwartete Termine bis zum Stichtag, ohne explizites Ende auch der nächste Termin."""
    mit_naechstem = bis is None
    bis = bis or zeitbasis.heute()
    q = db.query(KostenVorlage).options(selectinload(KostenVorlage.positionen)).filter(KostenVorlage.gruppe_id.is_(None))
    if immobilie_id is not None:
        q = q.filter(KostenVorlage.immobilie_id == immobilie_id)
    ergebnis = []
    for v in q.all():
        ergebnis.extend(kostenserien.plan(db, v, None, bis, von=von, mit_naechstem=mit_naechstem))
    gruppen = db.query(AusgabeGruppe).filter(AusgabeGruppe.ist_vorlage.is_(True)).options(selectinload(AusgabeGruppe.vorlagen))
    for g in gruppen:
        if immobilie_id is not None and all(v.immobilie_id != immobilie_id for v in g.vorlagen):
            continue
        ergebnis.extend(kostenserien.plan(db, g.vorlagen[0], g, bis, von=von, mit_naechstem=mit_naechstem))
    return sorted(ergebnis, key=lambda x: (x["termin"], x["vorlage_id"]))


@router.get("/kostenserien/{art}/{serie_id}", dependencies=[nur_admin], response_model=SerienPlan)
def serienplan(art: kostenserien.SerienArt, serie_id: int, db: Session = Depends(get_db)):
    v, g = kostenserien.laden(db, art, serie_id)
    return kostenserien.vorschau(db, v, g, zeitbasis.heute())


@router.post("/kostenserien/{art}/{serie_id}", dependencies=[nur_admin], response_model=SerienPlan)
def serie_erfassen(art: kostenserien.SerienArt, serie_id: int, payload: SerienErfassenIn, db: Session = Depends(get_db)):
    v, g = kostenserien.laden(db, art, serie_id, sperren=True)
    heute = zeitbasis.heute()
    kostenserien.bankstand_sperren(db, v, g, payload.zahlungen)
    vorschau = kostenserien.vorschau(db, v, g, heute, alle_termine=v.turnus == "individuell")
    daten = {e["termin"]: e for e in vorschau["termine"]}
    zahlungen = kostenserien.zahlungen_pruefen(daten, payload.zahlungen)
    if v.turnus == "individuell":
        if payload.termine or payload.bestand or payload.trotz_altbestand:
            raise HTTPException(422, "Die Raten sind bereits im Grundsteuerbescheid erfasst.")
    else:
        kostenserien.erfassen(db, v, g, daten, payload.termine + list(zahlungen), payload.bestand, payload.trotz_altbestand)
    kostenserien.zahlungen_buchen(db, v, g, zahlungen)
    db.commit()
    return kostenserien.vorschau(db, v, g, heute)


# --- Maßnahmen ---
def _massnahme_lesen(db: Session, m: Massnahme, raeume: dict[int, list[dict]] | None = None) -> dict:
    rechnungen = db.query(Ausgabe).options(selectinload(Ausgabe.positionen)).filter(Ausgabe.massnahme_id == m.id).all()
    summe = sum((auf_cent(p.betrag) for a in rechnungen for p in a.positionen), auf_cent(0))
    angenommen = sum((auf_cent(a.betrag) for a in m.angebote if a.angenommen), auf_cent(0))
    hinweise = []
    if m.budget is not None and summe > m.budget:
        hinweise.append(f"Die Rechnungen ({fmt_euro(summe)}) übersteigen das Budget ({fmt_euro(auf_cent(m.budget))}).")
    if m.budget is not None and angenommen > m.budget:
        hinweise.append(f"Angenommene Angebote ({fmt_euro(angenommen)}) liegen über dem Budget.")
    daten = {k: getattr(m, k) for k in ("id", "titel", "immobilie_id", "einheit_id", "status", "gemeldet_am", "beauftragt_am", "erledigt_am", "dienstleister", "beschreibung", "budget")}
    return {**daten, "angebote": m.angebote, "rechnungen_summe": float(summe), "rechnungen_anzahl": len(rechnungen), "angenommen_summe": float(angenommen), "hinweise": hinweise,
            "raeume": (raeume if raeume is not None else massnahme_raeume.raeume_lesen(db, [m.id])).get(m.id, [])}


def _massnahme_oder_404(db: Session, massnahme_id: int) -> Massnahme:
    m = db.get(Massnahme, massnahme_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Maßnahme nicht gefunden")
    return m


@router.get("/massnahmen", dependencies=[nur_admin], response_model=List[MassnahmeRead])
def massnahmen(immobilie_id: Optional[int] = None, offen: Optional[bool] = None, db: Session = Depends(get_db)):
    q = db.query(Massnahme).options(selectinload(Massnahme.angebote))
    if immobilie_id is not None:
        q = q.filter(Massnahme.immobilie_id == immobilie_id)
    if offen is not None:
        fertig = Massnahme.status.in_(["erledigt", "verworfen"])
        q = q.filter(~fertig if offen else fertig)
    liste = q.order_by(Massnahme.gemeldet_am.desc(), Massnahme.id.desc()).all()
    raeume = massnahme_raeume.raeume_lesen(db, [m.id for m in liste])
    return [_massnahme_lesen(db, m, raeume) for m in liste]


@router.post("/massnahmen", dependencies=[nur_admin], response_model=MassnahmeRead, status_code=201)
def massnahme_anlegen(payload: MassnahmeIn, db: Session = Depends(get_db)):
    _objekt_einheit_pruefen(db, payload.immobilie_id, payload.einheit_id)
    m = Massnahme(**payload.model_dump())
    db.add(m)
    db.commit()
    db.refresh(m)
    return _massnahme_lesen(db, m)


@router.patch("/massnahmen/{massnahme_id}", dependencies=[nur_admin], response_model=MassnahmeRead)
def massnahme_aendern(massnahme_id: int, payload: MassnahmeUpdate, db: Session = Depends(get_db)):
    m = _massnahme_oder_404(db, massnahme_id)
    daten = payload.model_dump(exclude_unset=True)
    if "einheit_id" in daten and daten["einheit_id"] != m.einheit_id and massnahme_raeume.hat_zuordnungen(db, massnahme_id=m.id):
        raise HTTPException(status_code=409, detail="Die Maßnahme ist Räumen der Einheit zugeordnet. Bitte zuerst die Räume entfernen.")
    for k, w in daten.items():
        setattr(m, k, w)
    _objekt_einheit_pruefen(db, m.immobilie_id, m.einheit_id)
    if daten.get("status") == "erledigt" and m.erledigt_am is None:
        m.erledigt_am = zeitbasis.heute()
    if daten.get("status") == "beauftragt" and m.beauftragt_am is None:
        m.beauftragt_am = zeitbasis.heute()
    db.commit()
    db.refresh(m)
    return _massnahme_lesen(db, m)


@router.delete("/massnahmen/{massnahme_id}", dependencies=[nur_admin], status_code=204)
def massnahme_loeschen(massnahme_id: int, db: Session = Depends(get_db)):
    m = _massnahme_oder_404(db, massnahme_id)
    if db.query(Ausgabe).filter(Ausgabe.massnahme_id == m.id).count():
        raise HTTPException(status_code=409, detail="Löschen nicht möglich: Der Maßnahme sind Rechnungen zugeordnet.")
    dokumente_service.loeschen_verhindern_wenn_dokumente(db, "massnahme", m.id)
    db.delete(m)
    db.commit()


@router.put("/massnahmen/{massnahme_id}/raeume", dependencies=[nur_admin], response_model=MassnahmeRead)
def massnahme_raeume_setzen(massnahme_id: int, payload: MassnahmeRaeumeSetzen, db: Session = Depends(get_db)):
    """Räume aus dem Grundriss der Einheit zuordnen; ersetzt die bisherige Zuordnung."""
    m = _massnahme_oder_404(db, massnahme_id)
    massnahme_raeume.setzen(db, m, payload.grundriss_id, payload.raum_ids)
    db.commit()
    db.refresh(m)
    return _massnahme_lesen(db, m)


@router.post("/massnahmen/{massnahme_id}/angebote", dependencies=[nur_admin], response_model=AngebotRead, status_code=201)
def angebot_anlegen(massnahme_id: int, payload: AngebotIn, db: Session = Depends(get_db)):
    m = _massnahme_oder_404(db, massnahme_id)
    a = MassnahmeAngebot(massnahme_id=m.id, **payload.model_dump())
    db.add(a)
    db.commit()
    db.refresh(a)
    return a


@router.put("/massnahmen/angebote/{angebot_id}", dependencies=[nur_admin], response_model=AngebotRead)
def angebot_aendern(angebot_id: int, payload: AngebotIn, db: Session = Depends(get_db)):
    a = db.get(MassnahmeAngebot, angebot_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Angebot nicht gefunden")
    for k, w in payload.model_dump().items():
        setattr(a, k, w)
    db.commit()
    db.refresh(a)
    return a


@router.delete("/massnahmen/angebote/{angebot_id}", dependencies=[nur_admin], status_code=204)
def angebot_loeschen(angebot_id: int, db: Session = Depends(get_db)):
    a = db.get(MassnahmeAngebot, angebot_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Angebot nicht gefunden")
    db.delete(a)
    db.commit()
