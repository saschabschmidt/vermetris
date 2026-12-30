"""Diagramme für die PDF-Berichte (reportlab.graphics, keine weitere Abhängigkeit).

A · Ertrag und Kapitaldienst je Jahr: gruppierte Balken der letzten vollen Jahre, darüber die DSCR.
B · Restschuld und Wertbasis: Restschuld der Darlehen zum Jahresende bis zum Laufzeitende laut Plan,
    Wertbasis (LTV) von heute als gestrichelte Linie, Enden der Zinsbindung als Punkte.
Die Datenfunktionen liefern nur Werte, die Vermetris ohnehin berechnet; geschätzt wird nichts.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.units import mm

from app import zeitbasis
from app.reports.stil import BLAU, GRAU, ORANGE, RASTER, SCHRIFT, TEXT, WEISS

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

JAHRE_ZURUECK = 5
HORIZONT_JAHRE = 30


def _tausend(wert: float) -> str:
    """Achsenbeschriftung in Tausend Euro (ab 1 Mio. in Mio.), deutsch formatiert."""
    if abs(wert) >= 1_000_000:
        return f"{wert / 1_000_000:.1f}".replace(".", ",") + " Mio. €"
    return f"{wert / 1000:,.0f}".replace(",", ".") + " T€"


def _euro(wert: float) -> str:
    return f"{wert:,.0f}".replace(",", ".") + " €"


def _achsenformat(hoechst: float):
    """Bei kleinen Beträgen ganze Euro statt Tausend Euro, damit die Achse nicht nur „0 T€“ zeigt."""
    return _euro if hoechst < 5000 else _tausend


def _legende(d: Drawing, x: float, y: float, eintraege: list[tuple[str, colors.Color, str]]) -> float:
    """Eintrag: (Text, Farbe, Art) mit Art „balken“, „linie“ oder „strich“ (gestrichelt).

    Passen die Einträge nicht nebeneinander, stehen sie untereinander. Gibt die belegte Höhe zurück.
    """
    from reportlab.pdfbase.pdfmetrics import stringWidth

    breiten = [20 + stringWidth(t, SCHRIFT, 7.5) for t, _, _ in eintraege]
    untereinander = sum(breiten) > d.width
    hoehe = 11
    for (text, farbe, art), w in zip(eintraege, breiten):
        if art == "balken":
            d.add(Rect(x, y - 1, 7, 7, fillColor=farbe, strokeColor=None))
        else:
            d.add(Line(x, y + 2.5, x + 12, y + 2.5, strokeColor=farbe, strokeWidth=1.5,
                       strokeDashArray=[3, 2] if art == "strich" else None))
        d.add(String(x + 15, y, text, fontName=SCHRIFT, fontSize=7.5, fillColor=TEXT))
        if untereinander:
            y -= 10
            hoehe += 10
        else:
            x += w
    return hoehe if not untereinander else hoehe - 10


def _achse_max(werte: list[float]) -> float:
    hoechst = max([w for w in werte if w is not None] + [1.0])
    stufe = 10 ** (len(str(int(hoechst))) - 1)
    return float((int(hoechst * 1.15 / stufe) + 1) * stufe)


# --- A: Ertrag und Kapitaldienst --------------------------------------------------------------

def daten_ertrag(db: Session, immobilie=None, bis_jahr: int | None = None, stichtag: date | None = None,
                 vorhanden: dict | None = None, ohne_kosten: list[int] | None = None) -> list[dict]:
    """Je volles Jahr: Ertrag (Einnahmen − nicht umlagefähige Kosten) und Kapitaldienst, wie in den Kennzahlen.

    Mit `immobilie` für ein Objekt, sonst für das Portfolio. `vorhanden` nimmt schon berechnete Kennzahlen
    je Jahr auf (spart einen Durchlauf). Leere Jahre am Anfang und Ende entfallen. Jahre, deren gemeinsame Kosten
    sich nicht auf eine Auswahl aufteilen lassen, bleiben als Lücke stehen und kommen in `ohne_kosten`.
    """
    stichtag = stichtag or zeitbasis.heute()
    bis_jahr = bis_jahr or stichtag.year - 1
    vorhanden = vorhanden or {}
    jahre = []
    for jahr in range(bis_jahr - JAHRE_ZURUECK + 1, bis_jahr + 1):
        if jahr in vorhanden:
            k = vorhanden[jahr]
            if k["bewirtschaftungskosten"] is None:
                if ohne_kosten is not None:
                    ohne_kosten.append(jahr)
                jahre.append({"jahr": jahr, "ertrag": 0.0, "kapitaldienst": 0.0, "leer": True})
                continue
            jahre.append({"jahr": jahr, "ertrag": float(k["einnahmen"]) - float(k["bewirtschaftungskosten"]),
                          "kapitaldienst": float(k["kapitaldienst"]), "leer": not k["einnahmen"] and not k["kapitaldienst"]})
            continue
        from app.services import kennzahlen

        if immobilie is not None:
            k = kennzahlen.objekt_kennzahlen(db, immobilie, jahr, stichtag)
        else:
            k = kennzahlen.portfolio(db, jahr, stichtag)["summe"]
        leer = not k["einnahmen"] and not k["kapitaldienst"]
        jahre.append({"jahr": jahr, "ertrag": float(k["einnahmen"]) - float(k["bewirtschaftungskosten"]),
                      "kapitaldienst": float(k["kapitaldienst"]), "leer": leer})
    # Leere Jahre nur am Anfang und Ende weglassen (vor dem Erwerb); Lücken dazwischen bleiben sichtbar.
    while jahre and jahre[0]["leer"]:
        jahre.pop(0)
    while jahre and jahre[-1]["leer"]:
        jahre.pop()
    return jahre


def ertrag_kapitaldienst(jahre: list[dict], breite_mm: float, hoehe_mm: float = 62) -> Drawing | None:
    if not jahre:
        return None
    b, h = breite_mm * mm, hoehe_mm * mm
    d = Drawing(b, h)
    legende = _legende(d, 0, h - 9, [("Ertrag (Einnahmen – nicht umlagefähige Kosten)", BLAU, "balken"),
                                     ("Kapitaldienst (Zins und Tilgung)", ORANGE, "balken")])
    c = VerticalBarChart()
    c.x, c.y, c.width, c.height = 42, 18, b - 50, h - 31 - legende
    c.data = [[j["ertrag"] for j in jahre], [j["kapitaldienst"] for j in jahre]]
    c.categoryAxis.categoryNames = [str(j["jahr"]) for j in jahre]
    c.categoryAxis.labels.fontName = SCHRIFT
    c.categoryAxis.labels.fontSize = 8
    c.categoryAxis.strokeColor = GRAU
    tief = min(0.0, min(min(r) for r in c.data))
    c.valueAxis.valueMin = -_achse_max([-tief]) if tief < 0 else 0
    c.categoryAxis.joinAxisMode = "bottom"
    c.valueAxis.valueMax = _achse_max([max(r) for r in c.data])
    c.valueAxis.labelTextFormat = _achsenformat(c.valueAxis.valueMax)
    c.valueAxis.labels.fontName = SCHRIFT
    c.valueAxis.labels.fontSize = 7.5
    c.valueAxis.strokeColor = None
    c.valueAxis.visibleGrid = True
    c.valueAxis.gridStrokeColor = RASTER
    c.valueAxis.gridStrokeWidth = 0.5
    c.bars[0].fillColor, c.bars[1].fillColor = BLAU, ORANGE
    c.bars.strokeColor = None
    c.barWidth = 9
    c.groupSpacing = 12
    c.barSpacing = 2
    d.add(c)
    # DSCR je Jahr über der Balkengruppe
    schritt = c.width / len(jahre)
    for i, j in enumerate(jahre):
        if j["kapitaldienst"] > 0:
            dscr = j["ertrag"] / j["kapitaldienst"]
            oben = max(j["ertrag"], j["kapitaldienst"], 0)
            y = c.y + (oben - c.valueAxis.valueMin) / (c.valueAxis.valueMax - c.valueAxis.valueMin) * c.height + 3
            d.add(String(c.x + schritt * (i + 0.5), y, f"DSCR {dscr:.2f}".replace(".", ","), fontName=SCHRIFT,
                         fontSize=7, fillColor=TEXT, textAnchor="middle"))
    return d


# --- B: Restschuld und Wertbasis ----------------------------------------------------------------

def daten_restschuld(db: Session, immobilie_ids: list[int] | None, heute: date | None = None,
                     anteile: dict[int, Decimal] | None = None) -> dict:
    """Restschuld zum Jahresende bis zum Ende aller Pläne, Zinsbindungsenden und Hinweise.

    Darlehen ohne Tilgungsplan gehen nur mit ihrer heutigen Restschuld ein (konstant, mit Hinweis).
    `anteile`: statt der Objekte nur diese Darlehen, je mit ihrem Anteil (Auswahl von Einheiten).
    """
    from app.models import Darlehen
    from app.services import darlehensplan as dp
    from app.services.finanzierung import am_objekt, objekt_betrag

    def anteil(d, betrag: Decimal) -> Decimal:
        if anteile is not None:
            return betrag * anteile[d.id]
        return betrag if immobilie_ids is None else sum((objekt_betrag(d, betrag, i) for i in set(immobilie_ids)), Decimal(0))

    heute = heute or zeitbasis.heute()
    q = db.query(Darlehen)
    if anteile is not None:
        q = q.filter(Darlehen.id.in_(anteile))
    elif immobilie_ids is not None:
        q = q.filter(am_objekt(immobilie_ids))
    laufend = [d for d in q.order_by(Darlehen.id) if d.abgeloest_am is None or d.abgeloest_am > heute]
    if not laufend:
        return {"punkte": [], "zinsbindungen": [], "hinweise": []}
    plaene = {d.id: dp.berechnen(d) for d in laufend}
    hinweise: list[str] = []
    # Unbekannte Restschuld heute (z. B. widersprüchlicher Bankstand): Darlehen nicht als 0 zählen, sondern weglassen.
    unbekannt = [d for d in laufend if dp.stichtagssaldo(d, heute, plaene[d.id]) is None]
    if unbekannt:
        hinweise.append(f"{len(unbekannt)} Darlehen ohne bekannte Restschuld sind im Verlauf nicht enthalten.")
        laufend = [d for d in laufend if d not in unbekannt]
        if not laufend:
            return {"punkte": [], "zinsbindungen": [], "hinweise": hinweise}
    ohne_plan = [d for d in laufend if plaene[d.id].quelle == "keiner"]
    if ohne_plan:
        hinweise.append(f"{len(ohne_plan)} Darlehen ohne Tilgungsplan mit heutiger Restschuld fortgeschrieben.")
    for d in laufend:
        if plaene[d.id].quelle == "bank":
            zeilen = [t.datum for t in (getattr(d, "tilgungsplan", []) or [])]
            if zeilen and max(zeilen) < date(heute.year + HORIZONT_JAHRE, 12, 31):
                hinweise.append(f"Tilgungsplan der Bank für {d.kreditgeber or 'ein Darlehen'} reicht bis "
                                f"{max(zeilen):%m/%Y}; danach bleibt der letzte Bankstand stehen.")
    punkte: list[tuple[float, float]] = []
    for jahr in range(heute.year, heute.year + HORIZONT_JAHRE + 1):
        tag = heute if jahr == heute.year else date(jahr, 12, 31)
        summe = Decimal(0)
        for d in laufend:
            stand = dp.stichtagssaldo(d, heute if d in ohne_plan else tag, plaene[d.id])
            if stand is None:  # später unbekannt: letzten bekannten Stand halten statt 0
                stand = dp.stichtagssaldo(d, heute, plaene[d.id])
            summe += anteil(d, Decimal(str(stand or 0)))
        punkte.append((jahr if jahr > heute.year else heute.year + (heute.timetuple().tm_yday - 1) / 365, float(summe)))
        if summe <= 0 and jahr > heute.year:
            break
    zinsbindungen = []
    for d in laufend:
        ende = d.end_zinsbindung
        if ende is not None and ende >= heute and d not in ohne_plan:
            rest = dp.stichtagssaldo(d, ende, plaene[d.id])
            if rest:
                zinsbindungen.append((ende.year + (ende.timetuple().tm_yday - 1) / 365, ende))
    return {"punkte": punkte, "zinsbindungen": sorted(zinsbindungen), "hinweise": hinweise}


def restschuld_verlauf(daten: dict, wertbasis: float | None, breite_mm: float, hoehe_mm: float = 62) -> Drawing | None:
    punkte = daten["punkte"]
    if len(punkte) < 2:
        return None
    b, h = breite_mm * mm, hoehe_mm * mm
    d = Drawing(b, h)
    eintraege = [("Restschuld aller Darlehen (Jahresende, laut Plan)", BLAU, "linie")]
    if wertbasis:
        eintraege.append(("Wertbasis (LTV) heute", GRAU, "strich"))
    legende = _legende(d, 0, h - 9, eintraege)
    p = LinePlot()
    p.x, p.y, p.width, p.height = 42, 18, b - 50, h - 31 - legende
    reihen = [punkte]
    if wertbasis:
        reihen.append([(punkte[0][0], wertbasis), (punkte[-1][0], wertbasis)])
    p.data = reihen
    p.lines[0].strokeColor, p.lines[0].strokeWidth = BLAU, 1.6
    if wertbasis:
        p.lines[1].strokeColor, p.lines[1].strokeWidth, p.lines[1].strokeDashArray = GRAU, 1.2, [3, 2]
    x_von, x_bis = int(punkte[0][0]), int(punkte[-1][0]) + 1
    p.xValueAxis.valueMin, p.xValueAxis.valueMax = x_von, x_bis
    spanne = x_bis - x_von
    p.xValueAxis.valueStep = 1 if spanne <= 8 else 2 if spanne <= 16 else 5
    p.xValueAxis.labelTextFormat = lambda v: str(int(v))
    p.xValueAxis.labels.fontName, p.xValueAxis.labels.fontSize = SCHRIFT, 8
    p.xValueAxis.strokeColor = GRAU
    p.yValueAxis.valueMin = 0
    p.yValueAxis.valueMax = _achse_max([y for _, y in punkte] + ([wertbasis] if wertbasis else []))
    p.yValueAxis.labelTextFormat = _achsenformat(p.yValueAxis.valueMax)
    p.yValueAxis.labels.fontName, p.yValueAxis.labels.fontSize = SCHRIFT, 7.5
    p.yValueAxis.strokeColor = None
    p.yValueAxis.visibleGrid = True
    p.yValueAxis.gridStrokeColor, p.yValueAxis.gridStrokeWidth = RASTER, 0.5
    d.add(p)
    # Zinsbindungsenden als Punkte auf der Restschuldlinie
    def _y(x: float) -> float:
        for (x1, y1), (x2, y2) in zip(punkte, punkte[1:]):
            if x1 <= x <= x2:
                return y1 + (y2 - y1) * ((x - x1) / (x2 - x1) if x2 > x1 else 0)
        return punkte[-1][1]
    skala_x = p.width / (x_bis - x_von)
    skala_y = p.height / (p.yValueAxis.valueMax - p.yValueAxis.valueMin)
    letzte_beschriftung = None
    versatz = 0
    for x, ende in daten["zinsbindungen"]:
        if not punkte[0][0] <= x <= punkte[-1][0]:
            continue  # außerhalb des gezeichneten Zeitraums
        px, py = p.x + (x - x_von) * skala_x, p.y + _y(x) * skala_y
        d.add(Circle(px, py, 2.6, fillColor=WEISS, strokeColor=BLAU, strokeWidth=1.4))
        # Dicht beieinanderliegende Beschriftungen versetzt untereinander statt übereinander
        versatz = versatz + 1 if letzte_beschriftung is not None and px - letzte_beschriftung < 55 else 0
        letzte_beschriftung = px
        d.add(String(px + 4, py + 4 + 8 * versatz, f"Zinsbindung {ende:%m/%Y}", fontName=SCHRIFT, fontSize=6.5,
                     fillColor=TEXT))
    return d
