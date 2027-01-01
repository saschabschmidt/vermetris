from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session
from decimal import Decimal
from typing import List

from app import zeitbasis
from app.schemas import (
    Mieter as MieterSchema, MieterCreate, MieterUpdate,
    Mietvertrag as MietvertragSchema, MietvertragCreate, MietvertragUpdate, Vertragsueberschneidung,
    ParteiEintrittIn, ParteiAustrittIn, ParteiKorrekturIn,
    Zahlung as ZahlungSchema, ZahlungCreate, ZahlungUpdate, MietrueckzahlungIn, MietrueckzahlungRead,
)
from app.crud import mieter as crud_mieter
from app.crud import mietvertrag as crud_mietvertrag
from app.models import Einheit as EinheitModel, Kautionsanteil as KautionsanteilModel, Mieter as MieterModel, Mietvertrag as MietvertragModel, MietvertragPartei as MietvertragParteiModel, Zahlung as ZahlungModel, ZahlungZuordnung as ZuordnungModel


from datetime import date
from app.db import get_db, sqlite_schreibsperre
from app.crud import zahlung as crud_zahlung
from app.services.audit import protokollieren, sicherheit_protokollieren, akteur_benutzer_id

from app.models import Mietrueckzahlung
from app.services import betriebskosten, mietrueckzahlungen
from app.models_betriebskosten import BetriebskostenAbrechnung
from app.models_mahnwesen import Mahnvorgang
from app.services import mietuebersicht as uebersicht_service
from app.services import indexmiete, mahnakte, mietkonto, vertraege_pruefung, vertragsparteien
from app.geld import auf_cent

from app.schemas import BeendeterSaldo, ForderungserlassIn, ForderungserlassRead, MietkonditionCreate, MietkonditionRead, MietkonditionUpdate, Mietuebersicht, Mietkonto, Kontoauszug, ZuordnungIn, ZuordnungVorschlag, Kautionskonto, KautionsbewegungIn, KautionsbewegungRead, KautionsanteilIn, KautionsanteilUpdate, KautionsanteilRead, KautionsanteileRead, VerrechnungsVorschlag
from app.services import kaution as kaution_service
from app.models import Kautionsbewegung as KautionsbewegungModel
from app.services import konditionen as konditionen_service
from app.services import dokumente as dokumente_service
from app.models_uebergabe import Uebergabe
from app.services import wohnungsgeber
from app.schemas_wohnungsgeber import WohnungsgeberEingabe, WohnungsgeberEntwurf

from app.zugriff import nur_admin

router = APIRouter(prefix="/miete", tags=["miete"])


