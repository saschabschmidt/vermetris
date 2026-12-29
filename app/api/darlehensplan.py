"""Darlehensplan, Tilgungsplan der Bank und Übernahme der Zinsen.

Bankplan und Zinsübernahme sind bewusst als JSON-API gebaut, damit später auch
eine Bankanbindung (in der App oder über n8n) sie nutzen kann.
"""
import csv
import io
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app import zeitbasis
from app.api.auth import admin_aenderung
from app.db import get_db
from app.geld import auf_cent
from app.models import Ausgabe, AusgabePosition, Darlehen, Tilgungsplan
from app.schemas import BankplanErgebnis, BankplanZeile, DarlehensplanRead, ZinsenAufteilen, ZinsenErgebnis, ZinsenUebernehmen, ZinsVorschlag, ZinsAbweichung
from app.services import darlehensplan as dp
from app.services.audit import protokollieren
from app.services.finanzierung import objekt_anteile, objekt_betraege, ungeteilte_zinsen

from app.zugriff import nur_admin

router = APIRouter(prefix="/finanzierung/darlehen", tags=["darlehensplan"])


def _darlehen(db: Session, darlehen_id: int) -> Darlehen:
    d = db.get(Darlehen, darlehen_id)
    if d is None:
        raise HTTPException(status_code=404, detail="Darlehen nicht gefunden")
    return d


def _abweichungen(liste) -> list[dict]:
    return [{"datum": a.datum, "bank": float(a.bank), "plan": float(a.plan), "differenz": float(a.differenz)} for a in liste]


@router.get("/{darlehen_id}/plan", dependencies=[nur_admin], response_model=DarlehensplanRead)
def plan_lesen(darlehen_id: int, db: Session = Depends(get_db)):
    d = _darlehen(db, darlehen_id)
    plan = dp.berechnen(d)
    heute = zeitbasis.heute()
    verglichen, abw, unklar = dp.abgleich(d, plan)
    # Zinssumme über Rate/Bank/Sondertilgung – aufgelaufene Zinsen einer Sondertilgung zählen mit
    raten = [z for z in plan.zeilen if z.art in ("rate", "bank", "sondertilgung")]
    getilgt = dp.getilgt_am(d, plan) if plan.quelle != "keiner" or d.abgeloest_am is not None else None
    ausgezahlt = sum((auf_cent(a.betrag) for a in dp.auszahlungen_von(d)
                      if a.datum <= heute and (d.abgeloest_am is None or a.datum < d.abgeloest_am)), Decimal(0))
    rest_heute = dp.stichtagssaldo(d, heute, plan)
    bindung = d.end_zinsbindung
    rest_zb = (dp.stichtagssaldo(d, bindung, plan) if bindung and (plan.quelle != "keiner"
               or (d.abgeloest_am is not None and bindung >= d.abgeloest_am)) else None)
    hinweise = list(plan.hinweise)
    if abw:
        groesste = max(abw, key=lambda a: abs(a.differenz))
        hinweise.append(f"Abweichung zum Tilgungsplan der Bank an {len(abw)} von {verglichen} Terminen, "
                        f"am größten am {groesste.datum:%d.%m.%Y}: {float(groesste.differenz):+.2f} €. Bitte Rate, Zinssatz und Termine prüfen.")
    for u in unklar:
        hinweise.append(f"Am {u:%d.%m.%Y} mehrere Bankstände – Tagesendstand nicht eindeutig; Vergleich für diesen Termin ausgesetzt.")
    return {
        "darlehen_id": d.id,
        "berechnet": plan.berechnet,
        "quelle": plan.quelle,
        "rate": float(plan.rate) if plan.rate is not None else None,
        "restschuld_heute": float(rest_heute) if rest_heute is not None else None,
        "ausgezahlt_bis_heute": float(ausgezahlt) if dp.auszahlungen_von(d) else None,
        "restschuld_zinsbindungsende": float(rest_zb) if rest_zb is not None else None,
        "getilgt_am": getilgt,
        "zinsen_summe": float(sum((z.zinsen for z in raten), Decimal(0))),
        "hinweise": hinweise,
        "zeilen": [z.__dict__ for z in plan.zeilen],
        "bank_verglichen": verglichen,
        "abweichungen": _abweichungen(abw),
    }


# --- Tilgungsplan der Bank ---
def _bank_speichern(db: Session, d: Darlehen, zeilen: list[BankplanZeile]) -> dict:
    if not zeilen:
        raise HTTPException(status_code=422, detail="Der Tilgungsplan enthält keine Zeilen.")
    db.query(Tilgungsplan).filter(Tilgungsplan.darlehen_id == d.id).delete()
    for z in sorted(zeilen, key=lambda z: z.datum):
        db.add(Tilgungsplan(darlehen_id=d.id, datum=z.datum, rate=z.rate, zinsanteil=z.zinsanteil, tilgungsanteil=z.tilgungsanteil, restschuld=z.restschuld))
    db.commit()
    db.refresh(d)
    verglichen, abw, unklar = dp.abgleich(d, dp.berechnen(d))
    return {"zeilen": len(zeilen), "verglichen": verglichen, "abweichungen": _abweichungen(abw), "unklar": unklar}


