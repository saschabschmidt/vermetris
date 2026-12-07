"""Explizite Jahres- und Quellkorrekturen, Historie."""
from datetime import date
from types import SimpleNamespace
import json
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Einheit
from app.models_extensions import Eigentuemer
from app.models_q5 import (
    SteuerJahresabschluss, SteuerJahreskorrektur, SteuerKorrekturbezug,
    SteuerErhaltungsverteilung, SteuerSonderposten, SteuerSonderzuordnung, SteuerVerfahren,
)
from app.reports.report_q5 import struktur, csv_bytes, pdf_bytes
from app.services import q5
from app.services.q5 import daten as _svc_daten
from app.services.q5 import fingerprint as _svc_fingerprint
from app.services.q5 import korrekturen as _svc_korrekturen
from app.services.q5 import kreis as _svc_kreis
from app.services.q5 import quellen as _svc_quellen
from .erweiterungen import SonderpostenIn
from .gemeinsam import Eingabe, _fehler, _beginn, _kreis, _beleg, _person, _schreiben, _deaktivieren


from app.zugriff import nur_admin

router = APIRouter(prefix="/steuer/q5", tags=["steuer-q5"])


class QuelleIn(Eingabe):
    zahlung_id: int | None = Field(default=None, gt=0)
    ausgabe_position_id: int | None = Field(default=None, gt=0)
    begruendung: str = Field(min_length=1, max_length=5000)
    bestaetigt: bool = False
    aktiv: bool = True


class JahreskorrekturIn(QuelleIn):
    zahlungsjahr: int = Field(ge=1900, le=2200)
    zieljahr: int = Field(ge=1900, le=2200)
    faellig_am: date
    regelmaessig_bestaetigt: bool
    dokument_id: int | None = Field(default=None, gt=0)


class BezugIn(QuelleIn):
    kreis_id: int = Field(gt=0)
    jahr: int = Field(ge=1900, le=2200)
    sonderposten_id: int | None = Field(default=None, gt=0)
    original_abschluss_id: int | None = Field(default=None, gt=0)
    original_quelle: Literal["zahlung", "ausgabe_position", "sonderposten"] | None = None
    original_quelle_id: int | None = Field(default=None, gt=0)
    verteilung: Literal["spiegeln", "aktuell"] = "spiegeln"


class SonderkorrekturIn(Eingabe):
    posten: SonderpostenIn
    original_abschluss_id: int = Field(gt=0)
    original_quelle_id: int = Field(gt=0)


def _quelle(p, sonder=False):
    ids = [("zahlung", p.zahlung_id), ("ausgabe_position", p.ausgabe_position_id)]
    if sonder:
        ids.append(("sonderposten", p.sonderposten_id))
    vorhanden = [(art, ident) for art, ident in ids if ident is not None]
    if len(vorhanden) != 1 or not p.begruendung.strip():
        _fehler("Genau eine Quelle und eine Begründung erforderlich.")
    return vorhanden[0]


def _jahreskorrektur(db, p, ident=None):
    _beginn(db)
    art, qid = _quelle(p)
    _beleg(db, p.dokument_id)
    q = _svc_quellen.jahreskorrekturquelle(db, art, qid)
    problem = _svc_quellen.jahresfehler(q, p.zieljahr, p.faellig_am, p.regelmaessig_bestaetigt)
    if problem:
        _fehler(problem)
    if q["datum"].year != p.zahlungsjahr:
        _fehler("Zahlungsjahr stimmt nicht mit der Quelle überein.")
    if db.query(SteuerJahreskorrektur).filter_by(quellart=art, quell_id=qid, aktiv=True).filter(SteuerJahreskorrektur.id != ident if ident is not None else True).first():
        _fehler("Für die Quelle existiert bereits eine aktive Jahreskorrektur.")
    if art == "ausgabe_position" and db.query(SteuerErhaltungsverteilung).filter_by(ausgabe_position_id=qid, aktiv=True).first():
        _fehler("§ 11 und § 82b derselben Quelle nicht kombinierbar.")
    if db.query(SteuerKorrekturbezug).filter_by(quellart=art, quell_id=qid, aktiv=True).first():
        _fehler("§ 11 nicht mit negativer Quellenkorrektur kombinierbar.")
    if db.query(SteuerSonderzuordnung).filter(SteuerSonderzuordnung.quellart == art, SteuerSonderzuordnung.quell_id == qid,
            SteuerSonderzuordnung.aktiv.is_(True), SteuerSonderzuordnung.jahr != p.zieljahr).first():
        _fehler("Vorhandene Sonderzuordnung zunächst deaktivieren und im Zieljahr erfassen.")
    return _schreiben(db, SteuerJahreskorrektur, p.model_dump() | {"quellart": art, "quell_id": qid, "quelle_snapshot": _svc_fingerprint.snapshot(q)}, ident)


