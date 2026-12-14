"""Gemeinsamer Stil der PDF-Berichte: Schrift, Farben, Linien (10.12.2026).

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
HINWEIS_RAHMEN = colors.HexColor("#8A6D1D")
HINWEIS_FLAECHE = colors.HexColor("#FBF6E4")

# Diagramme
BLAU = colors.HexColor("#257de0")
ORANGE = colors.HexColor("#f47230")
GRAU = colors.HexColor("#888780")
RASTER = colors.HexColor("#e7e7e7")
