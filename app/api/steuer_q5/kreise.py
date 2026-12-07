"""Zurechnungskreise, Jahresregeln und geprüfte Aufstellung."""
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Einheit, Erwerb, Immobilie
from app.models_extensions import Dokument, Eigentuemer
from app.models_q5 import (
    SteuerBeteiligung, SteuerJahresbestaetigung, SteuerKreisEinheit, SteuerObjektkostenschluessel,
    SteuerVerfahren, SteuerVerteilquote, SteuerVerteilregel, SteuerZurechnungskreis, SteuerJahrespool, SteuerJahrespoolquote,
)
from app.services import q5
from app.services.q5 import erhaltung as _svc_erhaltung
from app.services.q5 import korrekturen as _svc_korrekturen
from app.services.q5 import kreis as _svc_kreis
from app.services.q5 import regeln as _svc_regeln
from app.services.q5.kreis import bei_kreisaenderung
from app.services.q5.regeln import HINWEIS, RECHTSFORMEN, UNTERSTUETZT, afa_satz_vorschlag, ueberschneidet
from .gemeinsam import Eingabe, _fehler, _beginn, _kreis, _beleg, _zeitraum


from app.zugriff import nur_admin

router = APIRouter(prefix="/steuer/q5", tags=["steuer-q5"])
Verfahren = Literal["ungeklaert", "feststellung", "entbehrlich_bestaetigt", "einzel"]
AfAStatus = Literal["ungeklaert", "gemeinsam", "keine"]


class Zeitraum(Eingabe):
    gueltig_ab: date
    gueltig_bis: date | None = None


class EinheitIn(Zeitraum):
    einheit_id: int = Field(gt=0)
    selbstgenutzt: bool = False
    afa_status: AfAStatus = "ungeklaert"


class BeteiligungIn(Zeitraum):
    eigentuemer_id: int = Field(gt=0)
    rolle: Literal["alleineigentuemer", "miteigentuemer", "erbe", "gesellschafter", "sonstige"] = "miteigentuemer"
    zaehler: int = Field(gt=0, le=10**9)
    nenner: int = Field(gt=0, le=10**9)
    beschraenkt_steuerpflichtig: bool = False


class KreisIn(Zeitraum):
    name: str = Field(min_length=1, max_length=200)
    rechtsform: str
    rechtsform_freitext: str | None = Field(default=None, max_length=500)
    auswertbar: bool = False
    notiz: str | None = Field(default=None, max_length=5000)
    dokument_id: int | None = Field(default=None, gt=0)
    niessbrauch_ab: date | None = None
    niessbrauch_bis: date | None = None
    niessbrauch_notiz: str | None = Field(default=None, max_length=1000)
    einheiten: list[EinheitIn] = Field(default_factory=list)
    beteiligte: list[BeteiligungIn] = Field(default_factory=list)


class QuoteIn(Eingabe):
    eigentuemer_id: int = Field(gt=0)
    zaehler: int = Field(ge=0, le=10**9)
    nenner: int = Field(gt=0, le=10**9)


class KostenIn(Eingabe):
    immobilie_id: int = Field(gt=0)
    grundlage: Literal["flaeche", "mea", "manuell"]
    zaehler: int | None = Field(default=None, ge=0, le=10**9)
    nenner: int | None = Field(default=None, gt=0, le=10**9)
    bestaetigt: bool = False
    begruendung: str | None = Field(default=None, max_length=5000)


class VerfahrenIn(Eingabe):
    status: Verfahren = "ungeklaert"
    aktenzeichen: str | None = Field(default=None, max_length=100)
    begruendung: str | None = Field(default=None, max_length=5000)
    kg_verlustbeschraenkung_nicht_relevant: bool = False


class RegelIn(Eingabe):
    art: Literal["beteiligungsquote", "vereinbart", "jahrespool"] = "beteiligungsquote"
    vereinbart_am: date | None = None
    dokument_id: int | None = Field(default=None, gt=0)
    begruendung: str | None = Field(default=None, max_length=5000)
    bestaetigt: bool = False
    quoten: list[QuoteIn] = Field(default_factory=list)


class JahrIn(Eingabe):
    verfahren: VerfahrenIn
    regel: RegelIn
    kostenschluessel: list[KostenIn] = Field(default_factory=list)


class JahresbestaetigungIn(Eingabe):
    version: str = Field(pattern=r"^[0-9a-f]{64}$")


