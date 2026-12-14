"""Gemeinsamer Stil der PDF-Berichte: Schrift, Farben, Linien (10.12.2026).

Berichte und Diagramme verwenden nur diese Namen statt eigener Farbwerte. Fachliche
Festlegungen eines Berichts (z. B. Zeiträume eines Diagramms) bleiben im jeweiligen Modul.
"""
import logging
import os
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.fonts import addMapping
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# Schrift
SCHRIFT = "Helvetica"
SCHRIFT_FETT = "Helvetica-Bold"

# Unicode-Schrift (14.12.2026): Die eingebauten PDF-Schriften Helvetica und Courier kennen nur
# Windows-1252. Zeichen wie „−“, „→“, „≤“ oder Namen wie „Łukasz“ erschienen als Kästchen.
# Liberation Sans/Mono (SIL OFL 1.1) hat dieselben Laufweiten wie Helvetica/Courier; registriert
# unter deren Namen gilt sie für alle Berichte, Stilvorlagen, Tabellen und Diagramme, ohne dass sich
# Umbrüche verschieben. Fehlt sie, bleibt es bei den eingebauten Schriften (mit Warnung).
SCHRIFTEN_ENV = "VERMETRIS_SCHRIFTEN"
# „aus“ behält die eingebauten Schriften. Die Tests setzen das, weil sie Text in den unkomprimierten
# Inhaltsströmen der PDFs suchen; bei eingebetteten TrueType-Teilschriften ist er dort nicht lesbar.
UNICODE_ENV = "VERMETRIS_PDF_UNICODE"
_ORDNER = ("/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/truetype/liberation")
_FAMILIEN = {
    "Helvetica": ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf", "LiberationSans-BoldItalic.ttf"),
    "Courier": ("LiberationMono-Regular.ttf", "LiberationMono-Bold.ttf", "LiberationMono-Italic.ttf", "LiberationMono-BoldItalic.ttf"),
}
_ENDUNGEN = {"Helvetica": ("", "-Bold", "-Oblique", "-BoldOblique"), "Courier": ("", "-Bold", "-Oblique", "-BoldOblique")}


def unicode_schrift_registrieren() -> bool:
    ordner = [o for o in (os.environ.get(SCHRIFTEN_ENV), *_ORDNER) if o]
    for o in ordner:
        dateien = {familie: [Path(o) / d for d in namen] for familie, namen in _FAMILIEN.items()}
        if not all(p.is_file() for pfade in dateien.values() for p in pfade):
            continue
        for familie, pfade in dateien.items():
            namen = [familie + e for e in _ENDUNGEN[familie]]
            for name, pfad in zip(namen, pfade):
                pdfmetrics.registerFont(TTFont(name, str(pfad)))
            for (fett, kursiv), name in zip(((0, 0), (1, 0), (0, 1), (1, 1)), namen):
                addMapping(familie, fett, kursiv, name)
        return True
    logging.getLogger(__name__).warning(
        "Liberation-Schriften nicht gefunden (Paket fonts-liberation2 oder %s); PDF-Berichte zeigen nur Windows-1252-Zeichen.",
        SCHRIFTEN_ENV)
    return False


UNICODE = os.environ.get(UNICODE_ENV, "").strip().lower() != "aus" and unicode_schrift_registrieren()

# Text und Grundfarbe
TEXT = colors.HexColor("#444441")  # Beschriftungen in Diagrammen
WEISS = colors.white

# Tabellen
KOPF_HINTERGRUND = colors.HexColor("#f2f2f2")  # Kopfzeile, Gruppen- und Summenzeilen
ZEILE_WECHSEL = colors.HexColor("#F3F4F6")  # jede zweite Zeile
LINIE = colors.HexColor("#dddddd")  # feine Trennlinien
GITTER = colors.grey  # vollständige Tabellengitter
LINIE_KRAEFTIG = colors.black  # Linie unter dem Kopf bzw. über der Summe
LINIE_DUENN = 0.25  # Stärke in pt
LINIE_MITTEL = 0.4
LINIE_STARK = 0.6
RAHMEN = 0.8

# Schreiben an Dritte (Betriebskostenabrechnung, Zinsbescheinigung)
FLAECHE_HELL = colors.HexColor("#EAEFF4")
LINIE_BLAUGRAU = colors.HexColor("#B9C4CE")
HINWEIS_RAHMEN = colors.HexColor("#8A6D1D")
HINWEIS_FLAECHE = colors.HexColor("#FBF6E4")

# Diagramme
BLAU = colors.HexColor("#257de0")
ORANGE = colors.HexColor("#f47230")
GRAU = colors.HexColor("#888780")
RASTER = colors.HexColor("#e7e7e7")