def _bezug_daten(db, p, ident=None):
    k = _kreis(db, p.kreis_id)
    if q5.gesperrt(k, p.jahr) or not q5.aktiv(k, p.jahr):
        _fehler("Kreis im Jahr nicht steuerlich auswertbar.")
    art, qid = _quelle(p, sonder=True)
    if p.verteilung == "spiegeln" and not all((p.original_abschluss_id, p.original_quelle, p.original_quelle_id)):
        _fehler("Originalabschluss und Originalquelle erforderlich.")
    if p.verteilung == "aktuell" and any((p.original_abschluss_id, p.original_quelle, p.original_quelle_id)):
        _fehler("Bei aktueller Verteilung keinen Originalbezug übergeben.")
    if db.query(SteuerKorrekturbezug).filter_by(quellart=art, quell_id=qid, aktiv=True).filter(SteuerKorrekturbezug.id != ident if ident is not None else True).first():
        _fehler("Für die Quelle existiert bereits ein aktiver Korrekturbezug.")
    q = _svc_quellen.jahreskorrekturquelle(db, art, qid)
    daten = p.model_dump() | {"quellart": art, "quell_id": qid, "quelle_snapshot": _svc_fingerprint.snapshot(q)}
    problem = _svc_korrekturen.korrekturfehler(db, SimpleNamespace(**daten), q, ident)
    if problem:
        _fehler(problem)
    return daten


def _bezug(db, p, ident=None):
    _beginn(db)
    return _schreiben(db, SteuerKorrekturbezug, _bezug_daten(db, p, ident), ident)


