"""Halbjahressätze gemäß § 247 BGB aus Installation, Bundesbank und manueller Pflege."""
from __future__ import annotations

import csv
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import sqlite_schreibsperre
from app.models_mahnwesen import Basiszinssatz
from app.services.audit import protokollieren

ZEITREIHE = "BBIN1.M.DE.BBK.BBKBAS2.EUR.ME"
QUELLE = f"Deutsche Bundesbank, {ZEITREIHE}"
URL = "https://api.statistiken.bundesbank.de/rest/data/BBIN1/M.DE.BBK.BBKBAS2.EUR.ME?format=sdmx_csv"
MITGELIEFERT = Path(__file__).resolve().parents[1] / "data" / "basiszinssatz.csv"


class BasiszinsFehler(ValueError):
    pass


class BundesbankFehler(ValueError):
    pass


@dataclass(frozen=True)
class Satz:
    satz: Decimal
    quelle: str = "mitgeliefert"


@dataclass(frozen=True)
class Periode:
    von: date
    bis: date  # ausschließlich
    basiszins: Satz


def halbjahresbeginn(tag: date) -> date:
    return date(tag.year, 1 if tag.month < 7 else 7, 1)


def halbjahre(von: date, bis: date) -> Iterator[tuple[date, date, date]]:
    """Zerlegt [von, bis) in Zeiträume mit dem zugehörigen Halbjahresbeginn."""
    while von < bis:
        beginn = halbjahresbeginn(von)
        if beginn.month == 1:
            ende = min(bis, date(von.year, 7, 1))
        else:
            ende = bis if bis.year == von.year else date(von.year + 1, 1, 1)
        yield von, ende, beginn
        von = ende


def basiszins_perioden(von: date, bis: date, saetze: Mapping[date, Satz]) -> list[Periode]:
    """Ordnet jedem Teil des halboffenen Zeitraums seinen veröffentlichten oder erfassten Satz zu."""
    perioden = []
    for anfang, ende, beginn in halbjahre(von, bis):
        if beginn not in saetze:
            nummer = 1 if beginn.month == 1 else 2
            raise BasiszinsFehler(f"Basiszinssatz für das {nummer}. Halbjahr {beginn.year} fehlt ({beginn:%d.%m.%Y}).")
        perioden.append(Periode(anfang, ende, saetze[beginn]))
    return perioden


def sdmx_lesen(inhalt: bytes) -> dict[date, Decimal]:
    """Liest das semikolongetrennte SDMX-CSV der Bundesbank (Monatsendstände)."""
    try:
        zeilen = csv.DictReader(StringIO(inhalt.decode("utf-8-sig")), delimiter=";", strict=True)
        if not {"BBK_ID", "TIME_PERIOD", "OBS_VALUE"} <= set(zeilen.fieldnames or ()):
            raise ValueError("Spalten fehlen")
        werte: dict[date, Decimal] = {}
        for zeile in zeilen:
            if zeile["BBK_ID"] != ZEITREIHE:
                raise ValueError("Falsche Zeitreihe")
            monat = date.fromisoformat(zeile["TIME_PERIOD"] + "-01")
            if monat.month not in (1, 7):
                continue
            rohwert = zeile["OBS_VALUE"].strip()
            if rohwert in ("", "."):
                continue
            satz = Decimal(rohwert)
            if not satz.is_finite() or abs(satz) >= 10000 or satz != round(satz, 4) or monat in werte:
                raise ValueError("Ungültiger oder mehrfacher Satz")
            werte[monat] = satz
        if not werte:
            raise ValueError("Keine Halbjahressätze")
        return werte
    except (ValueError, TypeError, AttributeError, InvalidOperation, csv.Error) as exc:
        raise BundesbankFehler("Die Bundesbank hat keine lesbaren Basiszinssätze im erwarteten SDMX-CSV-Format geliefert.") from exc


def herunterladen() -> bytes:
    grenze = 2 * 1024 * 1024
    try:
        with urlopen(URL, timeout=15) as antwort:  # noqa: S310 – feste HTTPS-Adresse
            inhalt = antwort.read(grenze + 1)
    except (URLError, OSError) as exc:
        raise BundesbankFehler("Die Bundesbank ist zurzeit nicht erreichbar. Bitte später erneut versuchen.") from exc
    if len(inhalt) > grenze:
        raise BundesbankFehler("Die Antwort der Bundesbank ist unerwartet groß.")
    return inhalt


