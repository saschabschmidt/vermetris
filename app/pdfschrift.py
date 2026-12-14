"""Unicode-Schrift für die PDF-Berichte (14.12.2026).

Die eingebauten PDF-Schriften (Helvetica) kennen nur Windows-1252; Zeichen wie „−“, „→“, „≤“ oder Namen
wie „Łukasz“ erschienen als Kästchen. Liberation Sans (SIL OFL 1.1) hat dieselben Laufweiten wie Helvetica,
Umbrüche verschieben sich also nicht.

Die Schrift wird als eigene Familie „LiberationSans“ registriert und als Grundschrift von reportlab gesetzt
(rl_config.canvas_basefontname). Das muss vor dem ersten Import von reportlab.lib.styles geschehen, weil
reportlab dort die Grundschrift übernimmt; deshalb importiert app/__init__.py dieses Modul.

Fehlt die Schrift oder ist VERMETRIS_PDF_UNICODE=aus gesetzt (Tests, die Text im Inhaltsstrom suchen),
bleibt es bei Helvetica.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

SCHRIFTEN_ENV = "VERMETRIS_SCHRIFTEN"
UNICODE_ENV = "VERMETRIS_PDF_UNICODE"
FAMILIE = "LiberationSans"
_ORDNER = ("/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/truetype/liberation")
_DATEIEN = ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf")
_NAMEN = (FAMILIE, f"{FAMILIE}-Bold", f"{FAMILIE}-Italic", f"{FAMILIE}-BoldItalic")


def _dateien() -> list[Path] | None:
    for o in (os.environ.get(SCHRIFTEN_ENV), *_ORDNER):
        if o:
            pfade = [Path(o) / d for d in _DATEIEN]
            if all(p.is_file() for p in pfade):
                return pfade
    return None


def registrieren() -> bool:
    """Registriert die Familie LiberationSans (idempotent); False, wenn die Dateien fehlen."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if FAMILIE in pdfmetrics.getRegisteredFontNames():
        return True
    pfade = _dateien()
    if pfade is None:
        return False
    for name, pfad in zip(_NAMEN, pfade):
        pdfmetrics.registerFont(TTFont(name, str(pfad)))
    pdfmetrics.registerFontFamily(FAMILIE, normal=_NAMEN[0], bold=_NAMEN[1], italic=_NAMEN[2], boldItalic=_NAMEN[3])
    return True


def _einrichten() -> bool:
    if os.environ.get(UNICODE_ENV, "").strip().lower() == "aus":
        return False
    if not registrieren():
        logging.getLogger(__name__).warning(
            "Liberation-Schriften nicht gefunden (Paket fonts-liberation2 oder %s); PDF-Berichte zeigen nur Windows-1252-Zeichen.",
            SCHRIFTEN_ENV)
        return False
    from reportlab import rl_config

    rl_config.canvas_basefontname = FAMILIE  # Grundschrift für Stilvorlagen, Tabellenzellen und Canvas
    return True


AKTIV = _einrichten()
NORMAL = _NAMEN[0] if AKTIV else "Helvetica"
FETT = _NAMEN[1] if AKTIV else "Helvetica-Bold"