@router.get("/{darlehen_id}/bankplan", dependencies=[nur_admin], response_model=List[BankplanZeile])
def bank_lesen(darlehen_id: int, db: Session = Depends(get_db)):
    d = _darlehen(db, darlehen_id)
    return [{"datum": t.datum, "rate": float(t.rate), "zinsanteil": float(t.zinsanteil) if t.zinsanteil is not None else None,
             "tilgungsanteil": float(t.tilgungsanteil) if t.tilgungsanteil is not None else None,
             "restschuld": float(t.restschuld) if t.restschuld is not None else None} for t in sorted(d.tilgungsplan, key=lambda t: t.datum)]


@router.put("/{darlehen_id}/bankplan", dependencies=[nur_admin], response_model=BankplanErgebnis)
def bank_ersetzen(darlehen_id: int, zeilen: List[BankplanZeile], db: Session = Depends(get_db)):
    """Ersetzt den Tilgungsplan der Bank (z. B. aus einer Bankanbindung)."""
    return _bank_speichern(db, _darlehen(db, darlehen_id), zeilen)


@router.delete("/{darlehen_id}/bankplan", dependencies=[nur_admin], status_code=204)
def bank_loeschen(darlehen_id: int, db: Session = Depends(get_db)):
    _darlehen(db, darlehen_id)
    db.query(Tilgungsplan).filter(Tilgungsplan.darlehen_id == darlehen_id).delete()
    db.commit()


SPALTEN = {
    "datum": ("datum", "fällig", "faellig", "termin", "valuta", "date"),
    "rate": ("rate", "annuität", "annuitaet", "zahlung", "leistung", "betrag"),
    "zinsanteil": ("zins",),
    "tilgungsanteil": ("tilgung",),
    "restschuld": ("restschuld", "saldo", "rest", "kapital"),
}


def _zahl(text: str) -> Optional[float]:
    t = re.sub(r"[^\d,.\-]", "", text or "")
    if not t:
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(Decimal(t))
    except InvalidOperation:
        return None


def _datum(text: str) -> Optional[date]:
    text = (text or "").strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


class _Semikolon(csv.excel):
    delimiter = ";"


def csv_lesen(inhalt: str) -> list[BankplanZeile]:
    inhalt = inhalt.lstrip("﻿")
    try:
        dialekt = csv.Sniffer().sniff(inhalt[:4096], delimiters=";,\t")
    except csv.Error:
        dialekt = _Semikolon
    zeilen = list(csv.reader(io.StringIO(inhalt), dialekt))
    kopf_index, zuordnung = None, {}
    for i, zeile in enumerate(zeilen[:20]):
        kandidaten = {}
        for j, zelle in enumerate(zeile):
            name = zelle.strip().lower()
            for feld, worte in SPALTEN.items():
                if feld not in kandidaten and any(w in name for w in worte):
                    # "Zins" darf nicht die Spalte "Zinssatz" treffen
                    if feld == "zinsanteil" and "satz" in name:
                        continue
                    kandidaten[feld] = j
                    break
        if "datum" in kandidaten and ("restschuld" in kandidaten or "rate" in kandidaten):
            kopf_index, zuordnung = i, kandidaten
            break
    if kopf_index is None:
        raise HTTPException(status_code=422, detail="Keine Kopfzeile erkannt. Erwartet werden Spalten wie Datum, Rate, Zinsen, Tilgung, Restschuld.")
    ergebnis = []
    for zeile in zeilen[kopf_index + 1:]:
        wert = lambda f: zeile[zuordnung[f]] if f in zuordnung and zuordnung[f] < len(zeile) else ""
        tag = _datum(wert("datum"))
        if tag is None:
            continue
        zins, tilgung = _zahl(wert("zinsanteil")), _zahl(wert("tilgungsanteil"))
        rate = _zahl(wert("rate"))
        if rate is None:
            rate = (zins or 0) + (tilgung or 0)
        ergebnis.append(BankplanZeile(datum=tag, rate=rate, zinsanteil=zins, tilgungsanteil=tilgung, restschuld=_zahl(wert("restschuld"))))
    return ergebnis


