"""Zeichnung eines Grundrisses als SVG.

Das SVG wird bei jeder Anfrage aus dem gespeicherten Modell berechnet und nie gespeichert. Es
ist reiner Text ohne zusätzliche Bibliothek. Raumnamen kommen aus einer fremden Quelle (z. B.
einem KI-Werkzeug) und werden deshalb maskiert.

Koordinaten im Modell: Meter, y nach oben. Im SVG: Zentimeter, y nach unten (gespiegelt).
Räume ohne Lage im Plan (nur Maße) werden nicht gezeichnet.
"""
from __future__ import annotations

import math
from decimal import Decimal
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


def _grenzen(g: Geschoss) -> tuple[float, float, float, float] | None:
    punkte: list[Pkt] = []
    for w in g.waende:
        h = w.staerke / 2
        punkte += [(w.von[0] - h, w.von[1] - h), (w.von[0] + h, w.von[1] + h), (w.bis[0] - h, w.bis[1] - h), (w.bis[0] + h, w.bis[1] + h)]
    for r in g.raeume:
        punkte += list(r.polygon or [])
    if not punkte:
        return None
    return min(p[0] for p in punkte), min(p[1] for p in punkte), max(p[0] for p in punkte), max(p[1] for p in punkte)


class _Zeichnung:
    def __init__(self, x0: float, y_oben: float, versatz_x: float, versatz_y: float):
        self.x0, self.y_oben, self.vx, self.vy = x0, y_oben, versatz_x, versatz_y
        self.teile: list[str] = []

    def p(self, punkt: Pkt) -> tuple[float, float]:
        return (self.vx + (punkt[0] - self.x0) * SKALA, self.vy + (self.y_oben - punkt[1]) * SKALA)

    def punkte(self, poly: list[Pkt]) -> str:
        return " ".join(f"{_zahl(x)},{_zahl(y)}" for x, y in (self.p(q) for q in poly))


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
    return tuple(_trifft(p, hell, w) and not _trifft(p, dunkel, w) for p in (w.von, w.bis))  # type: ignore[return-value]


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
            z.teile.append(f'<polygon class="{klasse} umriss" points="{z.punkte(poly)}"/>')
        for poly in umrisse:
            z.teile.append(f'<polygon class="{klasse}" points="{z.punkte(poly)}"/>')


def _oeffnung(z: _Zeichnung, w: Wand, o: Oeffnung) -> None:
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
    z.teile.append(f'<polygon class="luecke" points="{z.punkte(luecke)}"/>')
    if o.art == "fenster":
        for s in (-w.staerke / 6, w.staerke / 6):
            p1, p2 = z.p((a[0] + nx * s, a[1] + ny * s)), z.p((b[0] + nx * s, b[1] + ny * s))
            z.teile.append(f'<line class="fenster" x1="{_zahl(p1[0])}" y1="{_zahl(p1[1])}" x2="{_zahl(p2[0])}" y2="{_zahl(p2[1])}"/>')
        return
    if o.art not in TUEREN or o.art == "schiebetuer":
        if o.art == "schiebetuer":
            p1, p2 = z.p(a), z.p(b)
            z.teile.append(f'<line class="tuer" x1="{_zahl(p1[0])}" y1="{_zahl(p1[1])}" x2="{_zahl(p2[0])}" y2="{_zahl(p2[1])}"/>')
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
    z.teile.append(f'<line class="tuer" x1="{_zahl(pb[0])}" y1="{_zahl(pb[1])}" x2="{_zahl(pk[0])}" y2="{_zahl(pk[1])}"/>')
    z.teile.append(f'<path class="schwenk" d="M {_zahl(pk[0])} {_zahl(pk[1])} A {_zahl(r)} {_zahl(r)} 0 0 {sweep} {_zahl(pf[0])} {_zahl(pf[1])}"/>')


def _raum(z: _Zeichnung, r: Raum, angerechnet: Decimal | None) -> None:
    if r.polygon is None:
        return
    poly = list(r.polygon)
    farbe = FARBEN.get(r.nutzung, STANDARDFARBE)
    z.teile.append(f'<polygon class="raum" fill="{farbe}" points="{z.punkte(poly)}"/>')
    for zone in r.hoehenzonen:
        z.teile.append(f'<polygon class="zone" points="{z.punkte(list(zone.polygon))}"/>')
    for a in r.aussparungen:
        z.teile.append(f'<polygon class="aussparung" points="{z.punkte(list(a.polygon))}"/>')
    x, y = z.p(beschriftungspunkt(poly))
    z.teile.append(f'<text class="name" x="{_zahl(x)}" y="{_zahl(y - 4)}">{escape(r.name)}</text>')
    if angerechnet is not None:
        z.teile.append(f'<text class="flaeche" x="{_zahl(x)}" y="{_zahl(y + 18)}">{_qm(angerechnet)}</text>')