@router.get("/quellen", dependencies=[nur_admin])
def quellen(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    return _svc_quellen.quellen(db, _kreis(db, kreis_id), jahr)


@router.get("/jahreskorrekturen", dependencies=[nur_admin])
def jahreskorrekturen(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    k = _kreis(db, kreis_id)
    links, _ = _svc_kreis.scope(db, k.id, jahr)
    ids = {x.einheit_id for x in links}
    objekte = {db.get(Einheit, x).immobilie_id for x in ids}
    return [q5._daten(x) for x in _svc_daten.korrekturdaten(db, k, jahr, ids, objekte)[0]]


@router.post("/jahreskorrekturen", dependencies=[nur_admin], status_code=201)
def jahreskorrektur_anlegen(p: JahreskorrekturIn, db: Session = Depends(get_db)):
    return _jahreskorrektur(db, p)


@router.put("/jahreskorrekturen/{ident}", dependencies=[nur_admin])
def jahreskorrektur_aendern(ident: int, p: JahreskorrekturIn, db: Session = Depends(get_db)):
    return _jahreskorrektur(db, p, ident)


@router.delete("/jahreskorrekturen/{ident}", dependencies=[nur_admin])
def jahreskorrektur_deaktivieren(ident: int, db: Session = Depends(get_db)):
    return _deaktivieren(db, SteuerJahreskorrektur, ident)


@router.get("/korrekturbezuege", dependencies=[nur_admin])
def korrekturbezuege(kreis_id: int, jahr: int = Query(ge=1900, le=2200), db: Session = Depends(get_db)):
    _kreis(db, kreis_id)
    return [q5._daten(x) for x in db.query(SteuerKorrekturbezug).filter_by(kreis_id=kreis_id, jahr=jahr).order_by(SteuerKorrekturbezug.id)]


@router.post("/korrekturbezuege", dependencies=[nur_admin], status_code=201)
def korrekturbezug_anlegen(p: BezugIn, db: Session = Depends(get_db)):
    return _bezug(db, p)


@router.put("/korrekturbezuege/{ident}", dependencies=[nur_admin])
def korrekturbezug_aendern(ident: int, p: BezugIn, db: Session = Depends(get_db)):
    return _bezug(db, p, ident)


@router.delete("/korrekturbezuege/{ident}", dependencies=[nur_admin])
def korrekturbezug_deaktivieren(ident: int, db: Session = Depends(get_db)):
    return _deaktivieren(db, SteuerKorrekturbezug, ident)


@router.post("/sonderposten/korrektur", dependencies=[nur_admin], status_code=201)
def sonderkorrektur(p: SonderkorrekturIn, db: Session = Depends(get_db)):
    """Negativen Sonderposten und Originalbezug in derselben Transaktion anlegen."""
    _beginn(db)
    s = p.posten
    _person(db, s.kreis_id, s.eigentuemer_id, s.jahr)
    _beleg(db, s.dokument_id)
    if s.betrag >= 0 or s.datum.year != s.jahr or not s.begruendung.strip() or not s.bestaetigt or not s.aktiv:
        _fehler("Negative Erstattung im Steuerjahr ausdrücklich bestätigen und begründen.")
    if s.kategorie in {"kaution", "tilgung"} or (s.rolle == "sonderwerbungskosten" and not _svc_quellen.abziehbar(s.kategorie)):
        _fehler("Kategorie nicht als Sonderposten zulässig.")
    z = SteuerSonderposten(**s.model_dump())
    db.add(z)
    db.flush()
    bezug = BezugIn(kreis_id=s.kreis_id, jahr=s.jahr, sonderposten_id=z.id, begruendung=s.begruendung,
                    bestaetigt=True, original_abschluss_id=p.original_abschluss_id, original_quelle="sonderposten",
                    original_quelle_id=p.original_quelle_id)
    db.add(SteuerKorrekturbezug(**_bezug_daten(db, bezug)))
    db.commit()
    return q5._daten(z)


@router.get("/jahresabschluesse", dependencies=[nur_admin])
def jahresabschluesse(kreis_id: int, jahr: int | None = Query(default=None, ge=1900, le=2200), db: Session = Depends(get_db)):
    k = _kreis(db, kreis_id)
    rows = db.query(SteuerJahresabschluss).filter_by(kreis_id=k.id)
    if jahr is not None:
        rows = rows.filter_by(jahr=jahr)
    # Gesperrte aktuelle Formen geben keine historischen Steuerzahlen aus.
    if k.rechtsform not in q5.UNTERSTUETZT or (jahr is not None and q5.gesperrt(k, jahr)):
        _fehler("Für die gesperrte Form keine steuerlichen Abschlussdaten.")
    return [q5._daten(a) | {"daten": json.loads(a.daten)} for a in rows.order_by(SteuerJahresabschluss.id.desc())]

def _export(db, kreis_id, jahr, eigentuemer_id, mit_aktenzeichen):

    k = _kreis(db, kreis_id)
    a = q5.auswertung(db, k, jahr)
    if a["status"] not in {"vollstaendig_zur_pruefung", "unvollstaendig"}:
        _fehler(" ".join(a["hinweise"]))
    _, ps = _svc_kreis.scope(db, k.id, jahr)
    ids = {p.eigentuemer_id for p in ps} | {p["eigentuemer_id"] for p in a["beteiligte"]}
    ids |= {z["eigentuemer_id"] for p in a["pruefliste"] for z in p["zuordnungen"] if z["eigentuemer_id"] is not None}
    if eigentuemer_id is not None and eigentuemer_id not in ids:
        _fehler("Person ist nicht am Kreisjahr bzw. an einem bestätigten Altanspruch beteiligt.")
    namen = {pid: db.get(Eigentuemer,pid).name for pid in ids if db.get(Eigentuemer,pid) is not None}
    v = q5.jahreszeile(db, SteuerVerfahren, k.id, jahr) if mit_aktenzeichen else None
    return struktur(a, k.name, namen, eigentuemer_id, v.aktenzeichen if v else None)


@router.get("/aufstellung/csv", dependencies=[nur_admin], response_class=Response)
def als_csv(kreis_id: int, jahr: int = Query(ge=1900, le=2200), eigentuemer_id: int | None = None,
            mit_aktenzeichen: bool = False, db: Session = Depends(get_db)):
    return Response(csv_bytes(_export(db, kreis_id, jahr, eigentuemer_id, mit_aktenzeichen)),
                    media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="q5_{kreis_id}_{jahr}.csv"'})


@router.get("/aufstellung/pdf", dependencies=[nur_admin], response_class=Response)
def als_pdf(kreis_id: int, jahr: int = Query(ge=1900, le=2200), eigentuemer_id: int | None = None,
            mit_aktenzeichen: bool = False, db: Session = Depends(get_db)):
    return Response(pdf_bytes(_export(db, kreis_id, jahr, eigentuemer_id, mit_aktenzeichen)),
                    media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="q5_{kreis_id}_{jahr}.pdf"'})
