"""Anschriften in Briefen: Postleitzahl und Ort stehen in einer eigenen Zeile. Nur synthetische TEST-Daten."""
import pytest

from app.services.anschrift import brieflich


@pytest.mark.parametrize("eingabe, erwartet", [
    ("TEST-Straße 1, 12345 TESTstadt", "TEST-Straße 1\n12345 TESTstadt"),
    ("TEST-Straße 1,12345 TESTstadt", "TEST-Straße 1\n12345 TESTstadt"),
    ("TEST-Straße 1a 12345 TESTstadt", "TEST-Straße 1a\n12345 TESTstadt"),
    ("TEST-Straße 1, D-12345 TESTstadt", "TEST-Straße 1\nD-12345 TESTstadt"),
    ("c/o TEST-Firma, TEST-Straße 1, 12345 TESTstadt", "c/o TEST-Firma, TEST-Straße 1\n12345 TESTstadt"),
    ("TEST-Straße 1\n12345 TESTstadt", "TEST-Straße 1\n12345 TESTstadt"),
    ("TEST-Straße 1,\n12345 TESTstadt", "TEST-Straße 1,\n12345 TESTstadt"),
    ("Tel. 01234 56789", "Tel. 01234 56789"),
    ("12345 TESTstadt", "12345 TESTstadt"),
    ("", ""),
])
def test_plz_und_ort_in_eigener_zeile(eingabe, erwartet):
    assert brieflich(eingabe) == erwartet
