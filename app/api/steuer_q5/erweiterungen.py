"""Typisierte Eingaben, keine implizite Bestätigung."""
from datetime import date
from decimal import Decimal
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Einheit, Erwerb
from app.models_extensions import EigentumsAnteil
from app.models_q5 import (
    SteuerKorrekturbezug, SteuerBeteiligung, SteuerKreisEinheit,
    SteuerAfATranche, SteuerErhaltungsverteilung, SteuerSonderposten,
    SteuerSonderzuordnung, SteuerVerfahren,
)
from app.services import q5
from app.services.q5 import afa as _svc_afa
from app.services.q5 import daten as _svc_daten
from app.services.q5 import fingerprint as _svc_fingerprint
from app.services.q5 import kreis as _svc_kreis
from app.services.q5 import quellen as _svc_quellen
from app.services.q5 import regeln as _svc_regeln
from app.services.q5 import zurechnung as _svc_zurechnung
from app.services.q5.regeln import ueberschneidet
from .gemeinsam import (
    Eingabe,
    _fehler,
    _beginn,
    _kreis,
    _beleg,
    _begruendung,
    _person,
    _lesen,
    _schreiben,
    _deaktivieren,
)


from app.zugriff import nur_admin

router = APIRouter(prefix="/steuer/q5", tags=["steuer-q5"])


class Belegt(Eingabe):
    begruendung: str = Field(min_length=1, max_length=5000)
    dokument_id: int = Field(gt=0)
    bestaetigt: bool = False
    aktiv: bool = True


class SonderpostenIn(Belegt):
    kreis_id: int = Field(gt=0)
    eigentuemer_id: int = Field(gt=0)
    jahr: int = Field(ge=1900, le=2200)
    datum: date
    betrag: Decimal = Field(max_digits=12, decimal_places=2)
    rolle: Literal["sonderwerbungskosten", "sondereinnahme"]
    kategorie: str = Field(min_length=1, max_length=200)
    keine_dublette: bool = False


class SonderzuordnungIn(Belegt):
    kreis_id: int = Field(gt=0)
    eigentuemer_id: int = Field(gt=0)
    jahr: int = Field(ge=1900, le=2200)
    ausgabe_position_id: int | None = Field(default=None, gt=0)
    zahlung_id: int | None = Field(default=None, gt=0)
    betrag: Decimal = Field(max_digits=12, decimal_places=2)
    rolle: Literal["sonderwerbungskosten", "sondereinnahme", "nicht_abziehbar"]


class TrancheIn(Belegt):
    kreis_id: int = Field(gt=0)
    eigentuemer_id: int = Field(gt=0)
    einheit_id: int = Field(gt=0)
    erwerb_id: int | None = Field(default=None, gt=0)
    art: Literal["entgeltlich", "fortgefuehrt"]
    gruppe: str | None = Field(default=None, max_length=100)
    basis: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    satz: Decimal
    beginn: date
    ende: date | None = None
    bisherige_afa: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    ergaenzung: bool = False


class VerteilungIn(Eingabe):
    ausgabe_position_id: int = Field(gt=0)
    jahre: int = Field(ge=2, le=5)
    erstes_jahr: int = Field(ge=1900, le=2200)
    wohnzwecke_bestaetigt: bool = False
    begruendung: str = Field(min_length=1, max_length=5000)
    dokument_id: int | None = Field(default=None, gt=0)
    bestaetigt: bool = False
    aktiv: bool = True


def _sonderposten(db, p, ident=None):
    _beginn(db)
    _begruendung(p)
    _person(db, p.kreis_id, p.eigentuemer_id, p.jahr)
    _beleg(db, p.dokument_id)
    # Eigene Sonderposten sind positive Beträge; die Rolle bestimmt das Vorzeichen im Ergebnis.
    # Korrekturen/Erstattungen als negative Sonderposten laufen über die Storno-Historie.
    if p.datum.year != p.jahr or p.betrag <= 0:
        _fehler("Zahlungsdatum muss im Steuerjahr liegen; Betrag muss positiv sein.")
    if p.kategorie in {"kaution", "tilgung"} or (p.rolle == "sonderwerbungskosten" and not _svc_quellen.abziehbar(p.kategorie)):
        _fehler("Kategorie nicht als Sonderposten zulässig.")
    return _schreiben(db, SteuerSonderposten, p.model_dump(), ident)


