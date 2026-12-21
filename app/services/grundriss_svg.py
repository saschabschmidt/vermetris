"""Zeichnung eines Grundrisses als SVG.

Das SVG wird bei jeder Anfrage aus dem gespeicherten Modell berechnet und nie gespeichert. Es
ist reiner Text ohne zusätzliche Bibliothek. Raumnamen kommen aus einer fremden Quelle (z. B.
einem KI-Werkzeug) und werden deshalb maskiert.

Koordinaten im Modell: Meter, y nach oben. Im SVG: Zentimeter, y nach unten (gespiegelt).
Räume ohne Lage im Plan (nur Maße) werden nicht gezeichnet.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal
from xml.sax.saxutils import escape

from app.schemas_grundriss import Geschoss, GrundrissModell, Oeffnung, Raum, Wand
from app.services.grundriss import Pkt, berechnen, flaeche

SKALA = 100  # SVG-Einheiten je Meter
RAND = 60
TITELHOEHE = 40
FUSSHOEHE = 70
ABSTAND_GESCHOSSE = 80

FARBEN = {
    "wohnen": "#f3ead8", "schlafen": "#e3ecf5", "kind": "#e9f2e1", "arbeiten": "#eee6f3", "essen": "#f3ead8",
    "kueche": "#f6e3d6", "bad": "#dceff0", "wc": "#dceff0", "flur": "#efefea", "abstellraum": "#e8e6e1",
    "hauswirtschaft": "#e8e6e1", "balkon": "#e6f0dc", "loggia": "#e6f0dc", "terrasse": "#e6f0dc",
    "dachgarten": "#e6f0dc", "wintergarten_beheizt": "#e6f0dc", "wintergarten_unbeheizt": "#e6f0dc",
}
STANDARDFARBE = "#ecebe7"
TUEREN = {"tuer", "wohnungstuer", "balkontuer", "schiebetuer"}


def _zahl(wert: float) -> str:
    return f"{wert:.1f}".rstrip("0").rstrip(".") if wert != int(wert) else str(int(wert))


def _qm(wert: Decimal | float) -> str:
    return f"{float(wert):.2f}".replace(".", ",") + " m²"


def _im_polygon(p: Pkt, poly: list[Pkt]) -> bool:
    innen = False
    for i, a in enumerate(poly):
        b = poly[i - 1]
        if (a[1] > p[1]) != (b[1] > p[1]):
            x = a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if p[0] < x:
                innen = not innen
    return innen


def _abstand_rand(p: Pkt, poly: list[Pkt]) -> float:
    beste = math.inf
    for i, a in enumerate(poly):
        b = poly[i - 1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
        beste = min(beste, math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy))
    return beste


def beschriftungspunkt(poly: list[Pkt]) -> Pkt:
    """Punkt im Raum mit möglichst großem Abstand zum Rand (auch bei L-förmigen Räumen innen)."""
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    a = flaeche(poly) or 1.0
    cx = sum((poly[i][0] + poly[i - 1][0]) * (poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1]) for i in range(len(poly)))
    cy = sum((poly[i][1] + poly[i - 1][1]) * (poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1]) for i in range(len(poly)))
    vorzeichen = 1 if sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly))) >= 0 else -1
    schwerpunkt = (vorzeichen * cx / (6 * a), vorzeichen * cy / (6 * a))
    if _im_polygon(schwerpunkt, poly) and _abstand_rand(schwerpunkt, poly) > 0.4:
        return schwerpunkt
    beste, wert = schwerpunkt, -1.0
    schritte = 24
    for i in range(1, schritte):
        for j in range(1, schritte):
            p = (min(xs) + (max(xs) - min(xs)) * i / schritte, min(ys) + (max(ys) - min(ys)) * j / schritte)
            if _im_polygon(p, poly):
                d = _abstand_rand(p, poly)
                if d > wert:
                    beste, wert = p, d
    return beste


def _grenzen(g: Geschoss, waende: list[Wand] | None = None, raeume: list[Raum] | None = None) -> tuple[float, float, float, float] | None:
    punkte: list[Pkt] = []
    for w in [*g.waende, *(waende or [])]:
        h = w.staerke / 2
        punkte += [(w.von[0] - h, w.von[1] - h), (w.von[0] + h, w.von[1] + h), (w.bis[0] - h, w.bis[1] - h), (w.bis[0] + h, w.bis[1] + h)]
    for r in [*g.raeume, *(raeume or [])]:
        punkte += list(r.polygon or [])
    if not punkte:
        return None
    return min(p[0] for p in punkte), min(p[1] for p in punkte), max(p[0] for p in punkte), max(p[1] for p in punkte)


@dataclass
class Form:
    """Ein Element der Zeichnung in SVG-Koordinaten (Zentimeter, y nach unten).

    Dieselben Formen werden als SVG ausgegeben oder für PDF-Berichte mit reportlab gezeichnet, damit
    Browser und Bericht dasselbe zeigen.
    """
    art: Literal["polygon", "linie", "bogen", "text"]
    klasse: str
    punkte: list[tuple[float, float]]
    farbe: str | None = None
    text: str = ""
    # Nur bei Bögen: Mittelpunkt, Radius und Drehsinn im SVG-System
    mitte: tuple[float, float] | None = None
    radius: float = 0.0
    sweep: int = 0


@dataclass
class Szene:
    breite: float
    hoehe: float
    titel: str
    formen: list[Form] = field(default_factory=list)


@dataclass
class Markierung:
    """Hervorhebungen für den Vergleich zweier Fassungen (IDs je Geschoss)."""
    waende_neu: set[tuple[str, str]] = field(default_factory=set)
    waende_geaendert: set[tuple[str, str]] = field(default_factory=set)
    raeume_neu: set[tuple[str, str]] = field(default_factory=set)
    raeume_geaendert: set[tuple[str, str]] = field(default_factory=set)
    oeffnungen_neu: set[tuple[str, str]] = field(default_factory=set)
    oeffnungen_geaendert: set[tuple[str, str]] = field(default_factory=set)
    # Wände und Räume der früheren Fassung, die es nicht mehr gibt (oder die verschoben wurden), je Geschoss-ID
    waende_entfallen: dict[str, list[Wand]] = field(default_factory=dict)
    raeume_entfallen: dict[str, list[Raum]] = field(default_factory=dict)


class _Zeichnung:
    def __init__(self, x0: float, y_oben: float, versatz_x: float, versatz_y: float):
        self.x0, self.y_oben, self.vx, self.vy = x0, y_oben, versatz_x, versatz_y
        self.formen: list[Form] = []

    def p(self, punkt: Pkt) -> tuple[float, float]:
        return (self.vx + (punkt[0] - self.x0) * SKALA, self.vy + (self.y_oben - punkt[1]) * SKALA)

    def punkte(self, poly: list[Pkt]) -> list[tuple[float, float]]:
        return [self.p(q) for q in poly]

    def polygon(self, klasse: str, poly: list[Pkt], farbe: str | None = None) -> None:
        self.formen.append(Form("polygon", klasse, self.punkte(poly), farbe=farbe))

    def linie(self, klasse: str, a: tuple[float, float], b: tuple[float, float]) -> None:
        self.formen.append(Form("linie", klasse, [a, b]))

    def text(self, klasse: str, x: float, y: float, text: str) -> None:
        self.formen.append(Form("text", klasse, [(x, y)], text=text))


def _wandpolygon(w: Wand, verlaengern: bool | tuple[bool, bool] = True) -> list[Pkt]:
    """Rechteck um die Mittellinie; mit `verlaengern` an den Enden um die halbe Stärke länger (schließt Ecken).

    `verlaengern` gilt für beide Enden oder getrennt als (Anfang, Ende).
    """
    (x1, y1), (x2, y2) = w.von, w.bis
    laenge = math.dist(w.von, w.bis) or 1.0
    ux, uy = (x2 - x1) / laenge, (y2 - y1) / laenge
    nx, ny = -uy, ux
    h = w.staerke / 2
    am_anfang, am_ende = verlaengern if isinstance(verlaengern, tuple) else (verlaengern, verlaengern)
    va, ve = (h if am_anfang else 0.0), (h if am_ende else 0.0)
    a = (x1 - ux * va, y1 - uy * va)
    b = (x2 + ux * ve, y2 + uy * ve)
    return [(a[0] + nx * h, a[1] + ny * h), (b[0] + nx * h, b[1] + ny * h), (b[0] - nx * h, b[1] - ny * h), (a[0] - nx * h, a[1] - ny * h)]


def _ist_dunkel(w: Wand) -> bool:
    return w.tragend == "ja" or w.art in {"aussen", "wohnungstrenn"}


def _trifft(p: Pkt, andere: list[Wand], ohne: Wand) -> bool:
    return any(o is not ohne and _abstand_rand(p, [o.von, o.bis]) <= o.staerke / 2 + 0.02 for o in andere)


def _enden(w: Wand, waende: list[Wand]) -> tuple[bool, bool]:
    """Helle Wand: ein Ende nur verlängern, wenn es an eine andere helle Wand stößt, nicht an eine dunkle."""
    hell = [o for o in waende if not _ist_dunkel(o)]
    dunkel = [o for o in waende if _ist_dunkel(o)]
    return (_trifft(w.von, hell, w) and not _trifft(w.von, dunkel, w),
            _trifft(w.bis, hell, w) and not _trifft(w.bis, dunkel, w))


def _waende(z: _Zeichnung, waende: list[Wand]) -> None:
    """Wände so zeichnen, dass Anschlüsse sauber wirken.

    Erst die hellen (nichttragenden Innen-)Wände, dann die dunklen darüber: Innenwände, die bis
    zur Mittellinie einer Außenwand reichen, verschwinden so unter ihr, statt hineinzuragen.
    Je Gruppe zuerst alle Umrisse, dann alle Flächen ohne Umriss; dadurch bleiben an Stößen und
    Ecken keine Nahtlinien stehen, nur der äußere Umriss der Gruppe. Dunkle Wände werden an den
    Enden verlängert, damit Außenecken schließen. Helle Wände nur dort, wo sie auf eine andere
    helle Wand stoßen; an einer Außenwand enden sie an ihrem Endpunkt und ragen nicht über sie hinaus.
    """
    for dunkel in (False, True):
        gruppe = [w for w in waende if _ist_dunkel(w) == dunkel]
        klasse = "tragend" if dunkel else "wand"
        umrisse = [_wandpolygon(w, True if dunkel else _enden(w, waende)) for w in gruppe]
        for poly in umrisse:
            z.polygon(f"{klasse} umriss", poly)
        for poly in umrisse:
            z.polygon(klasse, poly)


def _oeffnung(z: _Zeichnung, w: Wand, o: Oeffnung, markierung: str | None = None) -> None:
    (x1, y1), (x2, y2) = w.von, w.bis
    laenge = math.dist(w.von, w.bis)
    if laenge == 0:
        return
    ux, uy = (x2 - x1) / laenge, (y2 - y1) / laenge
    nx, ny = -uy, ux  # links der Laufrichtung
    h = w.staerke / 2 + 0.005
    a = (x1 + ux * o.abstand, y1 + uy * o.abstand)
    b = (x1 + ux * (o.abstand + o.breite), y1 + uy * (o.abstand + o.breite))
    luecke = [(a[0] + nx * h, a[1] + ny * h), (b[0] + nx * h, b[1] + ny * h), (b[0] - nx * h, b[1] - ny * h), (a[0] - nx * h, a[1] - ny * h)]
    z.polygon("luecke", luecke)
    if markierung:
        z.polygon(f"markiert-{markierung}", luecke)
    if o.art == "fenster":
        for s in (-w.staerke / 6, w.staerke / 6):
            z.linie("fenster", z.p((a[0] + nx * s, a[1] + ny * s)), z.p((b[0] + nx * s, b[1] + ny * s)))
        return
    if o.art not in TUEREN or o.art == "schiebetuer":
        if o.art == "schiebetuer":
            z.linie("tuer", z.p(a), z.p(b))
        return
    # Drehflügeltür: Blatt am Band, Viertelkreis bis zur Gegenseite
    band, frei = (b, a) if o.anschlag == "rechts" else (a, b)
    seite = -1 if o.oeffnet_zur == "rechten_seite" else 1
    blatt = (band[0] + nx * seite * o.breite, band[1] + ny * seite * o.breite)
    pb, pf, pk = z.p(band), z.p(frei), z.p(blatt)
    r = o.breite * SKALA
    # Bogen von der Blattspitze zur freien Kante; Richtung über das Kreuzprodukt im SVG-System
    kreuz = (pk[0] - pb[0]) * (pf[1] - pb[1]) - (pk[1] - pb[1]) * (pf[0] - pb[0])
    sweep = 1 if kreuz > 0 else 0
    z.linie("tuer", pb, pk)
    z.formen.append(Form("bogen", "schwenk", [pk, pf], mitte=pb, radius=r, sweep=sweep))


def _raum(z: _Zeichnung, r: Raum, angerechnet: Decimal | None, markierung: str | None = None) -> None:
    if r.polygon is None:
        return
    poly = list(r.polygon)
    farbe = FARBEN.get(r.nutzung, STANDARDFARBE)
    z.polygon("raum", poly, farbe)
    for zone in r.hoehenzonen:
        z.polygon("zone", list(zone.polygon))
    for a in r.aussparungen:
        z.polygon("aussparung", list(a.polygon))
    if markierung:
        z.polygon(f"raum-{markierung}", poly)
    x, y = z.p(beschriftungspunkt(poly))
    z.text("name", x, y - 4, r.name)
    if angerechnet is not None:
        z.text("flaeche", x, y + 18, _qm(angerechnet))


def szene(modell: GrundrissModell, faktor_aussenflaechen: str = "0.25", markierung: Markierung | None = None) -> Szene | None:
    """Formen der Zeichnung; None, wenn kein Geschoss eine Lage im Plan hat."""
    berechnung = berechnen(modell, faktor_aussenflaechen)
    flaechen = {(r.geschoss_id, r.id): (None if r.nutzflaeche else r.angerechnet) for r in berechnung.raeume}
    m = markierung or Markierung()
    geschosse = [(g, gr) for g in modell.geschosse
                 if (gr := _grenzen(g, m.waende_entfallen.get(g.id), m.raeume_entfallen.get(g.id))) is not None]
    if not geschosse:
        return None

    formen: list[Form] = []
    x = float(RAND)
    hoehe_inhalt = 0.0
    for g, (x0, y0, x1, y1) in geschosse:
        breite, hoehe = (x1 - x0) * SKALA, (y1 - y0) * SKALA
        z = _Zeichnung(x0, y1, x, RAND + TITELHOEHE)
        if len(geschosse) > 1:
            z.text("geschoss", x, RAND + 20, g.name)
        for r in g.raeume:
            schluessel = (g.id, r.id)
            art = "neu" if schluessel in m.raeume_neu else "geaendert" if schluessel in m.raeume_geaendert else None
            _raum(z, r, flaechen.get(schluessel), art)
        for r in m.raeume_entfallen.get(g.id, []):
            if r.polygon is not None:
                z.polygon("raum-entfallen", list(r.polygon))
                x_r, y_r = z.p(beschriftungspunkt(list(r.polygon)))
                z.text("entfallen", x_r, y_r, f"{r.name} (entfallen)")
        waende = {w.id: w for w in g.waende}
        _waende(z, g.waende)
        for w in g.waende:
            if (g.id, w.id) in m.waende_neu:
                z.polygon("markiert-neu", _wandpolygon(w, False))
            elif (g.id, w.id) in m.waende_geaendert:
                z.polygon("markiert-geaendert", _wandpolygon(w, False))
        for w in m.waende_entfallen.get(g.id, []):
            z.polygon("markiert-entfallen", _wandpolygon(w, False))
        for o in g.oeffnungen:
            if o.wand_id in waende:
                art = "neu" if (g.id, o.id) in m.oeffnungen_neu else "geaendert" if (g.id, o.id) in m.oeffnungen_geaendert else None
                _oeffnung(z, waende[o.wand_id], o, art)
        # Beschriftung zuletzt, damit Wände sie nicht verdecken
        z.formen.sort(key=lambda f: f.art == "text")
        formen += z.formen
        x += breite + ABSTAND_GESCHOSSE
        hoehe_inhalt = max(hoehe_inhalt, hoehe)

    gesamt_breite = max(x - ABSTAND_GESCHOSSE + RAND, 420.0)
    gesamt_hoehe = RAND + TITELHOEHE + hoehe_inhalt + FUSSHOEHE
    fuss_y = RAND + TITELHOEHE + hoehe_inhalt + 30
    formen.append(Form("linie", "massstab", [(RAND, fuss_y), (RAND + SKALA, fuss_y)]))
    formen.append(Form("text", "klein", [(RAND + SKALA + 8, fuss_y + 4)], text="1 m"))
    formen.append(Form("text", "klein", [(RAND, fuss_y + 26)], text=f"Wohnfläche nach WoFlV {_qm(berechnung.wohnflaeche)}. "
                       "Kein Aufmaß, Flächen aus dem Plan berechnet."))
    return Szene(gesamt_breite, gesamt_hoehe, modell.bezeichnung or "Grundriss", formen)


STIL = (
    "text{font-family:'IBM Plex Sans',Arial,sans-serif;fill:#1f1f1c;text-anchor:middle}"
    ".name{font-size:17px;font-weight:600}.flaeche{font-size:15px}"
    ".geschoss,.klein{text-anchor:start}.geschoss{font-size:18px;font-weight:600}.klein{font-size:14px;fill:#55554f}"
    ".raum{stroke:none}.zone{fill:#000;fill-opacity:.07;stroke:#8a8a82;stroke-dasharray:6 4}"
    ".aussparung{fill:#8a8a82}.wand{fill:#b9b8b1}.tragend{fill:#5a5a54}.umriss{stroke:#5a5a54;stroke-width:2}"
    ".luecke{fill:#fff;stroke:none}.fenster{stroke:#3a6ea5;stroke-width:2}"
    ".tuer{stroke:#3a3a36;stroke-width:2}.schwenk{fill:none;stroke:#8a8a82;stroke-width:1;stroke-dasharray:4 3}"
    ".massstab{stroke:#1f1f1c;stroke-width:4}"
)
# Nur in Vergleichszeichnungen
STIL_MARKIERUNG = (
    ".markiert-neu{fill:#2e8540;fill-opacity:.35;stroke:#2e8540;stroke-width:4}"
    ".markiert-geaendert{fill:#c26d00;fill-opacity:.3;stroke:#c26d00;stroke-width:4}"
    ".markiert-entfallen{fill:none;stroke:#b3261e;stroke-width:3;stroke-dasharray:8 5}"
    ".raum-neu{fill:#2e8540;fill-opacity:.15;stroke:#2e8540;stroke-width:3}"
    ".raum-geaendert{fill:#c26d00;fill-opacity:.12;stroke:#c26d00;stroke-width:3}"
    ".raum-entfallen{fill:none;stroke:#b3261e;stroke-width:2;stroke-dasharray:8 5}"
    ".entfallen{font-size:15px;font-style:italic;fill:#b3261e}"
)


def _svg_form(f: Form) -> str:
    pts = " ".join(f"{_zahl(x)},{_zahl(y)}" for x, y in f.punkte)
    if f.art == "polygon":
        fill = f' fill="{f.farbe}"' if f.farbe else ""
        return f'<polygon class="{f.klasse}"{fill} points="{pts}"/>'
    if f.art == "linie":
        (x1, y1), (x2, y2) = f.punkte
        return f'<line class="{f.klasse}" x1="{_zahl(x1)}" y1="{_zahl(y1)}" x2="{_zahl(x2)}" y2="{_zahl(y2)}"/>'
    if f.art == "bogen":
        (x1, y1), (x2, y2) = f.punkte
        r = _zahl(f.radius)
        return f'<path class="{f.klasse}" d="M {_zahl(x1)} {_zahl(y1)} A {r} {r} 0 0 {f.sweep} {_zahl(x2)} {_zahl(y2)}"/>'
    (x, y), = f.punkte
    return f'<text class="{f.klasse}" x="{_zahl(x)}" y="{_zahl(y)}">{escape(f.text)}</text>'


def als_svg(s: Szene) -> str:
    titel = escape(s.titel)
    stil = STIL + (STIL_MARKIERUNG if any(f.klasse.startswith(("markiert-", "raum-")) for f in s.formen) else "")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_zahl(s.breite)} {_zahl(s.hoehe)}" '
        f'width="{_zahl(s.breite)}" height="{_zahl(s.hoehe)}" role="img" aria-label="{titel}">'
        f'<title>{titel}</title><style>{stil}</style>'
        f'<rect width="100%" height="100%" fill="#fff"/>' + "".join(_svg_form(f) for f in s.formen) + "</svg>"
    )


def zeichnen(modell: GrundrissModell, faktor_aussenflaechen: str = "0.25", markierung: Markierung | None = None) -> str | None:
    """SVG des Grundrisses; None, wenn kein Geschoss eine Lage im Plan hat."""
    s = szene(modell, faktor_aussenflaechen, markierung)
    return None if s is None else als_svg(s)
