"""Rücklagen und Bewirtschaftungsübersicht."""
from datetime import date
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.geld import auf_cent
from app.models import Ausgabe, Einheit, Immobilie, Ruecklage, RuecklageBewegung, RuecklageStufe
from app.models_extensions import BankZuordnung
from app.schemas import Bewirtschaftung, RuecklageBewegungIn, RuecklageBewegungRead, RuecklageIn, RuecklageRead, RuecklageStufeIn
from app.services import uebersicht
from app.services.bankzuordnung import loeschen_verhindern
from app.services.mietkonto import NULL, fmt_euro, monatserster
from app.services.ruecklagen import bestand, bewegungen_im_zeitraum, flaeche_funktion, flaeche_hinweise, hinweise, kaltmiete_funktion, satz_im_monat, zufuehrung, zufuehrung_im_monat

from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_bestand import aktuelle_objekte, aktuelle_eigene_einheiten_ids
from app.zugriff_ruecklagen import sichtbare_ruecklagenbewegungen
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(tags=["ruecklagen"])


def lesen(db: Session, r: Ruecklage, stichtag: date) -> dict:
    kaltmiete = kaltmiete_funktion(db, r.immobilie_id, r.einheit_id)
    flaeche = flaeche_funktion(db, r.immobilie_id, r.einheit_id)
    monat = monatserster(stichtag)
    wert = bestand(r, stichtag, kaltmiete, flaeche)
    art, satz = satz_im_monat(r, monat)
    daten = {k: getattr(r, k) for k in RuecklageIn.model_fields}
    entnahmen, einlagen = bewegungen_im_zeitraum(r, date.min, stichtag)
    aus_bank: dict[int | None, int] = {b: u for b, u in db.query(BankZuordnung.ruecklage_bewegung_id, BankZuordnung.bankumsatz_id).filter(
        BankZuordnung.ruecklage_bewegung_id.in_([b.id for b in r.bewegungen]), BankZuordnung.status == "bestaetigt")}
    bewegungen = [RuecklageBewegungRead.model_validate(b).model_copy(update={"bankumsatz_id": aus_bank.get(b.id)}) for b in r.bewegungen]
    daten.update(
        id=r.id, bewegungen=bewegungen, stufen=r.stufen, aktuell_art=art, aktuell_wert=float(satz), bestand=float(wert), stichtag=stichtag,
        hinweise=hinweise(r, wert) + (flaeche_hinweise(db, r.immobilie_id, monat, r.einheit_id) if art == "flaeche" else []),
        zufuehrung_aktuell=float(zufuehrung_im_monat(r, monat, kaltmiete, flaeche)),
        zufuehrung_gesamt=float(zufuehrung(r, r.beginn, stichtag, kaltmiete, flaeche)),
        einlagen_gesamt=float(einlagen), entnahmen_gesamt=float(entnahmen),
        flaeche_aktuell=float(flaeche(monat)) if art == "flaeche" else None,
    )
    return daten