def _zuordnung(db, p, ident=None):
    _beginn(db)
    _begruendung(p)
    _person(db, p.kreis_id, p.eigentuemer_id, p.jahr)
    _beleg(db, p.dokument_id)
    if (p.ausgabe_position_id is None) == (p.zahlung_id is None):
        _fehler("Genau eine AusgabePosition oder Zahlung wählen.")
    art = "ausgabe_position" if p.ausgabe_position_id is not None else "zahlung"
    qid = p.ausgabe_position_id or p.zahlung_id
    q = _svc_quellen.buchungsquelle(db, art, qid)
    if not q or not q["datum"] or _svc_quellen.steuerjahr(db, art, qid, q) != p.jahr or q.get("mehrdeutig") or (q["jahreswechsel"] and q["datum"].year == p.jahr):
        _fehler("Quelle fehlt, gehört nicht eindeutig zum Steuerjahr oder ist ungeklärt.")
    if (art == "zahlung" and (q["kategorie"] not in {"miete", "sonstiges"} or p.rolle != "sondereinnahme")) or (art == "ausgabe_position" and p.rolle == "sondereinnahme"):
        _fehler("Rolle passt nicht zur Quelle; Kautionen sind ausgeschlossen.")
    if p.rolle == "sonderwerbungskosten" and (not q["abziehbar"] or not q["nachweis"]):
        _fehler("Nicht abziehbare Position oder fehlender tatsächlicher Zinsnachweis.")
    if db.query(SteuerKorrekturbezug).filter_by(quellart=art, quell_id=qid, aktiv=True).first():
        _fehler("Sonderzuordnung und negativer Korrekturbezug derselben Quelle nicht kombinierbar.")
    c = _svc_regeln.cent_quelle(p.betrag)
    verfuegbar = _svc_zurechnung.kreisanteil(db, q, p.kreis_id, p.jahr)
    if not c or c * verfuegbar <= 0:
        _fehler("Betrag oder Vorzeichen unzulässig; Quelle gehört nicht zum Kreis.")
    andere = [z for z in db.query(SteuerSonderzuordnung).filter_by(quellart=art, quell_id=qid, aktiv=True) if z.id != ident]
    if abs(c) + sum(abs(_svc_regeln.cent_quelle(z.betrag)) for z in andere) > abs(q["betrag"]) or abs(c) + sum(abs(_svc_regeln.cent_quelle(z.betrag)) for z in andere if z.kreis_id == p.kreis_id) > abs(verfuegbar):
        _fehler("Aktive Zuordnungen überschreiten Quellbetrag oder Kreisanteil.")
    if art == "ausgabe_position" and db.query(SteuerErhaltungsverteilung).filter_by(ausgabe_position_id=qid, aktiv=True).first():
        _fehler("Für diese Quelle ist bereits eine § 82b-Verteilung aktiv.")
    daten = p.model_dump() | {"quellart": art, "quell_id": qid, "quelle_snapshot": _svc_fingerprint.snapshot(q)}
    return _schreiben(db, SteuerSonderzuordnung, daten, ident)


