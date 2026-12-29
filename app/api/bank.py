"""Bankumsatzimport: Konten, Vorschau, Import, Umsätze.

Keine Bankzugangsdaten, kein Abruf: nur lokal exportierte Dateien (CSV, CAMT, MT940). Der Import
bucht nichts; Zuordnungen zu Mieten, Ausgaben usw. entstehen erst nach Bestätigung.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from decimal import Decimal
from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session, selectinload

from app import zeitbasis
from app.db import get_db, sqlite_schreibsperre
from app.geld import auf_cent
from app.models import AusgabeGruppe, Einheit, KostenVorlage, Mietvertrag, RuecklageBewegung, Zahlung
from app.models_extensions import Bankkonto, BankImportLauf, BankUmsatz, BankZuordnung, Eigentuemer
from app.models_tilgungsersatz import TilgungsersatzZahlung
from app.schemas import (BankAbgleich, BankAbgleichIn, BankAnteilIn, BankBelegvorschlag, BankImportLaufRead, BankkontoIn, BankkontoRead, BankkontoUpdate,
                         BankMietmonatIn, BankSammelEintrag, BankSammelUebernehmenErgebnis, BankSammelUebernehmenIn, BankStornoIn,
                         BankUmsatzDetail, BankUmsatzRead, BankVorschau, BankVorschlag, BankZuordnungIn, BankZuordnungRead,
                         MietzahlungVorschau, MietzahlungVorschauIn)
from app.services import ausgabengruppen as gruppen
from app.services import bankbelege
from app.services import bankimport as bi
from app.services import bankvorschlag as bv
from app.services import bankzuordnung as bz
from app.services import mietkonto

from app.zugriff import eigentuemer_lesen, nur_admin
from app.zugriff_bank import bankkonto_sichtbar, sichtbare_umsaetze
from app.zugriff_zeit import eigentuemer_benutzer_id

router = APIRouter(tags=["bank"])

VORSCHAU_ZEILEN = 200


def iban_maskieren(iban: Optional[str]) -> Optional[str]:
    if not iban:
        return None
    t = iban.replace(" ", "").upper()
    return t if len(t) <= 8 else f"{t[:4]} •••• {t[-4:]}"


def _inhaber_setzen(db: Session, k: Bankkonto, ids: Optional[list[int]]) -> None:
    if ids is None:
        return
    inhaber = db.query(Eigentuemer).filter(Eigentuemer.id.in_(ids)).all() if ids else []
    if len(inhaber) != len(set(ids)):
        raise HTTPException(status_code=422, detail="Kontoinhaber: unbekannter Eigentümer")
    k.inhaber = inhaber


def _konto_lesen(db: Session, k: Bankkonto) -> dict:
    anzahl, offen, letzter = db.query(func.count(BankUmsatz.id), func.sum(case((BankUmsatz.status == "offen", 1), else_=0)),
                                      func.max(BankUmsatz.buchungstag)).filter(BankUmsatz.bankkonto_id == k.id).one()
    return {"id": k.id, "name": k.name, "iban_maskiert": iban_maskieren(k.iban), "bank": k.bank, "art": k.art,
            "aktiv": bool(k.aktiv), "notiz": k.notiz,
            "inhaber_ids": [e.id for e in k.inhaber], "inhaber": [e.name for e in k.inhaber],
            "einheit_ids": [e.id for e in k.einheiten], "entgelt_grundlage": k.entgelt_grundlage,
            "einheiten": [{"id": e.id, "name": e.bezeichnung or e.typ, "objektname": e.immobilie.name} for e in k.einheiten],
            "entgelt_hinweise": bz.entgelt_hinweise(db, k, k.einheiten, zeitbasis.heute()),
            "abgeglichen_bis": k.abgeglichen_bis, "umsaetze": anzahl or 0, "offen": int(offen or 0), "letzter_buchungstag": letzter}


def _konto(db: Session, konto_id: int, *, sperren: bool = False) -> Bankkonto:
    if sperren:
        sqlite_schreibsperre(db)
    k = db.get(Bankkonto, konto_id, with_for_update=sperren)
    if k is None:
        raise HTTPException(status_code=404, detail="Bankkonto nicht gefunden")
    return k


# --- Bankkonten ---

@router.get("/bankkonten", dependencies=[nur_admin], response_model=List[BankkontoRead])
def konten(db: Session = Depends(get_db)):
    konten = db.query(Bankkonto).options(
        selectinload(Bankkonto.einheiten).selectinload(Einheit.immobilie), selectinload(Bankkonto.inhaber),
    ).order_by(Bankkonto.name, Bankkonto.id)
    return [_konto_lesen(db, k) for k in konten]


@router.get("/bankkonten/{konto_id}/entgelt-hinweise", dependencies=[nur_admin], response_model=list[str])
def konto_entgelt_hinweise(konto_id: int, stichtag: date, einheit_ids: list[int] = Query(),
                          db: Session = Depends(get_db)):
    k = _konto(db, konto_id)
    return bz.entgelt_hinweise(db, k, list(gruppen.einheiten(db, einheit_ids).values()), stichtag)


@router.post("/bankkonten", dependencies=[nur_admin], response_model=BankkontoRead, status_code=201)
def konto_anlegen(payload: BankkontoIn, db: Session = Depends(get_db)):
    daten = payload.model_dump()
    k = Bankkonto(name=daten["name"].strip(), iban=(daten["iban"] or "").replace(" ", "").upper() or None, bank=daten["bank"],
                  art=daten["art"] or "objekt", aktiv=True if daten["aktiv"] is None else daten["aktiv"], notiz=daten["notiz"])
    _inhaber_setzen(db, k, daten["inhaber_ids"])
    k.entgelt_grundlage = daten["entgelt_grundlage"] or "gleich"
    if daten["einheit_ids"]:
        k.einheiten = list(gruppen.einheiten(db, daten["einheit_ids"]).values())
    db.add(k)
    db.commit()
    db.refresh(k)
    return _konto_lesen(db, k)


@router.patch("/bankkonten/{konto_id}", dependencies=[nur_admin], response_model=BankkontoRead)
def konto_aendern(konto_id: int, payload: BankkontoUpdate, db: Session = Depends(get_db)):
    k = _konto(db, konto_id, sperren=True)
    for feld, wert in payload.model_dump(exclude_unset=True).items():
        if feld == "inhaber_ids":
            _inhaber_setzen(db, k, wert if wert is not None else [])
            continue
        if feld == "einheit_ids":
            k.einheiten = list(gruppen.einheiten(db, wert).values()) if wert else []
            continue
        if feld == "iban":
            wert = (wert or "").replace(" ", "").upper() or None
        if feld == "name":
            if not wert:
                raise HTTPException(status_code=422, detail="Name darf nicht leer sein")
            wert = wert.strip()
        if feld in ("art", "aktiv", "entgelt_grundlage") and wert is None:
            continue
        setattr(k, feld, wert)
    db.commit()
    db.refresh(k)
    return _konto_lesen(db, k)


@router.delete("/bankkonten/{konto_id}", dependencies=[nur_admin], status_code=204)
def konto_loeschen(konto_id: int, db: Session = Depends(get_db)):
    k = _konto(db, konto_id, sperren=True)
    if db.query(BankImportLauf).filter(BankImportLauf.bankkonto_id == k.id).first():
        raise HTTPException(status_code=409, detail="Zu diesem Konto gibt es importierte Umsätze. Bitte das Konto stattdessen deaktivieren.")
    for modell in (KostenVorlage, AusgabeGruppe):
        db.query(modell).filter_by(bankkonto_id=k.id).update({"bankkonto_id": None})
    db.delete(k)
    db.commit()


# --- Vorschau und Import ---

def _profil(text: Optional[str]) -> Optional[bi.Profil]:
    if not text:
        return None
    try:
        return bi.Profil.model_validate(json.loads(text))
    except (ValueError, ValidationError) as e:
        raise HTTPException(status_code=422, detail=f"Profil ungültig: {e}")


def _pruefen(db: Session, konto: Bankkonto, roh: bytes, profil: Optional[bi.Profil], auto: bool) -> bi.Gelesen:
    try:
        gelesen = bi.lesen(roh, profil, auto=auto)
    except bi.ImportFehler as e:
        raise HTTPException(status_code=422, detail=str(e))
    eigene = (konto.iban or "").replace(" ", "").upper()
    if eigene and gelesen.konto_iban and gelesen.konto_iban.upper() != eigene:
        raise HTTPException(status_code=422, detail=f"Die Datei gehört zum Konto {iban_maskieren(gelesen.konto_iban)}, "
                                                    f"nicht zu „{konto.name}“ ({iban_maskieren(eigene)}).")
    vorhandene = db.query(BankUmsatz.bank_id, BankUmsatz.fingerprint, BankUmsatz.saldo, BankUmsatz.buchungstag,
                          BankUmsatz.betrag, BankUmsatz.waehrung).filter(BankUmsatz.bankkonto_id == konto.id).all()
    ids = {b for b, *_ in vorhandene if b}
    fps: dict[str, list] = {}
    kerne: dict[tuple, list] = {}
    for b, fp, saldo, tag, betrag, waehrung in vorhandene:
        if not b:
            fps.setdefault(fp, []).append(saldo)
        kerne.setdefault(bi.kern(tag, betrag, waehrung), []).append((bool(b), saldo))
    bi.dubletten_markieren(konto.id, gelesen.zeilen, ids, fps, kerne)
    return gelesen


async def _datei(datei: UploadFile) -> bytes:
    roh = await datei.read(bi.MAX_BYTES + 1)
    if len(roh) > bi.MAX_BYTES:
        raise HTTPException(status_code=413, detail=f"Die Datei ist zu groß (höchstens {bi.MAX_BYTES // (1024 * 1024)} MiB).")
    if not roh.strip():
        raise HTTPException(status_code=422, detail="Die Datei ist leer.")
    return roh


def _abgleich_hinweis(konto: Bankkonto, neu: list) -> list[str]:
    if konto.abgeglichen_bis and any(z.buchungstag and z.buchungstag <= konto.abgeglichen_bis for z in neu):
        return [f"Neue Umsätze liegen im bereits abgeglichenen Zeitraum (bis {konto.abgeglichen_bis:%d.%m.%Y}). "
                "Zum Import bitte zuerst den Abgleich zurücknehmen."]
    return []


@router.post("/bankimporte/vorschau", dependencies=[nur_admin], response_model=BankVorschau)
async def vorschau(bankkonto_id: int = Form(...), datei: UploadFile = File(...), profil: Optional[str] = Form(None),
                   db: Session = Depends(get_db)):
    """Datei prüfen, ohne etwas zu speichern. Ohne Profil werden Format und Spalten erkannt."""
    konto = _konto(db, bankkonto_id)
    roh = await _datei(datei)
    p = _profil(profil)
    g = _pruefen(db, konto, roh, p, auto=p is None)
    sha = hashlib.sha256(roh).hexdigest()
    gueltig = [z for z in g.zeilen if z.status != "fehler"]
    neu = [z for z in g.zeilen if z.status == "neu"]
    wichtig = [z for z in g.zeilen if z.status != "neu" or z.hinweis]
    anzeige = sorted({id(z): z for z in (g.zeilen[:VORSCHAU_ZEILEN] + wichtig[:VORSCHAU_ZEILEN])}.values(), key=lambda z: z.quellzeile)
    tage = [z.buchungstag for z in gueltig if z.buchungstag]
    return {
        "profil": g.profil.model_dump(),
        "spalten": g.spalten,
        "zeilen_gesamt": len(g.zeilen),
        "neu": len(neu),
        "dubletten": sum(1 for z in g.zeilen if z.status == "dublette"),
        "fehler": sum(1 for z in g.zeilen if z.status == "fehler"),
        "eingang": float(sum((z.betrag for z in neu if z.betrag > 0), Decimal(0))),
        "ausgang": float(sum((z.betrag for z in neu if z.betrag < 0), Decimal(0))),
        "von": min(tage) if tage else None,
        "bis": max(tage) if tage else None,
        "hinweise": g.hinweise + _abgleich_hinweis(konto, neu) + ([f"Konto laut Datei: {iban_maskieren(g.konto_iban)}. Tipp: IBAN am Bankkonto hinterlegen, "
                                   "dann prüft Vermetris, dass die Datei zum Konto passt."] if g.konto_iban and not konto.iban else []),
        "datei_bereits_importiert": db.query(BankImportLauf).filter(BankImportLauf.bankkonto_id == konto.id, BankImportLauf.sha256 == sha).first() is not None,
        "zeilen": [{"quellzeile": z.quellzeile, "buchungstag": z.buchungstag, "valuta": z.valuta,
                    "betrag": float(z.betrag) if z.betrag is not None else None, "gegenpartei": z.gegenpartei,
                    "gegen_iban": z.gegen_iban, "verwendungszweck": z.verwendungszweck, "bank_id": z.bank_id,
                    "saldo": float(z.saldo) if z.saldo is not None else None, "status": z.status, "hinweis": z.hinweis, "fehler": z.fehler} for z in anzeige],
    }


@router.post("/bankimporte", dependencies=[nur_admin], response_model=BankImportLaufRead, status_code=201)
async def importieren(bankkonto_id: int = Form(...), datei: UploadFile = File(...), profil: str = Form(...),
                      fehlerhafte_auslassen: bool = Form(False), dubletten_uebernehmen: Optional[str] = Form(None),
                      db: Session = Depends(get_db)):
    """Umsätze in einer Transaktion speichern. Das Profil aus der Vorschau ist Pflicht und wird gespeichert.

    Fehlerhafte Zeilen brechen den Import ab, außer sie werden ausdrücklich ausgelassen.
    Mögliche Dubletten werden nur übernommen, wenn ihre Zeilennummern angegeben sind.
    """
    konto = _konto(db, bankkonto_id)
    roh = await _datei(datei)
    p = _profil(profil)
    g = _pruefen(db, konto, roh, p, auto=False)
    try:
        trotzdem = {int(x) for x in json.loads(dubletten_uebernehmen)} if dubletten_uebernehmen else set()
    except (ValueError, TypeError):
        raise HTTPException(status_code=422, detail="dubletten_uebernehmen: Liste von Zeilennummern erwartet")
    fehler = [z for z in g.zeilen if z.status == "fehler"]
    if fehler and not fehlerhafte_auslassen:
        beispiele = "; ".join(f"Zeile {z.quellzeile}: {', '.join(z.fehler)}" for z in fehler[:5])
        raise HTTPException(status_code=422, detail=f"{len(fehler)} Zeile(n) sind fehlerhaft und werden nicht importiert. {beispiele}. "
                                                    "Bitte das Format korrigieren oder die Zeilen ausdrücklich auslassen.")
    unbekannt = trotzdem - {z.quellzeile for z in g.zeilen if z.status == "dublette"}
    if unbekannt:
        raise HTTPException(status_code=422, detail="Diese Zeilen sind keine möglichen Dubletten: " + ", ".join(map(str, sorted(unbekannt))))
    uebernehmen = [z for z in g.zeilen if z.status == "neu" or (z.status == "dublette" and z.quellzeile in trotzdem and not z.bank_id)]
    if _abgleich_hinweis(konto, uebernehmen):
        raise HTTPException(status_code=409, detail=_abgleich_hinweis(konto, uebernehmen)[0])
    if any(z.bank_id and z.quellzeile in trotzdem for z in g.zeilen):
        raise HTTPException(status_code=422, detail="Umsätze mit bereits vorhandener Transaktions-ID können nicht erneut übernommen werden.")
    lauf = BankImportLauf(bankkonto_id=konto.id, zeitpunkt=zeitbasis.jetzt(), dateiname=(datei.filename or "")[:255] or None,
                          sha256=hashlib.sha256(roh).hexdigest(), groesse=len(roh), profil_json=json.dumps(g.profil.model_dump(), ensure_ascii=False),
                          zeilen=len(g.zeilen), importiert=len(uebernehmen),
                          dubletten=sum(1 for z in g.zeilen if z.status == "dublette") - sum(1 for z in uebernehmen if z.status == "dublette"),
                          fehler=len(fehler), status="importiert" if uebernehmen else "wiederholung")
    db.add(lauf)
    db.flush()
    for z in uebernehmen:
        hinweis = z.hinweis if z.status == "neu" else "Als mögliche Dublette gemeldet und ausdrücklich übernommen."
        db.add(BankUmsatz(bankkonto_id=konto.id, importlauf_id=lauf.id, quellzeile=z.quellzeile, buchungstag=z.buchungstag,
                          valuta=z.valuta, betrag=z.betrag, waehrung="EUR", gegenpartei=z.gegenpartei, gegen_iban=z.gegen_iban,
                          verwendungszweck=z.verwendungszweck, bank_id=z.bank_id, saldo=z.saldo, fingerprint=z.fingerprint, status="offen",
                          hinweis=hinweis))
    db.commit()
    db.refresh(lauf)
    return lauf


@router.get("/bankimporte", dependencies=[nur_admin], response_model=List[BankImportLaufRead])
def importlaeufe(bankkonto_id: Optional[int] = None, db: Session = Depends(get_db)):
    q = db.query(BankImportLauf)
    if bankkonto_id is not None:
        q = q.filter(BankImportLauf.bankkonto_id == bankkonto_id)
    return q.order_by(BankImportLauf.zeitpunkt.desc(), BankImportLauf.id.desc()).all()


def _suchfeld(feld):
    # Wie app/api/suche.py: SQLite lower() verarbeitet standardm\u00e4\u00dfig nur ASCII.
    for gross, klein in (("\u00c4", "\u00e4"), ("\u00d6", "\u00f6"), ("\u00dc", "\u00fc"), ("\u1e9e", "\u00df")):
        feld = func.replace(feld, gross, klein)
    return func.lower(feld)


_BETRAG_MUSTER = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?$|^[+-]?\d+(?:,\d{1,2})?$")


def _betrag_aus_suche(text: str) -> Optional[Decimal]:
    """Deutscher Betrag wie \u201e1.234,56\u201c oder \u201e-89,90\u201c, sonst None."""
    t = text.strip()
    if not _BETRAG_MUSTER.match(t):
        return None
    try:
        return auf_cent(Decimal(t.replace(".", "").replace(",", ".")))
    except ArithmeticError:
        return None


@router.get("/bankumsaetze", dependencies=[nur_admin], response_model=List[BankUmsatzRead])
def umsaetze(bankkonto_id: Optional[int] = None, status: Optional[str] = None, von: Optional[date] = None,
             bis: Optional[date] = None, importlauf_id: Optional[int] = None, suche: Optional[str] = Query(None, max_length=100),
             limit: int = Query(500, ge=1, le=5000), skip: int = Query(0, ge=0, le=2_147_483_647),
             db: Session = Depends(get_db)):
    q = db.query(BankUmsatz)
    if bankkonto_id is not None:
        q = q.filter(BankUmsatz.bankkonto_id == bankkonto_id)
    if importlauf_id is not None:
        q = q.filter(BankUmsatz.importlauf_id == importlauf_id)
    if status == "offen_teilweise":
        q = q.filter(BankUmsatz.status.in_(("offen", "teilweise")))
    elif status:
        q = q.filter(BankUmsatz.status == status)
    if von:
        q = q.filter(BankUmsatz.buchungstag >= von)
    if bis:
        q = q.filter(BankUmsatz.buchungstag <= bis)
    if suche and suche.strip():
        begriff = suche.strip().lower()
        texttreffer = or_(
            _suchfeld(BankUmsatz.gegenpartei).contains(begriff, autoescape=True),
            _suchfeld(BankUmsatz.verwendungszweck).contains(begriff, autoescape=True),
            _suchfeld(BankUmsatz.gegen_iban).contains(begriff, autoescape=True),
        )
        betrag = _betrag_aus_suche(begriff)
        q = q.filter(or_(texttreffer, BankUmsatz.betrag == betrag, BankUmsatz.betrag == -betrag) if betrag is not None else texttreffer)
    return q.order_by(BankUmsatz.buchungstag.desc(), BankUmsatz.id.desc()).offset(skip).limit(limit).all()



# --- Zuordnung ---

def _umsatz(db: Session, umsatz_id: int, *, sperren: bool = False) -> BankUmsatz:
    if sperren:
        sqlite_schreibsperre(db)
    u = db.get(BankUmsatz, umsatz_id, with_for_update=sperren)
    if u is None:
        raise HTTPException(status_code=404, detail="Bankumsatz nicht gefunden")
    return u


def _detail(db: Session, u: BankUmsatz) -> dict:
    daten = BankUmsatzRead.model_validate(u).model_dump()
    summe = bz.zugeordnet(u, db)
    zuordnungen = db.query(BankZuordnung).filter(BankZuordnung.bankumsatz_id == u.id).order_by(BankZuordnung.id).all()
    positionen = []
    from app.services.betriebskosten import ausgleiche_zur_zahlung

    for z in zuordnungen:
        position = BankZuordnungRead.model_validate(z).model_dump()
        if z.zahlung_id and z.ziel in bz.B7_ZIELE:
            ausgleich = next((a for a in ausgleiche_zur_zahlung(db, z.zahlung_id) if a.zahlung_id == z.zahlung_id), None)
            if ausgleich is not None:
                position["abrechnung_id"] = ausgleich.abrechnung_id
        if z.ziel == "mietzahlung" and z.zahlung_id:
            zahlung = db.get(Zahlung, z.zahlung_id)
            if zahlung is not None:
                position.update(mietmonate=sorted({m.forderung.monat for m in zahlung.zuordnungen}),
                                mietguthaben=float(mietkonto.rest_der_zahlung(zahlung)))
        if z.ruecklage_bewegung_id and (bewegung := db.get(RuecklageBewegung, z.ruecklage_bewegung_id)) is not None:
            position.update(ruecklage_id=bewegung.ruecklage_id, ruecklage_typ=bewegung.typ)
        if z.tilgungsersatz_zahlung_id and (tz := db.get(TilgungsersatzZahlung, z.tilgungsersatz_zahlung_id)) is not None:
            position.update(tilgungsersatz_id=tz.tilgungsersatz_id, tilgungsersatz_art=tz.art)
        positionen.append(position)
    daten.update(zugeordnet=float(summe), rest=float(abs(u.betrag) - summe), zuordnungen=positionen)
    return daten


def _abgeglichen_pruefen(db: Session, u: BankUmsatz) -> None:
    k = db.get(Bankkonto, u.bankkonto_id)
    bz.abgleich_pruefen(k, u)


def _zuordnung_zum_schreiben(db: Session, zuordnung_id: int) -> tuple[BankZuordnung, BankUmsatz]:
    z = db.get(BankZuordnung, zuordnung_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Zuordnung nicht gefunden")
    u = _umsatz(db, z.bankumsatz_id, sperren=True)
    db.refresh(z)
    _abgeglichen_pruefen(db, u)
    return z, u


@router.get("/bankumsaetze/export.csv", dependencies=[eigentuemer_lesen], response_class=Response)
def export(bankkonto_id: int, request: Request, von: Optional[date] = None,
           bis: Optional[date] = None, db: Session = Depends(get_db)):
    """Umsätze mit Zuordnungen als CSV (Semikolon, UTF-8 mit BOM); Textfelder gegen Formel-Injektion geschützt."""
    benutzer_id = eigentuemer_benutzer_id(request)
    q = sichtbare_umsaetze(db, benutzer_id).filter(BankUmsatz.bankkonto_id == bankkonto_id)
    if benutzer_id is None:
        konto = _konto(db, bankkonto_id)
        name = re.sub(r"[^A-Za-z0-9_-]+", "_", konto.name)[:40] or "konto"
    else:
        aktuell_sichtbar = db.query(Bankkonto.id).filter(
            Bankkonto.id == bankkonto_id, bankkonto_sichtbar(benutzer_id, Bankkonto.id, zeitbasis.heute()),
        ).first()
        if aktuell_sichtbar is None and q.with_entities(BankUmsatz.id).first() is None:
            raise HTTPException(404, "Bankkonto nicht gefunden")
        name = f"konto-{bankkonto_id}"
    if von:
        q = q.filter(BankUmsatz.buchungstag >= von)
    if bis:
        q = q.filter(BankUmsatz.buchungstag <= bis)
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    w.writerow(["Buchungstag", "Valuta", "Betrag", "Saldo", "Gegenseite", "IBAN", "Verwendungszweck", "Status", "Zuordnung"])
    zahl = lambda d: "" if d is None else f"{d:.2f}".replace(".", ",")
    for u in q.order_by(BankUmsatz.buchungstag, BankUmsatz.id):
        zuordnung = ", ".join(f"{bz.ZIEL_TEXT.get(z.ziel, z.ziel)} {zahl(z.betrag)}" for z in bz.aktive(u, db))
        w.writerow([u.buchungstag.strftime("%d.%m.%Y"), u.valuta.strftime("%d.%m.%Y") if u.valuta else "", zahl(u.betrag), zahl(u.saldo),
                    _sicher(u.gegenpartei), _sicher(u.gegen_iban), _sicher(u.verwendungszweck), _sicher(u.status), _sicher(zuordnung)])
    return Response(content="\ufeff" + puffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="bankumsaetze-{name}.csv"'})


def _sicher(t: Optional[str]) -> str:
    t = t or ""
    if t.startswith(("\t", "\r", "\n")) or t.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + t
    return t


@router.get("/bankumsaetze/{umsatz_id}/vorschlaege", dependencies=[nur_admin], response_model=List[BankVorschlag])
def vorschlaege(umsatz_id: int, db: Session = Depends(get_db)):
    """Nachvollziehbare Vorschläge (mit Gründen); nichts wird gebucht."""
    return bv.vorschlaege(db, _umsatz(db, umsatz_id))


@router.get("/bankumsaetze/{umsatz_id}/belege", dependencies=[nur_admin], response_model=List[BankBelegvorschlag])
def belegvorschlaege(umsatz_id: int, db: Session = Depends(get_db)):
    """Abgelegte Belege ohne Ausgabe, die zum Umsatz passen; nichts wird gebucht."""
    return bankbelege.vorschlaege(db, _umsatz(db, umsatz_id))


@router.post("/bank/mietzahlung/vorschau", dependencies=[nur_admin], response_model=MietzahlungVorschau)
def mietzahlung_vorschau(payload: MietzahlungVorschauIn, db: Session = Depends(get_db)):
    """Vorschau einer Mietzahlung: Zielmonat, Deckung je Forderung, Überschuss und
    Verrechnungsvorschlag nach § 366 Abs. 2 BGB. Rein lesend – schreibt nichts, bucht nichts."""
    v = db.get(Mietvertrag, payload.mietvertrag_id)
    if v is None:
        raise HTTPException(status_code=404, detail="Mietvertrag nicht gefunden")
    return mietkonto.mietzahlung_vorschau(db, v, payload.betrag, payload.buchungstag,
                                          payload.mietmonat, payload.verwendungszweck)


# --- Sammelprüfung: alle offenen Umsätze mit bestem Vorschlag, ein Klick bucht die markierten ---

@router.get("/bankumsaetze/sammelvorschlaege", dependencies=[nur_admin], response_model=List[BankSammelEintrag])
def sammelvorschlaege(bankkonto_id: int, importlauf_id: Optional[int] = None, db: Session = Depends(get_db)):
    """Alle offenen/teilweise zugeordneten Umsätze (optional nur eines Importlaufs) mit bestem Vorschlag und vorschlag_hash."""
    _konto(db, bankkonto_id)
    q = db.query(BankUmsatz).filter(BankUmsatz.bankkonto_id == bankkonto_id, BankUmsatz.status.in_(("offen", "teilweise")))
    if importlauf_id is not None:
        q = q.filter(BankUmsatz.importlauf_id == importlauf_id)
    eintraege = []
    umsaetze = q.order_by(BankUmsatz.buchungstag.desc(), BankUmsatz.id.desc()).all()
    erfasst = bv.kandidaten_laden(db, umsaetze[-1].buchungstag, umsaetze[0].buchungstag) if umsaetze else []
    for u in umsaetze:
        rest = abs(auf_cent(u.betrag)) - bz.zugeordnet(u, db)
        v = bv.bester(bv.vorschlaege(db, u, erfasst))
        eintraege.append({"umsatz": BankUmsatzRead.model_validate(u).model_dump(), "rest": float(rest), "vorschlag": v,
                          "vorschlag_hash": bv.vorschlag_hash(u, v, db) if v is not None else None})
    return eintraege


@router.post("/bankumsaetze/sammelvorschlaege/uebernehmen", dependencies=[nur_admin], response_model=BankSammelUebernehmenErgebnis)
def sammel_uebernehmen(payload: List[BankSammelUebernehmenIn], db: Session = Depends(get_db)):
    """Markierte Vorschläge buchen. Der Vorschlag wird je Umsatz neu berechnet und nur bei passendem Hash gebucht;
    je Umsatz ein eigener Savepoint, ein Fehler bricht die anderen nicht ab."""
    sqlite_schreibsperre(db)
    ergebnisse = []
    for e in payload:
        u = db.get(BankUmsatz, e.umsatz_id)
        if u is None:
            ergebnisse.append({"umsatz_id": e.umsatz_id, "ergebnis": "fehler", "text": "Bankumsatz nicht gefunden."})
            continue
        try:
            with db.begin_nested():
                _abgeglichen_pruefen(db, u)
                v = bv.bester(bv.vorschlaege(db, u))
                if v is None or bv.vorschlag_hash(u, v, db) != e.vorschlag_hash:
                    ergebnisse.append({"umsatz_id": u.id, "ergebnis": "veraltet", "text": "Veraltet, bitte einzeln prüfen."})
                else:
                    bz.zuordnen(db, u, [BankAnteilIn.model_validate(a) for a in v["anteile"]])
                    ergebnisse.append({"umsatz_id": u.id, "ergebnis": "gebucht", "text": None})
        except HTTPException as ex:
            ergebnisse.append({"umsatz_id": u.id, "ergebnis": "fehler", "text": str(ex.detail)})
        except Exception as ex:  # Savepoint wurde zurückgerollt; die übrigen Umsätze buchen weiter
            ergebnisse.append({"umsatz_id": u.id, "ergebnis": "fehler", "text": f"{type(ex).__name__}: {ex}"})
    db.commit()
    return {"ergebnisse": ergebnisse}


@router.get("/bankkonten/{konto_id}/abgleich", dependencies=[nur_admin], response_model=BankAbgleich)
def abgleich_lesen(konto_id: int, von: Optional[date] = None, bis: Optional[date] = None, db: Session = Depends(get_db)):
    k = _konto(db, konto_id)
    return {**bv.abgleich(db, k.id, von, bis), "abgeglichen_bis": k.abgeglichen_bis}


@router.post("/bankkonten/{konto_id}/abgleich", dependencies=[nur_admin], response_model=BankkontoRead)
def abgleich_bestaetigen(konto_id: int, payload: BankAbgleichIn, db: Session = Depends(get_db)):
    """Abgleich bis zu einem Tag bestätigen (nur ohne offene Umsätze und Saldolücken) oder mit leerem Datum zurücknehmen."""
    k = _konto(db, konto_id, sperren=True)
    if payload.bis is not None:
        a = bv.abgleich(db, k.id, None, payload.bis)
        if not a["kann_abschliessen"]:
            raise HTTPException(status_code=409, detail="Abgleich nicht möglich: " + " ".join(g for g in a["gruende"] if "trotzdem" not in g))
    k.abgeglichen_bis = payload.bis
    db.commit()
    db.refresh(k)
    return _konto_lesen(db, k)


@router.get("/bankumsaetze/{umsatz_id}", dependencies=[nur_admin], response_model=BankUmsatzDetail)
def umsatz_lesen(umsatz_id: int, db: Session = Depends(get_db)):
    return _detail(db, _umsatz(db, umsatz_id))


@router.post("/bankumsaetze/{umsatz_id}/zuordnungen", dependencies=[nur_admin], response_model=BankUmsatzDetail, status_code=201)
def umsatz_zuordnen(umsatz_id: int, payload: BankZuordnungIn, db: Session = Depends(get_db)):
    """Umsatz ganz oder in Anteilen bestätigt zuordnen; legt Mietzahlungen, Kautionsbewegungen oder Ausgaben an.

    Alles oder nichts: Scheitert ein Anteil, wird nichts gespeichert.
    """
    u = _umsatz(db, umsatz_id, sperren=True)
    _abgeglichen_pruefen(db, u)
    try:
        bz.zuordnen(db, u, payload.anteile)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(u)
    return _detail(db, u)


@router.post("/bankzuordnungen/{zuordnung_id}/stornieren", dependencies=[nur_admin], response_model=BankUmsatzDetail)
def zuordnung_stornieren(zuordnung_id: int, payload: BankStornoIn, db: Session = Depends(get_db)):
    """Zuordnung mit Grund stornieren; erzeugte Buchungen werden mit Audit-Snapshot entfernt."""
    z, u = _zuordnung_zum_schreiben(db, zuordnung_id)
    try:
        bz.stornieren(db, z, payload.grund)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _detail(db, u)


@router.post("/bankzuordnungen/{zuordnung_id}/mietmonat", dependencies=[nur_admin], response_model=BankUmsatzDetail)
def zuordnung_mietmonat_aendern(zuordnung_id: int, payload: BankMietmonatIn, db: Session = Depends(get_db)):
    """Verschiebt die Forderungszuordnung einer bestätigten Mietzahlung."""
    z, u = _zuordnung_zum_schreiben(db, zuordnung_id)
    try:
        zahlung = db.get(Zahlung, z.zahlung_id) if z.zahlung_id is not None else None
        if z.status != "bestaetigt" or z.ziel != "mietzahlung" or zahlung is None:
            raise HTTPException(status_code=409, detail="Die Zuordnung enthält keine bestätigte Mietzahlung.")
        mietkonto.monat_zuordnen(db, zahlung, payload.mietmonat, ersetzen=True)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return _detail(db, u)
