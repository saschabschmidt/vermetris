"""Digitale Grundrisse: Import, Prüfung und Wohnfläche nach WoFlV.

Reine Funktionen ohne Datenbank: `pruefen` liest das JSON im Format vermetris-grundriss,
normalisiert es (Rundung auf Millimeter, Polygone gegen den Uhrzeigersinn) und liefert Fehler,
Warnungen und die Flächenberechnung. Fehler verhindern das Speichern, Warnungen nicht.

Die Geometrie kommt ohne zusätzliche Bibliothek aus: Flächen über die Gaußsche Trapezformel,
Schnittflächen zweier Polygone über eine Zerlegung in Dreiecke (Ohrenschneiden), deren
paarweise Schnitte konvex sind und sich mit Sutherland-Hodgman berechnen lassen.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Sequence

from pydantic import ValidationError

from app.schemas_grundriss import (
    Befund, Flaechenberechnung, GrundrissModell, Pruefbericht, Raum, RaumFlaeche, Unsicherheit,
)

Pkt = tuple[float, float]

MAX_ZEICHEN = 1_000_000
MAX_ELEMENTE = 2000
TOLERANZ_LAENGE = 0.02      # m, Öffnung in Wand, Zonen im Raum
MIN_WANDLAENGE = 0.05       # m
MIN_RAUMFLAECHE = 0.5       # m²
MAX_UEBERLAPPUNG = 0.05     # m², Räume eines Geschosses
ABWEICHUNG_PLAN = 0.03      # 3 % zur Fläche laut Plan
ABZUG_AUSSPARUNG_AB = 0.1   # m², § 3 Abs. 3 WoFlV

AUSSENFLAECHEN = {"balkon", "loggia", "terrasse", "dachgarten"}
ZUBEHOER = {"keller", "abstellraum_ausserhalb", "dachboden", "garage"}
ZIMMER = {"wohnen", "schlafen", "kind", "arbeiten", "essen"}
NUTZUNG_TEXT = {
    "wohnen": "Wohnen", "schlafen": "Schlafen", "kind": "Kind", "arbeiten": "Arbeiten", "essen": "Essen",
    "kueche": "Küche", "bad": "Bad", "wc": "WC", "flur": "Flur", "abstellraum": "Abstellraum",
    "hauswirtschaft": "Hauswirtschaft", "balkon": "Balkon", "loggia": "Loggia", "terrasse": "Terrasse",
    "dachgarten": "Dachgarten", "wintergarten_beheizt": "Wintergarten (beheizt)",
    "wintergarten_unbeheizt": "Wintergarten (unbeheizt)", "keller": "Keller",
    "abstellraum_ausserhalb": "Abstellraum außerhalb", "dachboden": "Dachboden", "garage": "Garage",
    "sonstiges": "Sonstiges",
}
# Übliche Grenzen je Nutzung in m² (Plausibilität, keine Regel)
FLAECHENGRENZEN: dict[str, tuple[float, float]] = {
    "wc": (1.0, 6.0), "bad": (2.0, 25.0), "kueche": (3.0, 40.0), "flur": (1.0, 40.0),
    "wohnen": (6.0, 80.0), "schlafen": (6.0, 40.0), "kind": (6.0, 30.0), "arbeiten": (4.0, 30.0),
    "essen": (4.0, 40.0), "balkon": (1.0, 40.0), "loggia": (1.0, 40.0),
}
ZWEI = Decimal("0.01")


# --- Geometrie ---------------------------------------------------------------

def flaeche_signiert(poly: Sequence[Pkt]) -> float:
    s = 0.0
    for i, (x1, y1) in enumerate(poly):
        x2, y2 = poly[(i + 1) % len(poly)]
        s += x1 * y2 - x2 * y1
    return s / 2


def flaeche(poly: Sequence[Pkt]) -> float:
    return abs(flaeche_signiert(poly))


def _kreuz(o: Pkt, a: Pkt, b: Pkt) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _schneiden_sich(p1: Pkt, p2: Pkt, q1: Pkt, q2: Pkt) -> bool:
    """Echter Schnitt zweier Strecken (Berührung an Endpunkten zählt nicht)."""
    d1, d2 = _kreuz(q1, q2, p1), _kreuz(q1, q2, p2)
    d3, d4 = _kreuz(p1, p2, q1), _kreuz(p1, p2, q2)
    eps = 1e-12
    return ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and ((d3 > eps and d4 < -eps) or (d3 < -eps and d4 > eps))


def ist_einfach(poly: Sequence[Pkt]) -> bool:
    """Keine Selbstüberschneidung und keine doppelten Punkte."""
    n = len(poly)
    if len({(round(x, 6), round(y, 6)) for x, y in poly}) != n:
        return False
    kanten = [(poly[i], poly[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _schneiden_sich(*kanten[i], *kanten[j]):
                return False
    return True


def gegen_uhrzeigersinn(poly: Sequence[Pkt]) -> list[Pkt]:
    return list(poly) if flaeche_signiert(poly) >= 0 else list(reversed(poly))


def _im_dreieck(p: Pkt, a: Pkt, b: Pkt, c: Pkt) -> bool:
    return _kreuz(a, b, p) >= -1e-12 and _kreuz(b, c, p) >= -1e-12 and _kreuz(c, a, p) >= -1e-12


def dreiecke(poly: Sequence[Pkt]) -> list[tuple[Pkt, Pkt, Pkt]]:
    """Zerlegung eines einfachen Polygons in Dreiecke (Ohrenschneiden)."""
    rest = gegen_uhrzeigersinn(poly)
    # Punkte auf einer Geraden stören das Ohrenschneiden nicht, verlängern es aber; entfernen.
    rest = [p for i, p in enumerate(rest) if abs(_kreuz(rest[i - 1], p, rest[(i + 1) % len(rest)])) > 1e-12] or rest
    ergebnis: list[tuple[Pkt, Pkt, Pkt]] = []
    schutz = 0
    while len(rest) > 3 and schutz < 10_000:
        schutz += 1
        n = len(rest)
        for i in range(n):
            a, b, c = rest[i - 1], rest[i], rest[(i + 1) % n]
            if _kreuz(a, b, c) <= 1e-12:
                continue
            if any(_im_dreieck(p, a, b, c) for p in rest if p not in (a, b, c)):
                continue
            ergebnis.append((a, b, c))
            del rest[i]
            break
        else:
            break  # entartet; Rest als Fächer
    for i in range(1, len(rest) - 1):
        ergebnis.append((rest[0], rest[i], rest[i + 1]))
    return ergebnis


def _konvex_schneiden(subjekt: list[Pkt], clip: Sequence[Pkt]) -> list[Pkt]:
    """Sutherland-Hodgman: konvexes Polygon (gegen den Uhrzeigersinn) als Schnittfenster."""
    ausgabe = subjekt
    for i in range(len(clip)):
        a, b = clip[i], clip[(i + 1) % len(clip)]
        eingabe, ausgabe = ausgabe, []
        if not eingabe:
            break
        for j in range(len(eingabe)):
            p, q = eingabe[j], eingabe[(j + 1) % len(eingabe)]
            p_innen, q_innen = _kreuz(a, b, p) >= 0, _kreuz(a, b, q) >= 0
            if p_innen:
                ausgabe.append(p)
            if p_innen != q_innen:
                dx, dy = q[0] - p[0], q[1] - p[1]
                nenner = (b[0] - a[0]) * dy - (b[1] - a[1]) * dx
                if abs(nenner) > 1e-15:
                    t = ((b[0] - a[0]) * (a[1] - p[1]) - (b[1] - a[1]) * (a[0] - p[0])) / nenner
                    ausgabe.append((p[0] + t * dx, p[1] + t * dy))
    return ausgabe


def schnittflaeche(a: Sequence[Pkt], b: Sequence[Pkt]) -> float:
    """Fläche der Schnittmenge zweier einfacher Polygone."""
    summe = 0.0
    da, db = dreiecke(a), dreiecke(b)
    for ta in da:
        xs, ys = [p[0] for p in ta], [p[1] for p in ta]
        for tb in db:
            if max(p[0] for p in tb) <= min(xs) or min(p[0] for p in tb) >= max(xs):
                continue
            if max(p[1] for p in tb) <= min(ys) or min(p[1] for p in tb) >= max(ys):
                continue
            teil = _konvex_schneiden(list(ta), tb)
            if len(teil) >= 3:
                summe += flaeche(teil)
    return summe


def abstand_punkt_strecke(p: Pkt, a: Pkt, b: Pkt) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    laenge2 = dx * dx + dy * dy
    t = 0.0 if laenge2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / laenge2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def abstand_zum_rand(p: Pkt, poly: Sequence[Pkt]) -> float:
    return min(abstand_punkt_strecke(p, poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))


def umfang(poly: Sequence[Pkt]) -> float:
    return sum(math.dist(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))


# --- Einlesen ----------------------------------------------------------------

_CODEBLOCK = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def text_einlesen(inhalt: str) -> Any:
    """JSON aus dem eingefügten Text lesen; ein ```json-Block der KI-Antwort wird entfernt."""
    text = inhalt.strip().lstrip("\ufeff")
    if not text.startswith("{"):
        treffer = _CODEBLOCK.search(text)
        if treffer:
            text = treffer.group(1).strip()
        elif "{" in text and "}" in text:
            text = text[text.index("{"): text.rindex("}") + 1]
    return json.loads(text)


_FEHLERTEXTE = {
    "missing": "Pflichtfeld fehlt",
    "extra_forbidden": "Feld ist im Format nicht vorgesehen",
    "literal_error": "Wert nicht erlaubt",
    "string_pattern_mismatch": "Schreibweise nicht erlaubt",
    "string_too_long": "Text zu lang",
    "string_too_short": "Text zu kurz",
    "string_type": "Text erwartet",
    "float_type": "Zahl erwartet",
    "float_parsing": "Zahl erwartet",
    "int_type": "Zahl erwartet",
    "list_type": "Liste erwartet",
    "tuple_type": "Punkt [x, y] erwartet",
    "model_type": "Objekt erwartet",
    "dict_type": "Objekt erwartet",
    "too_short": "zu wenige Einträge",
    "too_long": "zu viele Einträge",
    "greater_than": "Wert zu klein",
    "greater_than_equal": "Wert zu klein",
    "less_than": "Wert zu groß",
    "less_than_equal": "Wert zu groß",
}


def _pfad(loc: Iterable[Any]) -> str:
    teile: list[str] = []
    for teil in loc:
        if isinstance(teil, int):
            teile[-1:] = [f"{teile[-1]}[{teil}]"] if teile else [f"[{teil}]"]
        else:
            teile.append(str(teil))
    return ".".join(teile) or "Dokument"


def _schemabefunde(fehler: ValidationError, roh: Any) -> list[Befund]:
    befunde = []
    for f in fehler.errors(include_url=False):
        text = _FEHLERTEXTE.get(f["type"], f["msg"])
        ctx = f.get("ctx") or {}
        if f["type"] == "value_error" and "error" in ctx:
            text = str(ctx["error"])
        elif f["type"] == "literal_error" and "expected" in ctx:
            text += f" (erlaubt: {ctx['expected']})"
        elif f["type"] in {"greater_than", "greater_than_equal"}:
            text += f" (mindestens {ctx.get('gt', ctx.get('ge'))})"
        elif f["type"] in {"less_than", "less_than_equal"}:
            text += f" (höchstens {ctx.get('lt', ctx.get('le'))})"
        pfad = _pfad(f["loc"])
        if f["loc"][:1] == ("version",) and isinstance(roh, dict) and roh.get("format") == "vermetris-grundriss":
            text = f"Version {roh.get('version')!r} unbekannt; unterstützt wird 1.0"
        befunde.append(Befund(stufe="fehler", pruefung="schema", element_id=_element_id(roh, f["loc"]),
                              meldung=f"{pfad}: {text}"))
    return befunde


def _element_id(roh: Any, loc: Sequence[Any]) -> str | None:
    """ID des innersten Elements mit `id` entlang des Fehlerpfads."""
    gefunden, knoten = None, roh
    for teil in loc:
        try:
            knoten = knoten[teil]
        except (KeyError, IndexError, TypeError):
            break
        if isinstance(knoten, dict) and isinstance(knoten.get("id"), str):
            gefunden = knoten["id"]
    return gefunden


def _punkte_runden(knoten: Any) -> int:
    """Koordinaten auf Millimeter runden (in place); liefert die Zahl der geänderten Werte."""
    geaendert = 0
    if isinstance(knoten, dict):
        for schluessel, wert in knoten.items():
            if schluessel in {"von", "bis"} and isinstance(wert, list):
                geaendert += _liste_runden(wert)
            elif schluessel == "polygon" and isinstance(wert, list):
                for punkt in wert:
                    if isinstance(punkt, list):
                        geaendert += _liste_runden(punkt)
            else:
                geaendert += _punkte_runden(wert)
    elif isinstance(knoten, list):
        for eintrag in knoten:
            geaendert += _punkte_runden(eintrag)
    return geaendert


def _liste_runden(punkt: list) -> int:
    geaendert = 0
    for i, wert in enumerate(punkt):
        if isinstance(wert, (int, float)) and not isinstance(wert, bool) and round(wert, 3) != wert:
            punkt[i] = round(wert, 3)
            geaendert += 1
    return geaendert


def _elemente(roh: Any) -> int:
    if not isinstance(roh, dict):
        return 0
    anzahl = 0
    for g in roh.get("geschosse") or []:
        if not isinstance(g, dict):
            continue
        anzahl += 1
        for schluessel in ("waende", "oeffnungen"):
            anzahl += len(g.get(schluessel) or [])
        for r in g.get("raeume") or []:
            anzahl += 1
            if isinstance(r, dict):
                anzahl += len(r.get("hoehenzonen") or []) + len(r.get("aussparungen") or [])
    return anzahl


# --- Prüfung -----------------------------------------------------------------

def _qm(wert: float) -> str:
    return f"{wert:.2f}".replace(".", ",") + " m²"


def _prozent(anteil: float) -> str:
    return f"{anteil * 100:.0f} %"


def _m(wert: float) -> str:
    return f"{wert:.2f}".replace(".", ",") + " m"


@dataclass
class _Sammler:
    befunde: list[Befund] = field(default_factory=list)

    def fehler(self, pruefung: str, meldung: str, element_id: str | None = None) -> None:
        self.befunde.append(Befund(stufe="fehler", pruefung=pruefung, element_id=element_id, meldung=meldung))

    def warnung(self, pruefung: str, meldung: str, element_id: str | None = None) -> None:
        self.befunde.append(Befund(stufe="warnung", pruefung=pruefung, element_id=element_id, meldung=meldung))


def _teilsumme(r: Raum, hoehe: str | None = None) -> float:
    """Summe der Teilflächen eines Raums mit Maßen, Abzüge negativ; optional nur einer Höhe."""
    return sum((-t.wert if t.abzug else t.wert) for t in r.masse or [] if hoehe is None or t.hoehe == hoehe)


def raumflaeche(r: Raum) -> float:
    """Fläche nach lichten Maßen ohne Faktoren: Polygon oder Summe der Teilflächen."""
    return flaeche(r.polygon) if r.polygon is not None else _teilsumme(r)


def _normalisieren(modell: GrundrissModell) -> None:
    for g in modell.geschosse:
        for r in g.raeume:
            if r.polygon is not None:
                r.polygon = gegen_uhrzeigersinn(r.polygon)
            for z in r.hoehenzonen:
                z.polygon = gegen_uhrzeigersinn(z.polygon)
            for a in r.aussparungen:
                a.polygon = gegen_uhrzeigersinn(a.polygon)


def _strukturpruefungen(modell: GrundrissModell, s: _Sammler) -> None:
    gesehen: dict[str, str] = {}

    def id_merken(element_id: str, art: str) -> None:
        if element_id in gesehen:
            s.fehler("ids", f"ID {element_id!r} ist doppelt vergeben ({gesehen[element_id]} und {art}).", element_id)
        else:
            gesehen[element_id] = art

    for g in modell.geschosse:
        id_merken(g.id, "Geschoss")
        for w in g.waende:
            id_merken(w.id, "Wand")
        for o in g.oeffnungen:
            id_merken(o.id, "Öffnung")
        for r in g.raeume:
            id_merken(r.id, "Raum")

    for g in modell.geschosse:
        waende = {w.id: w for w in g.waende}
        for w in g.waende:
            laenge = math.dist(w.von, w.bis)
            if laenge <= MIN_WANDLAENGE:
                s.fehler("wand", f"Wand {w.id}: Länge {_m(laenge)} ist zu kurz (Anfang und Ende fallen zusammen).", w.id)
            if w.staerke < 0.05 or w.staerke > 0.8:
                s.warnung("wandstaerke", f"Wand {w.id}: Wandstärke {_m(w.staerke)} ist unüblich.", w.id)
        duenn = _duenne_aussenwaende(g)
        if duenn:
            s.warnung("wandstaerke", f"Außenwände unter 17,5 cm ohne Fenster und nicht an Balkon oder Loggia: "
                      f"{', '.join(duenn)}. Bitte die Wandstärke am Plan prüfen.", duenn[0])

        je_wand: dict[str, list[tuple[float, float, str]]] = {}
        for o in g.oeffnungen:
            wand = waende.get(o.wand_id)
            if wand is None:
                s.fehler("oeffnung", f"Öffnung {o.id}: Wand {o.wand_id!r} gibt es in Geschoss {g.id} nicht.", o.id)
                continue
            laenge = math.dist(wand.von, wand.bis)
            if o.abstand + o.breite > laenge + TOLERANZ_LAENGE:
                s.fehler("oeffnung", f"Öffnung {o.id}: endet bei {_m(o.abstand + o.breite)}, Wand {wand.id} ist nur {_m(laenge)} lang.", o.id)
            je_wand.setdefault(wand.id, []).append((o.abstand, o.abstand + o.breite, o.id))
            if o.art in {"tuer", "wohnungstuer", "balkontuer", "schiebetuer"} and not 0.6 <= o.breite <= 1.5:
                s.warnung("oeffnung_mass", f"Öffnung {o.id}: Türbreite {_m(o.breite)} ist unüblich (0,60 bis 1,50 m).", o.id)
            if o.art == "fenster" and o.bruestung is not None and o.bruestung > 1.8:
                s.warnung("oeffnung_mass", f"Öffnung {o.id}: Brüstung {_m(o.bruestung)} ist unüblich hoch.", o.id)
        for liste in je_wand.values():
            liste.sort()
            for (a1, e1, id1), (a2, _e2, id2) in zip(liste, liste[1:]):
                if a2 < e1 - 1e-6:
                    s.fehler("oeffnung", f"Öffnungen {id1} und {id2} überlappen sich.", id2)

        gueltige: list = []
        for r in g.raeume:
            if r.polygon is None:
                f = raumflaeche(r)
                if f <= MIN_RAUMFLAECHE:
                    s.fehler("raum", f"Raum {r.id}: Fläche {_qm(f)} ist zu klein (mehr als 0,50 m² nötig).", r.id)
                continue
            if not ist_einfach(r.polygon):
                s.fehler("raum", f"Raum {r.id}: Umriss überschneidet sich selbst.", r.id)
                continue
            f = flaeche(r.polygon)
            if f <= MIN_RAUMFLAECHE:
                s.fehler("raum", f"Raum {r.id}: Fläche {_qm(f)} ist zu klein (mehr als 0,50 m² nötig).", r.id)
                continue
            gueltige.append(r)
            teile = [(z.polygon, "Höhenzone") for z in r.hoehenzonen] + [(a.polygon, "Aussparung") for a in r.aussparungen]
            brauchbar = []
            for poly, art in teile:
                if not ist_einfach(poly):
                    s.fehler("raum_teil", f"Raum {r.id}: {art} überschneidet sich selbst.", r.id)
                    continue
                aussen = flaeche(poly) - schnittflaeche(poly, r.polygon)
                if aussen > TOLERANZ_LAENGE * umfang(poly) / 2 + 1e-6:
                    s.fehler("raum_teil", f"Raum {r.id}: {art} ragt um {_qm(aussen)} über den Raum hinaus.", r.id)
                brauchbar.append(poly)
            for i, p1 in enumerate(brauchbar):
                for p2 in brauchbar[i + 1:]:
                    if schnittflaeche(p1, p2) > MAX_UEBERLAPPUNG:
                        s.fehler("raum_teil", f"Raum {r.id}: Höhenzonen oder Aussparungen überlappen sich.", r.id)
        for i, r1 in enumerate(gueltige):
            for r2 in gueltige[i + 1:]:
                schnitt = schnittflaeche(r1.polygon, r2.polygon)
                if schnitt > MAX_UEBERLAPPUNG:
                    s.fehler("ueberlappung", f"Räume {r1.id} und {r2.id} überlappen sich um {_qm(schnitt)}.", r2.id)


def _duenne_aussenwaende(g) -> list[str]:
    """Außenwände unter 17,5 cm, die keine Fensterfront und keine Brüstung zu einer Außenfläche sind.

    Fensterbänder, Balkontüren und Brüstungen von Balkonen oder Loggien sind oft dünn gezeichnet
    und kein Hinweis auf einen Fehler; sie werden deshalb nicht gemeldet.
    """
    mit_fenster = {o.wand_id for o in g.oeffnungen if o.art in {"fenster", "balkontuer", "schiebetuer"}}
    aussenflaechen = [r.polygon for r in g.raeume if r.nutzung in AUSSENFLAECHEN and r.polygon is not None]
    duenn = []
    for w in g.waende:
        if w.art != "aussen" or not 0.05 <= w.staerke < 0.175 or w.id in mit_fenster:
            continue
        mitte = ((w.von[0] + w.bis[0]) / 2, (w.von[1] + w.bis[1]) / 2)
        if any(abstand_zum_rand(mitte, poly) <= w.staerke / 2 + 0.05 for poly in aussenflaechen):
            continue
        duenn.append(w.id)
    return duenn


def _zugangspruefung(modell: GrundrissModell, s: _Sammler) -> None:
    """Jeder Raum braucht eine Tür, einen Durchgang oder (Außenflächen) eine Fenstertür."""
    for g in modell.geschosse:
        waende = {w.id: w for w in g.waende}
        mitten: list[tuple[Pkt, float, str]] = []
        for o in g.oeffnungen:
            wand = waende.get(o.wand_id)
            if wand is None or o.art == "fenster":
                continue
            laenge = math.dist(wand.von, wand.bis)
            if laenge == 0:
                continue
            t = (o.abstand + o.breite / 2) / laenge
            mitte = (wand.von[0] + t * (wand.bis[0] - wand.von[0]), wand.von[1] + t * (wand.bis[1] - wand.von[1]))
            mitten.append((mitte, wand.staerke / 2 + 0.05, o.art))
        if not mitten:
            continue  # ohne Türen im Plan nicht sinnvoll prüfbar; Hinweis bei den Räumen wäre nur Lärm
        for r in g.raeume:
            if r.nutzung in ZUBEHOER:
                continue
            if r.polygon is None:
                continue  # Raum ohne Lage im Plan
            if not any(abstand_zum_rand(m, r.polygon) <= grenze for m, grenze, _ in mitten):
                s.warnung("zugang", f"Raum {r.id}: keine Tür und kein Durchgang an seinem Rand gefunden.", r.id)


# --- Wohnfläche nach WoFlV ---------------------------------------------------

def _runden(wert: float | Decimal) -> Decimal:
    return Decimal(str(wert)).quantize(ZWEI, rounding=ROUND_HALF_UP)


def standardfaktor(nutzung: str, faktor_aussenflaechen: Decimal) -> Decimal:
    if nutzung in AUSSENFLAECHEN:
        return faktor_aussenflaechen
    if nutzung == "wintergarten_unbeheizt":
        return Decimal("0.5")
    if nutzung in ZUBEHOER:
        return Decimal("0")
    return Decimal("1")


def berechnen(modell: GrundrissModell, faktor_aussenflaechen: str = "0.25") -> Flaechenberechnung:
    """Wohnfläche nach WoFlV aus den Räumen.

    - Grundfläche nach lichten Maßen, abzüglich Aussparungen über 0,1 m² (Schornsteine, Pfeiler,
      Schächte; § 3 Abs. 3 WoFlV) und Treppenlöchern.
    - Flächen mit 1 bis 2 m lichter Höhe zur Hälfte, unter 1 m gar nicht (§ 4 WoFlV). Ist die
      Höhe des ganzen Raums angegeben und unter 2 m, gilt das für den ganzen Raum.
    - Balkone, Loggien, Terrassen und Dachgärten in der Regel zu einem Viertel, höchstens zur
      Hälfte (§ 4 Nr. 4 WoFlV); die Wahl gilt für die ganze Fassung. Unbeheizte Wintergärten zur
      Hälfte, Zubehörräume gar nicht (sie werden als Nutzfläche ausgewiesen).
    - Eine `anrechnung` am Raum geht dem Standard vor.
    - Räume mit Maßen statt Polygon: Teilflächen addiert, Abzüge abgezogen, Teilflächen mit
      geringerer Höhe wie Höhenzonen behandelt.
    - Je Raum auf zwei Nachkommastellen gerundet, die Summe aus den gerundeten Werten.
    """
    aussen = Decimal(faktor_aussenflaechen)
    raeume: list[RaumFlaeche] = []
    wohn = nutz = Decimal("0")
    zimmer = Decimal("0")
    for g in modell.geschosse:
        for r in g.raeume:
            if r.polygon is not None:
                brutto = flaeche(r.polygon)
                abzug = sum(flaeche(a.polygon) for a in r.aussparungen
                            if a.grund == "treppe" or flaeche(a.polygon) > ABZUG_AUSSPARUNG_AB)
                grund = max(brutto - abzug, 0.0)
                halb = sum(flaeche(z.polygon) for z in r.hoehenzonen if z.hoehe == "1_bis_2m")
                null = sum(flaeche(z.polygon) for z in r.hoehenzonen if z.hoehe == "unter_1m")
            else:
                # Abzüge stehen in der Wohnflächenberechnung ausdrücklich da und gelten unabhängig von 0,1 m².
                grund = max(_teilsumme(r), 0.0)
                halb, null = _teilsumme(r, "1_bis_2m"), _teilsumme(r, "unter_1m")
            hoehe = r.hoehe
            if hoehe is not None and hoehe < 1:
                hoehenabzug = grund
            elif hoehe is not None and hoehe < 2:
                hoehenabzug = grund / 2
            else:
                hoehenabzug = min(max(halb / 2 + null, 0.0), grund)
            if r.anrechnung is not None:
                faktor, faktor_grund = Decimal(str(r.anrechnung.faktor)), r.anrechnung.grund
            else:
                faktor, faktor_grund = standardfaktor(r.nutzung, aussen), None
            ist_nutzflaeche = r.nutzung in ZUBEHOER and r.anrechnung is None
            angerechnet = _runden((Decimal(str(grund)) - Decimal(str(hoehenabzug))) * faktor)
            grund_d = _runden(grund)
            if ist_nutzflaeche:
                nutz += grund_d
            else:
                wohn += angerechnet
            if r.nutzung in ZIMMER:
                # Jeder Wohn- oder Schlafraum ab 6 m² ist ein Zimmer; kleinere zählen nicht.
                zimmer += Decimal("1") if grund >= 6 else Decimal("0")
            raeume.append(RaumFlaeche(
                geschoss_id=g.id, geschoss=g.name, id=r.id, name=r.name, nutzung=r.nutzung,
                grundflaeche=grund_d, faktor=faktor, faktor_grund=faktor_grund,
                hoehenabzug=_runden(hoehenabzug), angerechnet=angerechnet, nutzflaeche=ist_nutzflaeche,
                flaeche_laut_plan=_runden(r.flaeche_laut_plan) if r.flaeche_laut_plan is not None else None,
            ))
    return Flaechenberechnung(
        raeume=raeume, wohnflaeche=wohn, nutzflaeche=nutz,
        flaeche_laut_plan=_runden(modell.flaeche_laut_plan) if modell.flaeche_laut_plan is not None else None,
        faktor_aussenflaechen="0.5" if aussen == Decimal("0.5") else "0.25", zimmer=zimmer,
    )


def _flaechenpruefungen(modell: GrundrissModell, b: Flaechenberechnung, s: _Sammler,
                        stammdaten_flaeche: float | None, stammdaten_zimmer: float | None) -> None:
    for g in modell.geschosse:
        for r in g.raeume:
            f = raumflaeche(r)
            grenzen = FLAECHENGRENZEN.get(r.nutzung)
            if grenzen and not grenzen[0] <= f <= grenzen[1]:
                s.warnung("raumgroesse", f"Raum {r.id}: {_qm(f)} ist für {NUTZUNG_TEXT[r.nutzung]} ungewöhnlich "
                          f"({_qm(grenzen[0])} bis {_qm(grenzen[1])}).", r.id)
            if r.flaeche_laut_plan:
                abweichung = abs(f - r.flaeche_laut_plan) / r.flaeche_laut_plan
                if abweichung > ABWEICHUNG_PLAN:
                    zusatz = (" Pläne nennen bei Balkonen und Terrassen oft schon die angerechnete Fläche."
                              if r.nutzung in AUSSENFLAECHEN else "")
                    s.warnung("flaeche_laut_plan", f"Raum {r.id}: Fläche {_qm(f)} statt {_qm(r.flaeche_laut_plan)} laut Plan "
                              f"({_prozent(abweichung)} Abweichung).{zusatz}", r.id)
    if modell.flaeche_laut_plan:
        summe = float(b.wohnflaeche)
        abweichung = abs(summe - modell.flaeche_laut_plan) / modell.flaeche_laut_plan
        if abweichung > ABWEICHUNG_PLAN:
            s.warnung("flaeche_laut_plan", f"Wohnfläche {_qm(summe)} statt {_qm(modell.flaeche_laut_plan)} laut Plan "
                      f"({_prozent(abweichung)} Abweichung). Prüfen Sie den Maßstab und den Faktor für Balkone.")
    if stammdaten_flaeche:
        summe = float(b.wohnflaeche)
        differenz = abs(summe - stammdaten_flaeche)
        anteil = differenz / stammdaten_flaeche
        if anteil > 0.1:
            s.warnung("stammdaten", f"Wohnfläche {_qm(summe)} weicht um {_prozent(anteil)} von der Fläche der Einheit "
                      f"({_qm(stammdaten_flaeche)}) ab. Für Mieterhöhung und Betriebskosten gilt die tatsächliche "
                      "Wohnfläche; bei mehr als 10 % Abweichung zur vereinbarten Fläche können Minderung oder "
                      "Rückforderung drohen.")
        elif anteil > 0.01 and differenz >= 0.5:
            s.warnung("stammdaten", f"Wohnfläche {_qm(summe)} weicht von der Fläche der Einheit ({_qm(stammdaten_flaeche)}) ab.")
    if stammdaten_zimmer is not None and Decimal(str(stammdaten_zimmer)) != b.zimmer:
        s.warnung("zimmer", f"Aus den Räumen ergeben sich {str(b.zimmer.normalize()).replace('.', ',')} Zimmer, "
                  f"in der Einheit sind {str(stammdaten_zimmer).replace('.', ',').removesuffix(',0')} erfasst.")


@dataclass
class Ergebnis:
    bericht: Pruefbericht
    modell: GrundrissModell | None = None

    @property
    def normalisiert(self) -> dict | None:
        return self.modell.model_dump(mode="json", exclude_none=True) if self.modell else None


def pruefen(inhalt: str | dict, faktor_aussenflaechen: str = "0.25", *,
            stammdaten_flaeche: float | None = None, stammdaten_zimmer: float | None = None) -> Ergebnis:
    """Grundriss einlesen, normalisieren, prüfen und die Flächen berechnen."""
    s = _Sammler()
    if isinstance(inhalt, str):
        if len(inhalt) > MAX_ZEICHEN:
            s.fehler("umfang", "Der Grundriss ist größer als 1 MB.")
            return Ergebnis(Pruefbericht(gueltig=False, befunde=s.befunde))
        try:
            roh = text_einlesen(inhalt)
        except json.JSONDecodeError as e:
            s.fehler("json", f"Kein gültiges JSON (Zeile {e.lineno}, Spalte {e.colno}).")
            return Ergebnis(Pruefbericht(gueltig=False, befunde=s.befunde))
    else:
        roh = json.loads(json.dumps(inhalt))
    if not isinstance(roh, dict):
        s.fehler("json", "Erwartet wird ein JSON-Objekt mit format, version und geschosse.")
        return Ergebnis(Pruefbericht(gueltig=False, befunde=s.befunde))
    if _elemente(roh) > MAX_ELEMENTE:
        s.fehler("umfang", f"Der Grundriss hat mehr als {MAX_ELEMENTE} Elemente.")
        return Ergebnis(Pruefbericht(gueltig=False, befunde=s.befunde))

    gerundet = _punkte_runden(roh)
    try:
        modell = GrundrissModell.model_validate(roh)
    except ValidationError as e:
        return Ergebnis(Pruefbericht(gueltig=False, befunde=_schemabefunde(e, roh)))
    if gerundet:
        s.warnung("koordinaten", f"{gerundet} Koordinaten hatten mehr als drei Nachkommastellen und wurden auf Millimeter gerundet.")

    _normalisieren(modell)
    _strukturpruefungen(modell, s)
    _zugangspruefung(modell, s)
    berechnung = berechnen(modell, faktor_aussenflaechen)
    _flaechenpruefungen(modell, berechnung, s, stammdaten_flaeche, stammdaten_zimmer)
    if modell.unsicherheiten:
        s.warnung("unsicherheiten", f"Das Werkzeug meldet {len(modell.unsicherheiten)} Unsicherheiten; bitte am Plan prüfen.")
    befunde = sorted(s.befunde, key=lambda b: b.stufe != "fehler")
    gueltig = not any(b.stufe == "fehler" for b in befunde)
    return Ergebnis(
        Pruefbericht(gueltig=gueltig, befunde=befunde,
                     unsicherheiten=[Unsicherheit.model_validate(u.model_dump()) for u in modell.unsicherheiten],
                     berechnung=berechnung),
        modell,
    )
