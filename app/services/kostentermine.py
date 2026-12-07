"""Gemeinsame Terminberechnung für Kostenvorlagen und Prognosen."""
import calendar
from datetime import date

from app.models import KostenVorlage

MONATE_JE_TURNUS = {"monatlich": 1, "vierteljaehrlich": 3, "halbjaehrlich": 6, "jaehrlich": 12}


def _plus_monate(d: date, n: int, tag: int) -> date:
    jahr, monat = divmod(d.month - 1 + n, 12)
    jahr, monat = d.year + jahr, monat + 1
    return date(jahr, monat, min(tag, calendar.monthrange(jahr, monat)[1]))


def folgetermin(v: KostenVorlage, termin: date) -> date | None:
    """Nächster rechnerischer Termin, unabhängig vom eingetragenen Serienende."""
    if v.turnus == "individuell":
        return next((a.vorlage_termin for a in v.ausgaben if a.vorlage_termin > termin), None)
    schritt = MONATE_JE_TURNUS[v.turnus]
    if (termin.year - 1) * 12 + termin.month - 1 + schritt >= date.max.year * 12:
        return None
    return _plus_monate(termin, schritt, v.erster_termin.day)


def termine(v: KostenVorlage, bis: date, *, mit_naechstem: bool = False) -> list[date]:
    ergebnis = []
    t = v.erster_termin
    while t is not None and (v.letzter_termin is None or t <= v.letzter_termin):
        if t > bis:
            if mit_naechstem:
                ergebnis.append(t)
            break
        ergebnis.append(t)
        t = folgetermin(v, t)
    return ergebnis