class SchnellwegIn(Eingabe):
    verfahren: VerfahrenIn
    afa_status: AfAStatus = "ungeklaert"
    jahr_bestaetigen: bool = False


class AfABestaetigungIn(Eingabe):
    wohngebaeude: bool
    satz: Literal["2", "2.5", "3"]


def _pruefe_kreis(db: Session, p: KreisIn, kid: int | None = None):
    _zeitraum(p)
    if not p.name.strip() or p.rechtsform not in RECHTSFORMEN:
        _fehler("Name oder Rechtsform ungültig.")
    if p.rechtsform == "sonstige" and not (p.rechtsform_freitext or "").strip():
        _fehler("Bitte sonstige Rechtsform beschreiben.")
    if p.rechtsform not in {"sonstige", "unbekannt"} and p.rechtsform_freitext:
        _fehler("Freitext nur bei sonstiger oder unbekannter Rechtsform.")
    if p.auswertbar and p.rechtsform not in UNTERSTUETZT:
        _fehler("Diese Rechtsform kann nicht steuerlich ausgewertet werden.")
    if p.niessbrauch_bis and (not p.niessbrauch_ab or p.niessbrauch_bis < p.niessbrauch_ab):
        _fehler("Nießbrauchzeitraum ungültig.")
    if p.niessbrauch_ab and not (p.niessbrauch_notiz or "").strip():
        _fehler("Bitte den Nießbrauch beschreiben.")
    if not p.niessbrauch_ab and p.niessbrauch_notiz:
        _fehler("Nießbrauchnotiz ohne Zeitraum.")
    _beleg(db, p.dokument_id)
    for i, u in enumerate(p.einheiten):
        _zeitraum(u, p)
        if db.get(Einheit, u.einheit_id) is None:
            _fehler("Einheit nicht vorhanden.")
        if (u.selbstgenutzt or p.rechtsform not in UNTERSTUETZT) and u.afa_status != "ungeklaert":
            _fehler("Bei selbstgenutzter Einheit oder nicht unterstützter Rechtsform keine AfA-Zuordnung vornehmen.")
        andere = db.query(SteuerKreisEinheit).filter_by(einheit_id=u.einheit_id).all()
        if any(x.kreis_id != kid and ueberschneidet(x.gueltig_ab, x.gueltig_bis, u.gueltig_ab, u.gueltig_bis) for x in andere):
            _fehler("Die Einheit ist im Zeitraum bereits einem anderen Kreis zugeordnet.")
        if any(x.einheit_id == u.einheit_id and ueberschneidet(x.gueltig_ab, x.gueltig_bis, u.gueltig_ab, u.gueltig_bis) for x in p.einheiten[:i]):
            _fehler("Überlappende Einheitszeiträume.")
    punkte = set()
    for i, b in enumerate(p.beteiligte):
        _zeitraum(b, p)
        person = db.get(Eigentuemer, b.eigentuemer_id)
        if person is None or b.zaehler > b.nenner:
            _fehler("Beteiligter oder Anteil ungültig.")
        if p.auswertbar and person.typ == "gesellschaft":
            _fehler("Gesellschaft als Beteiligter nicht unterstützt; Rechtsform/Auswertbarkeit prüfen.")
        if any(x.eigentuemer_id == b.eigentuemer_id and ueberschneidet(x.gueltig_ab, x.gueltig_bis, b.gueltig_ab, b.gueltig_bis) for x in p.beteiligte[:i]):
            _fehler("Überlappende Beteiligungszeiträume.")
        punkte.add(b.gueltig_ab)
        if b.gueltig_bis and b.gueltig_bis < date.max:
            punkte.add(b.gueltig_bis + timedelta(days=1))
    for tag in punkte:
        aktive = [b for b in p.beteiligte if b.gueltig_ab <= tag <= (b.gueltig_bis or date.max)]
        if sum((q5.bruch(b) for b in aktive), Fraction(0)) > 1:
            _fehler("Anteile ergeben zusammen mehr als 100 %.")
        if p.rechtsform == "alleineigentum" and len(aktive) > 1:
            _fehler("Alleineigentum erlaubt nur einen Beteiligten zur selben Zeit.")


def _lese_kreis(db: Session, k) -> dict:
    return {**q5._daten(k),
            "einheiten": [q5._daten(x) for x in db.query(SteuerKreisEinheit).filter_by(kreis_id=k.id).order_by(SteuerKreisEinheit.id)],
            "beteiligte": [q5._daten(x) for x in db.query(SteuerBeteiligung).filter_by(kreis_id=k.id).order_by(SteuerBeteiligung.id)]}


