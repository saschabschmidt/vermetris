"""Mietkonditionen anlegen, ändern und löschen – mit Prüfung der Gültigkeitszeiträume.

Regeln (Plan-Schritt 2.1):
- gueltig_bis liegt nicht vor gueltig_ab
- mindestens ein Betrag ist gesetzt, keiner ist negativ
- die Kondition liegt innerhalb der Vertragslaufzeit
- Konditionen desselben Vertrags überlappen sich nicht

Verletzungen ergeben HTTP 422 mit einer verständlichen Meldung.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import NoReturn, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Mietvertrag
from app.models_extensions import Dokument, Mietkondition

BETRAGSFELDER = ("kaltmiete", "nk_vorauszahlung", "stellplatzmiete")


def _fehler(meldung: str) -> NoReturn:
    raise HTTPException(status_code=422, detail=meldung)


def _datum(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def _ueberlappt(ab1: date, bis1: Optional[date], ab2: date, bis2: Optional[date]) -> bool:
    return (bis2 is None or ab1 <= bis2) and (bis1 is None or ab2 <= bis1)


def vertrag_oder_404(db: Session, vertrag_id: int) -> Mietvertrag:
    vertrag = db.get(Mietvertrag, vertrag_id)
    if vertrag is None:
        raise HTTPException(status_code=404, detail="Mietvertrag nicht gefunden")
    return vertrag


def kondition_oder_404(db: Session, kondition_id: int) -> Mietkondition:
    kondition = db.get(Mietkondition, kondition_id)
    if kondition is None:
        raise HTTPException(status_code=404, detail="Mietkondition nicht gefunden")
    return kondition


def konditionen_des_vertrags(db: Session, vertrag_id: int) -> list[Mietkondition]:
    return (
        db.query(Mietkondition)
        .filter(Mietkondition.mietvertrag_id == vertrag_id)
        .order_by(Mietkondition.gueltig_ab)
        .all()
    )


def _pruefen(
    db: Session,
    vertrag: Mietvertrag,
    werte: dict,
    ignoriere_id: Optional[int] = None,
    vorherige_beenden: bool = False,
) -> Optional[Mietkondition]:
    """Prüft die Werte; gibt ggf. die unbefristete Vorgängerin zurück, die beendet werden soll."""
    ab: date = werte["gueltig_ab"]
    bis: Optional[date] = werte.get("gueltig_bis")

    if bis is not None and bis < ab:
        _fehler(f"„Gültig bis“ ({_datum(bis)}) liegt vor „Gültig ab“ ({_datum(ab)}).")

    betraege = [werte.get(feld) for feld in BETRAGSFELDER]
    if all(b is None for b in betraege):
        _fehler("Mindestens ein Betrag (Kaltmiete, NK-Vorauszahlung oder Stellplatz) muss angegeben sein.")
    if any(b is not None and b < 0 for b in betraege):
        _fehler("Beträge dürfen nicht negativ sein.")

    dokument_id = werte.get("dokument_id")
    if dokument_id is not None:
        dok = db.get(Dokument, dokument_id)
        if dok is None or dok.geloescht_am is not None or dok.objekt_typ != "mietvertrag" or dok.objekt_id != vertrag.id:
            _fehler("Der Beleg muss ein Dokument dieses Mietvertrags sein.")

    if ab < vertrag.startdatum:
        _fehler(f"Die Kondition beginnt vor dem Vertragsbeginn ({_datum(vertrag.startdatum)}).")
    if vertrag.enddatum is not None:
        if ab > vertrag.enddatum:
            _fehler(f"Die Kondition beginnt nach dem Vertragsende ({_datum(vertrag.enddatum)}).")
        if bis is not None and bis > vertrag.enddatum:
            _fehler(f"Die Kondition endet nach dem Vertragsende ({_datum(vertrag.enddatum)}).")

    zu_beenden: Optional[Mietkondition] = None
    for andere in konditionen_des_vertrags(db, vertrag.id):
        if ignoriere_id is not None and andere.id == ignoriere_id:
            continue
        if not _ueberlappt(ab, bis, andere.gueltig_ab, andere.gueltig_bis):
            continue
        if vorherige_beenden and andere.gueltig_bis is None and andere.gueltig_ab < ab:
            zu_beenden = andere
            continue
        zeitraum = (
            f"bis {_datum(andere.gueltig_bis)}" if andere.gueltig_bis is not None else "unbefristet"
        )
        _fehler(
            f"Überschneidet sich mit der Kondition ab {_datum(andere.gueltig_ab)} ({zeitraum}). "
            "Zeiträume der Konditionen eines Vertrags dürfen sich nicht überlappen."
        )
    return zu_beenden


def anlegen(db: Session, werte: dict, vorherige_beenden: bool = False) -> Mietkondition:
    """Legt eine Kondition an.

    Mit vorherige_beenden=True wird eine überlappende, unbefristete Vorgängerin
    zum Vortag der neuen Kondition beendet (ausdrücklich angefordert, nie still).
    """
    vertrag = vertrag_oder_404(db, werte["mietvertrag_id"])
    vorgaengerin = _pruefen(db, vertrag, werte, vorherige_beenden=vorherige_beenden)
    if vorgaengerin is not None:
        vorgaengerin.gueltig_bis = werte["gueltig_ab"] - timedelta(days=1)
    kondition = Mietkondition(**werte)
    db.add(kondition)
    db.commit()
    db.refresh(kondition)
    return kondition


def aendern(db: Session, kondition: Mietkondition, aenderungen: dict) -> Mietkondition:
    werte = {
        "mietvertrag_id": kondition.mietvertrag_id,
        "gueltig_ab": kondition.gueltig_ab,
        "gueltig_bis": kondition.gueltig_bis,
        "kaltmiete": kondition.kaltmiete,
        "nk_vorauszahlung": kondition.nk_vorauszahlung,
        "stellplatzmiete": kondition.stellplatzmiete,
        "kommentar": kondition.kommentar,
        "dokument_id": kondition.dokument_id,
    }
    werte.update(aenderungen)
    vertrag = vertrag_oder_404(db, kondition.mietvertrag_id)
    _pruefen(db, vertrag, werte, ignoriere_id=kondition.id)
    for feld, wert in aenderungen.items():
        setattr(kondition, feld, wert)
    db.commit()
    db.refresh(kondition)
    return kondition


def loeschen(db: Session, kondition: Mietkondition) -> None:
    from app.models import Forderung
    from app.models_betriebskosten import BetriebskostenFassung

    if db.query(BetriebskostenFassung.id).filter_by(kondition_id=kondition.id).first() is not None:
        raise HTTPException(409, "Diese Kondition belegt eine Änderung aus einer Betriebskostenabrechnung.")

    forderungen = db.query(Forderung).filter(Forderung.kondition_id == kondition.id).all()
    if any(f.zuordnungen or f.erlasse or f.betriebskosten_abloesungen for f in forderungen):
        raise HTTPException(status_code=409, detail="Zu Forderungen aus dieser Kondition sind Zahlungen oder Erlasse erfasst. Beende die Kondition über „Gültig bis“.")
    for f in forderungen:
        db.delete(f)
    db.delete(kondition)
    db.commit()


def vorauszahlung_fortschreiben(db: Session, vertrag: Mietvertrag, ab: date, betrag,
                               beleg_id: int, begruendung: str) -> Mietkondition:
    """Teilt die am Stichtag gültige Kondition unter Beibehaltung ihrer übrigen Beträge."""
    vorher = next((k for k in konditionen_des_vertrags(db, vertrag.id)
                   if k.gueltig_ab <= ab and (k.gueltig_bis is None or k.gueltig_bis >= ab)), None)
    if vorher is None:
        _fehler("Zum Wirksamkeitsdatum fehlt eine Mietkondition.")
    if vorher.gueltig_ab == ab:
        _fehler("Zu diesem Datum beginnt schon eine Kondition. Bitte den gleichzeitigen Konditionswechsel dort prüfen.")
    werte = {
        "mietvertrag_id": vertrag.id, "gueltig_ab": ab, "gueltig_bis": vorher.gueltig_bis,
        "kaltmiete": vorher.kaltmiete, "stellplatzmiete": vorher.stellplatzmiete,
        "nk_vorauszahlung": betrag, "dokument_id": beleg_id, "kommentar": begruendung,
    }
    _pruefen(db, vertrag, werte, ignoriere_id=vorher.id)
    vorher.gueltig_bis = ab - timedelta(days=1)
    neu = Mietkondition(**werte)
    vertrag.konditionen.append(neu)
    db.flush()
    return neu
