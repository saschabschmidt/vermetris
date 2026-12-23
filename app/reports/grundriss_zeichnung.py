"""Zeichnung eines digitalen Grundrisses für PDF-Berichte.

Zeichnet dieselben Formen wie das SVG (`app.services.grundriss_svg.szene`) mit reportlab, ohne
zusätzliche Bibliothek für SVG. Browser und Bericht zeigen so dieselbe Zeichnung.
"""
from __future__ import annotations

import math

from reportlab.graphics.shapes import Drawing, Line, Polygon, PolyLine, String
from reportlab.lib import colors

from app.reports import stil
from app.services.grundriss_svg import Form, Szene

# Kleinste Schriftgröße in Punkt, damit Raumnamen auch bei kleinem Maßstab lesbar bleiben
MIN_SCHRIFT = 5.5

_FLAECHEN = {
    "zone": stil.GRUNDRISS_ZONE,
    "aussparung": stil.GRUNDRISS_LINIE_HELL,
    "wand": stil.GRUNDRISS_WAND,
    "tragend": stil.GRUNDRISS_TRAGEND,
    "luecke": stil.WEISS,
    "markiert-neu": stil.mit_deckkraft(stil.GRUNDRISS_NEU, 0.35),
    "markiert-geaendert": stil.mit_deckkraft(stil.GRUNDRISS_GEAENDERT, 0.3),
    "raum-neu": stil.mit_deckkraft(stil.GRUNDRISS_NEU, 0.15),
    "raum-geaendert": stil.mit_deckkraft(stil.GRUNDRISS_GEAENDERT, 0.12),
}
# Klasse: (Farbe, Breite in SVG-Einheiten, Strichmuster in SVG-Einheiten)
_LINIEN: dict[str, tuple[colors.Color, float, tuple[float, ...] | None]] = {
    "zone": (stil.GRUNDRISS_LINIE_HELL, 1, (6, 4)),
    "umriss": (stil.GRUNDRISS_TRAGEND, 2, None),
    "fenster": (stil.GRUNDRISS_FENSTER, 2, None),
    "tuer": (stil.GRUNDRISS_TUER, 2, None),
    "schwenk": (stil.GRUNDRISS_LINIE_HELL, 1, (4, 3)),
    "massstab": (stil.GRUNDRISS_TEXT, 4, None),
    "markiert-neu": (stil.GRUNDRISS_NEU, 4, None),
    "markiert-geaendert": (stil.GRUNDRISS_GEAENDERT, 4, None),
    "markiert-entfallen": (stil.GRUNDRISS_ENTFALLEN, 3, (8, 5)),
    "raum-neu": (stil.GRUNDRISS_NEU, 3, None),
    "raum-geaendert": (stil.GRUNDRISS_GEAENDERT, 3, None),
    "raum-entfallen": (stil.GRUNDRISS_ENTFALLEN, 2, (8, 5)),
}
# Klasse: (fett, Größe in SVG-Einheiten, Farbe, Ausrichtung)
_TEXTE = {
    "name": (True, 17, stil.GRUNDRISS_TEXT, "middle"),
    "flaeche": (False, 15, stil.GRUNDRISS_TEXT, "middle"),
    "geschoss": (True, 18, stil.GRUNDRISS_TEXT, "start"),
    "klein": (False, 14, stil.GRUNDRISS_TEXT_KLEIN, "start"),
    "entfallen": (False, 15, stil.GRUNDRISS_ENTFALLEN, "middle"),
}


def _bogenpunkte(f: Form, schritte: int = 12) -> list[tuple[float, float]]:
    """Viertelkreis des Türschwenks als Polylinie (kürzerer Bogen zwischen Anfang und Ende)."""
    assert f.mitte is not None
    (mx, my), (a, b) = f.mitte, f.punkte
    w1 = math.atan2(a[1] - my, a[0] - mx)
    w2 = math.atan2(b[1] - my, b[0] - mx)
    delta = (w2 - w1 + math.pi) % (2 * math.pi) - math.pi
    return [(mx + f.radius * math.cos(w1 + delta * i / schritte), my + f.radius * math.sin(w1 + delta * i / schritte))
            for i in range(schritte + 1)]


def als_drawing(s: Szene, max_breite: float, max_hoehe: float) -> Drawing:
    """reportlab-Zeichnung der Szene, eingepasst in die Größe (Punkt), Seitenverhältnis bleibt."""
    faktor = min(max_breite / s.breite, max_hoehe / s.hoehe)
    d = Drawing(s.breite * faktor, s.hoehe * faktor)

    def p(x: float, y: float) -> tuple[float, float]:
        return x * faktor, (s.hoehe - y) * faktor

    def flach(punkte: list[tuple[float, float]]) -> list[float]:
        return [k for x, y in punkte for k in p(x, y)]

    def strich(klasse: str) -> dict:
        for k in klasse.split():
            if k in _LINIEN:
                farbe, breite, muster = _LINIEN[k]
                return {"strokeColor": farbe, "strokeWidth": max(breite * faktor, 0.2),
                        "strokeDashArray": [m * faktor for m in muster] if muster else None}
        return {"strokeColor": None, "strokeWidth": 0}

    for f in s.formen:
        if f.art == "polygon":
            klassen = f.klasse.split()
            fuellung = stil.aus_hex(f.farbe) if f.farbe else _FLAECHEN.get(klassen[0])
            d.add(Polygon(flach(f.punkte), fillColor=fuellung, **strich(f.klasse)))
        elif f.art == "linie":
            (x1, y1), (x2, y2) = p(*f.punkte[0]), p(*f.punkte[1])
            d.add(Line(x1, y1, x2, y2, **strich(f.klasse)))
        elif f.art == "bogen":
            d.add(PolyLine(flach(_bogenpunkte(f)), fillColor=None, **strich(f.klasse)))
        else:
            fett, groesse, farbe, anker = _TEXTE.get(f.klasse, _TEXTE["klein"])
            x, y = p(*f.punkte[0])
            d.add(String(x, y, f.text, fontName=stil.SCHRIFT_FETT if fett else stil.SCHRIFT,
                         fontSize=max(groesse * faktor, MIN_SCHRIFT), fillColor=farbe, textAnchor=anker))
    return d