def _speichere_kreis(db: Session, p: KreisIn, k=None):
    _pruefe_kreis(db, p, k.id if k else None)
    daten = p.model_dump(exclude={"einheiten", "beteiligte"})
    if k is None:
        k = SteuerZurechnungskreis(**daten)
        db.add(k)
        db.flush()
    else:
        formwechsel = k.rechtsform != p.rechtsform
        bei_kreisaenderung(db, k.id, p, formwechsel)
        _svc_kreis.kreis_aenderung(db,k,p,formwechsel)
        # Alle abhängigen Jahresbestätigungen werden durch neue Link-IDs/Regeldaten ungültig.
        for feld, wert in daten.items():
            setattr(k, feld, wert)
        for modell in (SteuerKreisEinheit, SteuerBeteiligung):
            db.query(modell).filter_by(kreis_id=k.id).delete(synchronize_session=False)
        person_ids = {b.eigentuemer_id for b in p.beteiligte}
        objekt_ids = {db.get(Einheit, x.einheit_id).immobilie_id for x in p.einheiten}
        for regel in db.query(SteuerVerteilregel).filter_by(kreis_id=k.id):
            quoten = db.query(SteuerVerteilquote).filter_by(regel_id=regel.id).all()
            if formwechsel or any(x.eigentuemer_id not in person_ids for x in quoten):
                for x in quoten:
                    db.delete(x)
                regel.art = "beteiligungsquote"
                regel.vereinbart_am = None
                regel.dokument_id = None
                regel.begruendung = None
            regel.bestaetigt = False
        for v in db.query(SteuerVerfahren).filter_by(kreis_id=k.id):
            if formwechsel:
                v.status = "ungeklaert"
                v.aktenzeichen = None
                v.begruendung = None
            if p.rechtsform != "vv_kg" or formwechsel:
                v.kg_verlustbeschraenkung_nicht_relevant = False
        for s in db.query(SteuerObjektkostenschluessel).filter_by(kreis_id=k.id):
            if s.immobilie_id not in objekt_ids or p.rechtsform not in UNTERSTUETZT:
                db.delete(s)
            else:
                s.bestaetigt = False
        db.query(SteuerJahresbestaetigung).filter_by(kreis_id=k.id).delete(synchronize_session=False)
    for u in p.einheiten:
        db.add(SteuerKreisEinheit(kreis_id=k.id, **u.model_dump()))
    for b in p.beteiligte:
        db.add(SteuerBeteiligung(kreis_id=k.id, **b.model_dump()))
    db.flush()
    return k


def _lese_jahr(db: Session, kid: int, jahr: int) -> dict:
    v = q5.jahreszeile(db, SteuerVerfahren, kid, jahr)
    r = q5.jahreszeile(db, SteuerVerteilregel, kid, jahr)
    regel = q5._daten(r)
    if regel is not None:
        regel["quoten"] = [q5._daten(x) for x in db.query(SteuerVerteilquote).filter_by(regel_id=r.id).order_by(SteuerVerteilquote.id)]
    pool = db.query(SteuerJahrespool).filter_by(kreis_id=kid,jahr=jahr,aktiv=True).one_or_none()
    if pool:
        regel = q5._daten(pool) | {"art":"jahrespool","quoten":[q5._daten(x) for x in db.query(SteuerJahrespoolquote).filter_by(pool_id=pool.id).order_by(SteuerJahrespoolquote.id)]}
    return {"verfahren": q5._daten(v), "regel": regel,
            "kostenschluessel": [q5._daten(x) for x in db.query(SteuerObjektkostenschluessel).filter_by(kreis_id=kid, jahr=jahr).order_by(SteuerObjektkostenschluessel.id)]}


