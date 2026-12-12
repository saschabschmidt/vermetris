"""Gerichtsgebühr für das Mahnverfahren nach Nr. 1100 KV GKG."""
import csv
from datetime import date
from decimal import ROUND_CEILING, Decimal
from functools import cache
from pathlib import Path

from app.geld import auf_cent

TABELLE = Path(__file__).resolve().parents[1] / "data" / "gkg_gebuehren.csv"
KOSTBRAEG = date(2025, 6, 1)


@cache
def _tabellen() -> dict[date, list[tuple[int, Decimal]]]:
    fassungen: dict[date, list[tuple[int, Decimal]]] = {}
    with TABELLE.open(encoding="utf-8", newline="") as datei:
        for zeile in csv.DictReader((z for z in datei if not z.startswith("#")), delimiter=";"):
            beginn = date.fromisoformat(zeile["gueltig_ab"])
            fassungen.setdefault(beginn, []).append((int(zeile["wert_bis"]), Decimal(zeile["gebuehr"])))
    return {beginn: sorted(werte) for beginn, werte in fassungen.items()}


def mahngebuehr(wert: Decimal, antragsdatum: date) -> Decimal:
    tabellen = _tabellen()
    beginn = max((tag for tag in tabellen if tag <= antragsdatum), default=None)
    if beginn is None:
        raise ValueError("Für Anträge vor dem 01.01.2021 ist keine GKG-Tabelle hinterlegt.")
    if wert < 0:
        raise ValueError("Der Streitwert muss mindestens 0,00 € betragen.")
    tabelle = tabellen[beginn]
    gebuehr = next((gebuehr for grenze, gebuehr in tabelle if wert <= grenze), None)
    neu = antragsdatum >= KOSTBRAEG
    if gebuehr is None:
        grenze, letzte_gebuehr = tabelle[-1]
        schritte = ((wert - grenze) / 50_000).to_integral_value(rounding=ROUND_CEILING)
        gebuehr = letzte_gebuehr + schritte * (210 if neu else 198)
    return max(auf_cent(gebuehr / 2), Decimal("38.00" if neu else "36.00"))
