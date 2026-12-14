"""PDF-Berichte mit Unicode-Schrift: Zeichen außerhalb von Windows-1252 erscheinen nicht als Kästchen (14.12.2026)."""
import io

import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

from app.reports import stil

TEXT = "TEST-Łukasz Şahin: 5 − 3 ≤ Σ → „Anführung“ €"

pytestmark = pytest.mark.skipif(not stil.UNICODE, reason="Liberation-Schriften auf diesem Rechner nicht installiert")


def test_schriften_sind_truetype_mit_allen_zeichen():
    for name in ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique", "Courier", "Courier-Bold"):
        schrift = pdfmetrics.getFont(name)
        assert hasattr(schrift, "face"), name  # TrueType statt eingebauter Type-1-Schrift
        cmap = schrift.face.charToGlyph
        fehlend = [z for z in TEXT if z != " " and ord(z) not in cmap]
        assert not fehlend, (name, fehlend)


def test_bericht_bettet_schrift_ein():
    puffer = io.BytesIO()
    st = getSampleStyleSheet()
    SimpleDocTemplate(puffer).build([Paragraph(TEXT, st["BodyText"]), Paragraph(f"<b>{TEXT}</b>", st["BodyText"]), Table([[TEXT]])])
    pdf = puffer.getvalue()
    assert b"/FontFile2" in pdf  # eingebettete TrueType-Schrift
    assert b"/BaseFont /Helvetica" not in pdf  # keine eingebaute Helvetica mehr


def test_laufweite_wie_helvetica():
    """Liberation Sans hat die Laufweiten von Helvetica/Arial; Tabellenbreiten verschieben sich nicht."""
    breite = pdfmetrics.stringWidth("Restschuld 123.456,78 EUR", "Helvetica", 10)
    assert 120 < breite < 135  # Helvetica (Type 1): 126,2 pt