def _tranche(db, p, ident=None):
    _beginn(db)
    _begruendung(p)
    _beleg(db, p.dokument_id)
    # AfA-Beginn darf vor dem Kreisbeginn liegen, etwa fortgeführte Altbestände.
    k = _kreis(db, p.kreis_id)
    if p.satz not in (Decimal("2"), Decimal("2.5"), Decimal("3")):
        _fehler("Nur lineare AfA mit 2, 2,5 oder 3 Prozent unterstützt.")
    if not 1900 <= p.beginn.year <= 2200 or (p.ende and not 1900 <= p.ende.year <= 2200):
        _fehler("AfA-Zeitraum außerhalb des unterstützten Zeitraums.")
    if p.ende and p.ende < p.beginn:
        _fehler("AfA-Ende vor Beginn.")
    if (p.art == "fortgefuehrt" and (p.bisherige_afa is None or p.bisherige_afa > p.basis)) or (p.art == "entgeltlich" and p.bisherige_afa is not None):
        _fehler("Bisherige AfA nur bei Fortführung und höchstens in Höhe der Basis.")
    if p.ergaenzung != (k.rechtsform in _svc_regeln.GESELLSCHAFTEN) or (p.ergaenzung and p.art != "entgeltlich") or k.rechtsform not in _svc_regeln.DIREKT | _svc_regeln.GESELLSCHAFTEN:
        _fehler("Tranche passt nicht zur Rechtsform; Ergänzung nur entgeltlich bei Gesellschaft.")
    if p.ergaenzung and p.gruppe:
        _fehler("Teilentgeltliche Ergänzungsfälle werden nicht unterstützt.")

    links = [l for l in db.query(SteuerKreisEinheit).filter_by(kreis_id=k.id, einheit_id=p.einheit_id)
             if ueberschneidet(l.gueltig_ab, l.gueltig_bis, p.beginn, p.ende)]
    ps = [b for b in db.query(SteuerBeteiligung).filter_by(kreis_id=k.id, eigentuemer_id=p.eigentuemer_id)
          if ueberschneidet(b.gueltig_ab, b.gueltig_bis, p.beginn, p.ende)]
    if not links or not ps or any(l.selbstgenutzt for l in links):
        _fehler("Einheit und Beteiligter müssen dem Kreis im Zeitraum angehören.")
    if any(l.afa_status != ("gemeinsam" if p.ergaenzung else "ungeklaert") for l in links):
        _fehler("Keine Mischung individueller und gemeinsamer/Null-AfA ohne Ergänzungsfall.")
    if p.erwerb_id:
        e = db.get(Erwerb, p.erwerb_id)
        u = db.get(Einheit, p.einheit_id)
        bezug = db.query(EigentumsAnteil).filter_by(einheit_id=p.einheit_id, eigentuemer_id=p.eigentuemer_id, erwerb_id=p.erwerb_id).first()
        if e is None or (u.erwerb_id != e.id and bezug is None):
            _fehler("Erwerb gehört nicht zur Einheit oder zum belegten Anteilserwerb.")
    for t in db.query(SteuerAfATranche).filter_by(kreis_id=k.id, eigentuemer_id=p.eigentuemer_id, einheit_id=p.einheit_id, aktiv=True):
        if t.id == ident or not ueberschneidet(t.beginn, t.ende, p.beginn, p.ende):
            continue
        # Überlappung nur für die ausdrücklich gepaarte teilentgeltliche Übertragung.
        if t.art == p.art or not p.gruppe or t.gruppe != p.gruppe:
            _fehler("Überlappende AfA-Tranchen.")
    return _schreiben(db, SteuerAfATranche, p.model_dump(), ident)


def _verteilung(db, p, ident=None):
    _beginn(db)
    _begruendung(p)
    _beleg(db, p.dokument_id)
    q = _svc_quellen.buchungsquelle(db, "ausgabe_position", p.ausgabe_position_id)
    if not q or not q["datum"] or q["datum"].year != p.erstes_jahr or q["kategorie"] != "instandhaltung" or q["betrag"] <= 0:
        _fehler("§ 82b nur für bezahlte positive Instandhaltung im Zahlungsjahr.")
    if p.bestaetigt and not p.wohnzwecke_bestaetigt:
        _fehler("Wohnzwecke und Privatvermögen ausdrücklich bestätigen.")
    if db.query(SteuerSonderzuordnung).filter_by(ausgabe_position_id=p.ausgabe_position_id, aktiv=True).first():
        _fehler("Sonderzuordnung und § 82b derselben Quelle nicht kombinierbar.")
    if _svc_quellen.jahreskorrekturzeile(db, "ausgabe_position", p.ausgabe_position_id):
        _fehler("§ 11 und § 82b derselben Quelle nicht kombinierbar.")
    alt = db.query(SteuerErhaltungsverteilung).filter_by(ausgabe_position_id=p.ausgabe_position_id).first()
    if alt and alt.id != ident:
        _fehler("Verteilung bereits vorhanden; vorhandenen Datensatz bearbeiten.")
    kreise = _svc_zurechnung.verteilungs_scope(db, q, p.erstes_jahr)
    if p.bestaetigt and not kreise:
        _fehler("Bestätigte Verteilung benötigt eindeutigen Kreis und vollständigen Objektkostenschlüssel im Zahlungsjahr.")
    if alt:
        bisher = json.loads(alt.kreis_snapshot)
        if bisher and _svc_fingerprint.snapshot({k: v["scope"] for k, v in bisher.items()}) != _svc_fingerprint.snapshot({k: v["scope"] for k, v in kreise.items()}):
            _fehler("Beteiligten-/Kreiswechsel während § 82b-Verteilung: Restabzug wird noch nicht unterstützt.")
    return _schreiben(db, SteuerErhaltungsverteilung, p.model_dump() | {"quell_id": p.ausgabe_position_id, "kreis_snapshot": _svc_fingerprint.snapshot(kreise),
                      "quelle_snapshot": _svc_fingerprint.snapshot(q), "immobilie_id": q["immobilie_id"], "einheit_id": q["einheit_id"]}, ident)


