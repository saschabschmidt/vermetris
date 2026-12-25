"""Heizkosten nach Gradtagszahlen auf einen Teil des Abrechnungszeitraums umrechnen.

Die Monatswerte sind die in Heizkostenabrechnungen übliche Promilletabelle (VDI 2067): langjährige
Mittelwerte, nicht das Wetter des einzelnen Jahres. Juni bis August teilen sich 40 Promille.
"""

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from app.geld import auf_cent

PROMILLE = {1: 170, 2: 150, 3: 130, 4: 80, 5: 40, 9: 30, 10: 80, 11: 120, 12: 160}
SOMMER = Fraction(40, 92)  # je Tag von Juni bis August


def _tageswert(tag: date) -> Fraction:
    if tag.month not in PROMILLE:
        return SOMMER
    folgemonat = date(tag.year + tag.month // 12, tag.month % 12 + 1, 1)
    return Fraction(PROMILLE[tag.month], (folgemonat - date(tag.year, tag.month, 1)).days)


def summe(von: date, bis: date) -> Fraction:
    """Promille aller Tage von/bis einschließlich; ein volles Jahr ergibt 1000."""
    return sum((_tageswert(von + timedelta(days=i)) for i in range((bis - von).days + 1)), Fraction(0))


def anteil(betrag: Decimal, von: date, bis: date, nutzung_von: date, nutzung_bis: date) -> Decimal:
    """Anteil der Nutzung an den Kosten von/bis; kumuliert gerundet, damit Nachbarzeiträume centgenau aufgehen."""
    gesamt = summe(von, bis)

    def kumuliert(ende: date) -> Decimal:
        quote = summe(von, ende) / gesamt
        return auf_cent(betrag * quote.numerator / quote.denominator)

    return kumuliert(nutzung_bis) - kumuliert(nutzung_von - timedelta(days=1))