def _speichere_jahr(db: Session, k, jahr: int, p: JahrIn):
    if not q5.aktiv(k, jahr):
        _fehler("Jahr außerhalb des Zurechnungskreises.")
    if q5.gesperrt(k, jahr):
        _fehler("Für diese Rechtsform oder steuerliche Konstellation keine Jahresregeln.")
    v, r = p.verfahren, p.regel
    if v.kg_verlustbeschraenkung_nicht_relevant and k.rechtsform != "vv_kg":
        _fehler("KG-Merkmal nur bei vermögensverwaltender KG.")
    if v.status == "entbehrlich_bestaetigt" and not (v.begruendung or "").strip():
        _fehler("Bitte den Verzicht auf Feststellung begründen.")
    if v.status == "ungeklaert" and v.begruendung:
        _fehler("Begründung nur für ein ausgewähltes Verfahren.")
    if v.status != "feststellung" and v.aktenzeichen:
        _fehler("Feststellungsaktenzeichen nur bei Feststellung.")
    personen = {x.eigentuemer_id for x in db.query(SteuerBeteiligung).filter_by(kreis_id=k.id) if q5.aktiv(x, jahr)}
    if v.status == "einzel" and len(personen) != 1 and k.rechtsform != "alleineigentum":
        _fehler("Einzelverfahren erfordert genau einen Beteiligten.")
    if r.art == "jahrespool" and k.rechtsform not in _svc_regeln.GESELLSCHAFTEN:
        _fehler("Jahrespool nur für vermögensverwaltende Personengesellschaften.")
    if r.art != "jahrespool" and any(q.zaehler == 0 for q in r.quoten):
        _fehler("Nullquote nur im Jahrespool zulässig.")
    if r.art == "beteiligungsquote":
        if r.quoten or r.vereinbart_am or r.dokument_id or r.begruendung:
            _fehler("Abweichende Verteilregel enthält unzulässige Restfelder.")
    else:
        if len({q.eigentuemer_id for q in r.quoten}) != len(r.quoten) or any(q.eigentuemer_id not in personen or q.zaehler > q.nenner for q in r.quoten):
            _fehler("Abweichende Quoten müssen eindeutigen Beteiligten zugeordnet sein.")
        if sum((q5.bruch(q) for q in r.quoten), Fraction(0)) > 1:
            _fehler("Abweichende Quoten überschreiten 100 %.")
        if r.bestaetigt and (set(q.eigentuemer_id for q in r.quoten) != personen
                or sum((q5.bruch(q) for q in r.quoten), Fraction(0)) != 1
                or not r.vereinbart_am or r.vereinbart_am >= date(jahr, 1, 1)
                or not r.dokument_id or not (r.begruendung or "").strip()):
            _fehler("Bestätigte Regel benötigt vollständige Quoten, einen Beleg, Begründung und Vereinbarung vor Jahresbeginn.")
        _beleg(db, r.dokument_id)
    links = [x for x in q5.kreis_einheiten(db, jahr) if x.kreis_id == k.id]
    objekte = {db.get(Einheit, x.einheit_id).immobilie_id for x in links}
    if len({s.immobilie_id for s in p.kostenschluessel}) != len(p.kostenschluessel):
        _fehler("Objektkostenschlüssel doppelt.")
    for s in p.kostenschluessel:
        if s.immobilie_id not in objekte:
            _fehler("Objekt gehört nicht zum Zurechnungskreis in diesem Jahr.")
        if s.grundlage == "manuell":
            if s.zaehler is None or s.nenner is None or s.zaehler > s.nenner:
                _fehler("Manueller Kostenschlüssel ungültig.")
        elif s.zaehler is not None or s.nenner is not None:
            _fehler("Bruch nur bei manuellem Kostenschlüssel.")
        if s.bestaetigt and not (s.begruendung or "").strip():
            _fehler("Bestätigten Objektkostenschlüssel begründen.")
        andere = db.query(SteuerObjektkostenschluessel).filter_by(immobilie_id=s.immobilie_id, jahr=jahr, bestaetigt=True).all()
        andere = [x for x in andere if x.kreis_id != k.id]
        if s.bestaetigt and any(x.grundlage != s.grundlage for x in andere):
            _fehler("Alle bestätigten Schlüssel des Objekts benötigen dieselbe Grundlage.")
        if s.bestaetigt and s.grundlage == "manuell" and q5.bruch(s) + sum((q5.bruch(x) for x in andere), Fraction(0)) > 1:
            _fehler("Objektkostenschlüssel ergeben zusammen mehr als 100 %.")
    alt = q5.jahreszeile(db, SteuerVerteilregel, k.id, jahr)
    if alt:
        db.query(SteuerVerteilquote).filter_by(regel_id=alt.id).delete(synchronize_session=False)
    for modell in (SteuerVerteilregel, SteuerVerfahren, SteuerObjektkostenschluessel, SteuerJahresbestaetigung):
        db.query(modell).filter_by(kreis_id=k.id, jahr=jahr).delete(synchronize_session=False)
    db.flush()
    db.add(SteuerVerfahren(kreis_id=k.id, jahr=jahr, **v.model_dump()))
    for altpool in db.query(SteuerJahrespool).filter_by(kreis_id=k.id,jahr=jahr,aktiv=True):
        altpool.aktiv = False
        altpool.bestaetigt = False
    if r.art == "jahrespool":
        if not r.vereinbart_am or not r.dokument_id or not (r.begruendung or "").strip() or r.vereinbart_am >= date(jahr,1,1):
            _fehler("Jahrespool benötigt Vereinbarung vor Jahresbeginn, Beleg und Begründung.")
        pool = SteuerJahrespool(kreis_id=k.id,jahr=jahr,vereinbart_am=r.vereinbart_am,dokument_id=r.dokument_id,begruendung=r.begruendung,bestaetigt=r.bestaetigt,aktiv=True)
        db.add(pool)
        db.flush()
        for q in r.quoten:
            db.add(SteuerJahrespoolquote(pool_id=pool.id,**q.model_dump()))
        # Kompatibler Platzhalter im unveränderten 2a-Schema; nie als Ersatzquote verwenden.
        r = RegelIn(bestaetigt=r.bestaetigt)
    regel = SteuerVerteilregel(kreis_id=k.id, jahr=jahr, **r.model_dump(exclude={"quoten"}))
    db.add(regel)
    db.flush()
    for q in r.quoten:
        db.add(SteuerVerteilquote(regel_id=regel.id, **q.model_dump()))
    for s in p.kostenschluessel:
        db.add(SteuerObjektkostenschluessel(kreis_id=k.id, jahr=jahr, **s.model_dump()))
    db.flush()