@router.get("/sonderposten", dependencies=[nur_admin])
def sonderposten_liste(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    _kreis(db, kreis_id)
    return [_lesen(z) for z in db.query(SteuerSonderposten).filter_by(kreis_id=kreis_id, jahr=jahr).order_by(SteuerSonderposten.id)]


@router.post("/sonderposten", dependencies=[nur_admin], status_code=201)
def sonderposten_anlegen(p: SonderpostenIn, db: Session = Depends(get_db)):
    return _sonderposten(db, p)


@router.put("/sonderposten/{ident}", dependencies=[nur_admin])
def sonderposten_aendern(ident: int, p: SonderpostenIn, db: Session = Depends(get_db)):
    return _sonderposten(db, p, ident)


@router.delete("/sonderposten/{ident}", dependencies=[nur_admin])
def sonderposten_deaktivieren(ident: int, db: Session = Depends(get_db)):
    return _deaktivieren(db, SteuerSonderposten, ident)


@router.get("/sonderzuordnungen", dependencies=[nur_admin])
def sonderzuordnungen_liste(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    _kreis(db, kreis_id)
    return [_lesen(z) for z in db.query(SteuerSonderzuordnung).filter_by(kreis_id=kreis_id, jahr=jahr).order_by(SteuerSonderzuordnung.id)]


@router.post("/sonderzuordnungen", dependencies=[nur_admin], status_code=201)
def sonderzuordnung_anlegen(p: SonderzuordnungIn, db: Session = Depends(get_db)):
    return _zuordnung(db, p)


@router.put("/sonderzuordnungen/{ident}", dependencies=[nur_admin])
def sonderzuordnung_aendern(ident: int, p: SonderzuordnungIn, db: Session = Depends(get_db)):
    return _zuordnung(db, p, ident)


@router.delete("/sonderzuordnungen/{ident}", dependencies=[nur_admin])
def sonderzuordnung_deaktivieren(ident: int, db: Session = Depends(get_db)):
    return _deaktivieren(db, SteuerSonderzuordnung, ident)


@router.get("/afa-tranchen", dependencies=[nur_admin])
def tranchen_liste(kreis_id: int, db: Session = Depends(get_db)):
    _kreis(db, kreis_id)
    return [_lesen(z) for z in db.query(SteuerAfATranche).filter_by(kreis_id=kreis_id).order_by(SteuerAfATranche.id)]


@router.get("/afa-tranchen/vorschlaege", dependencies=[nur_admin])
def tranchen_vorschlaege(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    return _svc_afa.tranchen_vorschlaege(db, _kreis(db, kreis_id), jahr)


@router.post("/afa-tranchen", dependencies=[nur_admin], status_code=201)
def tranche_anlegen(p: TrancheIn, db: Session = Depends(get_db)):
    return _tranche(db, p)


@router.put("/afa-tranchen/{ident}", dependencies=[nur_admin])
def tranche_aendern(ident: int, p: TrancheIn, db: Session = Depends(get_db)):
    return _tranche(db, p, ident)


@router.delete("/afa-tranchen/{ident}", dependencies=[nur_admin])
def tranche_deaktivieren(ident: int, db: Session = Depends(get_db)):
    return _deaktivieren(db, SteuerAfATranche, ident)


@router.get("/erhaltungsverteilungen", dependencies=[nur_admin])
def verteilungen_liste(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    k = _kreis(db, kreis_id)
    links, _ = _svc_kreis.scope(db, kreis_id, jahr)
    return [_lesen(v) for v in _svc_daten.erweiterungsdaten(db, k, jahr, links)[3]]


@router.post("/erhaltungsverteilungen", dependencies=[nur_admin], status_code=201)
def verteilung_anlegen(p: VerteilungIn, db: Session = Depends(get_db)):
    return _verteilung(db, p)


@router.put("/erhaltungsverteilungen/{ident}", dependencies=[nur_admin])
def verteilung_aendern(ident: int, p: VerteilungIn, db: Session = Depends(get_db)):
    return _verteilung(db, p, ident)


@router.delete("/erhaltungsverteilungen/{ident}", dependencies=[nur_admin])
def verteilung_deaktivieren(ident: int, db: Session = Depends(get_db)):
    return _deaktivieren(db, SteuerErhaltungsverteilung, ident)