def liste(db: Session) -> list[Basiszinssatz]:
    return list(db.scalars(select(Basiszinssatz).order_by(Basiszinssatz.gueltig_ab)))


def _satz_speichern(db: Session, eintrag: Basiszinssatz | None, tag: date, satz: Decimal, quelle: str) -> Basiszinssatz:
    grund = {
        "manuell": "Basiszinssatz manuell erfasst.",
        "bundesbank": "Basiszinssatz aus der Zeitreihe der Deutschen Bundesbank übernommen.",
        "mitgeliefert": "Mitgelieferten Basiszinssatz ergänzt.",
    }[quelle]
    werte = {"gueltig_ab": tag, "satz": satz, "quelle": quelle}
    if eintrag is None:
        eintrag = Basiszinssatz(**werte)
        db.add(eintrag)
        db.flush()
        protokollieren(db, eintrag, "angelegt", grund)
    elif (eintrag.satz, eintrag.quelle) != (satz, quelle):
        protokollieren(db, eintrag, "geaendert", grund, werte)
        eintrag.satz, eintrag.quelle = satz, quelle
    return eintrag


def ergaenzen(db: Session) -> None:
    """Ergänzt beim Start ausschließlich fehlende Halbjahre."""
    with MITGELIEFERT.open(encoding="utf-8", newline="") as datei:
        saetze = {date.fromisoformat(z["gueltig_ab"]): Decimal(z["satz"])
                  for z in csv.DictReader((z for z in datei if not z.startswith("#")), delimiter=";")}
    sqlite_schreibsperre(db)
    vorhanden = {e.gueltig_ab for e in liste(db)}
    for tag in sorted(saetze.keys() - vorhanden):
        _satz_speichern(db, None, tag, saetze[tag], "mitgeliefert")
    db.commit()


def manuell_speichern(db: Session, tag: date, satz: Decimal) -> Basiszinssatz:
    if tag != halbjahresbeginn(tag):
        raise BasiszinsFehler("Der Basiszinssatz muss ab dem 1. Januar oder 1. Juli gelten.")
    sqlite_schreibsperre(db)
    eintrag = db.scalar(select(Basiszinssatz).filter_by(gueltig_ab=tag).with_for_update())
    eintrag = _satz_speichern(db, eintrag, tag, satz, "manuell")
    db.commit()
    return eintrag


def manuell_loeschen(db: Session, tag: date) -> None:
    sqlite_schreibsperre(db)
    eintrag = db.scalar(select(Basiszinssatz).filter_by(gueltig_ab=tag).with_for_update())
    if eintrag is None:
        raise LookupError("Basiszinssatz nicht gefunden.")
    if eintrag.quelle != "manuell":
        raise BasiszinsFehler("Nur manuell erfasste Basiszinssätze können gelöscht werden.")
    protokollieren(db, eintrag, "geloescht", "Manuellen Basiszinssatz gelöscht.")
    db.delete(eintrag)
    db.commit()


def abrufen(db: Session) -> dict:
    werte = sdmx_lesen(herunterladen())
    sqlite_schreibsperre(db)
    vorhanden = {e.gueltig_ab: e for e in db.scalars(
        select(Basiszinssatz).order_by(Basiszinssatz.gueltig_ab).with_for_update()
    )}
    abweichungen = []
    uebernommen = 0
    for tag, satz in sorted(werte.items()):
        eintrag = vorhanden.get(tag)
        manuell = eintrag is not None and eintrag.quelle == "manuell"
        if eintrag is not None and eintrag.satz != satz:
            abweichungen.append({"gueltig_ab": tag, "vorhanden": eintrag.satz, "bundesbank": satz,
                                 "uebernommen": not manuell})
        if not manuell and (eintrag is None or (eintrag.satz, eintrag.quelle) != (satz, "bundesbank")):
            _satz_speichern(db, eintrag, tag, satz, "bundesbank")
            uebernommen += 1
    db.commit()
    return {"uebernommen": uebernommen, "abweichungen": abweichungen}