# --- Mieter ---
@router.get("/mieter", dependencies=[nur_admin], response_model=List[MieterSchema])
def list_mieter(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return crud_mieter.list_mieter(db, skip=skip, limit=limit)

@router.post("/mieter", dependencies=[nur_admin], response_model=MieterSchema, status_code=201)
def create_mieter(payload: MieterCreate, db: Session = Depends(get_db)):
    return crud_mieter.create_mieter(db, payload)

@router.patch("/mieter/{mieter_id}", dependencies=[nur_admin], response_model=MieterSchema)
@router.put("/mieter/{mieter_id}", dependencies=[nur_admin], response_model=MieterSchema)
def update_mieter(mieter_id: int, payload: MieterUpdate, db: Session = Depends(get_db)):
    obj = crud_mieter.get_mieter(db, mieter_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden.")
    alter_name = f"{obj.vorname} {obj.nachname}".strip()
    # Felder setzen ohne Commit; Namensänderung und Audit-Eintrag in einem einzigen Commit
    obj = crud_mieter.update_mieter(db, obj, payload, commit=False)
    neuer_name = f"{obj.vorname} {obj.nachname}".strip()
    if neuer_name != alter_name:
        # Sicherheitsereignis: Namensänderung nachvollziehbar protokollieren
        sicherheit_protokollieren(
            db, "mieter_name_geaendert", quelle="mieter", ziel=obj.id, akteur=akteur_benutzer_id.get(),
            details=f"{alter_name} -> {neuer_name}",
        )
    db.commit()
    db.refresh(obj)
    return obj

@router.delete("/mieter/{mieter_id}", dependencies=[nur_admin], status_code=204)
def delete_mieter(mieter_id: int, db: Session = Depends(get_db)):
    obj = crud_mieter.get_mieter(db, mieter_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Mieter nicht gefunden.")
    crud_mieter.remove_mieter(db, obj)

# --- Mietverträge ---
@router.get("/vertraege", dependencies=[nur_admin], response_model=List[MietvertragSchema])
def list_mietvertraege(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return crud_mietvertrag.list_mietvertraege(db, skip=skip, limit=limit)


@router.get("/vertraege/ueberschneidungen", dependencies=[nur_admin], response_model=list[Vertragsueberschneidung])
def vertragsueberschneidungen(db: Session = Depends(get_db)):
    return vertraege_pruefung.bestandskonflikte(db)


def _ueberschneidungen_abweisen(
    db: Session, einheit_ids: set[int], startdatum: date, enddatum: date | None, *, vertrag_id: int | None = None,
) -> None:
    vertraege_pruefung.belegung_sperren(db, einheit_ids)
    konflikte = vertraege_pruefung.konflikte_finden(db, einheit_ids, startdatum, enddatum, vertrag_id=vertrag_id)
    if konflikte:
        meldungen = []
        for konflikt in konflikte:
            if konflikt.bis is None:
                zeitraum = f"ab {konflikt.von:%d.%m.%Y} (unbefristet)"
            elif konflikt.bis == konflikt.von:
                zeitraum = f"am {konflikt.von:%d.%m.%Y}"
            else:
                zeitraum = f"vom {konflikt.von:%d.%m.%Y} bis {konflikt.bis:%d.%m.%Y}"
            meldungen.append(
                f"Die Einheit „{konflikt.einheit_bezeichnung}“ ist {zeitraum} bereits durch "
                f"Mietvertrag #{konflikt.vertrag_ids[0]} belegt."
            )
        raise HTTPException(status_code=422, detail=" ".join(meldungen))


def _parteien_aus_payload(db: Session, vertrag: MietvertragModel, parteien) -> None:
    """Hängt die Parteien aus dem POST-Payload an (Reihenfolge = Listenreihenfolge) und prüft die Regeln a–c."""
    for i, p in enumerate(parteien, start=1):
        if db.get(MieterModel, p.mieter_id) is None:
            raise HTTPException(status_code=422, detail=f"Unbekannter Mieter: #{p.mieter_id}")
        vertrag.parteien.append(MietvertragParteiModel(
            mietvertrag_id=vertrag.id, mieter_id=p.mieter_id, reihenfolge=i, eintritt=p.eintritt, austritt=p.austritt,
        ))
    db.flush()
    _parteien_regeln_abweisen(vertrag)


def _parteien_regeln_abweisen(vertrag: MietvertragModel, *, beginn=vertragsparteien.UNSET, ende=vertragsparteien.UNSET) -> None:
    """Regeln a–c: mindestens eine Partei je Tag, Ein-/Austritt in der Laufzeit, kein Doppelter mit Überlappung.

    beginn/ende: UNSET = Werte des Vertrags; explizites None = unbefristet.
    """
    fehler = vertragsparteien.regel_verletzungen(vertrag, beginn=beginn, ende=ende)
    if fehler:
        raise HTTPException(status_code=422, detail=" ".join(fehler))


@router.post("/vertraege", dependencies=[nur_admin], response_model=MietvertragSchema, status_code=201)
def create_mietvertrag(payload: MietvertragCreate, db: Session = Depends(get_db)):
    """Legt einen Mietvertrag an, optional zusammen mit der ersten Kondition.

    Mit `erste_kondition` gilt sie ab Vertragsbeginn bis Vertragsende. Schlägt
    deren Prüfung fehl (HTTP 422), wird auch der Vertrag nicht gespeichert.
    """
    if payload.enddatum is not None and payload.enddatum < payload.startdatum:
        raise HTTPException(status_code=422, detail="Das Vertragsende liegt vor dem Vertragsbeginn.")
    if payload.kuendigung_zum is not None and payload.kuendigung_zum < payload.startdatum:
        raise HTTPException(status_code=422, detail="Der Kündigungstermin liegt vor dem Vertragsbeginn.")
    # Stichtag und Anfangssaldo vorab prüfen, damit kein halber Vertrag entsteht
    mietkonto.kontostart_pruefen(payload.startdatum, payload.enddatum, payload.konto_ab, payload.anfangssaldo)
    daten = payload.model_dump(exclude={"erste_kondition", "weitere_einheit_ids", "konto_ab", "anfangssaldo", "anfangssaldo_kommentar", "parteien"})
    if payload.parteien is not None:
        daten.pop("mieter_id", None)  # Parteien kommen aus der Liste
    for feld in ("mietart", "nebenkosten_art"):
        if daten.get(feld) is None:
            daten.pop(feld, None)  # Standard aus dem Modell
    for feld in ("kaution", "kaution_raten", "kaution_anlage"):
        if daten.get(feld) is None:
            daten.pop(feld, None)  # leer = kein Kautionsanteil anlegen
    if daten.get("index_basis_monat") is not None:
        daten["index_basis_monat"] = daten["index_basis_monat"].replace(day=1)
    vertrag = MietvertragModel(**daten)
    try:
        sqlite_schreibsperre(db)
        vertrag.weitere_einheiten = _weitere_einheiten(db, payload.einheit_id, payload.weitere_einheit_ids)
        _ueberschneidungen_abweisen(db, {payload.einheit_id, *vertrag.weitere_einheit_ids}, payload.startdatum, payload.enddatum)
        db.add(vertrag)
        db.flush()
        if payload.parteien is not None:
            _parteien_aus_payload(db, vertrag, payload.parteien)
        if payload.erste_kondition is not None:
            werte = payload.erste_kondition.model_dump()
            werte.update(mietvertrag_id=vertrag.id, gueltig_ab=payload.startdatum, gueltig_bis=payload.enddatum)
            konditionen_service.anlegen(db, werte)  # prüft und speichert beides
        else:
            db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(vertrag)
    if payload.konto_ab is not None:
        mietkonto.kontostart_setzen(db, vertrag, payload.konto_ab, payload.anfangssaldo, payload.anfangssaldo_kommentar)
    # Die initiale Sollstellung gehört zum POST, nicht zu einem späteren GET.
    mietkonto.sollstellung(db, vertrag, mietkonto.monatserster(zeitbasis.heute()))
    db.commit()
    return vertrag


@router.get("/vertraege/{vertrag_id}", dependencies=[nur_admin], response_model=MietvertragSchema)
def get_mietvertrag(vertrag_id: int, db: Session = Depends(get_db)):
    return konditionen_service.vertrag_oder_404(db, vertrag_id)

@router.patch("/vertraege/{vertrag_id}", dependencies=[nur_admin], response_model=MietvertragSchema)
@router.put("/vertraege/{vertrag_id}", dependencies=[nur_admin], response_model=MietvertragSchema)
def update_mietvertrag(vertrag_id: int, payload: MietvertragUpdate, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    obj = db.get(MietvertragModel, vertrag_id, with_for_update=True)
    if not obj:
        raise HTTPException(status_code=404, detail="Mietvertrag nicht gefunden.")
    daten = payload.model_dump(exclude_unset=True)
    for feld in ("mietart", "nebenkosten_art"):
        if feld in daten and daten[feld] is None:
            daten.pop(feld)
    if daten.get("index_basis_monat") is not None:
        daten["index_basis_monat"] = daten["index_basis_monat"].replace(day=1)
    weitere = daten.pop("weitere_einheit_ids", None)
    konto = {k: daten.pop(k) for k in ("konto_ab", "anfangssaldo", "anfangssaldo_kommentar") if k in daten}
    haupt_id = daten.get("einheit_id", obj.einheit_id)
    beginn = daten.get("startdatum", obj.startdatum)
    ende = daten.get("enddatum", obj.enddatum)
    kuendigung = daten.get("kuendigung_zum", obj.kuendigung_zum)
    if beginn is None:
        raise HTTPException(status_code=422, detail="Der Vertragsbeginn ist erforderlich.")
    if ende is not None and ende < beginn:
        raise HTTPException(status_code=422, detail="Das Vertragsende liegt vor dem Vertragsbeginn.")
    if kuendigung is not None and kuendigung < beginn:
        raise HTTPException(status_code=422, detail="Der Kündigungstermin liegt vor dem Vertragsbeginn.")
    if haupt_id is None:
        raise HTTPException(status_code=422, detail="Die Haupteinheit ist erforderlich.")
    try:
        laufzeit_geaendert = (beginn, ende) != (obj.startdatum, obj.enddatum)
        haupt_geaendert = haupt_id != obj.einheit_id
        if laufzeit_geaendert:
            # Regel d: Laufzeitänderung, die gegen a) oder b) verstößt
            _parteien_regeln_abweisen(obj, beginn=beginn, ende=ende)
        if laufzeit_geaendert or haupt_geaendert or weitere is not None:
            alte_weitere = set(obj.weitere_einheit_ids)
            neue_weitere = (set(weitere) if weitere is not None else alte_weitere) - {haupt_id}
            einheiten_geaendert = haupt_geaendert or neue_weitere != alte_weitere - {obj.einheit_id}
            if laufzeit_geaendert or einheiten_geaendert:
                weitere_einheiten = _weitere_einheiten(db, haupt_id, sorted(neue_weitere)) if einheiten_geaendert else None
                _ueberschneidungen_abweisen(db, {haupt_id, *neue_weitere}, beginn, ende, vertrag_id=obj.id)
                if weitere_einheiten is not None:
                    obj.weitere_einheiten = weitere_einheiten
        if len(obj.kautionsanteile) > 1 and any(f in daten for f in ("kaution", "kaution_raten", "kaution_anlage")):
            raise HTTPException(
                status_code=422,
                detail="Bei mehreren Kautionsanteilen bitte die Anteile einzeln ändern (PATCH /miete/kautionsanteile/{anteil_id}).",
            )
        for feld, wert in daten.items():
            setattr(obj, feld, wert)
        # Stichtag/Saldo neu abgleichen, wenn sie oder die Vertragsdaten sich ändern.
        if konto or (obj.konto_ab is not None and {"startdatum", "enddatum", "einheit_id"} & daten.keys()):
            mietkonto.kontostart_setzen(
                db, obj,
                konto.get("konto_ab", obj.konto_ab),
                konto.get("anfangssaldo", obj.anfangssaldo),
                konto.get("anfangssaldo_kommentar", obj.anfangssaldo_kommentar),
            )
        mietkonto.sollstellung(db, obj, mietkonto.monatserster(zeitbasis.heute()))
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(obj)
    return obj


def _weitere_einheiten(db: Session, haupt_id: int, ids: list[int]) -> list[EinheitModel]:
    """Weitere Einheiten eines Vertrags; die Haupteinheit zählt nicht doppelt."""
    ids = [i for i in dict.fromkeys(ids) if i != haupt_id]
    if not ids:
        return []
    einheiten = db.query(EinheitModel).filter(EinheitModel.id.in_(ids)).all()
    fehlend = set(ids) - {e.id for e in einheiten}
    if fehlend:
        raise HTTPException(status_code=422, detail=f"Unbekannte Einheit(en): {', '.join(map(str, sorted(fehlend)))}")
    return sorted(einheiten, key=lambda e: e.id)

@router.delete("/vertraege/{vertrag_id}", dependencies=[nur_admin], status_code=204)
def delete_mietvertrag(vertrag_id: int, db: Session = Depends(get_db)):
    obj = crud_mietvertrag.get_mietvertrag(db, vertrag_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Mietvertrag nicht gefunden.")
    dokumente_service.loeschen_verhindern_wenn_dokumente(db, "mietvertrag", vertrag_id)
    if db.query(BetriebskostenAbrechnung.id).filter_by(mietvertrag_id=vertrag_id).first() is not None:
        raise HTTPException(409, "Zu diesem Vertrag sind Betriebskostenabrechnungen erfasst. Bitte beende den Vertrag über das Vertragsende.")
    if db.query(Mahnvorgang.id).filter_by(mietvertrag_id=vertrag_id).first() is not None:
        raise HTTPException(409, "Zu diesem Vertrag sind Mahnvorgänge erfasst. Bitte beende den Vertrag über das Vertragsende.")
    if db.query(Uebergabe.id).filter_by(mietvertrag_id=vertrag_id).first() is not None:
        raise HTTPException(409, "Zu diesem Vertrag sind Übergabeprotokolle erfasst. Lösche sie zuerst oder beende den Vertrag über das Vertragsende.")
    if obj.rueckzahlungen:
        raise HTTPException(409, "Zu diesem Vertrag sind Mietrückzahlungen erfasst. Bitte beende den Vertrag über das Vertragsende.")
    if any(f.erlasse for f in obj.forderungen):
        raise HTTPException(status_code=409, detail="Zu diesem Vertrag sind Forderungserlasse erfasst. Bitte beende den Vertrag über das Vertragsende.")
    crud_mietvertrag.remove_mietvertrag(db, obj)

# --- Vertragsparteien ---
def _partei_oder_404(db: Session, vertrag_id: int, partei_id: int) -> MietvertragParteiModel:
    partei = db.get(MietvertragParteiModel, partei_id)
    if partei is None or partei.mietvertrag_id != vertrag_id:
        raise HTTPException(status_code=404, detail="Partei nicht gefunden")
    return partei


def _ereignis_beleg_oder_notiz(
    dokument_id: int | None, notiz: str | None, partei: MietvertragParteiModel, ereignis: str,
) -> None:
    """Vorläufige Regel, je Ereignis getrennt:
    Ein-/Austritt ohne Beleg nur mit Begründung (Notiz ≥ 5 Zeichen). Gilt nicht für Parteien
    ab Vertragsbeginn ohne eigenen Eintritt (Bestand und POST ohne Ereignisfelder)."""
    bestehend_dok = getattr(partei, f"{ereignis}_dokument_id")
    bestehend_notiz = getattr(partei, f"{ereignis}_notiz")
    if dokument_id is None and bestehend_dok is None:
        n = notiz if notiz is not None else bestehend_notiz
        if n is None or len(n.strip()) < 5:
            raise HTTPException(
                status_code=422,
                detail=f"Ohne Beleg ({ereignis}_dokument_id) ist eine {ereignis}_notiz mit mindestens 5 Zeichen erforderlich.",
            )


@router.post("/vertraege/{vertrag_id}/parteien", dependencies=[nur_admin], response_model=MietvertragSchema, status_code=201)
def partei_eintreten(vertrag_id: int, payload: ParteiEintrittIn, db: Session = Depends(get_db)):
    """Partei tritt in den laufenden Vertrag ein; eintritt ist Pflicht, Reihenfolge = nächste freie.

    Setzt die Eintrittsfelder (eintritt, eintritt_dokument_id, eintritt_notiz). Genau eine Angabe:
    mieter_id (bestehender Mieter) oder neuer_mieter – ein neuer Mieter wird in derselben
    Transaktion angelegt; wird der Eintritt abgewiesen, entsteht auch kein Mieter."""
    sqlite_schreibsperre(db)
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    if payload.neuer_mieter is None and db.get(MieterModel, payload.mieter_id) is None:
        raise HTTPException(status_code=422, detail=f"Unbekannter Mieter: #{payload.mieter_id}")
    reihenfolge = max((p.reihenfolge for p in vertrag.parteien), default=0) + 1
    try:
        if payload.neuer_mieter is not None:
            mieter = MieterModel(
                vorname=payload.neuer_mieter.vorname,
                nachname=payload.neuer_mieter.nachname,
                kontakt_daten=payload.neuer_mieter.kontakt_daten,
            )
            db.add(mieter)
            db.flush()
            mieter_id = mieter.id
        else:
            mieter_id = payload.mieter_id
        partei = MietvertragParteiModel(
            mietvertrag_id=vertrag.id, mieter_id=mieter_id, reihenfolge=reihenfolge,
            eintritt=payload.eintritt, austritt=payload.austritt,
            eintritt_dokument_id=payload.eintritt_dokument_id, eintritt_notiz=payload.eintritt_notiz,
        )
        _ereignis_beleg_oder_notiz(payload.eintritt_dokument_id, payload.eintritt_notiz, partei, "eintritt")
        vertrag.parteien.append(partei)
        db.flush()
        _parteien_regeln_abweisen(vertrag)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(vertrag)
    return vertrag


@router.post("/vertraege/{vertrag_id}/parteien/{partei_id}/austritt", dependencies=[nur_admin], response_model=MietvertragSchema)
def partei_austritt_setzen(vertrag_id: int, partei_id: int, payload: ParteiAustrittIn, db: Session = Depends(get_db)):
    """Austritt einer Partei setzen; austritt ist Pflicht. Setzt die Austrittsfelder."""
    sqlite_schreibsperre(db)
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    partei = _partei_oder_404(db, vertrag_id, partei_id)
    _ereignis_beleg_oder_notiz(payload.austritt_dokument_id, payload.austritt_notiz, partei, "austritt")
    partei.austritt = payload.austritt
    if payload.austritt_dokument_id is not None:
        partei.austritt_dokument_id = payload.austritt_dokument_id
    if payload.austritt_notiz is not None:
        partei.austritt_notiz = payload.austritt_notiz
    try:
        db.flush()
        _parteien_regeln_abweisen(vertrag)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(vertrag)
    return vertrag


@router.patch("/vertraege/{vertrag_id}/parteien/{partei_id}", dependencies=[nur_admin], response_model=MietvertragSchema)
def partei_korrigieren(vertrag_id: int, partei_id: int, payload: ParteiKorrekturIn, db: Session = Depends(get_db)):
    """Partei korrigieren: Mieter, eintritt/austritt, Reihenfolge sowie beide Beleg/Notiz-Paare."""
    sqlite_schreibsperre(db)
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    partei = _partei_oder_404(db, vertrag_id, partei_id)
    daten = payload.model_dump(exclude_unset=True)
    # Beleg/Notiz je Ereignis getrennt: eintritt geändert → eintritts-Paar, austritt geändert → austritts-Paar
    if "eintritt" in daten:
        _ereignis_beleg_oder_notiz(daten.get("eintritt_dokument_id"), daten.get("eintritt_notiz"), partei, "eintritt")
    if "austritt" in daten:
        _ereignis_beleg_oder_notiz(daten.get("austritt_dokument_id"), daten.get("austritt_notiz"), partei, "austritt")
    if "mieter_id" in daten and db.get(MieterModel, daten["mieter_id"]) is None:
        raise HTTPException(status_code=422, detail=f"Unbekannter Mieter: #{daten['mieter_id']}")
    if "reihenfolge" in daten and any(p.id != partei.id and p.reihenfolge == daten["reihenfolge"] for p in vertrag.parteien):
        # Reihenfolge je Vertrag eindeutig (Unique-Constraint uq_mietvertrag_parteien_reihenfolge als Rückfall)
        raise HTTPException(status_code=422, detail=f"Die Reihenfolge {daten['reihenfolge']} ist in diesem Vertrag bereits vergeben.")
    for feld, wert in daten.items():
        setattr(partei, feld, wert)
    try:
        db.flush()
        _parteien_regeln_abweisen(vertrag)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(vertrag)
    return vertrag

# --- Zahlungen ---
@router.get("/zahlungen", dependencies=[nur_admin], response_model=List[ZahlungSchema])
def list_zahlungen(mietvertrag_id: int | None = None, db: Session = Depends(get_db)):
    return crud_zahlung.list_zahlungen(db, mietvertrag_id=mietvertrag_id)

@router.post("/zahlungen", dependencies=[nur_admin], response_model=ZahlungSchema, status_code=201)
def create_zahlung(payload: ZahlungCreate, db: Session = Depends(get_db)):
    """Zahlung buchen; mit `zuordnungen` wird sie gleich Forderungen zugeordnet."""
    if payload.art == mietkonto.ANFANGSGUTHABEN:
        raise HTTPException(status_code=422, detail="Ein Anfangsguthaben wird über den Anfangssaldo des Vertrags gepflegt.")
    if sum((bool(payload.zuordnungen), payload.nach_vorschlag_zuordnen, payload.mietmonat is not None)) > 1:
        raise HTTPException(status_code=422, detail="Bitte nur eine Art der Zuordnung wählen: feste Zuordnungen, Mietmonat oder Vorschlag.")
    if payload.mietmonat is not None and (payload.art or "miete") != "miete":
        raise HTTPException(status_code=422, detail="Ein Mietmonat gehört nur zu einer Mietzahlung.")
    daten = payload.model_dump(exclude={"zuordnungen", "nach_vorschlag_zuordnen", "mietmonat"})
    # Kautionsanteil bei art="kaution“ – Pflicht bei mehreren, sonst automatisch der einzige
    if (daten.get("art") or "miete") == "kaution":
        vertrag = db.get(MietvertragModel, daten["mietvertrag_id"])
        anteil = kaution_service.anteil_fuer_zahlung(db, vertrag, daten.get("kautionsanteil_id"))
        daten["kautionsanteil_id"] = anteil.id if anteil is not None else None
    elif daten.get("kautionsanteil_id") is not None:
        raise HTTPException(status_code=422, detail="kautionsanteil_id ist nur bei der Zahlungsart „kaution“ erlaubt.")
    zahlung = ZahlungModel(**daten)
    db.add(zahlung)
    try:
        db.flush()
        if payload.zuordnungen:
            mietkonto.zuordnen(db, zahlung, [(z.forderung_id, z.betrag) for z in payload.zuordnungen], "buchung")
        elif payload.mietmonat is not None:
            mietkonto.zielmonat_zuordnen(db, zahlung, payload.mietmonat)
        elif payload.nach_vorschlag_zuordnen and (zahlung.art or "miete") == "miete":
            # Mietguthaben: nur den Zielmonat zuordnen (genannter Monat im Kommentar,
            # sonst laufender Monat, sofern dort offen); ein Überschuss bleibt als Guthaben.
            ziel = mietkonto.zielmonat_fuer(zahlung.mietvertrag, zahlung.datum, None, zahlung.kommentar)
            if ziel is not None:
                mietkonto.zielmonat_zuordnen(db, zahlung, ziel)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(zahlung)
    return zahlung

@router.patch("/zahlungen/{zahlung_id}", dependencies=[nur_admin], response_model=ZahlungSchema)
@router.put("/zahlungen/{zahlung_id}", dependencies=[nur_admin], response_model=ZahlungSchema)
def update_zahlung(zahlung_id: int, payload: ZahlungUpdate, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    obj = db.get(ZahlungModel, zahlung_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Zahlung nicht gefunden.")
    daten = payload.model_dump(exclude_unset=True)
    if daten.keys() & {"betrag", "mietvertrag_id", "datum", "art", "status"}:
        mietkonto.zahlung_sperren(db, obj)
        if any(k in daten and daten[k] != getattr(obj, k) for k in ("betrag", "datum", "mietvertrag_id", "art", "status")):
            mietrueckzahlungen.quellzahlung_schuetzen(obj)
        if any(z.gebucht_am is not None for z in obj.mahnzahlungen) and any(
            k in daten and daten[k] != getattr(obj, k) for k in ("betrag", "datum", "mietvertrag_id", "art")
        ):
            raise HTTPException(409, "Bitte die Titelbuchung im Mahnvorgang rückgängig machen, bevor die Zahlungsdaten geändert werden.")
        anteile = mahnakte.zahlungsanteile(db, obj.id)
        if anteile and (("betrag" in daten and (daten["betrag"] is None or auf_cent(daten["betrag"]) < anteile))
                        or daten.get("mietvertrag_id", obj.mietvertrag_id) != obj.mietvertrag_id):
            raise HTTPException(422, "Die Zahlung ist mit Mahnvorgängen verknüpft. Ihre erfassten Anteile müssen gedeckt bleiben.")
    betriebskosten.aenderung_verhindern(db, obj.id)
    if obj.art == mietkonto.ANFANGSGUTHABEN or daten.get("art") == mietkonto.ANFANGSGUTHABEN:
        raise HTTPException(status_code=409, detail="Ein Anfangsguthaben wird über den Anfangssaldo des Vertrags gepflegt.")
    if any(k in daten and daten[k] != getattr(obj, k) for k in ("betrag", "datum", "mietvertrag_id", "art")):
        from app.services.bankzuordnung import loeschen_verhindern
        loeschen_verhindern(db, zahlung_id=obj.id)  # Betrag, Datum, Vertrag und Art kommen aus dem Bankumsatz
    if obj.zuordnungen:
        zugeordnet = obj.betrag - mietkonto.rest_der_zahlung(obj)
        if ("art" in daten and daten["art"] != "miete") or ("betrag" in daten and auf_cent(daten["betrag"]) < zugeordnet) \
                or ("mietvertrag_id" in daten and daten["mietvertrag_id"] != obj.mietvertrag_id):
            raise HTTPException(status_code=409, detail="Die Zahlung ist bereits Forderungen zugeordnet. Bitte zuerst die Zuordnung lösen.")
    # Kautionsanteil bei art="kaution“ – Pflicht bei mehreren, sonst automatisch der einzige
    # (Payload und Objekt setzen, weil crud_zahlung.update_zahlung das Payload unverändert übernimmt)
    art_alt = obj.art or "miete"
    art_neu = daten.get("art", art_alt) or "miete"
    if art_neu == "kaution":
        # Bei geändertem mietvertrag_id den Anteil über den neuen
        # Vertrag neu bestimmen (sonst bliebe der alte Anteil des Vorgängervertrags stehen)
        vertrag_geaendert = daten.get("mietvertrag_id") is not None and daten["mietvertrag_id"] != obj.mietvertrag_id
        if "kautionsanteil_id" in daten or art_alt != "kaution" or vertrag_geaendert:
            vertrag = db.get(MietvertragModel, daten.get("mietvertrag_id", obj.mietvertrag_id))
            anteil = kaution_service.anteil_fuer_zahlung(db, vertrag, daten.get("kautionsanteil_id"))
            wert = anteil.id if anteil is not None else None
            payload.kautionsanteil_id = wert
            obj.kautionsanteil_id = wert
            daten["kautionsanteil_id"] = wert
    else:
        if daten.get("kautionsanteil_id") is not None:
            raise HTTPException(status_code=422, detail="kautionsanteil_id ist nur bei der Zahlungsart „kaution“ erlaubt.")
        if art_alt == "kaution" or "kautionsanteil_id" in daten:
            payload.kautionsanteil_id = None
            obj.kautionsanteil_id = None  # bei anderer Art bleibt das Feld leer
            daten["kautionsanteil_id"] = None
    protokollieren(db, obj, "korrigiert", "Zahlung aktualisiert", daten)
    return crud_zahlung.update_zahlung(db, obj, payload)


from pydantic import BaseModel, ConfigDict, Field


class StornoAnfrage(BaseModel):
    grund: str = Field(min_length=5)


@router.post("/zahlungen/{zahlung_id}/stornieren", dependencies=[nur_admin], status_code=204)
def zahlung_stornieren(zahlung_id: int, payload: StornoAnfrage, db: Session = Depends(get_db)):
    """Gebuchte Zahlung unter Erhalt eines unveränderlichen Snapshots stornieren."""
    sqlite_schreibsperre(db)
    obj = db.get(ZahlungModel, zahlung_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="Zahlung nicht gefunden")
    mietkonto.zahlung_sperren(db, obj)
    mietrueckzahlungen.quellzahlung_schuetzen(obj)
    if mahnakte.zahlungsanteile(db, obj.id):
        raise HTTPException(409, "Die Zahlung ist mit Mahnvorgängen verknüpft. Bitte zuerst die Verknüpfungen lösen.")
    betriebskosten.aenderung_verhindern(db, obj.id)
    if obj.art == mietkonto.ANFANGSGUTHABEN:
        raise HTTPException(status_code=409, detail="Ein Anfangsguthaben wird über den Anfangssaldo des Vertrags gepflegt.")
    from app.services.bankzuordnung import loeschen_verhindern
    loeschen_verhindern(db, zahlung_id=obj.id)
    protokollieren(db, obj, "storniert", payload.grund)
    crud_zahlung.remove_zahlung(db, obj)


@router.delete("/zahlungen/{zahlung_id}", dependencies=[nur_admin], status_code=204)
def delete_zahlung(zahlung_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    obj = db.get(ZahlungModel, zahlung_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Zahlung nicht gefunden.")
    mietkonto.zahlung_sperren(db, obj)
    mietrueckzahlungen.quellzahlung_schuetzen(obj)
    if mahnakte.zahlungsanteile(db, obj.id):
        raise HTTPException(409, "Die Zahlung ist mit Mahnvorgängen verknüpft. Bitte zuerst die Verknüpfungen lösen.")
    betriebskosten.aenderung_verhindern(db, obj.id)
    if obj.art == mietkonto.ANFANGSGUTHABEN:
        raise HTTPException(status_code=409, detail="Ein Anfangsguthaben wird über den Anfangssaldo des Vertrags gepflegt.")
    from app.services.bankzuordnung import loeschen_verhindern
    loeschen_verhindern(db, zahlung_id=obj.id)
    if obj.zuordnungen:
        raise HTTPException(status_code=409, detail="Zugeordnete Zahlung bitte mit begründetem Storno korrigieren.")
    protokollieren(db, obj, "geloescht", "Entfernung unzugeordneter Zahlung")
    crud_zahlung.remove_zahlung(db, obj)

# --- Mietübersicht ---
def _einheit_text(e) -> str:
    if e is None:
        return ""
    if e.bezeichnung:
        return f"{e.bezeichnung} ({e.typ})" if e.typ else e.bezeichnung
    teile = [e.typ or "Einheit"]
    if e.flaeche:
        teile.append(f"{e.flaeche:g} m²".replace(".", ","))
    return " · ".join(teile)


@router.get("/beendete-salden", dependencies=[nur_admin], response_model=list[BeendeterSaldo])
def beendete_salden(db: Session = Depends(get_db)):
    """Beendete Verträge (Vertragsende vor heute) mit offenem Rückstand oder Guthaben.

    Übersicht und Einheitenliste zeigen sonst nur laufende Verträge; ein Rest nach dem Auszug wäre unsichtbar.
    """
    from sqlalchemy.orm import selectinload

    heute = zeitbasis.heute()
    ergebnis = []
    for v in (db.query(MietvertragModel)
              .options(selectinload(MietvertragModel.forderungen), selectinload(MietvertragModel.zahlungen), selectinload(MietvertragModel.weitere_einheiten))
              .filter(MietvertragModel.enddatum.isnot(None), MietvertragModel.enddatum < heute)
              .order_by(MietvertragModel.enddatum.desc(), MietvertragModel.id)):
        rueckstand = sum((max(Decimal(0), mietkonto.offen(f, heute)) for f in v.forderungen if f.faellig_am <= heute), Decimal(0))
        guthaben = mietkonto.guthaben(v)
        if rueckstand > 0 or guthaben > 0:
            ergebnis.append({"mietvertrag_id": v.id, "einheit_ids": [v.einheit_id, *(e.id for e in v.weitere_einheiten)],
                             "mieter": vertragsparteien.namen_vertrag(v, v.enddatum), "vertragsende": v.enddatum,
                             "rueckstand": float(rueckstand), "guthaben": float(guthaben)})
    return ergebnis


@router.get("/uebersicht", dependencies=[nur_admin], response_model=Mietuebersicht)
def mietuebersicht(
    jahr: int = Query(..., ge=1900, le=2200),
    monat: int = Query(..., ge=1, le=12),
    immobilie_id: int | None = Query(None, description="nur Verträge dieser Immobilie"),
    db: Session = Depends(get_db),
):
    """Soll, Ist, Offen und Status je Mietvertrag für einen Monat, dazu Summen.

    Ohne Kondition oder bei angebrochenem Monat gibt es kein Soll, sondern einen
    Status mit Hinweis. Nur Zahlungen der Art "miete" zählen als Ist.
    """
    zeilen = uebersicht_service.berechne(db, jahr, monat, immobilie_id)
    ergebnis = []
    for z in zeilen:
        v = z.vertrag
        e = v.einheit
        ergebnis.append({
            "mietvertrag_id": v.id,
            "mieter_id": v.mieter_id,
            "mieter": vertragsparteien.namen_vertrag(v, mietkonto.monatsletzter(date(jahr, monat, 1))),  # letzter Tag des Monats
            "einheit_id": v.einheit_id,
            "einheit": " + ".join(_einheit_text(x) for x in [e, *v.weitere_einheiten]),
            "immobilie_id": e.immobilie_id if e else 0,
            "immobilie": e.immobilie.name if e and e.immobilie else "",
            "vertragsbeginn": v.startdatum,
            "vertragsende": v.enddatum,
            "gekuendigt_zum": v.kuendigung_zum,
            "soll_positionen": [
                {"forderung_id": f.id, "typ": f.typ, "bezeichnung": uebersicht_service.position_text(f), "betrag": float(f.betrag),
                 "offen": float(mietkonto.offen(f)), "faellig_am": f.faellig_am, "tage": f.tage, "tage_im_monat": f.tage_im_monat,
                 "abgeloest": float(abl[0]), "abgeloest_bis": abl[1]}
                for f in z.forderungen for abl in [mietkonto.abloesung_fuer_zahlung(f)]
            ],
            "soll": None if z.soll is None else float(z.soll),
            "ist": float(z.ist),
            "offen": None if z.offen is None else float(z.offen),
            "kaution_eingang": float(z.kaution),
            "unzugeordnet": float(z.unzugeordnet),
            "guthaben": float(z.guthaben),
            "zufluss": float(z.zufluss), "rueckzahlungen": float(z.rueckzahlungen),
            "rueckstand": float(z.rueckstand),
            "rueckstand_monate": z.rueckstand_monate,
            "rueckstand_seit": z.rueckstand_seit,
            "rueckstand_nachzahlungen": float(z.rueckstand_nachzahlungen),
            "rueckstand_titel": float(z.rueckstand_titel),
            "rueckstand_gesamt": float(z.rueckstand_gesamt),
            "faellig_am": z.faellig_am,
            "sonstige_eingang": float(z.sonstiges),
            "status": z.status,
            "hinweise": z.hinweise,
            "zahlungen": [
                {"id": p.id, "datum": p.datum, "betrag": float(uebersicht_service.euro(p.betrag)),
                 "art": p.art or "miete", "kommentar": p.kommentar,
                 "rest": float(mietkonto.verfuegbarer_rest(p)) if (p.art or "miete") == "miete" else 0.0}
                for p in z.zahlungen
            ],
        })
    s = uebersicht_service.summen(zeilen)
    return {
        "jahr": jahr,
        "monat": monat,
        "zeilen": ergebnis,
        "summen": {**s, "soll": float(s["soll"]), "ist": float(s["ist"]), "offen": float(s["offen"]), "rueckstand": float(s["rueckstand"]),
                   "rueckstand_nachzahlungen": float(s["rueckstand_nachzahlungen"]), "rueckstand_titel": float(s["rueckstand_titel"]),
                   "rueckstand_gesamt": float(s["rueckstand_gesamt"]), "guthaben": float(s["guthaben"])},
    }


# --- Mietkonditionen ---
@router.post("/kondition", dependencies=[nur_admin], response_model=MietkonditionRead, status_code=201)
def create_mietkondition(
    data: MietkonditionCreate,
    vorherige_beenden: bool = Query(
        False,
        description="Eine überlappende, unbefristete Vorgängerin zum Vortag beenden.",
    ),
    db: Session = Depends(get_db),
):
    ergebnis = konditionen_service.anlegen(db, data.model_dump(), vorherige_beenden=vorherige_beenden)
    vertrag = konditionen_service.vertrag_oder_404(db, data.mietvertrag_id)
    mietkonto.sollstellung(db, vertrag, mietkonto.monatserster(zeitbasis.heute()))
    db.commit()
    return ergebnis


@router.get("/vertraege/{vertrag_id}/konditionen", dependencies=[nur_admin], response_model=List[MietkonditionRead])
def list_konditionen(vertrag_id: int, db: Session = Depends(get_db)):
    konditionen_service.vertrag_oder_404(db, vertrag_id)
    return konditionen_service.konditionen_des_vertrags(db, vertrag_id)


@router.patch("/konditionen/{kondition_id}", dependencies=[nur_admin], response_model=MietkonditionRead)
def update_kondition(kondition_id: int, payload: MietkonditionUpdate, db: Session = Depends(get_db)):
    kondition = konditionen_service.kondition_oder_404(db, kondition_id)
    ergebnis = konditionen_service.aendern(db, kondition, payload.model_dump(exclude_unset=True))
    vertrag = konditionen_service.vertrag_oder_404(db, ergebnis.mietvertrag_id)
    mietkonto.sollstellung(db, vertrag, mietkonto.monatserster(zeitbasis.heute()))
    db.commit()
    return ergebnis


@router.delete("/konditionen/{kondition_id}", dependencies=[nur_admin], status_code=204)
def delete_kondition(kondition_id: int, db: Session = Depends(get_db)):
    kondition = konditionen_service.kondition_oder_404(db, kondition_id)
    konditionen_service.loeschen(db, kondition)


# --- Ausdrückliche Soll-Synchronisierung (schreibend) ---
@router.post("/sollstellungen", dependencies=[nur_admin], status_code=200)
def sollstellungen_aktualisieren(bis_monat: date, db: Session = Depends(get_db)):
    """Idempotent; GET /uebersicht und GET /mietkonto bleiben rein lesend."""
    mietkonto.alle_sollstellen(db, mietkonto.monatserster(bis_monat))
    return {"bis_monat": mietkonto.monatserster(bis_monat), "status": "synchronisiert"}


@router.post("/vertraege/{vertrag_id}/sollstellung", dependencies=[nur_admin], status_code=200)
def vertrag_soll_aktualisieren(vertrag_id: int, bis_monat: date | None = None,
                               db: Session = Depends(get_db)):
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    bis = mietkonto.monatserster(bis_monat or zeitbasis.heute())
    hinweise = mietkonto.sollstellung(db, vertrag, bis)
    db.commit()
    return {"mietvertrag_id": vertrag_id, "bis_monat": bis, "hinweise": hinweise}


# --- Mietkonto ---
def _zuordnung_lesen(z: ZuordnungModel) -> dict:
    return {"id": z.id, "zahlung_id": z.zahlung_id, "forderung_id": z.forderung_id, "betrag": float(z.betrag),
            "methode": z.methode, "monat": z.forderung.monat, "typ": z.forderung.typ}


@router.get("/vertraege/{vertrag_id}/rueckzahlung-guthaben", dependencies=[nur_admin], response_model=float)
def rueckzahlbares_guthaben(vertrag_id: int, datum: date, db: Session = Depends(get_db)):
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    return float(mietrueckzahlungen.rueckzahlbar(vertrag, datum))


@router.post("/vertraege/{vertrag_id}/rueckzahlungen", dependencies=[nur_admin],
             response_model=MietrueckzahlungRead, status_code=201)
def rueckzahlung_erfassen(vertrag_id: int, eingabe: MietrueckzahlungIn, db: Session = Depends(get_db)):
    rueckzahlung = mietrueckzahlungen.erfassen(db, vertrag_id, **eingabe.model_dump())
    db.commit()
    return rueckzahlung


@router.delete("/rueckzahlungen/{rueckzahlung_id}", dependencies=[nur_admin], status_code=204)
def rueckzahlung_stornieren(rueckzahlung_id: int, payload: StornoAnfrage, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    rueckzahlung = db.get(Mietrueckzahlung, rueckzahlung_id, with_for_update=True)
    if rueckzahlung is None:
        raise HTTPException(404, "Rückzahlung nicht gefunden.")
    grund = payload.grund.strip()
    if len(grund) < 5:
        raise HTTPException(422, "Bitte einen Stornogrund angeben.")
    mietrueckzahlungen.stornieren(db, rueckzahlung, grund)
    db.commit()


@router.get("/vertraege/{vertrag_id}/mietkonto", dependencies=[nur_admin], response_model=Mietkonto)
def mietkonto_lesen(vertrag_id: int, db: Session = Depends(get_db)):
    """Forderungen bis zum laufenden Monat, Zahlungen mit Zuordnungen, Saldo."""
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    heute = zeitbasis.heute()
    # Auch frühere Monate ohne Mutation prüfen, damit rückwirkende
    # Konditionsänderungen an bereits bezahlten Forderungen sichtbar bleiben.
    monate = sorted({f.monat for f in vertrag.forderungen} | {mietkonto.monatserster(heute)})
    hinweise = indexmiete.historische_konflikte(db, vertrag) if vertrag.mietart == "index" else []
    hinweise.extend(h for m in monate for h in mietkonto.abgleich_lesen(vertrag, m))
    forderungen = sorted(vertrag.forderungen, key=lambda f: (f.monat, f.von, f.typ), reverse=True)
    tituliert = mahnakte.titulierte_forderungen(db, vertrag.id)
    soll_cache: dict = {}

    def kondition_abgleich(f) -> dict:
        if f.typ in mietkonto.KEINE_KONDITION:
            return {}
        p = mietkonto.laut_kondition(vertrag, f, soll_cache)
        if p is None:
            return {"passt_zur_kondition": False}
        return {"laut_kondition": float(p.betrag)} if p.betrag != auf_cent(f.betrag) else {}
    zahlungen = sorted(
        (z for z in vertrag.zahlungen if mietkonto.tilgt_forderungen(z)
         or z.art in (betriebskosten.ERSTATTUNG, betriebskosten.AUFRECHNUNG_ERSTATTUNG)),
        key=lambda z: (z.datum, z.id), reverse=True,
    )
    # Zahlungen anderer Verträge, die Forderungen dieses Vertrags tilgen (Sammelzahlungen)
    fremde = {zo.zahlung for f in vertrag.forderungen for zo in f.zuordnungen if zo.zahlung.mietvertrag_id != vertrag.id}
    zahlungen += sorted(fremde, key=lambda z: (z.datum, z.id), reverse=True)
    faellig = [f for f in vertrag.forderungen if f.faellig_am <= heute]
    soll_faellig = sum((f.betrag for f in faellig), mietkonto.NULL)
    erlassen = sum((mietkonto.summe_erlassen(f) for f in faellig), mietkonto.NULL)
    abgeloest = sum((mietkonto.summe_abgeloest(f) for f in faellig), mietkonto.NULL)
    erstattung = sum((max(-(betriebskosten.offen(a) or mietkonto.NULL), mietkonto.NULL)
                     for a in db.query(BetriebskostenAbrechnung).filter_by(mietvertrag_id=vertrag.id)), mietkonto.NULL)
    offen_faellig = sum((mietkonto.offen(f) for f in faellig), mietkonto.NULL)
    guthaben = mietkonto.guthaben(vertrag)
    saldo_veraltet = []
    for a in db.query(BetriebskostenAbrechnung).filter_by(mietvertrag_id=vertrag.id).order_by(BetriebskostenAbrechnung.id):
        betrag = betriebskosten.saldo_veraltet(a)
        if betrag is not None:
            saldo_veraltet.append({"abrechnung_id": a.id, "jahr": a.von.year, "betrag": float(betrag)})
            hinweise.append(betriebskosten.saldo_veraltet_hinweis(a))
    return {
        "mietvertrag_id": vertrag.id,
        "stichtag": heute,
        "konto_ab": vertrag.konto_ab,
        "anfangssaldo": None if vertrag.anfangssaldo is None else float(vertrag.anfangssaldo),
        "forderungen": [
            {"id": f.id, "monat": f.monat, "typ": f.typ, "bezeichnung": mietkonto.BEZEICHNUNG.get(f.typ, f.typ), "betrag": float(f.betrag),
             "offen": float(mietkonto.offen(f)), "faellig_am": f.faellig_am, "tage": f.tage, "tage_im_monat": f.tage_im_monat,
             "einheit_id": f.einheit_id, "zuordnungen": [_zuordnung_lesen(z) for z in f.zuordnungen], "erlasse": f.erlasse,
             "abgeloest": float(mietkonto.summe_abgeloest(f)), "mahnvorgaenge": tituliert.get(f.id, []), **kondition_abgleich(f)}
            for f in forderungen
        ],
        "zahlungen": [
            {"id": z.id, "mietvertrag_id": z.mietvertrag_id, "datum": z.datum, "betrag": float(z.betrag), "art": z.art or "miete",
             "kommentar": z.kommentar, "rest": float(mietkonto.rest_der_zahlung(z)) if mietkonto.tilgt_forderungen(z) else 0,
             "verfuegbarer_rest": float(mietkonto.verfuegbarer_rest(z)),
             "mahnvorgaenge": [{"id": v.id, "bezeichnung": v.bezeichnung} for v in {
                 m.vorgang_id: m.vorgang for m in z.mahnzahlungen if m.gebucht_am is not None
             }.values()],
             "zuordnungen": [_zuordnung_lesen(x) for x in z.zuordnungen]}
            for z in zahlungen
        ],
        "summen": {"soll_faellig": float(soll_faellig), "zugeordnet": float(soll_faellig - offen_faellig - erlassen - abgeloest),
                   "erlassen": float(erlassen), "abgeloest": float(abgeloest), "erstattung_offen": float(erstattung),
                   "offen_faellig": float(offen_faellig), "guthaben": float(guthaben),
                   "saldo": float(offen_faellig - guthaben - erstattung)},
        "hinweise": hinweise,
        "abgeloeste_nk": betriebskosten.abgeloeste_vorauszahlungen(db, vertrag),
        "saldo_veraltet": saldo_veraltet,
        "rueckzahlungen": list(reversed(vertrag.rueckzahlungen)),
        "rueckzahlbares_guthaben": float(mietrueckzahlungen.rueckzahlbar(vertrag, heute)),
    }


def _kontoauszug(db: Session, vertrag_id: int, von: date | None, bis: date | None) -> dict:
    from app.services import kontoauszug

    if von and bis and von > bis:
        raise HTTPException(422, detail="„Von“ liegt nach „Bis“.")
    vertrag = kontoauszug.laden(db, vertrag_id)
    if vertrag is None:
        raise HTTPException(status_code=404, detail="Mietvertrag nicht gefunden")
    return kontoauszug.erstellen(db, vertrag, von, bis)


@router.get("/vertraege/{vertrag_id}/kontoauszug", dependencies=[nur_admin], response_model=Kontoauszug)
def kontoauszug_lesen(vertrag_id: int, von: date | None = None, bis: date | None = None, db: Session = Depends(get_db)):
    """Alle Forderungen und Zahlungen in zeitlicher Reihenfolge mit laufendem Saldo."""
    return _kontoauszug(db, vertrag_id, von, bis)


def _datei(inhalt: bytes, typ: str, a: dict, endung: str) -> Response:
    zeitraum = f"{a['von'].isoformat()}_bis_" if a["von"] else ""
    name = f"kontoauszug_vertrag_{a['mietvertrag_id']}_{zeitraum}{a['bis'].isoformat()}.{endung}"
    return Response(inhalt, media_type=typ, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                     "Cache-Control": "private, no-store"})


@router.get("/vertraege/{vertrag_id}/kontoauszug.csv", dependencies=[nur_admin], response_class=Response)
def kontoauszug_csv(vertrag_id: int, von: date | None = None, bis: date | None = None, db: Session = Depends(get_db)):
    from app.reports.kontoauszug import csv_bytes

    a = _kontoauszug(db, vertrag_id, von, bis)
    return _datei(csv_bytes(a), "text/csv", a, "csv")


@router.get("/vertraege/{vertrag_id}/kontoauszug.pdf", dependencies=[nur_admin], response_class=Response,
            responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}})
def kontoauszug_pdf(vertrag_id: int, von: date | None = None, bis: date | None = None, db: Session = Depends(get_db)):
    from app.reports.kontoauszug import pdf_bytes

    a = _kontoauszug(db, vertrag_id, von, bis)
    return _datei(pdf_bytes(a), "application/pdf", a, "pdf")


# --- Wohnungsgeberbestätigung (§ 19 BMG) ---
@router.get("/vertraege/{vertrag_id}/wohnungsgeberbestaetigung", dependencies=[nur_admin], response_model=WohnungsgeberEntwurf)
def wohnungsgeberbestaetigung_entwurf(vertrag_id: int, db: Session = Depends(get_db)):
    """Vorbelegung aus Mietern, Einheit und Eigentum."""
    return wohnungsgeber.entwurf(db, konditionen_service.vertrag_oder_404(db, vertrag_id))


@router.post("/vertraege/{vertrag_id}/wohnungsgeberbestaetigung.pdf", dependencies=[nur_admin], response_class=Response,
             responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}})
def wohnungsgeberbestaetigung_pdf(vertrag_id: int, eingabe: WohnungsgeberEingabe, db: Session = Depends(get_db)):
    """PDF aus den geprüften Angaben. POST, damit keine Namen in Adressen und Protokollen stehen; gespeichert wird nichts."""
    from app.reports import report_wohnungsgeber

    wohnungsgeber.wohnung(konditionen_service.vertrag_oder_404(db, vertrag_id))
    return Response(report_wohnungsgeber.pdf(eingabe), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="wohnungsgeberbestaetigung_vertrag_{vertrag_id}.pdf"',
        "Cache-Control": "private, no-store"})


@router.post("/forderungen/{forderung_id}/an-kondition-angleichen", dependencies=[nur_admin], status_code=204)
def forderung_an_kondition_angleichen(forderung_id: int, db: Session = Depends(get_db)):
    """Betrag einer bezahlten Forderung auf den Betrag laut Kondition setzen."""
    try:
        mietkonto.an_kondition_angleichen(db, forderung_id)
        db.commit()
    except Exception:
        db.rollback()
        raise


@router.post("/forderungen/{forderung_id}/erlasse", dependencies=[nur_admin], response_model=ForderungserlassRead, status_code=201)
def forderung_erlass_erfassen(forderung_id: int, payload: ForderungserlassIn, db: Session = Depends(get_db)):
    try:
        erlass = mietkonto.erlass_erfassen(db, forderung_id, payload.betrag, payload.wirksam_am, payload.grund)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(erlass)
    return erlass


@router.post("/erlasse/{erlass_id}/stornieren", dependencies=[nur_admin], status_code=204)
def forderung_erlass_stornieren(erlass_id: int, payload: StornoAnfrage, db: Session = Depends(get_db)):
    try:
        mietkonto.erlass_stornieren(db, erlass_id, payload.grund)
        db.commit()
    except Exception:
        db.rollback()
        raise


@router.post("/zahlungen/{zahlung_id}/sollstellung", dependencies=[nur_admin], status_code=200)
def zahlung_soll_aktualisieren(zahlung_id: int, db: Session = Depends(get_db)):
    zahlung = db.get(ZahlungModel, zahlung_id)
    if zahlung is None:
        raise HTTPException(404, detail="Zahlung nicht gefunden.")
    bis = max(mietkonto.monatserster(zahlung.datum), mietkonto.monatserster(zeitbasis.heute()))
    hinweise = mietkonto.sollstellung(db, zahlung.mietvertrag, bis)
    db.commit()
    return {"zahlung_id": zahlung_id, "bis_monat": bis, "hinweise": hinweise}


@router.get("/zahlungen/offen", dependencies=[nur_admin], response_model=list[ZahlungSchema])
def zahlungen_offen(db: Session = Depends(get_db)):
    """Mietzahlungen mit noch nicht zugeordnetem Rest."""
    return [z for z in db.query(ZahlungModel).order_by(ZahlungModel.datum.desc()).all()
            if mietkonto.tilgt_forderungen(z) and mietkonto.rest_der_zahlung(z) > 0]


@router.get("/zahlungen/{zahlung_id}/vorschlag", dependencies=[nur_admin], response_model=list[ZuordnungVorschlag])
def zuordnung_vorschlag(zahlung_id: int, db: Session = Depends(get_db)):
    """Vorschlag für den Rest einer Zahlung: im Verwendungszweck genannte Monate, sonst älteste offene Forderung (§ 366 BGB). Speichert nichts."""
    zahlung = db.get(ZahlungModel, zahlung_id)
    if zahlung is None:
        raise HTTPException(status_code=404, detail="Zahlung nicht gefunden.")
    vorschlag = mietkonto.vorschlag(db, zahlung)
    return [{"forderung_id": f.id, "mietvertrag_id": f.mietvertrag_id, "monat": f.monat, "typ": f.typ,
             "bezeichnung": mietkonto.BEZEICHNUNG.get(f.typ, f.typ), "offen": float(mietkonto.offen(f)), "betrag": float(b)}
            for f, b in vorschlag]


@router.post("/zahlungen/{zahlung_id}/zuordnungen", dependencies=[nur_admin], response_model=ZahlungSchema, status_code=201)
def zuordnungen_speichern(zahlung_id: int, payload: list[ZuordnungIn], methode: str = Query("manuell", pattern="^(manuell|vorschlag)$"), db: Session = Depends(get_db)):
    """Ordnet die Zahlung Forderungen zu, auch Forderungen anderer Verträge (Sammelzahlung)."""
    zahlung = db.get(ZahlungModel, zahlung_id)
    if zahlung is None:
        raise HTTPException(status_code=404, detail="Zahlung nicht gefunden.")
    try:
        mietkonto.zuordnen(db, zahlung, [(z.forderung_id, z.betrag) for z in payload], methode)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(zahlung)
    return zahlung


class MietmonatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mietmonat: date


@router.post("/zahlungen/{zahlung_id}/mietmonat", dependencies=[nur_admin], response_model=ZahlungSchema)
def zahlung_mietmonat_aendern(zahlung_id: int, payload: MietmonatIn, db: Session = Depends(get_db)):
    """Verschiebt die Forderungszuordnung einer Mietzahlung in einen anderen Monat (ersetzt bisherige Zuordnungen)."""
    zahlung = db.get(ZahlungModel, zahlung_id)
    if zahlung is None:
        raise HTTPException(status_code=404, detail="Zahlung nicht gefunden.")
    try:
        mietkonto.monat_zuordnen(db, zahlung, payload.mietmonat, ersetzen=True)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(zahlung)
    return zahlung


@router.delete("/zuordnungen/{zuordnung_id}", dependencies=[nur_admin], status_code=204)
def zuordnung_loesen(zuordnung_id: int, db: Session = Depends(get_db)):
    sqlite_schreibsperre(db)
    z = db.get(ZuordnungModel, zuordnung_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Zuordnung nicht gefunden")
    zahlung = z.zahlung
    mietkonto.zahlung_sperren(db, zahlung)
    if z not in zahlung.zuordnungen:
        raise HTTPException(status_code=404, detail="Zuordnung nicht gefunden")
    if z.methode in {"mahnwesen", "aufrechnung"}:
        raise HTTPException(409, "Bitte diese Zuordnung im Mahnvorgang korrigieren.")
    if z.methode == "betriebskosten":
        raise HTTPException(409, "Bitte den Ausgleich bei der Betriebskostenabrechnung korrigieren.")
    db.delete(z)
    db.commit()


# --- Kautionskonto ---
def _kaution_ein_anteil(vertrag: MietvertragModel) -> None:
    """Alte Kautionsrouten wirken nur bei genau einem Anteil; bei mehreren 422 mit Hinweis."""
    if len(vertrag.kautionsanteile) > 1:
        raise HTTPException(
            status_code=422,
            detail="Dieser Vertrag hat mehrere Kautionsanteile. Bitte /miete/vertraege/{id}/kautionsanteile bzw. "
                   "/miete/kautionsanteile/{anteil_id}/bewegungen verwenden.",
        )


@router.get("/vertraege/{vertrag_id}/kaution", dependencies=[nur_admin], response_model=Kautionskonto)
def kaution_lesen(vertrag_id: int, db: Session = Depends(get_db)):
    """Zusammengefasste Übersicht (Summen über alle Anteile, Bewegungen mit kautionsanteil_id, Hinweise).

    Lesen geht auch bei mehreren Anteilen (Fachentscheidung, Frage 2); die schreibenden Routen bleiben bei 422.
    """
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    return kaution_service.kautionskonto(vertrag)


@router.post("/vertraege/{vertrag_id}/kaution/bewegungen", dependencies=[nur_admin], response_model=Kautionskonto, status_code=201)
def kaution_bewegung(vertrag_id: int, payload: KautionsbewegungIn, db: Session = Depends(get_db)):
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    _kaution_ein_anteil(vertrag)
    daten = payload.model_dump()
    if len(vertrag.kautionsanteile) == 1:
        if daten.get("kautionsanteil_id") not in (None, vertrag.kautionsanteile[0].id):
            raise HTTPException(status_code=422, detail="Der Kautionsanteil gehört nicht zu diesem Vertrag.")
        daten["kautionsanteil_id"] = vertrag.kautionsanteile[0].id
    elif daten.get("kautionsanteil_id") is not None:
        raise HTTPException(status_code=422, detail="Der Kautionsanteil gehört nicht zu diesem Vertrag.")
    if payload.typ in ("rueckzahlung", "einbehalt"):
        bestand = kaution_service.kautionskonto(vertrag)["bestand"]
        if auf_cent(payload.betrag) > bestand:
            raise HTTPException(status_code=422, detail=f"Auf dem Kautionskonto sind nur {mietkonto.fmt_euro(bestand)} vorhanden.")
    db.add(KautionsbewegungModel(mietvertrag_id=vertrag.id, **daten))
    db.commit()
    db.refresh(vertrag)
    return kaution_service.kautionskonto(vertrag)


@router.delete("/kaution/bewegungen/{bewegung_id}", dependencies=[nur_admin], status_code=204)
def kaution_bewegung_loeschen(bewegung_id: int, db: Session = Depends(get_db)):
    b = db.get(KautionsbewegungModel, bewegung_id)
    if b is None:
        raise HTTPException(status_code=404, detail="Buchung nicht gefunden")
    from app.services.bankzuordnung import loeschen_verhindern
    loeschen_verhindern(db, kautionsbewegung_id=b.id)
    db.delete(b)
    db.commit()


# --- Kautionsanteile ---
def _anteil_oder_404(db: Session, anteil_id: int) -> KautionsanteilModel:
    anteil = db.get(KautionsanteilModel, anteil_id)
    if anteil is None:
        raise HTTPException(status_code=404, detail="Kautionsanteil nicht gefunden")
    return anteil


def _anteil_read(vertrag: MietvertragModel, anteil: KautionsanteilModel) -> dict:
    return {
        "id": anteil.id,
        "mietvertrag_id": anteil.mietvertrag_id,
        "partei_id": anteil.partei_id,
        "betrag": None if anteil.betrag is None else float(anteil.betrag),
        "raten": anteil.raten,
        "zahler_art": anteil.zahler_art,
        "zahler_name": anteil.zahler_name,
        "rueckzahlung_an": anteil.rueckzahlung_an,
        "rueckzahlung_name": anteil.rueckzahlung_name,
        "abtretung_angezeigt_am": anteil.abtretung_angezeigt_am,
        "abtretung_dokument_id": anteil.abtretung_dokument_id,
        "anlage": anteil.anlage,
        "notiz": anteil.notiz,
        "eingezahlt": float(kaution_service.anteil_eingezahlt(vertrag, anteil)),
        "bestand": float(kaution_service.anteil_bestand(vertrag, anteil)),
        "rueckzahlung_vorschlag": kaution_service.rueckzahlung_vorschlag(anteil),
    }


def _partei_gehoert_zum_vertrag(db: Session, partei_id: int | None, vertrag_id: int) -> None:
    if partei_id is None:
        return
    partei = db.get(MietvertragParteiModel, partei_id)
    if partei is None or partei.mietvertrag_id != vertrag_id:
        raise HTTPException(status_code=422, detail="Die Partei gehört nicht zu diesem Vertrag.")


@router.get("/vertraege/{vertrag_id}/kautionsanteile", dependencies=[nur_admin], response_model=KautionsanteileRead)
def anteile_lesen(vertrag_id: int, db: Session = Depends(get_db)):
    """Alle Kautionsanteile des Vertrags mit Einzahlungen/Bestand je Anteil, Rückzahlungsvorschlag und Hinweisen."""
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    return {
        "anteile": [_anteil_read(vertrag, a) for a in vertrag.kautionsanteile],
        "hinweise": kaution_service.anteile_hinweise(vertrag),
    }


@router.post("/vertraege/{vertrag_id}/kautionsanteile", dependencies=[nur_admin], response_model=KautionsanteilRead, status_code=201)
def anteil_anlegen(vertrag_id: int, payload: KautionsanteilIn, db: Session = Depends(get_db)):
    """Kautionsanteil anlegen; partei_id leer = „gemeinsam“."""
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    daten = payload.model_dump()
    _partei_gehoert_zum_vertrag(db, daten.get("partei_id"), vertrag.id)
    anteil = KautionsanteilModel(mietvertrag_id=vertrag.id, **daten)
    db.add(anteil)
    db.commit()
    db.refresh(anteil)
    return _anteil_read(vertrag, anteil)


@router.patch("/kautionsanteile/{anteil_id}", dependencies=[nur_admin], response_model=KautionsanteilRead)
def anteil_aendern(anteil_id: int, payload: KautionsanteilUpdate, db: Session = Depends(get_db)):
    """Kautionsanteil ändern; partei_id-Wechsel = Übernahme durch eine andere Partei (ohne Geldbewegung)."""
    sqlite_schreibsperre(db)
    anteil = _anteil_oder_404(db, anteil_id)
    vertrag = anteil.mietvertrag
    daten = payload.model_dump(exclude_unset=True)
    if "partei_id" in daten:
        # Übernahme: ausdrückliche Änderung von partei_id mit Beleg oder Notiz ≥ 5 Zeichen (wie bei den Parteien)
        _partei_gehoert_zum_vertrag(db, daten.get("partei_id"), vertrag.id)
        dok = daten.get("abtretung_dokument_id", anteil.abtretung_dokument_id)
        notiz = daten.get("notiz", anteil.notiz)
        if dok is None and (notiz is None or len(notiz.strip()) < 5):
            raise HTTPException(
                status_code=422,
                detail="Übernahme des Anteils ohne Beleg (abtretung_dokument_id) nur mit Notiz (mindestens 5 Zeichen).",
            )
    for feld, wert in daten.items():
        setattr(anteil, feld, wert)
    db.commit()
    db.refresh(anteil)
    return _anteil_read(vertrag, anteil)


@router.delete("/kautionsanteile/{anteil_id}", dependencies=[nur_admin], status_code=204)
def anteil_aufloesen(anteil_id: int, db: Session = Depends(get_db)):
    """Kautionsanteil auflösen; nur ohne Bewegungen und ohne zugeordnete Kautionseingänge."""
    anteil = _anteil_oder_404(db, anteil_id)
    if anteil.bewegungen:
        raise HTTPException(status_code=409, detail="Der Anteil hat Kautionsbewegungen und kann nicht aufgelöst werden.")
    if db.query(ZahlungModel.id).filter(ZahlungModel.kautionsanteil_id == anteil.id).first() is not None:
        raise HTTPException(status_code=409, detail="Dem Anteil sind Kautionseingänge zugeordnet und er kann nicht aufgelöst werden.")
    db.delete(anteil)
    db.commit()


@router.post("/kautionsanteile/{anteil_id}/bewegungen", dependencies=[nur_admin], response_model=KautionsbewegungRead, status_code=201)
def anteil_bewegung(anteil_id: int, payload: KautionsbewegungIn, db: Session = Depends(get_db)):
    """Bewegung (Zinsen/Rückzahlung/Einbehalt) auf einem Kautionsanteil."""
    anteil = _anteil_oder_404(db, anteil_id)
    vertrag = anteil.mietvertrag
    daten = payload.model_dump()
    daten.pop("kautionsanteil_id", None)
    if payload.typ in ("rueckzahlung", "einbehalt"):
        bestand = kaution_service.anteil_bestand(vertrag, anteil)
        if auf_cent(payload.betrag) > bestand:
            raise HTTPException(status_code=422, detail=f"Auf dem Anteil sind nur {mietkonto.fmt_euro(bestand)} vorhanden.")
    bewegung = KautionsbewegungModel(mietvertrag_id=vertrag.id, kautionsanteil_id=anteil.id, **daten)
    db.add(bewegung)
    db.commit()
    db.refresh(bewegung)
    return bewegung


@router.get("/vertraege/{vertrag_id}/kaution/verrechnung", dependencies=[nur_admin], response_model=VerrechnungsVorschlag)
def verrechnung_vorschlag(vertrag_id: int, betrag: float = Query(..., gt=0), db: Session = Depends(get_db)):
    """Verrechnung bei Vertragsende als Vorschlag, anteilig nach Anteilshöhe; keine automatische Buchung."""
    vertrag = konditionen_service.vertrag_oder_404(db, vertrag_id)
    return {"betrag": betrag, "anteile": kaution_service.verrechnungs_vorschlag(vertrag, betrag)}