def _hole(db: Session, ruecklage_id: int) -> Ruecklage:
    r = db.get(Ruecklage, ruecklage_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Rücklage nicht gefunden")
    return r


def _satz_pruefen(art: str, wert: float) -> None:
    if art == "prozent" and wert > 100:
        raise HTTPException(status_code=422, detail="Mehr als 100 % der Miete ist nicht möglich.")
    if art == "flaeche" and wert > 1000:
        raise HTTPException(status_code=422, detail="Mehr als 1.000 € je m² und Jahr ist nicht möglich.")


def _pruefen(db: Session, payload: RuecklageIn) -> None:
    if db.get(Immobilie, payload.immobilie_id) is None:
        raise HTTPException(status_code=422, detail="Objekt nicht gefunden")
    if payload.einheit_id is not None:
        e = db.get(Einheit, payload.einheit_id)
        if e is None or e.immobilie_id != payload.immobilie_id:
            raise HTTPException(status_code=422, detail="Die Einheit gehört nicht zu diesem Objekt.")
    if payload.ende and payload.ende < payload.beginn:
        raise HTTPException(status_code=422, detail="Das Ende liegt vor dem Beginn.")
    _satz_pruefen(payload.zufuehrung_art, payload.zufuehrung_wert)


class EigeneRuecklagenbewegung(BaseModel):
    id: int
    ruecklage_id: int
    immobilie_id: int
    objekt: str | None
    einheit_id: int | None
    einheit: str | None
    datum: date
    typ: Literal["einlage", "entnahme", "korrektur"]
    betrag: Decimal


@router.get("/ruecklagen/eigene-bewegungen", dependencies=[eigentuemer_lesen], response_model=list[EigeneRuecklagenbewegung])
def eigene_bewegungen(
    request: Request, von: date, bis: date, immobilie_id: int | None = None, einheit_id: int | None = None, db: Session = Depends(get_db),
):
    if von > bis or bis > zeitbasis.heute():
        raise HTTPException(422, "Der Zeitraum muss geordnet sein und spätestens heute enden.")
    benutzer_id = eigentuemer_benutzer_id(request)
    q = sichtbare_ruecklagenbewegungen(db, benutzer_id, aktuelle_objekte(request), aktuelle_eigene_einheiten_ids(benutzer_id), von, bis)
    if immobilie_id is not None:
        q = q.where(RuecklageBewegung.ursprungsobjekt_id == immobilie_id)
    if einheit_id is not None:
        q = q.where(RuecklageBewegung.ursprungseinheit_id == einheit_id)
    return db.execute(q.order_by(RuecklageBewegung.datum.desc(), RuecklageBewegung.id.desc())).mappings().all()


@router.get("/ruecklagen", dependencies=[nur_admin], response_model=List[RuecklageRead])
def liste(immobilie_id: Optional[int] = None, einheit_id: Optional[int] = None, stichtag: Optional[date] = None, db: Session = Depends(get_db)):
    q = db.query(Ruecklage).order_by(Ruecklage.immobilie_id, Ruecklage.einheit_id, Ruecklage.id)
    if immobilie_id is not None:
        q = q.filter(Ruecklage.immobilie_id == immobilie_id)
    if einheit_id is not None:
        q = q.filter(Ruecklage.einheit_id == einheit_id)
    return [lesen(db, r, stichtag or zeitbasis.heute()) for r in q]


@router.post("/ruecklagen", dependencies=[nur_admin], response_model=RuecklageRead, status_code=201)
def anlegen(payload: RuecklageIn, db: Session = Depends(get_db)):
    _pruefen(db, payload)
    r = Ruecklage(**payload.model_dump())
    db.add(r)
    db.commit()
    db.refresh(r)
    return lesen(db, r, zeitbasis.heute())


@router.put("/ruecklagen/{ruecklage_id}", dependencies=[nur_admin], response_model=RuecklageRead)
def aendern(ruecklage_id: int, payload: RuecklageIn, db: Session = Depends(get_db)):
    r = _hole(db, ruecklage_id)
    _pruefen(db, payload)
    # Das tatsächlich gespeicherte Paar prüfen: ein ausgelassenes Einheitsfeld übernimmt
    # den bisherigen Bezug, der dann zum neuen Objekt passen muss.
    effektiv_einheit = payload.einheit_id if "einheit_id" in payload.model_fields_set else r.einheit_id
    if effektiv_einheit is not None:
        e = db.get(Einheit, effektiv_einheit)
        if e is None or e.immobilie_id != payload.immobilie_id:
            raise HTTPException(status_code=422, detail="Die Einheit gehört nicht zu diesem Objekt.")
    if payload.immobilie_id != r.immobilie_id and any(b.ausgabe_id for b in r.bewegungen):
        raise HTTPException(status_code=409, detail="Die Rücklage hat Entnahmen mit Rechnungen dieses Objekts; das Objekt kann nicht gewechselt werden.")
    for s in r.stufen:
        _stufe_im_zeitraum(s.gueltig_ab, payload.beginn, payload.ende)
    for k, v in payload.model_dump().items():
        if k == "einheit_id" and "einheit_id" not in payload.model_fields_set:
            continue  # ausgelassenes Einheitsfeld löscht einen gespeicherten Bezug nicht
        setattr(r, k, v)
    db.commit()
    db.refresh(r)
    return lesen(db, r, zeitbasis.heute())


def _stufe_im_zeitraum(ab: date, beginn: date, ende: Optional[date]) -> None:
    if ab <= monatserster(beginn):
        raise HTTPException(status_code=422, detail="Eine geänderte Zuführung muss nach dem Monat des Beginns liegen.")
    if ende and ab > ende:
        raise HTTPException(status_code=422, detail="Eine geänderte Zuführung muss vor dem Ende der Rücklage liegen.")


@router.post("/ruecklagen/{ruecklage_id}/stufen", dependencies=[nur_admin], response_model=RuecklageRead, status_code=201)
def stufe_anlegen(ruecklage_id: int, payload: RuecklageStufeIn, db: Session = Depends(get_db)):
    r = _hole(db, ruecklage_id)
    ab = monatserster(payload.gueltig_ab)
    _stufe_im_zeitraum(ab, r.beginn, r.ende)
    _satz_pruefen(payload.zufuehrung_art, payload.zufuehrung_wert)
    if any(s.gueltig_ab == ab for s in r.stufen):
        raise HTTPException(status_code=409, detail="Ab diesem Monat ist schon eine geänderte Zuführung erfasst. Bitte diese zuerst löschen.")
    db.add(RuecklageStufe(ruecklage_id=r.id, gueltig_ab=ab, zufuehrung_art=payload.zufuehrung_art, zufuehrung_wert=payload.zufuehrung_wert))
    db.commit()
    db.refresh(r)
    return lesen(db, r, zeitbasis.heute())


@router.delete("/ruecklagen/stufen/{stufe_id}", dependencies=[nur_admin], status_code=204)
def stufe_loeschen(stufe_id: int, db: Session = Depends(get_db)):
    s = db.get(RuecklageStufe, stufe_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Geänderte Zuführung nicht gefunden")
    db.delete(s)
    db.commit()


@router.delete("/ruecklagen/{ruecklage_id}", dependencies=[nur_admin], status_code=204)
def loeschen(ruecklage_id: int, db: Session = Depends(get_db)):
    r = _hole(db, ruecklage_id)
    if r.bewegungen:
        raise HTTPException(status_code=409, detail="Die Rücklage hat Bewegungen. Bitte zuerst die Bewegungen löschen.")
    db.delete(r)
    db.commit()


def _bewegung_pruefen(db: Session, r: Ruecklage, payload: RuecklageBewegungIn) -> None:
    if payload.typ in ("entnahme", "einlage") and auf_cent(payload.betrag) <= 0:
        raise HTTPException(status_code=422, detail="Entnahmen und Einlagen werden positiv erfasst.")
    if payload.typ == "korrektur" and auf_cent(payload.betrag) == 0:
        raise HTTPException(status_code=422, detail="Eine Korrektur braucht einen Betrag.")
    if payload.ausgabe_id is not None:
        if payload.typ != "entnahme":
            raise HTTPException(status_code=422, detail="Nur Entnahmen können mit einer Rechnung verknüpft werden.")
        a = db.get(Ausgabe, payload.ausgabe_id)
        if a is None or a.immobilie_id != r.immobilie_id:
            raise HTTPException(status_code=422, detail="Die Rechnung gehört nicht zum Objekt dieser Rücklage.")
        if r.einheit_id is not None and a.einheit_id != r.einheit_id:
            raise HTTPException(status_code=422, detail="Die Rechnung gehört nicht zur Einheit dieser Rücklage.")
        # Über alle Töpfe hinweg höchstens der Zahlbetrag, sonst wäre dieselbe Rechnung doppelt entnommen.
        summe = sum((auf_cent(p.betrag) for p in a.positionen), NULL)
        entnommen = sum((auf_cent(b.betrag) for b in db.query(RuecklageBewegung).filter(RuecklageBewegung.ausgabe_id == a.id)), NULL)
        if entnommen + auf_cent(payload.betrag) > summe:
            raise HTTPException(status_code=422, detail=(
                f"Die Entnahme übersteigt die Rechnung: Von {fmt_euro(summe)} sind noch {fmt_euro(max(summe - entnommen, NULL))} offen."))


@router.post("/ruecklagen/{ruecklage_id}/bewegungen", dependencies=[nur_admin], response_model=RuecklageBewegungRead, status_code=201)
def bewegung_anlegen(ruecklage_id: int, payload: RuecklageBewegungIn, db: Session = Depends(get_db)):
    r = _hole(db, ruecklage_id)
    _bewegung_pruefen(db, r, payload)
    b = RuecklageBewegung(
        ruecklage_id=r.id, ursprungsobjekt_id=r.immobilie_id, ursprungseinheit_id=r.einheit_id, ursprungsausgabe_id=payload.ausgabe_id,
        **payload.model_dump(),
    )
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


@router.delete("/ruecklagen/bewegungen/{bewegung_id}", dependencies=[nur_admin], status_code=204)
def bewegung_loeschen(bewegung_id: int, db: Session = Depends(get_db)):
    b = db.get(RuecklageBewegung, bewegung_id)
    if b is None:
        raise HTTPException(status_code=404, detail="Bewegung nicht gefunden")
    loeschen_verhindern(db, ruecklage_bewegung_id=b.id)
    db.delete(b)
    db.commit()


@router.get("/bewirtschaftung/uebersicht", dependencies=[nur_admin], response_model=Bewirtschaftung, tags=["bewirtschaftung"])
def uebersicht_lesen(jahr: Optional[int] = None, immobilie_id: Optional[int] = None, db: Session = Depends(get_db)):
    heute = zeitbasis.heute()
    return uebersicht.portfolio(db, jahr or heute.year, heute, immobilie_id)
