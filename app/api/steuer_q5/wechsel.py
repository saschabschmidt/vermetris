"""Bestätigte Postenzurechnung, AfA-Abgang und Restereignis."""
from datetime import date
from typing import Literal
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.models_q5 import (
    SteuerPostenzurechnung, SteuerAbschnittsbestaetigung, SteuerAfATranche,
    SteuerAfAAbgang, SteuerErhaltungsverteilung, SteuerErhaltungsereignis,
    SteuerJahrespool,
)
from app.services import q5
from app.services.q5 import daten as _svc_daten
from app.services.q5 import erhaltung as _svc_erhaltung
from app.services.q5 import fingerprint as _svc_fingerprint
from app.services.q5 import kreis as _svc_kreis
from app.services.q5 import quellen as _svc_quellen
from app.services.q5 import regeln as _svc_regeln
from app.services.q5 import zurechnung as _svc_zurechnung
from .gemeinsam import Eingabe, _fehler, _beginn, _kreis, _datensatz, _deaktivieren, _nachweis, _ersetzen


from app.zugriff import nur_admin

router = APIRouter(prefix="/steuer/q5", tags=["steuer-q5"])


class Nachweis(Eingabe):
    begruendung: str = Field(min_length=1,max_length=5000)
    dokument_id: int | None = Field(default=None,gt=0)
    bestaetigt: bool = False


class PostenIn(Nachweis):
    kreis_id: int = Field(gt=0)
    jahr: int = Field(ge=1900,le=2200)
    quellart: Literal["zahlung","zahlung_rest","zahlung_zuordnung","ausgabe_position"]
    quell_id: int = Field(gt=0)
    art: Literal["abschnitt","person","offen"]
    abschnitt_beginn: date | None = None
    eigentuemer_id: int | None = Field(default=None,gt=0)


class AbschnittIn(Eingabe):
    version: str = Field(pattern=r"^[0-9a-f]{64}$")
    bestaetigt: bool


class AbgangIn(Nachweis):
    tranche_id: int = Field(gt=0)
    ende: date
    wahl: Literal["einschliesslich","ausschliesslich"]


class EreignisIn(Nachweis):
    verteilung_id: int = Field(gt=0)
    datum: date
    art: Literal["veraeusserung","betriebsvermoegen","nutzungsende","erbfall","anteilsveraeusserung"]
    erbfall_wahl: Literal["bfh","fortfuehrung"] | None = None
    nachfolger_kreis_id: int | None = Field(default=None,gt=0)


@router.get("/postenzurechnungen", dependencies=[nur_admin])
def posten_liste(kreis_id: int,jahr: int = Query(ge=1900,le=2200),db: Session = Depends(get_db)):
    k = _kreis(db,kreis_id)
    return [q5._daten(z) for z in db.query(SteuerPostenzurechnung).filter_by(kreis_id=k.id,jahr=jahr).order_by(SteuerPostenzurechnung.id)]


