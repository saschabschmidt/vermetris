"""Geldbeträge exakt speichern (Entscheidung 3.6).

`Geld` speichert Beträge als Numeric(12, 2) und liefert sie als Decimal mit genau
zwei Nachkommastellen. Eingehende Werte (auch float aus der API) werden vorher
kaufmännisch auf den Cent gerundet. Im JSON bleiben Beträge Zahlen; gerechnet
wird im Backend mit Decimal.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.types import Numeric, TypeDecorator

CENT = Decimal("0.01")


def auf_cent(wert) -> Decimal | None:
    """float, int, str oder Decimal → Decimal mit zwei Nachkommastellen."""
    if wert is None:
        return None
    if not isinstance(wert, Decimal):
        wert = Decimal(str(wert))
    return wert.quantize(CENT, rounding=ROUND_HALF_UP)


class Geld(TypeDecorator):
    impl = Numeric(12, 2)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return auf_cent(value)

    def process_result_value(self, value, dialect):
        return auf_cent(value)
