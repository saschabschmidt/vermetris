"""Index- und Staffelmiete, Verbraucherpreisindex (23.11.2026).

Der Verbraucherpreisindex wird von Hand oder per API (z. B. n8n mit eigenem, eng begrenztem Token, siehe
`VERMETRIS_INDEX_TOKEN`) eingetragen. Der automatische Abruf bei Destatis folgt, sobald ein GENESIS-Zugang vorliegt.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app import zeitbasis
from app.db import get_db
from app.geld import auf_cent
from app.models import Einheit, Mietvertrag
from app.models_extensions import Indexanpassung, Mietkondition, Verbraucherpreisindex
from app.models_extensions import VpiAbruf
from app.schemas import IndexBezug, IndexVorschlagQuery, IndexanpassungHistorischIn, IndexanpassungHistorischVorschau
from app.schemas import (GenesisAbrufIn, GenesisStatus, GenesisTokenIn, IndexanpassungIn, IndexanpassungRead, IndexFaellig, IndexVorschlag,
                         MietartUebersicht, StaffelnIn, VpiIn, VpiMonatIn, VpiRead, VpiVorschau)
from app.services import geheim
from app.services import vpi_genesis
from app.services import indexmiete as im
from app.services import vertragsparteien
from app.services import mietkonto
from app.services import konditionen as konditionen_service

from app.zugriff import admin_oder_index, nur_admin

router = APIRouter(tags=["mietarten"])


def _vertrag(db: Session, vertrag_id: int) -> Mietvertrag:
    return konditionen_service.vertrag_oder_404(db, vertrag_id)


# --- Verbraucherpreisindex ---

def _quelle(request: Request) -> str:
    return "api" if getattr(request.state, "index_token", False) else "manuell"


def _speichern(db: Session, monat: date, wert: float, basisjahr: int, quelle: str) -> Verbraucherpreisindex:
    monat = monat.replace(day=1)
    if monat > zeitbasis.heute().replace(day=1):
        raise HTTPException(status_code=422, detail="Für einen künftigen Monat gibt es noch keinen Indexwert.")
    x = db.query(Verbraucherpreisindex).filter(Verbraucherpreisindex.monat == monat, Verbraucherpreisindex.basisjahr == basisjahr).first()
    wert_d = Decimal(str(wert)).quantize(Decimal("0.01"))
    if x is None:
        x = Verbraucherpreisindex(monat=monat, basisjahr=basisjahr, wert=wert_d, quelle=quelle, erfasst_am=zeitbasis.jetzt())
        db.add(x)
    elif Decimal(x.wert) != wert_d:
        x.wert, x.quelle, x.erfasst_am = wert_d, quelle, zeitbasis.jetzt()  # z. B. Korrektur eines vorläufigen Werts
    return x


@router.get("/index/vpi", dependencies=[nur_admin], response_model=List[VpiRead])
def vpi_liste(basisjahr: Optional[int] = None, db: Session = Depends(get_db)):
    q = db.query(Verbraucherpreisindex)
    if basisjahr is not None:
        q = q.filter(Verbraucherpreisindex.basisjahr == basisjahr)
    return q.order_by(Verbraucherpreisindex.monat.desc(), Verbraucherpreisindex.basisjahr.desc()).all()


@router.put("/index/vpi/{monat}", dependencies=[admin_oder_index], response_model=VpiRead)
def vpi_setzen(monat: date, payload: VpiIn, request: Request, db: Session = Depends(get_db)):
    """Indexwert eines Monats setzen (idempotent). Auch für n8n mit `Authorization: Bearer <VERMETRIS_INDEX_TOKEN>`."""
    x = _speichern(db, monat, payload.wert, payload.basisjahr, _quelle(request))
    db.commit()
    db.refresh(x)
    return x


@router.post("/index/vpi", dependencies=[admin_oder_index], response_model=List[VpiRead])
def vpi_mehrere(payload: List[VpiMonatIn], request: Request, db: Session = Depends(get_db)):
    """Mehrere Monate auf einmal (z. B. Nachtragen der Historie); alles oder nichts."""
    if len(payload) > 1200:
        raise HTTPException(status_code=422, detail="Höchstens 1200 Werte je Aufruf.")
    try:
        ergebnis = [_speichern(db, p.monat, p.wert, p.basisjahr, _quelle(request)) for p in payload]
        db.commit()
    except Exception:
        db.rollback()
        raise
    for x in ergebnis:
        db.refresh(x)
    return ergebnis


@router.delete("/index/vpi/{vpi_id}", dependencies=[nur_admin], status_code=204)
def vpi_loeschen(vpi_id: int, db: Session = Depends(get_db)):
    x = db.get(Verbraucherpreisindex, vpi_id)
    if x is None:
        raise HTTPException(status_code=404, detail="Indexwert nicht gefunden")
    db.delete(x)
    db.commit()


# --- Mietart je Vertrag ---

@router.get("/miete/vertraege/{vertrag_id}/mietart", dependencies=[nur_admin], response_model=MietartUebersicht)
def mietart(vertrag_id: int, db: Session = Depends(get_db)):
    v = _vertrag(db, vertrag_id)
    anpassungen = im.anpassungen_des_vertrags(db, v).order_by(Indexanpassung.wirksam_ab, Indexanpassung.id).all()
    return {"mietvertrag_id": v.id, "mietart": v.mietart, "mietart_text": im.MIETARTEN.get(v.mietart, v.mietart),
            "nebenkosten_art": v.nebenkosten_art, "nebenkosten_text": im.NK_ARTEN.get(v.nebenkosten_art, v.nebenkosten_art),
            "wohnraum": im.wohnraum(db, v),
            "kaltmieten": [{"ab": d, "kaltmiete": float(b)} for d, b in im.kaltmiete_aenderungen(db, v)],
            "anpassungen": anpassungen, "hinweise": im.pruefung(db, v)}


@router.get("/miete/vertraege/{vertrag_id}/indexanpassung/vorschlag", dependencies=[nur_admin], response_model=IndexVorschlag)
def index_vorschlag(vertrag_id: int, daten: Annotated[IndexVorschlagQuery, Query()], db: Session = Depends(get_db)):
    """Vorschlag bei Zugang der Erklärung am gewählten Tag, standardmäßig heute."""
    return im.vorschlag(db, _vertrag(db, vertrag_id), daten.zugang, daten.index_monat, daten)


@router.get("/miete/vertraege/{vertrag_id}/indexanpassung/bezug", dependencies=[nur_admin], response_model=IndexBezug)
def index_bezug(
    vertrag_id: int, wirksam_ab: date, basisjahr: Optional[int] = Query(None, ge=1990, le=2100),
    db: Session = Depends(get_db),
):
    """Index und Kaltmiete vor dem angegebenen Wirksamkeitstermin."""
    v = _vertrag(db, vertrag_id)
    if v.mietart != "index":
        raise HTTPException(status_code=422, detail="Der Vertrag ist keine Indexmiete.")
    return im.historischer_bezug(db, v, wirksam_ab, basisjahr)


@router.post("/miete/vertraege/{vertrag_id}/indexanpassungen", dependencies=[nur_admin], response_model=IndexanpassungRead, status_code=201)
def index_anpassen(vertrag_id: int, payload: IndexanpassungIn, db: Session = Depends(get_db)):
    """Anpassung übernehmen, nachdem die Erklärung zugegangen ist: neue Kaltmiete ab Wirksamkeit."""
    try:
        v = im.vertrag_zum_schreiben(db, vertrag_id)
        a = im.anpassen(
            db, v, payload.zugang_am, payload.index_monat, payload.notiz, payload,
            erwartet_miete_alt=payload.erwartet_miete_alt, erwartet_index_alt_monat=payload.erwartet_index_alt_monat,
        )
        db.expire(v, ["konditionen"])
        mietkonto.sollstellung(db, v, mietkonto.monatserster(zeitbasis.heute()))
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(a)
    return a


@router.post(
    "/miete/vertraege/{vertrag_id}/indexanpassungen/historisch/vorschau",
    dependencies=[nur_admin],
    response_model=IndexanpassungHistorischVorschau,
)
def index_historisch_vorschau(vertrag_id: int, payload: IndexanpassungHistorischIn, db: Session = Depends(get_db)):
    return im.historischer_nachtrag(db, _vertrag(db, vertrag_id), payload)


@router.post(
    "/miete/vertraege/{vertrag_id}/indexanpassungen/historisch",
    dependencies=[nur_admin],
    response_model=IndexanpassungRead,
)
def index_historisch_speichern(vertrag_id: int, payload: IndexanpassungHistorischIn, db: Session = Depends(get_db)):
    try:
        v = im.vertrag_zum_schreiben(db, vertrag_id)
        a = im.historischer_nachtrag(db, v, payload, speichern=True)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(a)
    return a


@router.get("/miete/indexanpassungen/faellig", dependencies=[nur_admin], response_model=List[IndexFaellig])
def faellig(db: Session = Depends(get_db)):
    """Indexmieten, bei denen eine Anpassung jetzt möglich ist oder in den nächsten zwei Monaten möglich wird."""
    heute = zeitbasis.heute()
    ergebnis = []
    for v in db.query(Mietvertrag).filter(Mietvertrag.mietart == "index").all():
        # Ende des Vertrags: Vertragsende oder Kündigungstermin, je nachdem, was früher liegt
        ende = min((d for d in (v.enddatum, v.kuendigung_zum) if d is not None), default=None)
        if ende is not None and ende < heute:
            continue
        vs = im.vorschlag(db, v, heute)
        bald = vs.get("fruehester_zugang") is not None and vs["fruehester_zugang"] <= im.plus_monate(heute, 2) and (vs.get("differenz") or 0) > 0
        if (vs["moeglich"] and (vs.get("differenz") or 0) > 0) or bald:
            wirksam = vs["wirksam_ab"] if vs["moeglich"] else vs.get("fruehestens_wirksam") or vs["wirksam_ab"]
            if ende is not None and wirksam is not None and wirksam > ende:
                continue  # die Anpassung würde erst nach dem Ende des Vertrags wirksam
            e = db.get(Einheit, v.einheit_id)
            ergebnis.append({"mietvertrag_id": v.id, "mieter": vertragsparteien.namen_vertrag(v, heute),  # alle Parteien heute
                             "einheit": (e.bezeichnung or e.typ) if e else "", "moeglich": vs["moeglich"],
                             "miete_alt": vs.get("miete_alt"), "miete_neu": vs.get("miete_neu"), "differenz": vs.get("differenz"),
                             "wirksam_ab": wirksam,
                             "fruehester_zugang": vs.get("fruehester_zugang")})
    return ergebnis


@router.post("/miete/vertraege/{vertrag_id}/staffeln", dependencies=[nur_admin], response_model=MietartUebersicht, status_code=201)
def staffeln_anlegen(vertrag_id: int, payload: StaffelnIn, db: Session = Depends(get_db)):
    """Staffeln als künftige Kaltmieten anlegen (Nebenkosten und Stellplatz bleiben); Wohnraum: je mindestens ein Jahr Abstand."""
    v = _vertrag(db, vertrag_id)
    if v.mietart != "staffel":
        raise HTTPException(status_code=422, detail="Staffeln gibt es nur bei einer Staffelmiete (Mietart am Vertrag).")
    neue = sorted((s.ab, auf_cent(s.kaltmiete)) for s in payload.staffeln)
    if len({d for d, _ in neue}) != len(neue):
        raise HTTPException(status_code=422, detail="Zwei Staffeln beginnen am selben Tag.")
    fehler = im.staffeln_pruefen(db, v, neue)
    if fehler and im.wohnraum(db, v):
        raise HTTPException(status_code=422, detail="Staffelmiete: Die Miete muss jeweils mindestens ein Jahr unverändert bleiben "
                                                    "(§ 557a Abs. 2 BGB). " + " ".join(fehler))
    try:
        for ab, kalt in neue:
            k = im.kondition_am(db, v, ab)
            if k is None:
                raise HTTPException(status_code=422, detail=f"Zum {ab:%d.%m.%Y} gibt es keine Kondition, an die die Staffel anschließen kann.")
            werte = {"mietvertrag_id": v.id, "gueltig_ab": ab, "gueltig_bis": None, "kaltmiete": float(kalt),
                     "nk_vorauszahlung": float(k.nk_vorauszahlung) if k.nk_vorauszahlung is not None else None,
                     "stellplatzmiete": float(k.stellplatzmiete) if k.stellplatzmiete is not None else None,
                     "kommentar": "Staffel laut Mietvertrag", "dokument_id": None}
            vorgaengerin = konditionen_service._pruefen(db, v, werte, vorherige_beenden=True)
            if vorgaengerin is not None:
                vorgaengerin.gueltig_bis = date.fromordinal(ab.toordinal() - 1)
            db.add(Mietkondition(**werte))
            db.flush()
        mietkonto.sollstellung(db, v, mietkonto.monatserster(zeitbasis.heute()))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return mietart(vertrag_id, db)


# --- Abruf bei GENESIS-Online (Destatis) ---

def _genesis_status(db: Session) -> dict:
    try:
        hinterlegt = bool(vpi_genesis.token())
    except geheim.GeheimFehler:
        hinterlegt = False
    abrufe = db.query(VpiAbruf).order_by(VpiAbruf.zeitpunkt.desc(), VpiAbruf.id.desc()).limit(20).all()
    return {"token_hinterlegt": hinterlegt, "geheim_eingerichtet": geheim.eingerichtet(), "automatisch": hinterlegt,
            "abrufe": abrufe, "quelle": vpi_genesis.QUELLE}


@router.get("/index/genesis", dependencies=[nur_admin], response_model=GenesisStatus)
def genesis_status(db: Session = Depends(get_db)):
    return _genesis_status(db)


@router.put("/index/genesis/token", dependencies=[nur_admin], response_model=GenesisStatus)
def genesis_token_setzen(payload: GenesisTokenIn, db: Session = Depends(get_db)):
    """Persönlichen GENESIS-Token speichern (verschlüsselt, wird nie wieder angezeigt)."""
    if not geheim.eingerichtet():
        raise HTTPException(status_code=409, detail=f"Bitte zuerst {geheim.SCHLUESSEL_ENV} in der .env setzen (siehe Einstellungen → Datensicherung).")
    tok = payload.token.strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{8,200}", tok):
        raise HTTPException(status_code=422, detail="Der Token enthält unerwartete Zeichen. Bitte genau so einfügen, wie GENESIS ihn anzeigt.")
    try:
        geheim.setzen(tok, "genesis", "token")
    except geheim.GeheimFehler as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _genesis_status(db)


@router.delete("/index/genesis/token", dependencies=[nur_admin], response_model=GenesisStatus)
def genesis_token_loeschen(db: Session = Depends(get_db)):
    if geheim.eingerichtet():
        try:
            geheim.setzen(None, "genesis")
        except geheim.GeheimFehler as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _genesis_status(db)


def _abruf(db: Session, uebernehmen: bool, payload: Optional[GenesisAbrufIn]) -> dict:
    einmal = (payload.token or "").strip() if payload else ""
    if einmal and not re.fullmatch(r"[A-Za-z0-9_\-]{8,200}", einmal):
        raise HTTPException(status_code=422, detail="Der Token enthält unerwartete Zeichen. Bitte genau so einfügen, wie GENESIS ihn anzeigt.")
    try:
        if not einmal and not vpi_genesis.token():
            raise HTTPException(status_code=409, detail="Kein GENESIS-Token hinterlegt. Token eintragen – gespeichert oder nur für diesen Abruf.")
        return vpi_genesis.abrufen(db, uebernehmen=uebernehmen, einmal_token=einmal or None,
                                   startjahr=payload.startjahr if payload else None)
    except geheim.GeheimFehler as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except vpi_genesis.GenesisFehler as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/index/genesis/vorschau", dependencies=[nur_admin], response_model=VpiVorschau)
def genesis_vorschau(payload: Optional[GenesisAbrufIn] = None, db: Session = Depends(get_db)):
    """Abrufen und zeigen, was übernommen würde – speichert keine Werte. Optional mit Token nur für diesen Abruf."""
    return _abruf(db, uebernehmen=False, payload=payload)


@router.post("/index/genesis/uebernehmen", dependencies=[nur_admin], response_model=VpiVorschau)
def genesis_uebernehmen(payload: Optional[GenesisAbrufIn] = None, db: Session = Depends(get_db)):
    """Abrufen und neue Monatswerte speichern; vorhandene Werte werden nie überschrieben. Optional mit Token nur für diesen Abruf."""
    return _abruf(db, uebernehmen=True, payload=payload)