@router.post("/{darlehen_id}/bankplan/csv", dependencies=[nur_admin], response_model=BankplanErgebnis)
async def bank_csv(darlehen_id: int, datei: UploadFile = File(...), db: Session = Depends(get_db)):
    d = _darlehen(db, darlehen_id)
    roh = await datei.read()
    if len(roh) > 2_000_000:
        raise HTTPException(status_code=413, detail="Die Datei ist zu groß (höchstens 2 MB).")
    try:
        inhalt = roh.decode("utf-8")
    except UnicodeDecodeError:
        inhalt = roh.decode("cp1252")
    return _bank_speichern(db, d, csv_lesen(inhalt))


# --- Zinsen als Ausgabe übernehmen ---
def _vorschlaege(db: Session, d: Darlehen, von: date, bis: date) -> list[dict]:
    plan = dp.berechnen(d, bis=bis)
    # Nur Ausgaben mit Schuldzinsposition decken Zinsen ab – dieselbe Qualifikation wie im Abweichungsendpunkt
    vorhanden = [a for a in db.query(Ausgabe).filter(Ausgabe.darlehen_id == d.id).all()
                 if a.leistung_von and a.leistung_bis
                 and any(p.kategorie == "schuldzinsen" for p in a.positionen)]
    ergebnis, vorher = [], dp.effektiver_beginn(d) or von
    for z in plan.zeilen:
        if not dp.zinsereignis(z):  # Rate/Bank oder Sondertilgung mit Zinsbetrag (Schlusszinsen)
            continue
        periode_von = vorher + timedelta(days=1)
        vorher = z.datum
        if not (von <= z.datum <= bis) or z.zinsen <= 0:
            continue
        treffer = next((a for a in vorhanden if a.leistung_von and a.leistung_bis and a.leistung_von <= z.datum <= a.leistung_bis), None)
        ergebnis.append({"datum": z.datum, "von": periode_von, "zinsen": float(z.zinsen), "uebernommen": treffer is not None,
                         "ausgabe_id": treffer.id if treffer else None})
    return ergebnis


@router.get("/{darlehen_id}/zinsen", dependencies=[nur_admin], response_model=List[ZinsVorschlag])
def zinsen_vorschlag(darlehen_id: int, von: date, bis: date, db: Session = Depends(get_db)):
    return _vorschlaege(db, _darlehen(db, darlehen_id), von, bis)


@router.get("/{darlehen_id}/zinsen/abweichungen", dependencies=[nur_admin], response_model=List[ZinsAbweichung])
def zinsen_abweichungen(darlehen_id: int, db: Session = Depends(get_db)):
    """Übernommene Ausgaben mit abweichender Planrate (T6a: nur lesend melden, nie automatisch ändern).

    Vergleicht die Beträge je Rate bzw. über den vollen Leistungszeitraum einer Sammelübernahme
    (Fachentscheidung): keine Planrate im Zeitraum oder Plan-Zinssumme ≠ übernommener Betrag.
    """
    d = _darlehen(db, darlehen_id)
    plan = dp.berechnen(d)
    # Schlusszinsen einer Sondertilgung gehören als Plan-Zins in den Vergleich
    raten = [z for z in plan.zeilen if dp.zinsereignis(z)]
    abw = []
    ausgaben = db.query(Ausgabe).filter(Ausgabe.darlehen_id == d.id).order_by(Ausgabe.datum, Ausgabe.id).all()
    # Darlehen über mehrere Objekte: Die Ausgaben der Objekte ergeben erst zusammen die Zinsen des Zeitraums.
    objekte = {a.immobilie_id for a in ausgaben}
    je_zeitraum: dict[tuple, Decimal] = {}
    if len(objekte) > 1:
        for a in ausgaben:
            je_zeitraum[a.leistung_von, a.leistung_bis] = je_zeitraum.get((a.leistung_von, a.leistung_bis), Decimal(0)) + sum(
                (auf_cent(p.betrag) for p in a.positionen if p.kategorie == "schuldzinsen"), Decimal(0))
    gemeldet = set()
    for a in ausgaben:
        if not (a.leistung_von and a.leistung_bis):
            continue
        pos = [p for p in a.positionen if p.kategorie == "schuldzinsen"]
        if not pos:
            continue  # keine Schuldzinsposition: keine Zinsübernahme, nicht vergleichen
        betrag = sum((auf_cent(p.betrag) for p in pos), Decimal(0))
        if je_zeitraum:
            if (a.leistung_von, a.leistung_bis) in gemeldet:
                continue
            gemeldet.add((a.leistung_von, a.leistung_bis))
            betrag = je_zeitraum[a.leistung_von, a.leistung_bis]
        treffer = [z for z in raten if a.leistung_von <= z.datum <= a.leistung_bis]
        if not treffer:
            abw.append(ZinsAbweichung(ausgabe_id=a.id, datum=a.datum, von=a.leistung_von, bis=a.leistung_bis, betrag=float(betrag),
                                      erwartet=None,
                                      hinweis="Keine Planrate im Leistungszeitraum (Rate entfallen oder verschoben); Ausgabe bleibt bis zur bewussten Korrektur erhalten."))
            continue
        erwartet = sum((z.zinsen for z in treffer), Decimal(0))
        if auf_cent(erwartet) != betrag:
            abw.append(ZinsAbweichung(ausgabe_id=a.id, datum=a.datum, von=a.leistung_von, bis=a.leistung_bis, betrag=float(betrag),
                                      erwartet=float(auf_cent(erwartet)),
                                      hinweis=f"Plan {auf_cent(erwartet)} € vs. übernommen {betrag} € im Leistungszeitraum; Ausgabe bleibt bis zur bewussten Korrektur erhalten."))
    return abw


