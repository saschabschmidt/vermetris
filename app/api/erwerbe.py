"""Erwerbe (Kaufvorgänge) anlegen, ändern, löschen."""
import dataclasses
import json
from typing import List

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.api.auth import admin_aenderung
from app.crud._common import commit_or_rollback
from app.db import get_db
from app.models import Darlehen, Einheit, Erwerb, Immobilie
from app.models_extensions import Eigentuemer
from app.schemas import (AssistentObjekt, ErwerbAssistent, ErwerbAssistentStand, ErwerbCreate, ErwerbOffenerPunkt,
                         ErwerbRead, ErwerbUpdate, Haltefrist, NebenkostenVorschlag)
from app.services import erwerb_eigentum, erwerbsstand, grunderwerbsteuer, haltefrist, objektaenderungen
from app.services import dokumente as dokumente_service
from app.services import bankzuordnung as bz
from app.services.eigentum import anteil_lesen
from app.services.erwerbe import erwerb_hinweise, nebenkosten_finanzierung, position_lesen, positionen_abgleichen, positionen_darlehen_zuordnen

from app.zugriff import nur_admin

router = APIRouter(prefix="/erwerbe", tags=["erwerbe"])


def _lesen(erwerb: Erwerb, db: Session, punkte: list[ErwerbOffenerPunkt] | None = None) -> dict:
    return {
        "id": erwerb.id,
        "bezeichnung": erwerb.bezeichnung,
        "datum": erwerb.datum,
        "datum_vorlaeufig": erwerb.datum_vorlaeufig,
        "art": erwerb.art or "kauf",
        "vertragsdatum": erwerb.vertragsdatum,
        "mieten_ab": erwerb.mieten_ab,
        "lasten_ab": erwerb.lasten_ab,
        "kaufpreis": erwerb.kaufpreis,
        "nebenkosten": erwerb.nebenkosten,
        "nebenkosten_finanzierung": float(nebenkosten_finanzierung(erwerb)),
        "nebenkosten_positionen": [_position_lesen_mit_bank(db, p) for p in erwerb.nebenkosten_positionen],
        "vorgaenger_afa_basis": erwerb.vorgaenger_afa_basis,
        "vorgaenger_afa_bisher": erwerb.vorgaenger_afa_bisher,
        "vorgaenger_anschaffung_am": erwerb.vorgaenger_anschaffung_am,
        "notiz": erwerb.notiz,
        "gebaeudeanteil_methode": erwerb.gebaeudeanteil_methode,
        "gebaeudeanteil": erwerb.gebaeudeanteil,
        "afa_satz": erwerb.afa_satz,
        "afa_beginn": erwerb.afa_beginn,
        "baujahr": erwerb.baujahr,
        "arbeitshilfe": json.loads(erwerb.arbeitshilfe) if erwerb.arbeitshilfe else None,
        "einheit_ids": sorted(e.id for e in erwerb.einheiten),
        "immobilie_ids": sorted({e.immobilie_id for e in erwerb.einheiten}),
        "kaufpreis_bank_gezahlt": float(bz.bank_summe_kaufpreis(db, erwerb.id)) if db else 0.0,
        "kaufpreis_bank_zuordnungen": bz.bank_zuordnungen_kaufpreis(db, erwerb.id) if db else [],
        "hinweise": erwerb_hinweise(erwerb),
        "offene_punkte": erwerbsstand.offene_punkte(db, [erwerb])[erwerb.id] if punkte is None else punkte,
        "haltefrist": Haltefrist(**dataclasses.asdict(haltefrist.haltefrist_fuer_erwerb(erwerb, zeitbasis.heute()))),
    }


def _position_lesen_mit_bank(db: Session | None, p) -> dict:
    daten = position_lesen(p)
    if db is not None:
        daten["bank_bezahlt"] = float(bz.bank_summe_nebenkosten(db, p.id))
        daten["bank_zuordnungen"] = bz.bank_zuordnungen_nebenkosten(db, p.id)
    return daten


def _arbeitshilfe(eingaben: dict | None) -> str | None:
    if not eingaben:
        return None
    gesetzt = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in eingaben.items() if v is not None}
    return json.dumps(gesetzt, ensure_ascii=False, default=str) if gesetzt else None


def _oder_404(db: Session, erwerb_id: int) -> Erwerb:
    erwerb = db.get(Erwerb, erwerb_id)
    if erwerb is None:
        raise HTTPException(status_code=404, detail="Erwerb nicht gefunden")
    return erwerb


