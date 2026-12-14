"""Einheitliche Zeitbasis.

- Kalendertage (Fälligkeit, Stichtag „heute“) gelten in der Zeitzone des Betriebs, Standard Europe/Berlin,
  einstellbar über VERMETRIS_TZ (in compose.yaml auch als TZ gesetzt). Ein Container läuft meist in UTC; date.today() lieferte dort zwischen
  Mitternacht und 1 bzw. 2 Uhr deutscher Zeit noch den Vortag.
- Gespeicherte Zeitpunkte sind naive UTC-Werte; die Oberfläche rechnet sie in die Ortszeit des Browsers um.
- Uhrzeiten, die Nutzer einstellen (z. B. die Sicherung um 02:00), meinen die Ortszeit des Betriebs.
"""
from __future__ import annotations

import logging
import os
from datetime import date, datetime, timezone, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

STANDARD = "Europe/Berlin"
ZEITZONE_ENV = "VERMETRIS_TZ"
_log = logging.getLogger(__name__)


def zone() -> tzinfo:
    """Zeitzone des Betriebs; eine unbekannte Angabe fällt mit Warnung auf Europe/Berlin zurück."""
    return _zone(os.environ.get(ZEITZONE_ENV) or STANDARD)


@lru_cache(maxsize=8)
def _zone(name: str) -> tzinfo:
    for kandidat in dict.fromkeys((name, STANDARD)):
        try:
            z = ZoneInfo(kandidat)
        except (ZoneInfoNotFoundError, ValueError):
            continue
        if kandidat != name:
            _log.warning("Unbekannte Zeitzone %r in %s, verwende %s.", name, ZEITZONE_ENV, STANDARD)
        return z
    _log.warning("Keine Zeitzonendaten gefunden (Paket tzdata fehlt?), verwende UTC.")
    return timezone.utc


def heute() -> date:
    """Heutiges Datum in der Zeitzone des Betriebs."""
    return datetime.now(zone()).date()


def jetzt() -> datetime:
    """Aktueller Zeitpunkt als naiver UTC-Wert, so wie Zeitpunkte gespeichert werden."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def ortszeit(zeitpunkt: datetime | None = None) -> datetime:
    """Naiver UTC-Zeitpunkt (Standard: jetzt) als naive Ortszeit des Betriebs, z. B. für Anzeigen in Berichten."""
    utc = (zeitpunkt or jetzt()).replace(tzinfo=timezone.utc)
    return utc.astimezone(zone()).replace(tzinfo=None)


def nach_utc(ortszeit_wert: datetime) -> datetime:
    """Naive Ortszeit des Betriebs als naiver UTC-Zeitpunkt (bei der Zeitumstellung gilt die erste Belegung)."""
    return ortszeit_wert.replace(tzinfo=zone(), fold=0).astimezone(timezone.utc).replace(tzinfo=None)