@router.post("/{darlehen_id}/zinsen", dependencies=[nur_admin], response_model=ZinsenErgebnis, status_code=201)
def zinsen_uebernehmen(darlehen_id: int, payload: ZinsenUebernehmen, request: Request, db: Session = Depends(get_db)):
    """Legt für noch nicht übernommene Monate Ausgaben mit der Kategorie Schuldzinsen an."""
    admin_aenderung(db, request)
    d = _darlehen(db, darlehen_id)
    if payload.bis < payload.von:
        raise HTTPException(status_code=422, detail="Der Zeitraum endet vor seinem Beginn.")
    offen = [v for v in _vorschlaege(db, d, payload.von, payload.bis) if not v["uebernommen"]]
    if not offen:
        db.rollback()
        return {"angelegt": 0, "summe": 0.0, "ausgabe_ids": []}
    gruppen = [offen] if payload.zusammenfassen else [[v] for v in offen]
    neu = []
    for g in gruppen:
        summe = auf_cent(sum((Decimal(str(v["zinsen"])) for v in g), Decimal(0)))
        letzter = g[-1]["datum"]
        # Darlehen über mehrere Objekte: je Objekt eine Ausgabe mit seinem Anteil
        for immobilie_id, betrag in objekt_betraege(d, summe).items():
            if betrag <= 0:
                continue
            a = Ausgabe(datum=letzter, bezahlt_am=letzter, lieferant=d.kreditgeber, immobilie_id=immobilie_id, erwerb_id=d.erwerb_id,
                        darlehen_id=d.id, leistung_von=g[0]["von"], leistung_bis=letzter,
                        beschreibung="Schuldzinsen laut Darlehensplan" + (f" ({len(g)} Raten)" if len(g) > 1 else ""),
                        positionen=[AusgabePosition(kategorie="schuldzinsen", betrag=betrag, umlagefaehig=False)])
            db.add(a)
            neu.append(a)
    db.commit()
    return {"angelegt": len(neu), "summe": float(sum((Decimal(str(v["zinsen"])) for v in offen), Decimal(0))), "ausgabe_ids": [a.id for a in neu]}


@router.post("/{darlehen_id}/zinsen/aufteilen", dependencies=[nur_admin], response_model=ZinsenErgebnis)
def zinsen_aufteilen(darlehen_id: int, payload: ZinsenAufteilen, request: Request, db: Session = Depends(get_db)):
    """Früher übernommene Zinsen eines Darlehens über mehrere Objekte auf die Objekte verteilen, ab dem gewählten Jahr."""
    admin_aenderung(db, request)
    d = _darlehen(db, darlehen_id)
    if len(objekt_anteile(d)) < 2:
        raise HTTPException(status_code=422, detail="Das Darlehen finanziert nur ein Objekt.")
    neu: list[Ausgabe] = []
    summe = Decimal(0)
    for a in ungeteilte_zinsen(db, d, payload.ab_jahr):
        [position] = a.positionen
        teile = objekt_betraege(d, auf_cent(position.betrag))
        protokollieren(db, a, "korrigiert", "Schuldzinsen auf die finanzierten Objekte verteilt",
                       {"betrag": str(position.betrag), "teile": {str(i): str(b) for i, b in teile.items()}})
        summe += position.betrag
        position.betrag = teile.pop(d.immobilie_id)
        for immobilie_id, betrag in teile.items():
            if betrag > 0:
                neu.append(Ausgabe(datum=a.datum, bezahlt_am=a.bezahlt_am, lieferant=a.lieferant, immobilie_id=immobilie_id,
                                   erwerb_id=a.erwerb_id, darlehen_id=d.id, leistung_von=a.leistung_von, leistung_bis=a.leistung_bis,
                                   beschreibung=a.beschreibung,
                                   positionen=[AusgabePosition(kategorie="schuldzinsen", betrag=betrag, umlagefaehig=False)]))
    db.add_all(neu)
    db.commit()
    return {"angelegt": len(neu), "summe": float(summe), "ausgabe_ids": [a.id for a in neu]}
