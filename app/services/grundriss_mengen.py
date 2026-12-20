"""Grobe Mengen je Raum für Renovierungen: Boden, Decke, Umfang, Wände, Türen und Fenster.

Die Mengen kommen aus derselben Fassung wie die Wohnfläche, aber ohne Faktoren: Boden und Decke
sind die Fläche nach lichten Maßen abzüglich Aussparungen, Dachschrägen werden nicht abgezogen.
Öffnungen gehören zu einem Raum, wenn ihre Mitte höchstens halbe Wandstärke plus 5 cm vom Rand
des Raums entfernt liegt. Das ergibt Mengen für Angebote, ausdrücklich kein Aufmaß.
"""
from __future__ import annotations

import csv
import io
import math
from decimal import Decimal

from app.schemas_grundriss import GrundrissModell, Oeffnung, Raum, RaumMengen, Wand
from app.services.grundriss import AUSSENFLAECHEN, NUTZUNG_TEXT, abstand_zum_rand, flaeche, raumflaeche, umfang

ZUSCHLAG_ZUORDNUNG = 0.05   # m über die halbe Wandstärke hinaus
HOEHE_FENSTER = 1.25        # m, wenn der Plan keine Höhe nennt
HOEHE_TUER = 2.01           # m, Rohbaurichtmaß
TUEREN = {"tuer", "wohnungstuer", "balkontuer", "schiebetuer", "durchgang"}
HINWEIS = "Grobe Mengen aus dem Grundriss, kein Aufmaß."
ART_TEXT = {"tuer": "Tür", "wohnungstuer": "Wohnungstür", "balkontuer": "Balkontür", "schiebetuer": "Schiebetür",
            "durchgang": "Durchgang", "fenster": "Fenster"}


def _m(wert: float) -> Decimal:
    return Decimal(str(round(wert + 1e-9, 2))).quantize(Decimal("0.01"))


def _mitte(o: Oeffnung, w: Wand) -> tuple[float, float]:
    laenge = math.dist(w.von, w.bis)
    t = (o.abstand + o.breite / 2) / laenge if laenge else 0
    return (w.von[0] + (w.bis[0] - w.von[0]) * t, w.von[1] + (w.bis[1] - w.von[1]) * t)


def _hoehe(o: Oeffnung) -> float:
    return o.hoehe or (HOEHE_FENSTER if o.art == "fenster" else HOEHE_TUER)


def _umfang_aus_massen(r: Raum) -> float | None:
    """Umfang nur, wenn der Raum genau ein Rechteck ist; aus mehreren Teilflächen lässt er sich nicht ableiten."""
    teile = r.masse or []
    if len(teile) == 1 and not teile[0].abzug and teile[0].laenge and teile[0].breite:
        return 2 * (teile[0].laenge + teile[0].breite)
    return None


def berechnen(modell: GrundrissModell) -> list[RaumMengen]:
    zeilen = []
    for g in modell.geschosse:
        waende = {w.id: w for w in g.waende}
        for r in g.raeume:
            hinweise = []
            if r.polygon is not None:
                boden = raumflaeche(r) - sum(flaeche(a.polygon) for a in r.aussparungen)
                rand: float | None = umfang(r.polygon)
                oeffnungen = [o for o in g.oeffnungen if o.wand_id in waende and abstand_zum_rand(
                    _mitte(o, waende[o.wand_id]), r.polygon) <= waende[o.wand_id].staerke / 2 + ZUSCHLAG_ZUORDNUNG]
            else:
                boden = raumflaeche(r)
                rand = _umfang_aus_massen(r)
                oeffnungen = []
                hinweise.append("Raum nur mit Maßen erfasst: Türen und Fenster unbekannt."
                                + ("" if rand is not None else " Umfang nur bei einem einzelnen Rechteck."))
            aussen = r.nutzung in AUSSENFLAECHEN
            hoehe = None if aussen else (r.hoehe or g.lichte_hoehe)
            tueren = [o for o in oeffnungen if o.art in TUEREN]
            fenster = [o for o in oeffnungen if o.art == "fenster"]
            wand = None
            if rand is not None and hoehe and not aussen:
                wand = max(rand * hoehe - sum(o.breite * _hoehe(o) for o in oeffnungen), 0)
                if r.hoehenzonen:
                    hinweise.append("Dachschräge: Wand- und Deckenfläche nur grob.")
            elif not aussen and rand is not None:
                hinweise.append("Ohne Raumhöhe keine Wandfläche.")
            sockel = None if rand is None or aussen else max(rand - sum(o.breite for o in tueren), 0)
            zeilen.append(RaumMengen(
                geschoss=g.name, id=r.id, name=r.name, nutzung=NUTZUNG_TEXT.get(r.nutzung, r.nutzung),
                boden=_m(boden), decke=None if aussen else _m(boden), umfang=None if rand is None else _m(rand),
                sockelleisten=None if sockel is None else _m(sockel), hoehe=None if hoehe is None else _m(hoehe),
                wandflaeche=None if wand is None else _m(wand),
                tueren=len(tueren), fenster=len(fenster),
                oeffnungen=[f"{ART_TEXT[o.art]} {_text(o.breite)} × {_text(_hoehe(o))} m"
                            + ("" if o.hoehe else " (Höhe angenommen)") for o in tueren + fenster],
                hinweise=hinweise,
            ))
    return zeilen


def _text(wert: float | Decimal) -> str:
    """Deutsche Zahl mit zwei, bei Millimetern drei Nachkommastellen (0,885)."""
    text = f"{float(wert):.3f}"
    return (text[:-1] if text.endswith("0") else text).replace(".", ",")


def _zelle(text: str) -> str:
    """Freitext so schreiben, dass Tabellenkalkulationen ihn nicht als Formel lesen."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def als_csv(zeilen: list[RaumMengen]) -> str:
    """CSV für Tabellenkalkulationen: Semikolon, Dezimalkomma, Flächen in m², Längen in m."""
    puffer = io.StringIO()
    schreiber = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    schreiber.writerow(["Geschoss", "Raum", "Nutzung", "Boden m²", "Decke m²", "Umfang m", "Sockelleisten m", "Raumhöhe m",
                        "Wandfläche m²", "Türen", "Fenster", "Öffnungen", "Hinweise"])
    leer = ""
    for z in zeilen:
        schreiber.writerow([_zelle(z.geschoss), _zelle(z.name), z.nutzung, _text(z.boden),
                            *(leer if v is None else _text(v) for v in (z.decke, z.umfang, z.sockelleisten, z.hoehe, z.wandflaeche)),
                            z.tueren, z.fenster, "; ".join(z.oeffnungen), " ".join(z.hinweise)])
    schreiber.writerow([])
    schreiber.writerow([HINWEIS])
    return "\ufeff" + puffer.getvalue()
