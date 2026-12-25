"""Gemeinsamer Stil der PDF-Berichte: Schrift, Farben, Linien.

Berichte und Diagramme verwenden nur diese Namen statt eigener Farbwerte. Fachliche
Festlegungen eines Berichts (z. B. Zeiträume eines Diagramms) bleiben im jeweiligen Modul.
"""
from reportlab.lib import colors

from app import pdfschrift

# Schrift: Liberation Sans (Unicode, Laufweiten wie Helvetica), sonst Helvetica; siehe app/pdfschrift.py
SCHRIFT = pdfschrift.NORMAL
SCHRIFT_FETT = pdfschrift.FETT
SCHRIFT_MONO = pdfschrift.MONO
UNICODE = pdfschrift.AKTIV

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
AKZENT = colors.HexColor("#23425C")  # Absender, Überschriften, Ergebnis
BRIEF_TEXT = colors.HexColor("#1F2328")
BRIEF_GRAU = colors.HexColor("#5B6670")  # Beschriftungen und Fußzeile
HINWEIS_RAHMEN = colors.HexColor("#8A6D1D")
HINWEIS_FLAECHE = colors.HexColor("#FBF6E4")

# Diagramme
BLAU = colors.HexColor("#257de0")
ORANGE = colors.HexColor("#f47230")
GRAU = colors.HexColor("#888780")
RASTER = colors.HexColor("#e7e7e7")

# Digitale Grundrisse: dieselben Farben wie im SVG (app/services/grundriss_svg.py, STIL)
GRUNDRISS_TRAGEND = colors.HexColor("#5a5a54")
GRUNDRISS_WAND = colors.HexColor("#b9b8b1")
GRUNDRISS_LINIE_HELL = colors.HexColor("#8a8a82")
GRUNDRISS_FENSTER = colors.HexColor("#3a6ea5")
GRUNDRISS_TUER = colors.HexColor("#3a3a36")
GRUNDRISS_TEXT = colors.HexColor("#1f1f1c")
GRUNDRISS_TEXT_KLEIN = colors.HexColor("#55554f")
GRUNDRISS_ZONE = colors.Color(0, 0, 0, alpha=0.07)
GRUNDRISS_NEU = colors.HexColor("#2e8540")
GRUNDRISS_GEAENDERT = colors.HexColor("#c26d00")
GRUNDRISS_ENTFALLEN = colors.HexColor("#b3261e")


def mit_deckkraft(farbe: colors.Color, alpha: float) -> colors.Color:
    return colors.Color(farbe.red, farbe.green, farbe.blue, alpha=alpha)


def aus_hex(wert: str) -> colors.Color:
    """Farbe aus einem Hex-Wert, der aus einer anderen gemeinsamen Quelle stammt (z. B. Raumfarben der Grundrisse)."""
    return colors.HexColor(wert)
