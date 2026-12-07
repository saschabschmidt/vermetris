"""Grunderwerbsteuer-Sätze und Schätzwerte für Nebenkosten.

Die Daten pflegt das Projekt in app/daten/grunderwerbsteuer.json mit Quelle und
Gültigkeit. Eine eigene Datei im selben Format kann sie lokal ersetzen
(Umgebungsvariable VERMETRIS_GREST_DATEI). Für Daten vor dem ersten hinterlegten
Gültigkeitsdatum eines Landes liefert Vermetris keinen Satz, statt zu raten.
"""
from __future__ import annotations

import json
import os
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Optional

STANDARD = Path(__file__).resolve().parents[1] / "daten" / "grunderwerbsteuer.json"


@lru_cache(maxsize=4)
def _laden(pfad: str) -> dict:
    return json.loads(Path(pfad).read_text(encoding="utf-8"))


def daten() -> dict:
    eigene = os.environ.get("VERMETRIS_GREST_DATEI")
    return _laden(eigene if eigene else str(STANDARD))


def satz(land: Optional[str], stichtag: date) -> Optional[dict]:
    """Satz für Land und Datum oder None, wenn nichts hinterlegt ist."""
    if not land:
        return None
    d = daten()
    passend = [s for s in d["saetze"] if s["land"] == land and date.fromisoformat(s["gueltig_ab"]) <= stichtag]
    if not passend:
        return None
    aktuell = max(passend, key=lambda s: s["gueltig_ab"])
    return {"land": land, "satz": aktuell["satz"], "gueltig_ab": aktuell["gueltig_ab"], "stand": d["stand"],
            "quellen": d["quellen"], "hinweis": d["hinweis"]}


def schaetzwerte() -> dict:
    return dict(daten().get("schaetzwerte", {}))
