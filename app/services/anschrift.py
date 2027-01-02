"""Schreibweise von Anschriften in Briefen."""
from __future__ import annotations

import re

# Trennstelle vor „12345 Ort“ oder „D-12345 Ort“: Komma, oder nur Leerzeichen nach der Hausnummer.
# Ohne folgenden Ortsnamen zählen fünf Ziffern nicht als Postleitzahl (z. B. ein Teil einer Telefonnummer).
VOR_POSTLEITZAHL = re.compile(r"(?:[ \t]*,[ \t]*|(?<=[\w.])[ \t]+)(?=(?:D[-–])?\d{5}[ \t]+[^\W\d])")


def brieflich(anschrift: str) -> str:
    """„Straße 1, 12345 Ort“ zweizeilig wie im Brief; vorhandene Zeilen bleiben."""
    return VOR_POSTLEITZAHL.sub("\n", anschrift)