def _einheiten_zuordnen(db: Session, erwerb: Erwerb, einheit_ids: list[int]) -> None:
    einheiten = db.query(Einheit).filter(Einheit.id.in_(einheit_ids)).all() if einheit_ids else []
    fehlend = set(einheit_ids) - {e.id for e in einheiten}
    if fehlend:
        raise HTTPException(status_code=422, detail=f"Unbekannte Einheit(en): {', '.join(map(str, sorted(fehlend)))}")
    for e in list(erwerb.einheiten):
        if e.id not in einheit_ids:
            e.erwerb_id = None
            e.kaufpreisanteil = None
            e.gebaeudeanteil_eintrag = None
    for e in einheiten:
        e.erwerb_id = erwerb.id


@router.get("", dependencies=[nur_admin], response_model=List[ErwerbRead])
def liste(db: Session = Depends(get_db)):
    erwerbe = db.query(Erwerb).options(selectinload(Erwerb.einheiten)).order_by(Erwerb.datum, Erwerb.id).all()
    punkte = erwerbsstand.offene_punkte(db, erwerbe)
    return [_lesen(e, db, punkte[e.id]) for e in erwerbe]


@router.post("", dependencies=[nur_admin], response_model=ErwerbRead, status_code=201)
def anlegen(payload: ErwerbCreate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    if payload.nebenkosten is not None and payload.nebenkosten_positionen:
        raise HTTPException(status_code=422, detail="Entweder Nebenkosten als Positionen oder als Summe, nicht beides.")
    daten = payload.model_dump(exclude={"einheit_ids", "nebenkosten", "nebenkosten_positionen"})
    daten["arbeitshilfe"] = _arbeitshilfe(daten.get("arbeitshilfe"))
    erwerb = Erwerb(**daten)
    db.add(erwerb)
    try:
        db.flush()
        _einheiten_zuordnen(db, erwerb, payload.einheit_ids)
        positionen = [p.model_dump() for p in payload.nebenkosten_positionen or []]
        if payload.nebenkosten is not None:
            positionen = [{"art": "sonstiges", "bezeichnung": "Nebenkosten (Summe)", "betrag": payload.nebenkosten}]
        positionen_abgleichen(db, erwerb, positionen)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(erwerb)
    return _lesen(erwerb, db)


@router.get("/nebenkosten/vorschlag", dependencies=[nur_admin], response_model=NebenkostenVorschlag)
def nebenkosten_vorschlag(kaufpreis: float = Query(..., ge=0), datum: date = Query(...), bundesland: str | None = None,
                          art: str = "kauf"):
    """Vorschläge für Nebenkosten: Grunderwerbsteuer nach Land und Datum, Notar und Grundbuch
    als Schätzung nach Faustwert. Alles bleibt Schätzung, bis Bescheid oder Rechnung vorliegen. Speichert nichts."""
    positionen, hinweise = [], []
    quellen: list[str] = []
    if art != "kauf":
        hinweise.append("Vorschläge gibt es nur für einen Kauf. Bei Erbschaft, Schenkung oder Neubau bitte die Kosten einzeln eintragen.")
        return {"positionen": [], "hinweise": hinweise, "quellen": []}
    s = grunderwerbsteuer.satz(bundesland, datum)
    if s is None:
        hinweise.append("Kein Grunderwerbsteuersatz hinterlegt" + (f" für {bundesland} am {datum:%d.%m.%Y}" if bundesland else " – Bundesland des Objekts fehlt")
                        + ". Bitte den Satz aus dem Bescheid eintragen.")
    else:
        quellen = s["quellen"]
        positionen.append({"art": "grunderwerbsteuer", "bezeichnung": f"{str(s['satz']).replace('.', ',')} % ({bundesland}, gilt ab {date.fromisoformat(s['gueltig_ab']):%d.%m.%Y})",
                           "betrag": round(kaufpreis * s["satz"] / 100, 2), "status": "schaetzung", "traeger": "kaeufer",
                           "steuer": "anschaffung", "schaetz_satz": s["satz"]})
        hinweise.append("Grunderwerbsteuer berechnet aus Kaufpreis und Landessatz; maßgeblich ist der Bescheid des Finanzamts.")
    werte = grunderwerbsteuer.schaetzwerte()
    for art_nk in ("notar_kaufvertrag", "grundbuch_eigentum"):
        if werte.get(art_nk) is not None:
            prozent = float(werte[art_nk])
            positionen.append({"art": art_nk, "bezeichnung": None, "betrag": round(kaufpreis * prozent / 100, 2), "status": "schaetzung",
                               "traeger": "kaeufer", "steuer": "anschaffung", "schaetz_satz": prozent})
    if werte.get("hinweis"):
        hinweise.append(werte["hinweis"])
    return {"positionen": positionen, "hinweise": hinweise, "quellen": quellen}


def _assistent_einheiten_setzen(db: Session, erwerb: Erwerb, objekte: list[AssistentObjekt]) -> list[list[Einheit]]:
    einheiten: list[list[Einheit]] = []
    vorhandene_ids: set[int] = set()
    for oi, o in enumerate(objekte, start=1):
        if o.id is not None:
            objekt = db.get(Immobilie, o.id)
            if objekt is None:
                raise HTTPException(status_code=422, detail=f"Objekt {oi}: nicht gefunden.")
        else:
            if not (o.name or "").strip() or not (o.adresse or "").strip():
                raise HTTPException(status_code=422, detail=f"Objekt {oi}: Name und Adresse sind nötig.")
            objekt = Immobilie(name=o.name.strip(), adresse=o.adresse.strip(), bundesland=o.bundesland or None)
            db.add(objekt)
            db.flush()
        liste = []
        for ei, e in enumerate(o.einheiten, start=1):
            if e.id is not None:
                einheit = db.get(Einheit, e.id)
                if einheit is None or einheit.immobilie_id != objekt.id:
                    raise HTTPException(status_code=422, detail=f"Objekt {oi}, Einheit {ei}: gehört nicht zu diesem Objekt.")
                if einheit.erwerb_id not in (None, erwerb.id):
                    raise HTTPException(status_code=422, detail=f"Objekt {oi}, Einheit {ei}: ist bereits einem anderen Erwerb zugeordnet.")
                if einheit.id in vorhandene_ids:
                    raise HTTPException(422, f"Objekt {oi}, Einheit {ei}: Einheit ist mehrfach ausgewählt.")
                vorhandene_ids.add(einheit.id)
            else:
                if not (e.typ or "").strip():
                    raise HTTPException(status_code=422, detail=f"Objekt {oi}, Einheit {ei}: Typ fehlt.")
                einheit = Einheit(immobilie_id=objekt.id, typ=e.typ.strip(), bezeichnung=(e.bezeichnung or "").strip() or None,
                                  flaeche=e.flaeche, zimmeranzahl=e.zimmeranzahl)
                db.add(einheit)
            if einheit.erwerb_id is None or "kaufpreisanteil" in e.model_fields_set:
                einheit.kaufpreisanteil = e.kaufpreisanteil
            einheit.erwerb_id = erwerb.id
            liste.append(einheit)
        einheiten.append(liste)
    db.flush()

    db.expire(erwerb, ["einheiten"])
    return einheiten


@router.post("/assistent", dependencies=[nur_admin], response_model=ErwerbRead, status_code=201)
def assistent(payload: ErwerbAssistent, request: Request, db: Session = Depends(get_db)):
    """Geführter Ablauf „Erwerb erfassen“: Erwerb, Objekte, Einheiten, Nebenkosten,
    Eigentum, Darlehen und die Zuordnung der Finanzierungskosten zu einem Darlehen in einer
    Transaktion – alles oder nichts."""
    from app.services.eigentum import Regelverstoss, anteil_hinzufuegen, bruch_parsen

    admin_aenderung(db, request)
    if payload.anfrage_id is not None:
        vorhanden = db.scalar(select(Erwerb).where(Erwerb.assistent_anfrage_id == payload.anfrage_id))
        if vorhanden is not None:
            stand = _lesen(vorhanden, db)
            db.commit()
            return stand
    objekte_mit_eigentum = {
        o.id for o in payload.objekte
        if o.id is not None and objektaenderungen.eigentum_erfasst(db, o.id)
    }
    try:
        daten = payload.erwerb.model_dump()
        daten["arbeitshilfe"] = _arbeitshilfe(daten.get("arbeitshilfe"))
        erwerb = Erwerb(**daten, assistent_anfrage_id=payload.anfrage_id)
        db.add(erwerb)
        db.flush()

        einheiten = _assistent_einheiten_setzen(db, erwerb, payload.objekte)
        objekt_ids = {liste[0].immobilie_id for liste in einheiten}

        objekt_liste = [liste[0].immobilie_id if liste else None for liste in einheiten]
        positionen = [p.model_dump() for p in payload.nebenkosten_positionen or []]
        darlehen_neu = payload.darlehen_neu or []
        altweg = any(neu.finanzierungskosten for neu in darlehen_neu)
        neuweg = any(p.get("darlehen_neu_index") is not None for p in positionen) or any(
            q.darlehen_neu_index is not None for neu in darlehen_neu for q in (neu.finanzierungskosten or []))
        if altweg and neuweg:
            raise HTTPException(status_code=422, detail="Finanzierungskosten wurden auf beiden Wegen übergeben: über darlehen_neu[].finanzierungskosten (veraltet) und über darlehen_neu_index in den Nebenkostenpositionen. Bitte nur einen der beiden Wege nutzen.")
        neue_darlehen_ids: list[int] = []
        for di, neu in enumerate(darlehen_neu, start=1):
            if neu.objekt_index >= len(objekt_liste) or objekt_liste[neu.objekt_index] is None:
                raise HTTPException(status_code=422, detail=f"Neues Darlehen {di}: unbekanntes Objekt.")
            immobilie_id = objekt_liste[neu.objekt_index]
            if (immobilie_id in objekte_mit_eigentum
                    and objektaenderungen.gemeinsame_zuordnung(db, immobilie_id, None, erwerb.id)):
                raise HTTPException(409, "Die Neuanlage eines gemeinsamen Darlehens braucht einen belegten Vorschlag.")
            werte = neu.model_dump(exclude={"objekt_index", "finanzierungskosten"})
            darlehen = Darlehen(immobilie_id=immobilie_id, erwerb_id=erwerb.id, kreditgeber=werte.pop("kreditgeber").strip(), **werte)
            db.add(darlehen)
            db.flush()
            neue_darlehen_ids.append(darlehen.id)
            for p in neu.finanzierungskosten or []:
                pos = p.model_dump()
                pos.pop("darlehen_neu_index", None)
                pos["darlehen_id"] = darlehen.id
                pos["steuer"] = pos.get("steuer") or "finanzierung"
                positionen.append(pos)
        positionen = positionen_darlehen_zuordnen(positionen, neue_darlehen_ids, set(payload.darlehen_ids or []) | set(neue_darlehen_ids))
        positionen_abgleichen(db, erwerb, positionen)

        alle = [x for liste in einheiten for x in liste]
        for ri, eig in enumerate(payload.eigentum or [], start=1):
            if eig.eigentuemer_id is not None:
                if db.get(Eigentuemer, eig.eigentuemer_id) is None:
                    raise HTTPException(status_code=422, detail=f"Eigentümer {ri}: nicht gefunden.")
                eid = eig.eigentuemer_id
            else:
                if not (eig.neuer_name or "").strip():
                    raise HTTPException(status_code=422, detail=f"Eigentümer {ri}: Name fehlt.")
                neu = Eigentuemer(name=eig.neuer_name.strip(), typ="natuerliche_person")
                db.add(neu)
                db.flush()
                eid = neu.id
            try:
                f = bruch_parsen(eig.anteil)
            except Regelverstoss as fehler:
                raise HTTPException(status_code=422, detail=f"Eigentümer {ri}: {fehler}")
            ziele = alle
            if eig.einheiten:
                try:
                    ziele = [einheiten[o][e] for o, e in eig.einheiten]
                except (IndexError, ValueError):
                    raise HTTPException(status_code=422, detail=f"Eigentümer {ri}: unbekannte Einheit.")
            for einheit in ziele:
                try:
                    anteil_hinzufuegen(db, einheit.id, eid, f, erwerb.datum, None, erwerb.id)
                except Regelverstoss as fehler:
                    raise HTTPException(status_code=422, detail=f"Eigentümer {ri}: {fehler}")
                db.flush()

        for did in payload.darlehen_ids or []:
            d = db.get(Darlehen, did)
            if d is None or d.immobilie_id not in objekt_ids:
                raise HTTPException(status_code=422, detail=f"Darlehen {did} gehört zu keinem Objekt dieses Erwerbs.")
            if d.abgeloest_am is not None or (
                d.immobilie_id in objekte_mit_eigentum
                and (objektaenderungen.darlehen_bestaetigung_noetig(db, d)
                     or objektaenderungen.gemeinsame_zuordnung(db, d.immobilie_id, d.einheit_ids, erwerb.id))
            ):
                raise HTTPException(409, "Gemeinsame Darlehen können hier keinem anderen Erwerb zugeordnet werden.")
            d.erwerb_id = erwerb.id
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(erwerb)
    return _lesen(erwerb, db)


@router.get("/{erwerb_id}/assistent", dependencies=[nur_admin], response_model=ErwerbAssistentStand)
def assistent_stand(erwerb_id: int, db: Session = Depends(get_db)):
    erwerb = _oder_404(db, erwerb_id)
    einheiten = sorted(erwerb.einheiten, key=lambda e: (e.immobilie_id, e.id))
    objekte = {e.immobilie_id: e.immobilie for e in einheiten}
    anteile, gesperrt = erwerb_eigentum.assistent_anteile(db, erwerb)
    return {
        "erwerb": _lesen(erwerb, db),
        "objekte": list(objekte.values()),
        "einheiten": einheiten,
        "eigentum": [anteil_lesen(a) for a in anteile],
        "eigentum_gesperrte_einheit_ids": gesperrt,
        "darlehen": list(db.scalars(select(Darlehen).where(Darlehen.erwerb_id == erwerb.id).order_by(Darlehen.id))),
    }


@router.get("/{erwerb_id}", dependencies=[nur_admin], response_model=ErwerbRead)
def lesen(erwerb_id: int, db: Session = Depends(get_db)):
    return _lesen(_oder_404(db, erwerb_id), db)


@router.patch("/{erwerb_id}", dependencies=[nur_admin], response_model=ErwerbRead)
def aendern(erwerb_id: int, payload: ErwerbUpdate, request: Request, db: Session = Depends(get_db)):
    admin_aenderung(db, request)
    erwerb = _oder_404(db, erwerb_id)
    daten = payload.model_dump(exclude_unset=True)
    einheit_ids = daten.pop("einheit_ids", None)
    basis_einheit_ids = daten.pop("basis_einheit_ids", None)
    daten.pop("objekte", None)
    if einheit_ids is not None and payload.objekte is not None:
        raise HTTPException(422, "Einheiten entweder ersetzen oder im Assistenten ergänzen.")
    if basis_einheit_ids is not None:
        if payload.objekte is None:
            raise HTTPException(422, "Der geladene Einheitenstand gehört zum Ergänzen von Objekten und Einheiten.")
        if set(basis_einheit_ids) != {e.id for e in erwerb.einheiten}:
            raise HTTPException(409, "Die zugeordneten Einheiten wurden inzwischen geändert. Bitte den aktuellen Erwerb öffnen.")
    if any(feld in daten and daten[feld] is None for feld in ("datum", "kaufpreis", "datum_vorlaeufig")):
        raise HTTPException(422, "Übergang, Kennzeichnung und Kaufpreis dürfen nicht leer sein.")
    daten.pop("nebenkosten_positionen", None)
    if "arbeitshilfe" in daten:
        daten["arbeitshilfe"] = _arbeitshilfe(daten["arbeitshilfe"])
    if "art" in daten and daten["art"] is None:
        daten.pop("art")
    try:
        for feld, wert in daten.items():
            setattr(erwerb, feld, wert)
        if einheit_ids is not None:
            _einheiten_zuordnen(db, erwerb, einheit_ids)
        if payload.objekte is not None:
            _assistent_einheiten_setzen(db, erwerb, payload.objekte)
        if payload.nebenkosten_positionen is not None:
            positionen_abgleichen(db, erwerb, [p.model_dump() for p in payload.nebenkosten_positionen])
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(erwerb)
    return _lesen(erwerb, db)


@router.delete("/{erwerb_id}", dependencies=[nur_admin], status_code=204)
def loeschen(erwerb_id: int, request: Request, db: Session = Depends(get_db)):
    """Nur möglich, wenn keine Einheit und kein Darlehen mehr daran hängt (sonst 409)."""
    admin_aenderung(db, request)
    erwerb = _oder_404(db, erwerb_id)
    if erwerb.einheiten:
        raise HTTPException(status_code=409, detail="Löschen nicht möglich: Dem Erwerb sind noch Einheiten zugeordnet.")
    bz.loeschen_verhindern(db, erwerb_id=erwerb_id)
    dokumente_service.loeschen_verhindern_wenn_dokumente(db, "erwerb", erwerb_id)
    db.delete(erwerb)
    commit_or_rollback(db)