def _bestaetigen(db: Session, k, jahr: int, version: str):
    a = q5.auswertung(db, k, jahr)
    if a["version"] != version:
        raise HTTPException(status_code=409, detail="Daten geändert. Bitte Auswertung neu laden und erneut bestätigen.")
    if not a["bestaetigbar"]:
        _fehler("Offene Prüfpositionen zuerst klären.")
    alt = q5.jahreszeile(db, SteuerJahresbestaetigung, k.id, jahr)
    if alt:
        db.delete(alt)
        db.flush()
    jetzt = datetime.now(timezone.utc).replace(tzinfo=None)
    db.add(SteuerJahresbestaetigung(kreis_id=k.id, jahr=jahr, version=version, bestaetigt_am=jetzt))
    db.flush()
    _svc_korrekturen.abschluss_speichern(db, q5.auswertung(db, k, jahr), jetzt)


@router.get("/stammdaten", dependencies=[nur_admin])
def stammdaten(db: Session = Depends(get_db)):
    return {"rechtsformen": [{"wert": k, "name": v, "unterstuetzt": k in UNTERSTUETZT} for k, v in RECHTSFORMEN.items()],
            "eigentuemer": [{"id": x.id, "name": x.name, "typ": x.typ} for x in db.query(Eigentuemer).order_by(Eigentuemer.name)],
            "einheiten": [{"id": x.id, "name": x.bezeichnung or x.typ, "immobilie_id": x.immobilie_id} for x in db.query(Einheit).order_by(Einheit.id)],
            "objekte": [{"id": x.id, "name": x.name} for x in db.query(Immobilie).order_by(Immobilie.name)],
            "belege": [{"id": x.id, "name": x.dateiname} for x in db.query(Dokument).filter(Dokument.geloescht_am.is_(None)).order_by(Dokument.id)],
            "hinweis": HINWEIS}