@router.post("/postenzurechnungen", dependencies=[nur_admin],status_code=201)
def posten_speichern(p: PostenIn,db: Session = Depends(get_db)):
    _beginn(db)
    _nachweis(db,p)
    k = _kreis(db,p.kreis_id)
    if k.rechtsform not in _svc_regeln.DIREKT or q5.gesperrt(k,p.jahr) or not q5.aktiv(k,p.jahr):
        _fehler("Einzelpostenzurechnung nur bei auswertbaren direkten Formen.")
    if db.query(SteuerJahrespool).filter_by(kreis_id=k.id,jahr=p.jahr,aktiv=True).first():
        _fehler("Jahrespool und Einzelpostenzurechnung schließen sich aus.")
    a = q5.auswertung(db,k,p.jahr)
    kandidat = next((x for x in a.get("abschnittspruefung",{}).get("posten",[]) if x["quellart"] == p.quellart and x["quell_id"] == p.quell_id),None)
    q = _svc_quellen.einzelpostenquelle(db,p.quellart,p.quell_id)
    # Bei §11 liegt das tatsächliche Zahlungsjahr ggf. außerhalb des Zieljahres.
    qart = "ausgabe_position" if p.quellart == "ausgabe_position" else "zahlung"
    qid = p.quell_id if qart == "ausgabe_position" else q.get("zahlung_id") if q else None
    raw = _svc_quellen.buchungsquelle(db,qart,qid) if qid else None
    steuerjahr = _svc_quellen.steuerjahr(db,qart,qid,raw) if raw else None
    if not kandidat or not q or q.get("mehrdeutig") or steuerjahr != p.jahr or q["betrag"] == 0:
        _fehler(_svc_quellen.grundsteuer_pruefhinweis(q)
                or "Quelle nicht eindeutig als Posten dieses Kreisjahres verfügbar.")
    if p.art == "abschnitt":
        if p.eigentuemer_id is not None or not p.abschnitt_beginn or kandidat["abschnitt_vorschlag"] != str(p.abschnitt_beginn):
            _fehler("Zahlung und Leistung müssen im gewählten Abschnitt liegen.")
    elif p.art == "person":
        if not p.eigentuemer_id or p.abschnitt_beginn:
            _fehler("Genau eine Person wählen.")
        _, personen = _svc_kreis.scope(db,k.id,p.jahr)
        historisch = _svc_zurechnung.person_historisch(db,k,q,p.eigentuemer_id,p.jahr)
        if p.eigentuemer_id not in {b.eigentuemer_id for b in personen} and not historisch and not _svc_zurechnung.person_bei_zahlung(db,k,q,p.eigentuemer_id):
            _fehler("Person gehört nicht zum Kreis oder zum belegten früheren Anspruch.")
        if not historisch and not _svc_quellen.beleg_ok(db,p.dokument_id):
            _fehler("Beleg zum Anspruchsübergang bzw. zur individuellen Zurechnung erforderlich.")
    elif p.eigentuemer_id or p.abschnitt_beginn:
        _fehler("Offene Zurechnung darf keine Person oder Abschnitt enthalten.")
    daten = p.model_dump() | {"zahlung_id":q.get("zahlung_id"),"zahlung_zuordnung_id":q.get("zahlung_zuordnung_id"),
                               "ausgabe_position_id":p.quell_id if p.quellart == "ausgabe_position" else None,
                               "quelle_snapshot":_svc_fingerprint.snapshot(q)}
    return _ersetzen(db,SteuerPostenzurechnung,{"kreis_id":k.id,"jahr":p.jahr,"quellart":p.quellart,"quell_id":p.quell_id},daten)


@router.delete("/postenzurechnungen/{ident}", dependencies=[nur_admin])
def posten_deaktivieren(ident: int,db: Session = Depends(get_db)):
    return _deaktivieren(db,SteuerPostenzurechnung,ident)


@router.post("/abschnittsbestaetigungen", dependencies=[nur_admin],status_code=201)
def abschnitt_bestaetigen(p: AbschnittIn,kreis_id: int,jahr: int = Query(ge=1900,le=2200),db: Session = Depends(get_db)):
    _beginn(db)
    k = _kreis(db,kreis_id)
    if not p.bestaetigt or k.rechtsform not in _svc_regeln.DIREKT or q5.gesperrt(k,jahr):
        _fehler("Abschnittsvorschläge ausdrücklich bestätigen.")
    a = q5.auswertung(db,k,jahr).get("abschnittspruefung")
    if not a or not a["anzahl_vorschlaege"]:
        _fehler("Keine bestätigbaren Abschnittsvorschläge.")
    if a["version"] != p.version:
        raise HTTPException(status_code=409,detail="Abschnittsvorschläge geändert; neu laden.")
    return _ersetzen(db,SteuerAbschnittsbestaetigung,{"kreis_id":k.id,"jahr":jahr},
                     {"kreis_id":k.id,"jahr":jahr,"version":p.version,"bestaetigt":True})


@router.get("/afa-abgaenge", dependencies=[nur_admin])
def abgaenge(kreis_id: int,db: Session = Depends(get_db)):
    k = _kreis(db,kreis_id)
    ids = [t.id for t in db.query(SteuerAfATranche).filter_by(kreis_id=k.id)]
    return [q5._daten(z) for z in db.query(SteuerAfAAbgang).filter(SteuerAfAAbgang.tranche_id.in_(ids)).order_by(SteuerAfAAbgang.id)]


