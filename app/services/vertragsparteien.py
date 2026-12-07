"""Vertragsparteien eines Mietvertrags.

parteien_am/namen_am/namen_vertrag liefern die an einem Tag beteiligten Parteien in Reihenfolge
(reihenfolge, id); eintritt/austritt leer = Vertragsbeginn bzw. Vertragsende.
namen_am/namen_vertrag liefern Vollnamen („Vorname Nachname“, mit „ / “ verbunden).

regel_verletzungen prüft die Geschäftsregeln:
a) an jedem Tag der Vertragslaufzeit mindestens eine Partei;
b) eintritt/austritt innerhalb der Laufzeit, austritt nicht vor eintritt;
c) derselbe Mieter nicht zweimal mit überlappendem Zeitraum im selben Vertrag.
Die Meldungen enthalten bewusst keine Mieternamen anderer Verträge (nur ids und Daten).
"""
from __future__ import annotations

from datetime import date, timedelta

from app.models import Mieter, Mietvertrag, MietvertragPartei

_UNBEFRISTET = date.max

# Sentinel für „nicht übergeben“: None ist ein gültiger Wert (leer = unbefristet)
UNSET = object()


def beteiligt(partei: MietvertragPartei, tag: date) -> bool:
    """True, wenn die Partei am Tag beteiligt ist (leer = offen)."""
    return (partei.eintritt is None or partei.eintritt <= tag) and (partei.austritt is None or tag <= partei.austritt)


def parteien_am(vertrag: Mietvertrag, tag: date) -> list[MietvertragPartei]:
    """Am Tag beteiligte Parteien in Reihenfolge (reihenfolge, id)."""
    return [p for p in vertrag.parteien if beteiligt(p, tag)]


def _vollname(m: Mieter) -> str:
    """„Vorname Nachname“, leere Teile weggelassen ."""
    return " ".join(t for t in (m.vorname, m.nachname) if t)


def namen_am(vertrag: Mietvertrag, tag: date) -> str:
    """Vollnamen der am Tag beteiligten Parteien: „Vorname Nachname1 / Vorname Nachname2“."""
    return " / ".join(n for p in parteien_am(vertrag, tag) if p.mieter is not None and (n := _vollname(p.mieter)))


def namen_vertrag(vertrag: Mietvertrag, tag: date) -> str:
    """Wie namen_am, aber der Tag wird auf die Vertragslaufzeit begrenzt (vor Beginn → startdatum, nach Ende → enddatum).

    Gleiche Logik wie parteienTextVertrag im Frontend (frontend/src/api/stammdaten.ts).
    """
    if tag < vertrag.startdatum:
        tag = vertrag.startdatum
    if vertrag.enddatum is not None and tag > vertrag.enddatum:
        tag = vertrag.enddatum
    return namen_am(vertrag, tag)


def _intervall(partei: MietvertragPartei, beginn: date, ende: date | None) -> tuple[date, date | None]:
    """Effektiver Zeitraum der Partei, auf die Vertragslaufzeit begrenzt (leer = Beginn/Ende)."""
    von = partei.eintritt or beginn
    bis = partei.austritt if partei.austritt is not None else ende
    if von < beginn:
        von = beginn
    if bis is not None and bis < von:
        bis = von
    if ende is not None and (bis is None or bis > ende):
        bis = ende
    return von, bis


def parteien_im_fenster(vertrag: Mietvertrag, von: date, bis: date) -> list[MietvertragPartei]:
    """Parteien, deren Zeitraum (auf die Vertragslaufzeit begrenzt) das Fenster [von, bis] berührt."""
    aus = []
    for p in vertrag.parteien:
        pv, pb = _intervall(p, vertrag.startdatum, vertrag.enddatum)
        if pv <= bis and (pb is None or pb >= von):
            aus.append(p)
    return aus


def _luecke(parteien, beginn: date, ende: date | None) -> tuple[date, date | None] | None:
    """Erster Zeitraum der Laufzeit ohne Partei; None = lückenlos abgedeckt."""
    cur = beginn
    for von, bis in sorted((_intervall(p, beginn, ende) for p in parteien), key=lambda x: (x[0], x[1] or _UNBEFRISTET)):
        if von > cur:
            lueckenende = von - timedelta(days=1)
            if ende is not None:
                lueckenende = min(lueckenende, ende)
            return cur, lueckenende
        if bis is None:
            return None
        cur = max(cur, bis + timedelta(days=1))
        if ende is not None and cur > ende:
            return None
    return cur, ende


def regel_verletzungen(
    vertrag: Mietvertrag, *, beginn=UNSET, ende=UNSET, parteien=None,
) -> list[str]:
    """Verstöße gegen die Regeln a–c für den Vertrag (ggf. mit abweichender Laufzeit/Parteien).

    beginn/ende: UNSET (Default) = die Werte des Vertrags; ein explizites None ist
    „unbefristet“ und wird nicht durch das alte Vertragsende ersetzt.
    """
    beginn = vertrag.startdatum if beginn is UNSET else beginn
    ende = vertrag.enddatum if ende is UNSET else ende
    ps = list(parteien) if parteien is not None else list(vertrag.parteien)
    fehler: list[str] = []

    # b) eintritt/austritt innerhalb der Laufzeit, austritt nicht vor eintritt
    for p in ps:
        if p.eintritt is not None and p.eintritt < beginn:
            fehler.append(f"Der Eintritt einer Partei ({p.eintritt:%d.%m.%Y}) liegt vor dem Vertragsbeginn ({beginn:%d.%m.%Y}).")
        if p.eintritt is not None and ende is not None and p.eintritt > ende:
            fehler.append(f"Der Eintritt einer Partei ({p.eintritt:%d.%m.%Y}) liegt nach dem Vertragsende ({ende:%d.%m.%Y}).")
        if p.austritt is not None and ende is not None and p.austritt > ende:
            fehler.append(f"Der Austritt einer Partei ({p.austritt:%d.%m.%Y}) liegt nach dem Vertragsende ({ende:%d.%m.%Y}).")
        if p.eintritt is not None and p.austritt is not None and p.austritt < p.eintritt:
            fehler.append(f"Der Austritt einer Partei ({p.austritt:%d.%m.%Y}) liegt vor dem Eintritt ({p.eintritt:%d.%m.%Y}).")

    # c) derselbe Mieter nicht zweimal mit überlappendem Zeitraum
    for i, a in enumerate(ps):
        for b in ps[i + 1:]:
            if a.mieter_id != b.mieter_id:
                continue
            av, ab = _intervall(a, beginn, ende)
            bv, bb = _intervall(b, beginn, ende)
            if av <= (bb or _UNBEFRISTET) and bv <= (ab or _UNBEFRISTET):
                fehler.append(f"Mieter #{a.mieter_id} ist zweimal mit überlappendem Zeitraum Partei dieses Vertrags.")

    # a) an jedem Tag der Vertragslaufzeit mindestens eine Partei
    luecke = _luecke(ps, beginn, ende)
    if luecke is not None:
        von, bis = luecke
        if bis is None:
            fehler.append(f"Ab {von:%d.%m.%Y} (unbefristet) ist keine Partei am Vertrag beteiligt.")
        else:
            fehler.append(f"Vom {von:%d.%m.%Y} bis {bis:%d.%m.%Y} ist keine Partei am Vertrag beteiligt.")

    return fehler