@router.get("/kreise", dependencies=[nur_admin])
def kreise(jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    return [_lese_kreis(db, k) for k in db.query(SteuerZurechnungskreis).order_by(SteuerZurechnungskreis.id) if q5.aktiv(k, jahr) or _svc_erhaltung.historischer_82b_fall(db, k, jahr)]


@router.post("/kreise", dependencies=[nur_admin], status_code=201)
def kreis_anlegen(p: KreisIn, db: Session = Depends(get_db)):
    _beginn(db)
    k = _speichere_kreis(db, p)
    db.commit()
    return _lese_kreis(db, k)


@router.put("/kreise/{kreis_id}", dependencies=[nur_admin])
def kreis_aendern(kreis_id: int, p: KreisIn, db: Session = Depends(get_db)):
    _beginn(db)
    k = _speichere_kreis(db, p, _kreis(db, kreis_id))
    db.commit()
    return _lese_kreis(db, k)


@router.get("/kreise/{kreis_id}/jahr", dependencies=[nur_admin])
def jahr_lesen(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    _kreis(db, kreis_id)
    return _lese_jahr(db, kreis_id, jahr)


@router.put("/kreise/{kreis_id}/jahr", dependencies=[nur_admin])
def jahr_speichern(kreis_id: int, p: JahrIn, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    _beginn(db)
    k = _kreis(db, kreis_id)
    _speichere_jahr(db, k, jahr, p)
    db.commit()
    return q5.auswertung(db, k, jahr)


@router.get("/aufstellung", dependencies=[nur_admin])
def aufstellung(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    return q5.auswertung(db, _kreis(db, kreis_id), jahr)


@router.post("/kreise/{kreis_id}/bestaetigen", dependencies=[nur_admin])
def bestaetigen(kreis_id: int, p: JahresbestaetigungIn, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    _beginn(db)
    k = _kreis(db, kreis_id)
    _bestaetigen(db, k, jahr, p.version)
    db.commit()
    return q5.auswertung(db, k, jahr)


@router.get("/vorschlaege", dependencies=[nur_admin])
def vorschlaege(jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    return q5.vorschlaege(db, jahr)


@router.post("/vorschlaege/{immobilie_id}/bestaetigen", dependencies=[nur_admin], status_code=201)
def schnellweg(immobilie_id: int, p: SchnellwegIn, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    _beginn(db)
    v = next((x for x in q5.vorschlaege(db, jahr) if x["immobilie_id"] == immobilie_id), None)
    if not v or not v["bestaetigbar"]:
        _fehler("Kein eindeutiger Schnellweg-Vorschlag; bitte Zurechnungskreis manuell klären.")
    ab, bis = q5.jahresgrenzen(jahr)
    kreis = KreisIn(name=v["name"], rechtsform=v["rechtsform"], auswertbar=True, gueltig_ab=ab, gueltig_bis=bis,
                    einheiten=[EinheitIn(einheit_id=e, gueltig_ab=ab, gueltig_bis=bis, afa_status=p.afa_status) for e in v["einheiten"]],
                    beteiligte=[BeteiligungIn(**b, gueltig_ab=ab, gueltig_bis=bis,
                                rolle="alleineigentuemer" if len(v["beteiligte"]) == 1 else "miteigentuemer") for b in v["beteiligte"]])
    k = _speichere_kreis(db, kreis)
    _speichere_jahr(db, k, jahr, JahrIn(verfahren=p.verfahren, regel=RegelIn(bestaetigt=True),
                    kostenschluessel=[KostenIn(immobilie_id=immobilie_id, grundlage="manuell", zaehler=1, nenner=1,
                                    bestaetigt=True, begruendung="Bestätigter Schnellweg: alle Einheiten gehören zum selben Kreis.")]))
    a = q5.auswertung(db, k, jahr)
    if p.jahr_bestaetigen and a["bestaetigbar"]:
        _bestaetigen(db, k, jahr, a["version"])
    db.commit()
    return q5.auswertung(db, k, jahr)


@router.get("/afa-vorschlaege", dependencies=[nur_admin])
def afa_vorschlaege(db: Session = Depends(get_db)):
    result = []
    for e in db.query(Erwerb).filter(Erwerb.afa_satz.is_(None)).order_by(Erwerb.id):
        wohngebaeude = any(u.typ.lower() == "wohnung" for u in e.einheiten)
        satz = afa_satz_vorschlag(e.baujahr, wohngebaeude)
        if satz is not None:
            result.append({"erwerb_id": e.id, "name": e.bezeichnung or f"Erwerb {e.id}", "baujahr": e.baujahr,
                           "wohngebaeude": wohngebaeude, "satz": str(satz)})
    return result


@router.post("/afa-vorschlaege/{erwerb_id}/bestaetigen", dependencies=[nur_admin])
def afa_bestaetigen(erwerb_id: int, p: AfABestaetigungIn, db: Session = Depends(get_db)):
    _beginn(db)
    e = db.get(Erwerb, erwerb_id)
    if e is None:
        raise HTTPException(status_code=404, detail="Erwerb nicht gefunden.")
    if e.afa_satz is not None:
        raise HTTPException(status_code=409, detail="AfA-Satz bereits erfasst; bitte Erwerb prüfen.")
    satz = afa_satz_vorschlag(e.baujahr, p.wohngebaeude)
    if satz is None or str(satz) != p.satz:
        _fehler("AfA-Vorschlag stimmt nicht mehr; bitte Baujahr und Gebäudeart prüfen.")
    e.afa_satz = satz
    db.commit()
    return {"erwerb_id": e.id, "satz": str(satz), "hinweis": HINWEIS}