@router.post("/afa-abgaenge", dependencies=[nur_admin],status_code=201)
def abgang(p: AbgangIn,db: Session = Depends(get_db)):
    _beginn(db)
    _nachweis(db,p)
    t = _datensatz(db,SteuerAfATranche,p.tranche_id)
    k = _kreis(db,t.kreis_id)
    if not t.aktiv or not t.ende or t.ende != p.ende or q5.gesperrt(k,p.ende.year):
        _fehler("Abgang muss zum aktiven AfA-Tranchenende passen.")
    if p.ende.day == 1 and p.wahl != "ausschliesslich":
        _fehler("Übergang zum Monatsersten: bis Vormonat.")
    return _ersetzen(db,SteuerAfAAbgang,{"tranche_id":t.id},p.model_dump())


@router.delete("/afa-abgaenge/{ident}", dependencies=[nur_admin])
def abgang_deaktivieren(ident: int,db: Session = Depends(get_db)):
    return _deaktivieren(db,SteuerAfAAbgang,ident)


@router.get("/erhaltungsereignisse", dependencies=[nur_admin])
def ereignisse(kreis_id: int,jahr: int = Query(ge=1900,le=2200),db: Session = Depends(get_db)):
    k = _kreis(db,kreis_id)
    links,_ = _svc_kreis.scope(db,k.id,jahr)
    ids = [v.id for v in _svc_daten.erweiterungsdaten(db,k,jahr,links)[3]]
    return [q5._daten(z) for z in db.query(SteuerErhaltungsereignis).filter(SteuerErhaltungsereignis.verteilung_id.in_(ids)).order_by(SteuerErhaltungsereignis.id)]


@router.post("/erhaltungsereignisse", dependencies=[nur_admin],status_code=201)
def ereignis(p: EreignisIn,db: Session = Depends(get_db)):
    _beginn(db)
    _nachweis(db,p)
    v = _datensatz(db,SteuerErhaltungsverteilung,p.verteilung_id)
    if not v.aktiv or not v.bestaetigt or not v.erstes_jahr <= p.datum.year < v.erstes_jahr + v.jahre:
        _fehler("Ereignis muss innerhalb der bestätigten Erhaltungsverteilung liegen.")
    q = _svc_quellen.buchungsquelle(db,"ausgabe_position",v.ausgabe_position_id)
    if not q or q["datum"] > p.datum or _svc_fingerprint.snapshot(q) != v.quelle_snapshot:
        _fehler("Ereignis liegt vor Zahlung oder Quelle wurde geändert.")
    if not p.dokument_id:
        _fehler("Ereignis benötigt einen Beleg.")
    if p.art == "erbfall":
        if p.bestaetigt and not p.erbfall_wahl:
            _fehler("Erbfall: Auffassung ausdrücklich wählen und begründen.")
        if p.erbfall_wahl == "fortfuehrung" and not p.nachfolger_kreis_id:
            _fehler("Historische Fortführung benötigt einen ausdrücklich benannten Nachfolgerkreis.")
        if p.nachfolger_kreis_id:
            _kreis(db,p.nachfolger_kreis_id)
        if p.erbfall_wahl != "fortfuehrung" and p.nachfolger_kreis_id:
            _fehler("Nachfolgerkreis nur bei Fortführung.")
    elif p.erbfall_wahl or p.nachfolger_kreis_id:
        _fehler("Erbfallfelder nur beim Erbfall.")
    daten = p.model_dump() | {"verteilung_snapshot":_svc_erhaltung.verteilung_snapshot(v)}
    if p.bestaetigt and p.erbfall_wahl == "fortfuehrung":
        if not _svc_erhaltung.fortfuehrungsdaten(db,v,SimpleNamespace(**daten)):
            _fehler("Historische Fortführung nur bei eindeutiger vollständiger Rechtsnachfolge mit getrennten Kreisen.")
    return _ersetzen(db,SteuerErhaltungsereignis,{"verteilung_id":v.id},daten)


@router.delete("/erhaltungsereignisse/{ident}", dependencies=[nur_admin])
def ereignis_deaktivieren(ident: int,db: Session = Depends(get_db)):
    return _deaktivieren(db,SteuerErhaltungsereignis,ident)
