"""Tilgungsersatz am Darlehen: Zahlungen, Vertragswert und vereinbarte Beiträge.

Im Ist zählen nur erfasste Zahlungen (von Hand, nachgetragen oder aus dem Bankabgleich). Der
vereinbarte Beitrag dient Vorschlägen, dem Nachtragen und den Prognosen.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal

from app import zeitbasis
from app.geld import auf_cent
from app.models import Darlehen
from app.models_tilgungsersatz import Tilgungsersatz, TilgungsersatzZahlung
from app.services.kostentermine import MONATE_JE_TURNUS

NULL = Decimal("0.00")
ART_TEXT = {"rentenversicherung": "Rentenversicherung", "lebensversicherung": "Lebensversicherung", "sonstiges": "Sonstiger Vertrag"}
TURNUS_TEXT = {"monatlich": "im Monat", "vierteljaehrlich": "im Quartal", "halbjaehrlich": "im Halbjahr", "jaehrlich": "im Jahr"}
TAGE_PASSEND = 15  # so weit darf eine Zahlung vom vereinbarten Termin abweichen


def geldfluss(z: TilgungsersatzZahlung) -> tuple[Decimal, Decimal]:
    """Beitrag (Erstattung negativ) und Auszahlung einer Zahlung."""
    betrag = auf_cent(z.betrag)
    if z.art == "auszahlung":
        return NULL, betrag
    return (-betrag if z.art == "erstattung" else betrag), NULL


def im_zeitraum(d: Darlehen, von: date, bis: date) -> tuple[Decimal, Decimal]:
    """Gezahlte Beiträge (abzüglich Erstattungen) und Auszahlungen aller Verträge eines Darlehens."""
    fluss = [geldfluss(z) for t in d.tilgungsersatz for z in t.zahlungen if von <= z.datum <= bis]
    return sum((b for b, _ in fluss), NULL), sum((a for _, a in fluss), NULL)


def letzter_beitrag(t: Tilgungsersatz) -> date | None:
    """Letzter Tag, an dem noch ein Beitrag fällig sein kann; None = kein Ende erfasst."""
    enden = [e for e in (t.beitrag_bis, t.auszahlung_am - timedelta(days=1) if t.auszahlung_am else None) if e is not None]
    return min(enden, default=None)


def beitragstermine(t: Tilgungsersatz, von: date, bis: date) -> list[date]:
    """Vereinbarte Beitragstermine im Zeitraum."""
    schluss = letzter_beitrag(t)
    bis = min(bis, schluss) if schluss is not None else bis
    schritt = MONATE_JE_TURNUS[t.turnus]
    termine: list[date] = []
    monat = t.beitrag_ab.year * 12 + t.beitrag_ab.month - 1
    while True:
        jahr, m = divmod(monat, 12)
        termin = date(jahr, m + 1, min(t.beitrag_ab.day, calendar.monthrange(jahr, m + 1)[1]))
        if termin > bis:
            return termine
        if termin >= von:
            termine.append(termin)
        monat += schritt


def erwartete_auszahlung(t: Tilgungsersatz, heute: date) -> tuple[date, Decimal] | None:
    """Noch ausstehende Auszahlung; überfällige gelten als heute. None, wenn Datum oder Betrag fehlen oder schon ausgezahlt ist."""
    if t.auszahlung_am is None or t.erwartete_auszahlung is None or any(z.art == "auszahlung" for z in t.zahlungen):
        return None
    return max(t.auszahlung_am, heute), auf_cent(t.erwartete_auszahlung)


def fehlende_beitraege(t: Tilgungsersatz, ab: date, bis: date) -> list[date]:
    """Vereinbarte Termine ohne erfassten Beitrag; jede Zahlung deckt höchstens einen Termin."""
    frei = sorted(z.datum for z in t.zahlungen if z.art == "beitrag")
    offen = []
    for termin in beitragstermine(t, ab, bis):
        passend = next((d for d in frei if abs((d - termin).days) <= TAGE_PASSEND), None)
        if passend is None:
            offen.append(termin)
        else:
            frei.remove(passend)
    return offen


def lesen(t: Tilgungsersatz, aus_bank: dict[int, int]) -> dict:
    """Vertrag mit Summen; `aus_bank`: Bankumsatz je gebuchter Zahlung."""
    heute = zeitbasis.heute()
    fluss = [geldfluss(z) for z in t.zahlungen if z.datum <= heute]
    ausgezahlt = sum((a for _, a in fluss), NULL)
    stand = next((w for w in reversed(t.werte) if w.datum <= heute), None)
    letzte_auszahlung = max((z.datum for z in t.zahlungen if z.art == "auszahlung" and z.datum <= heute), default=None)
    wert, wert_am = (float(stand.wert), stand.datum) if stand is not None else (None, None)
    if letzte_auszahlung is not None and (wert_am is None or wert_am <= letzte_auszahlung):
        wert, wert_am = 0.0, letzte_auszahlung  # ausgezahlt; ein späterer Stand zeigt einen verbliebenen Rest
    spalten = {c.name: getattr(t, c.name) for c in t.__table__.columns}
    return {
        **spalten,
        "kreditgeber": t.darlehen.kreditgeber,
        "eingezahlt": float(auf_cent(t.eingezahlt_vorher) + sum((b for b, _ in fluss), NULL)),
        "ausgezahlt": float(ausgezahlt),
        "wert": wert,
        "wert_am": wert_am,
        "zahlungen": [{"id": z.id, "datum": z.datum, "art": z.art, "betrag": z.betrag, "notiz": z.notiz, "bankumsatz_id": aus_bank.get(z.id)}
                      for z in reversed(t.zahlungen)],
        "werte": list(reversed(t.werte)),
    }
