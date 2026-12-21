"""Vergleich zweier Fassungen eines Grundrisses, etwa vor und nach einem Umbau.

Räume, Wände und Öffnungen werden über ihre IDs zugeordnet. Wurde ein Plan neu importiert und
haben sich die IDs geändert, sucht der Vergleich Räume über den Namen und Wände und Öffnungen über
die gleiche Lage. Lässt sich kein Raum zuordnen, bleibt nur der grobe Vergleich der Flächen.
Reine Funktionen ohne Datenbank.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from app.schemas_grundriss import ElementVergleich, Geschoss, GrundrissModell, Oeffnung, RaumFlaeche, RaumVergleich, Wand
from app.services.grundriss import NUTZUNG_TEXT as NUTZUNG, berechnen
from app.services.grundriss_svg import Markierung

# Toleranzen: Koordinaten werden beim Import auf Millimeter gerundet; kleinere Abweichungen sind keine Änderung.
LAGE = 0.01
STAERKE = 0.005

WANDART = {"aussen": "Außenwand", "innen": "Innenwand", "wohnungstrenn": "Wohnungstrennwand"}
OEFFNUNGSART = {"tuer": "Tür", "wohnungstuer": "Wohnungstür", "balkontuer": "Balkontür", "schiebetuer": "Schiebetür",
                "durchgang": "Durchgang", "fenster": "Fenster"}


@dataclass
class Ergebnis:
    raeume: list[RaumVergleich]
    waende: list[ElementVergleich]
    oeffnungen: list[ElementVergleich]
    wohnflaeche_vorher: Decimal
    wohnflaeche: Decimal
    nutzflaeche_vorher: Decimal
    nutzflaeche: Decimal
    zimmer_vorher: Decimal
    zimmer: Decimal
    grob: bool
    hinweise: list[str] = field(default_factory=list)
    markierung: Markierung = field(default_factory=Markierung)


def _qm(wert: Decimal | float) -> str:
    return f"{float(wert):.2f}".replace(".", ",") + " m²"


def _m(wert: float) -> str:
    return f"{wert:.2f}".replace(".", ",") + " m"


def _cm(wert: float) -> str:
    return f"{wert * 100:.1f}".rstrip("0").rstrip(",.").replace(".", ",") + " cm"


def _geschosspaare(alt: GrundrissModell, neu: GrundrissModell) -> list[tuple[Geschoss | None, Geschoss | None]]:
    """Geschosse über die ID zuordnen; je ein einziges Geschoss gilt auch bei anderer ID als dasselbe."""
    if len(alt.geschosse) == 1 and len(neu.geschosse) == 1:
        return [(alt.geschosse[0], neu.geschosse[0])]
    alte = {g.id: g for g in alt.geschosse}
    paare: list[tuple[Geschoss | None, Geschoss | None]] = [(alte.pop(g.id, None), g) for g in neu.geschosse]
    return paare + [(g, None) for g in alte.values()]


def _gleiche_lage(a: Wand, b: Wand) -> bool:
    def nah(p: tuple[float, float], q: tuple[float, float]) -> bool:
        return math.dist(p, q) <= LAGE
    return (nah(a.von, b.von) and nah(a.bis, b.bis)) or (nah(a.von, b.bis) and nah(a.bis, b.von))


def _wandname(w: Wand) -> str:
    return f"{WANDART.get(w.art, 'Wand')} {w.id}"


def _wandbeschreibung(w: Wand) -> str:
    return f"{_wandname(w)}, {_m(math.dist(w.von, w.bis))} lang, {_cm(w.staerke)} stark"


def _wandaenderungen(a: Wand, b: Wand) -> list[str]:
    teile: list[str] = []
    laenge_a, laenge_b = math.dist(a.von, a.bis), math.dist(b.von, b.bis)
    if not math.isclose(laenge_a, laenge_b, abs_tol=LAGE):
        teile.append(f"Länge {_m(laenge_a)} → {_m(laenge_b)}")
    elif not _gleiche_lage(a, b):
        teile.append("verschoben")
    if abs(a.staerke - b.staerke) > STAERKE:
        teile.append(f"Stärke {_cm(a.staerke)} → {_cm(b.staerke)}")
    if a.art != b.art:
        teile.append(f"{WANDART.get(a.art, a.art)} → {WANDART.get(b.art, b.art)}")
    if a.tragend != b.tragend:
        teile.append({"ja": "jetzt tragend", "nein": "jetzt nicht tragend"}.get(b.tragend, "Tragwirkung jetzt unbekannt"))
    return teile


def _waende_zuordnen(alt: list[Wand], neu: list[Wand]) -> tuple[list[tuple[Wand, Wand]], list[Wand], list[Wand]]:
    """(Paare, nur alt, nur neu): erst über die ID, dann übrige über die gleiche Lage."""
    alte = {w.id: w for w in alt}
    paare: list[tuple[Wand, Wand]] = []
    nur_neu: list[Wand] = []
    for w in neu:
        if w.id in alte:
            paare.append((alte.pop(w.id), w))
        else:
            nur_neu.append(w)
    rest_alt = list(alte.values())
    for w in list(nur_neu):
        treffer = next((a for a in rest_alt if _gleiche_lage(a, w)), None)
        if treffer is not None:
            paare.append((treffer, w))
            rest_alt.remove(treffer)
            nur_neu.remove(w)
    return paare, rest_alt, nur_neu


def _oeffnungsname(o: Oeffnung) -> str:
    return f"{OEFFNUNGSART.get(o.art, 'Öffnung')} {o.id}"


def _oeffnungen(ga: Geschoss | None, gn: Geschoss | None, wandpaare: dict[str, str], geschoss: str,
                ergebnis: list[ElementVergleich], markierung: Markierung, gid: str) -> None:
    alt = list(ga.oeffnungen) if ga else []
    neu = list(gn.oeffnungen) if gn else []
    alte = {o.id: o for o in alt}
    paare: list[tuple[Oeffnung, Oeffnung]] = []
    nur_neu: list[Oeffnung] = []
    for o in neu:
        if o.id in alte:
            paare.append((alte.pop(o.id), o))
        else:
            nur_neu.append(o)
    rest_alt = list(alte.values())
    for o in list(nur_neu):
        treffer = next((a for a in rest_alt if wandpaare.get(a.wand_id) == o.wand_id and a.art == o.art
                        and abs(a.abstand - o.abstand) <= LAGE and abs(a.breite - o.breite) <= LAGE), None)
        if treffer is not None:
            paare.append((treffer, o))
            rest_alt.remove(treffer)
            nur_neu.remove(o)
    for a, b in paare:
        teile: list[str] = []
        if a.art != b.art:
            teile.append(f"{OEFFNUNGSART.get(a.art, a.art)} → {OEFFNUNGSART.get(b.art, b.art)}")
        if abs(a.breite - b.breite) > LAGE:
            teile.append(f"Breite {_m(a.breite)} → {_m(b.breite)}")
        if wandpaare.get(a.wand_id) != b.wand_id:
            teile.append(f"jetzt in Wand {b.wand_id}")
        elif abs(a.abstand - b.abstand) > LAGE:
            teile.append("verschoben")
        if a.hoehe != b.hoehe and a.hoehe is not None and b.hoehe is not None and abs(a.hoehe - b.hoehe) > LAGE:
            teile.append(f"Höhe {_m(a.hoehe)} → {_m(b.hoehe)}")
        if teile:
            ergebnis.append(ElementVergleich(art="geaendert", geschoss=geschoss, id=b.id, beschreibung=f"{_oeffnungsname(b)}: " + "; ".join(teile)))
            markierung.oeffnungen_geaendert.add((gid, b.id))
    for o in nur_neu:
        ergebnis.append(ElementVergleich(art="neu", geschoss=geschoss, id=o.id, beschreibung=f"{_oeffnungsname(o)}, {_m(o.breite)} breit, in Wand {o.wand_id}"))
        markierung.oeffnungen_neu.add((gid, o.id))
    for o in rest_alt:
        ergebnis.append(ElementVergleich(art="entfallen", geschoss=geschoss, id=o.id, beschreibung=f"{_oeffnungsname(o)}, {_m(o.breite)} breit"))


def _name(n: str) -> str:
    return " ".join(n.casefold().split())


def vergleichen(alt: GrundrissModell, neu: GrundrissModell, faktor_alt: str = "0.25", faktor_neu: str = "0.25") -> Ergebnis:
    """Unterschiede von `alt` (frühere Fassung) zu `neu` (spätere Fassung)."""
    b_alt, b_neu = berechnen(alt, faktor_alt), berechnen(neu, faktor_neu)
    flaechen_alt = {(r.geschoss_id, r.id): r for r in b_alt.raeume}
    flaechen_neu = {(r.geschoss_id, r.id): r for r in b_neu.raeume}
    markierung = Markierung()
    raeume: list[RaumVergleich] = []
    waende: list[ElementVergleich] = []
    oeffnungen: list[ElementVergleich] = []
    zugeordnet = 0
    hinweise: list[str] = []

    for ga, gn in _geschosspaare(alt, neu):
        g = gn if gn is not None else ga
        assert g is not None
        geschoss, gid = g.name, g.id
        # Räume: ID, dann eindeutiger Name
        r_alt = {r.id: r for r in (ga.raeume if ga else [])}
        paare: list[tuple[str, str, Literal["id", "name"]]] = []  # (id alt, id neu, zuordnung)
        offen_neu = []
        for r in (gn.raeume if gn else []):
            if r.id in r_alt:
                paare.append((r.id, r.id, "id"))
                r_alt.pop(r.id)
            else:
                offen_neu.append(r)
        namen_alt: dict[str, list[str]] = {}
        for r in r_alt.values():
            namen_alt.setdefault(_name(r.name), []).append(r.id)
        namen_neu: dict[str, int] = {}
        for r in offen_neu:
            namen_neu[_name(r.name)] = namen_neu.get(_name(r.name), 0) + 1
        for r in list(offen_neu):
            kandidaten = namen_alt.get(_name(r.name), [])
            if len(kandidaten) == 1 and namen_neu[_name(r.name)] == 1:
                paare.append((kandidaten[0], r.id, "name"))
                r_alt.pop(kandidaten[0])
                offen_neu.remove(r)
        zugeordnet += len(paare)

        def fl(quelle: dict[tuple[str, str], RaumFlaeche], g: Geschoss | None, rid: str) -> RaumFlaeche:
            assert g is not None
            return quelle[(g.id, rid)]

        for id_alt, id_neu, zuordnung in paare:
            a, n = fl(flaechen_alt, ga, id_alt), fl(flaechen_neu, gn, id_neu)
            aenderungen: list[str] = []
            if a.name != n.name:
                aenderungen.append(f"umbenannt, vorher „{a.name}“")
            if a.nutzung != n.nutzung:
                aenderungen.append(f"Nutzung {NUTZUNG.get(a.nutzung, a.nutzung)} → {NUTZUNG.get(n.nutzung, n.nutzung)}")
            if a.grundflaeche != n.grundflaeche:
                aenderungen.append(f"Grundfläche {_qm(a.grundflaeche)} → {_qm(n.grundflaeche)}")
            if a.faktor != n.faktor:
                aenderungen.append(f"Faktor {str(a.faktor).replace('.', ',')} → {str(n.faktor).replace('.', ',')}")
            if a.hoehenabzug != n.hoehenabzug:
                aenderungen.append(f"Abzug für Höhen unter 2 m {_qm(a.hoehenabzug)} → {_qm(n.hoehenabzug)}")
            art: Literal["geaendert", "gleich"] = "geaendert" if aenderungen else "gleich"
            if art == "geaendert":
                markierung.raeume_geaendert.add((gid, id_neu))
            raeume.append(RaumVergleich(
                art=art, zuordnung=zuordnung, geschoss=geschoss, id=id_neu, id_vorher=id_alt, name=n.name, name_vorher=a.name,
                nutzung=n.nutzung, nutzung_vorher=a.nutzung, grundflaeche_vorher=a.grundflaeche, grundflaeche=n.grundflaeche,
                angerechnet_vorher=a.angerechnet, angerechnet=n.angerechnet, differenz=n.angerechnet - a.angerechnet,
                aenderungen=aenderungen))
        for r in offen_neu:
            n = fl(flaechen_neu, gn, r.id)
            markierung.raeume_neu.add((gid, r.id))
            raeume.append(RaumVergleich(art="neu", geschoss=geschoss, id=r.id, name=n.name, nutzung=n.nutzung,
                                        grundflaeche=n.grundflaeche, angerechnet=n.angerechnet, differenz=n.angerechnet))
        for r in r_alt.values():
            a = fl(flaechen_alt, ga, r.id)
            if gn is not None:
                markierung.raeume_entfallen.setdefault(gid, []).append(r)
            raeume.append(RaumVergleich(art="entfallen", geschoss=geschoss, id=r.id, name=a.name, nutzung=a.nutzung,
                                        grundflaeche_vorher=a.grundflaeche, angerechnet_vorher=a.angerechnet, differenz=-a.angerechnet))

        # Wände
        wandpaare, nur_alt, nur_neu = _waende_zuordnen(list(ga.waende) if ga else [], list(gn.waende) if gn else [])
        for a_w, n_w in wandpaare:
            teile = _wandaenderungen(a_w, n_w)
            if teile:
                waende.append(ElementVergleich(art="geaendert", geschoss=geschoss, id=n_w.id, beschreibung=f"{_wandname(n_w)}: " + "; ".join(teile)))
                markierung.waende_geaendert.add((gid, n_w.id))
                if not _gleiche_lage(a_w, n_w):
                    markierung.waende_entfallen.setdefault(gid, []).append(a_w)
        for w in nur_neu:
            waende.append(ElementVergleich(art="neu", geschoss=geschoss, id=w.id, beschreibung=_wandbeschreibung(w)))
            markierung.waende_neu.add((gid, w.id))
        for w in nur_alt:
            waende.append(ElementVergleich(art="entfallen", geschoss=geschoss, id=w.id, beschreibung=_wandbeschreibung(w)))
            if gn is not None:
                markierung.waende_entfallen.setdefault(gid, []).append(w)
        _oeffnungen(ga, gn, {a_w.id: n_w.id for a_w, n_w in wandpaare}, geschoss, oeffnungen, markierung, gid)

        if ga is None:
            hinweise.append(f"Das Geschoss „{geschoss}“ ist neu.")
        elif gn is None:
            hinweise.append(f"Das Geschoss „{geschoss}“ gibt es in der späteren Fassung nicht mehr.")

    grob = zugeordnet == 0 and bool(b_alt.raeume) and bool(b_neu.raeume)
    if grob:
        hinweise.append("Kein Raum der früheren Fassung ließ sich zuordnen (andere IDs und Namen). "
                        "Verglichen werden deshalb nur die Summen der Flächen.")
    if b_alt.faktor_aussenflaechen != b_neu.faktor_aussenflaechen:
        anteil = {"0.25": "zu einem Viertel", "0.5": "zur Hälfte"}
        hinweise.append(f"Balkone, Loggien und Terrassen sind in der früheren Fassung {anteil[b_alt.faktor_aussenflaechen]}, "
                        f"in der späteren {anteil[b_neu.faktor_aussenflaechen]} angerechnet.")
    reihenfolge = {"neu": 0, "entfallen": 1, "geaendert": 2, "gleich": 3}
    raeume.sort(key=lambda r: reihenfolge[r.art])
    waende.sort(key=lambda e: reihenfolge[e.art])
    oeffnungen.sort(key=lambda e: reihenfolge[e.art])
    return Ergebnis(
        raeume=raeume, waende=waende, oeffnungen=oeffnungen,
        wohnflaeche_vorher=b_alt.wohnflaeche, wohnflaeche=b_neu.wohnflaeche,
        nutzflaeche_vorher=b_alt.nutzflaeche, nutzflaeche=b_neu.nutzflaeche,
        zimmer_vorher=b_alt.zimmer, zimmer=b_neu.zimmer, grob=grob, hinweise=hinweise, markierung=markierung,
    )
