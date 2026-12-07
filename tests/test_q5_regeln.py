"""Unabhängig hergeleitete Sollwerte für die Grundregeln der steuerlichen Zuordnung."""
from decimal import Decimal
from fractions import Fraction

import pytest

from app.services.q5.regeln import afa_satz_vorschlag, verteilen


def test_q3_5_unbestimmter_anteil():
    assert verteilen(100000, {1: Fraction(4, 5)}) == {1: 80000, None: 20000}


def test_q3_6_centrest_stabile_id_und_vorzeichen():
    quoten = {3: Fraction(1, 3), 1: Fraction(1, 3), 2: Fraction(1, 3)}
    assert verteilen(10000, quoten) == {1: 3334, 2: 3333, 3: 3333}
    assert verteilen(-10000, quoten) == {1: -3334, 2: -3333, 3: -3333}
    assert verteilen(1, {7: Fraction(1, 2)}) == {7: 1, None: 0}
    assert verteilen(100, {}) == {None: 100}


@pytest.mark.parametrize("quoten", [{1: Fraction(2)}, {1: Fraction(0)}, {1: Fraction(-1)}])
def test_ungueltige_quoten(quoten):
    with pytest.raises(ValueError):
        verteilen(100, quoten)


@pytest.mark.parametrize(("jahr", "wohngebaeude", "erwartet"), [
    (1924, True, Decimal("2.5")), (1925, True, Decimal("2")), (2023, True, Decimal("3")),
    (2023, False, Decimal("2")), (None, True, None),
])
def test_afa_satz_vorschlag(jahr, wohngebaeude, erwartet):
    assert afa_satz_vorschlag(jahr, wohngebaeude) == erwartet
