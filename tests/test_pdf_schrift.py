"""PDF-Berichte mit Unicode-Schrift: Zeichen außerhalb von Windows-1252 erscheinen nicht als Kästchen (14.12.2026).

Die übrigen Tests laufen mit den eingebauten Schriften (conftest: VERMETRIS_PDF_UNICODE=aus), weil sie Text im
Inhaltsstrom der PDFs suchen. Hier wird die Unicode-Schrift ausdrücklich registriert und danach wieder entfernt.
"""
import io

import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

from app.reports import stil

TEXT = "TEST-Łukasz Şahin: 5 − 3 ≤ Σ → „Anführung“ €"
NAMEN = [f + e for f in ("Helvetica", "Courier") for e in ("", "-Bold", "-Oblique", "-BoldOblique")]


@pytest.fixture
def unicode_schrift():
    vorher = {n: pdfmetrics._fonts.get(n) for n in NAMEN}
    if not stil.unicode_schrift_registrieren():
        pytest.skip("Liberation-Schriften auf diesem Rechner nicht installiert")
    yield
    for n, schrift in vorher.items():  # andere Tests im selben Prozess erwarten die eingebauten Schriften
        if schrift is None:
            pdfmetrics._fonts.pop(n, None)
        else:
            pdfmetrics._fonts[n] = schrift


def test_schriften_sind_truetype_mit_allen_zeichen(unicode_schrift):
    for name in NAMEN:
        schrift = pdfmetrics.getFont(name)
        assert hasattr(schrift, "face"), name  # TrueType statt eingebauter Type-1-Schrift
        cmap = schrift.face.charToGlyph
        fehlend = [z for z in TEXT if z != " " and ord(z) not in cmap]
        assert not fehlend, (name, fehlend)


def test_bericht_bettet_schrift_ein(unicode_schrift):
    puffer = io.BytesIO()
    st = getSampleStyleSheet()
    SimpleDocTemplate(puffer).build([Paragraph(TEXT, st["BodyText"]), Paragraph(f"<b>{TEXT}</b>", st["BodyText"]), Table([[TEXT]])])
    pdf = puffer.getvalue()
    assert b"/FontFile2" in pdf  # eingebettete TrueType-Schrift
    assert b"/BaseFont /Helvetica" not in pdf  # keine eingebaute Helvetica mehr


def test_laufweite_wie_helvetica(unicode_schrift):
    """Liberation Sans hat die Laufweiten von Helvetica/Arial; Tabellenbreiten verschieben sich nicht."""
    breite = pdfmetrics.stringWidth("Restschuld 123.456,78 EUR", "Helvetica", 10)
    assert 120 < breite < 135  # Helvetica (Type 1): 126,2 pt


def test_abschaltbar_fuer_tests():
    assert stil.UNICODE is False  # conftest setzt VERMETRIS_PDF_UNICODE=aus
