"""Gemeinsame Eingaben, Validierung und Schreiboperationen der Router zur steuerlichen Zuordnung."""
from decimal import Decimal
from typing import NoReturn

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models_extensions import Dokument
from app.models_q5 import SteuerVerfahren, SteuerZurechnungskreis
from app.services import q5
from app.services.q5.kreis import scope


class Eingabe(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _fehler(meldung: str) -> NoReturn:
    raise HTTPException(status_code=422, detail=meldung)


def _beginn(db: Session) -> None:
    # SQLite-Schreibsperre *vor* der Überlappungs- und Summenprüfung.
    # Die FastAPI-Session ist pro Anfrage frisch. Bei einem bereits begonnenen
    # SQLite-Transaktionskontext (z. B. Test-Fixture) nicht verschachtelt beginnen.
    if db.get_bind().dialect.name == "sqlite":
        # Ein SELECT beginnt bei sqlite3 im Legacy-Modus noch keine DB-Transaktion.
        conn = db.connection()
        if not conn.connection.driver_connection.in_transaction:
            conn.execute(text("BEGIN IMMEDIATE"))
    else:
        # Die Anwendung verwendet SQLite; für andere DBs vorhandene Kreise sperren.
        db.query(SteuerZurechnungskreis).with_for_update().all()


def _kreis(db: Session, kid: int) -> SteuerZurechnungskreis:
    k = db.get(SteuerZurechnungskreis, kid)
    if k is None:
        raise HTTPException(status_code=404, detail="Zurechnungskreis nicht gefunden.")
    return k


def _beleg(db: Session, ident: int | None):
    if ident is not None:
        d = db.get(Dokument, ident)
        if d is None or d.geloescht_am is not None:
            _fehler("Beleg nicht vorhanden oder im Papierkorb.")


def _zeitraum(x, kreis=None):
    if x.gueltig_bis is not None and x.gueltig_bis < x.gueltig_ab:
        _fehler("Das Ende liegt vor dem Beginn.")
    if kreis and (x.gueltig_ab < kreis.gueltig_ab or
                  (kreis.gueltig_bis and (x.gueltig_bis is None or x.gueltig_bis > kreis.gueltig_bis))):
        _fehler("Zeitraum liegt außerhalb des Zurechnungskreises.")


def _begruendung(p):
    if not p.begruendung.strip():
        _fehler("Begründung erforderlich.")


def _person(db, kreis_id, eigentuemer_id, jahr, sonder=True):
    k = _kreis(db, kreis_id)
    if q5.gesperrt(k, jahr) or not q5.aktiv(k, jahr):
        _fehler("Kreis im Jahr nicht steuerlich auswertbar.")
    links, ps = scope(db, kreis_id, jahr)
    if eigentuemer_id not in {p.eigentuemer_id for p in ps}:
        _fehler("Person ist im Jahr nicht Beteiligter des Kreises.")
    v = q5.jahreszeile(db, SteuerVerfahren, kreis_id, jahr)
    if sonder and (k.rechtsform == "alleineigentum" or (v and v.status == "einzel")):
        _fehler("Sonderposten und Sonderzuordnungen sind bei Einzelverfahren nicht zulässig.")
    return k, links, ps


def _datensatz(db, modell, ident):
    z = db.get(modell, ident)
    if z is None:
        raise HTTPException(status_code=404, detail="Datensatz der steuerlichen Zuordnung nicht gefunden.")
    return z


def _lesen(z):
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in q5._daten(z).items()}


def _schreiben(db, modell, daten, ident=None):
    if ident is None:
        z = modell(**daten)
        db.add(z)
    else:
        z = _datensatz(db, modell, ident)
        # Keine stille Umbuchung einer historischen Zuordnung auf einen anderen Kreis/Empfänger.
        for feld in ("kreis_id", "eigentuemer_id", "quellart", "quell_id"):
            if feld in daten and getattr(z, feld) != daten[feld]:
                _fehler("Quell- oder Beteiligtenwechsel: alten Eintrag deaktivieren und neuen anlegen.")
        for feld, wert in daten.items():
            setattr(z, feld, wert)
    db.commit()
    return _lesen(z)


def _deaktivieren(db, modell, ident):
    _beginn(db)
    z = _datensatz(db, modell, ident)
    z.aktiv = False
    z.bestaetigt = False
    db.commit()
    return _lesen(z)


def _nachweis(db, p):
    _begruendung(p)
    _beleg(db, p.dokument_id)


def _ersetzen(db,modell,filter_,daten):
    # Alte Bezüge bleiben als inaktive Zeilen im Fingerabdruck.
    for z in db.query(modell).filter_by(**filter_,aktiv=True):
        z.aktiv = False
        z.bestaetigt = False
    z = modell(**daten,aktiv=True)
    db.add(z)
    db.commit()
    return q5._daten(z)