def zeichnen(modell: GrundrissModell, faktor_aussenflaechen: str = "0.25") -> str | None:
    """SVG des Grundrisses; None, wenn kein Geschoss eine Lage im Plan hat."""
    berechnung = berechnen(modell, faktor_aussenflaechen)
    flaechen = {(r.geschoss_id, r.id): (None if r.nutzflaeche else r.angerechnet) for r in berechnung.raeume}
    geschosse = [(g, gr) for g in modell.geschosse if (gr := _grenzen(g)) is not None]
    if not geschosse:
        return None

    teile: list[str] = []
    x = float(RAND)
    hoehe_inhalt = 0.0
    for g, (x0, y0, x1, y1) in geschosse:
        breite, hoehe = (x1 - x0) * SKALA, (y1 - y0) * SKALA
        z = _Zeichnung(x0, y1, x, RAND + TITELHOEHE)
        if len(geschosse) > 1:
            z.teile.append(f'<text class="geschoss" x="{_zahl(x)}" y="{RAND + 20}">{escape(g.name)}</text>')
        for r in g.raeume:
            _raum(z, r, flaechen.get((g.id, r.id)))
        waende = {w.id: w for w in g.waende}
        _waende(z, g.waende)
        for o in g.oeffnungen:
            if o.wand_id in waende:
                _oeffnung(z, waende[o.wand_id], o)
        # Beschriftung zuletzt, damit Wände sie nicht verdecken
        z.teile.sort(key=lambda t: t.startswith("<text"))
        teile += z.teile
        x += breite + ABSTAND_GESCHOSSE
        hoehe_inhalt = max(hoehe_inhalt, hoehe)

    gesamt_breite = max(x - ABSTAND_GESCHOSSE + RAND, 420.0)
    gesamt_hoehe = RAND + TITELHOEHE + hoehe_inhalt + FUSSHOEHE
    fuss_y = RAND + TITELHOEHE + hoehe_inhalt + 30
    teile.append(f'<line class="massstab" x1="{RAND}" y1="{_zahl(fuss_y)}" x2="{RAND + SKALA}" y2="{_zahl(fuss_y)}"/>')
    teile.append(f'<text class="klein" x="{RAND + SKALA + 8}" y="{_zahl(fuss_y + 4)}">1 m</text>')
    teile.append(f'<text class="klein" x="{RAND}" y="{_zahl(fuss_y + 26)}">Wohnfläche nach WoFlV {_qm(berechnung.wohnflaeche)}. '
                 'Kein Aufmaß, Flächen aus dem Plan berechnet.</text>')
    stil = (
        "text{font-family:'IBM Plex Sans',Arial,sans-serif;fill:#1f1f1c;text-anchor:middle}"
        ".name{font-size:17px;font-weight:600}.flaeche{font-size:15px}"
        ".geschoss,.klein{text-anchor:start}.geschoss{font-size:18px;font-weight:600}.klein{font-size:14px;fill:#55554f}"
        ".raum{stroke:none}.zone{fill:#000;fill-opacity:.07;stroke:#8a8a82;stroke-dasharray:6 4}"
        ".aussparung{fill:#8a8a82}.wand{fill:#b9b8b1}.tragend{fill:#5a5a54}.umriss{stroke:#5a5a54;stroke-width:2}"
        ".luecke{fill:#fff;stroke:none}.fenster{stroke:#3a6ea5;stroke-width:2}"
        ".tuer{stroke:#3a3a36;stroke-width:2}.schwenk{fill:none;stroke:#8a8a82;stroke-width:1;stroke-dasharray:4 3}"
        ".massstab{stroke:#1f1f1c;stroke-width:4}"
    )
    titel = escape(modell.bezeichnung or "Grundriss")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_zahl(gesamt_breite)} {_zahl(gesamt_hoehe)}" '
        f'width="{_zahl(gesamt_breite)}" height="{_zahl(gesamt_hoehe)}" role="img" aria-label="{titel}">'
        f'<title>{titel}</title><style>{stil}</style>'
        f'<rect width="100%" height="100%" fill="#fff"/>' + "".join(teile) + "</svg>"
    )
