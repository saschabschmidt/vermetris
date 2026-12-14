"""PDF-Berichte mit Unicode-Schrift: Zeichen außerhalb von Windows-1252 erscheinen nicht als Kästchen (14.12.2026).

Die übrigen Tests laufen mit Helvetica (conftest: VERMETRIS_PDF_UNICODE=aus), weil sie Text im Inhaltsstrom der
PDFs suchen. Hier wird die Schriftfamilie ausdrücklich registriert und benutzt. Dass sie im Docker-Image die
Grundschrift ist, prüft der CI-Job docker-smoke.
"""
import io
import os

import pytest

from app import pdfschrift  # vor reportlab.lib.styles: legt die Grundschrift fest (siehe app/pdfschrift.py)
from app.reports import stil

from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

TEXT = "TEST-Łukasz Şahin: 5 − 3 ≤ Σ → „Anführung“ €"


@pytest.fixture
def familie():
    if not pdfschrift.registrieren():
        if os.environ.get("CI"):  # in der CI nicht stillschweigend überspringen
            pytest.fail("Liberation-Schriften fehlen auf dem CI-Runner (Paket fonts-liberation2)")
        pytest.skip("Liberation-Schriften auf diesem Rechner nicht installiert")
    return pdfschrift.FAMILIE


def test_schriften_sind_truetype_mit_allen_zeichen(familie):
    namen = [f + s for f in (familie, pdfschrift.FAMILIE_MONO) for s in ("", "-Bold", "-Italic", "-BoldItalic")]
    for name in namen:
        schrift = pdfmetrics.getFont(name)
        assert isinstance(schrift, TTFont), name
        cmap = schrift.face.charToGlyph
        fehlend = [z for z in TEXT if z != " " and ord(z) not in cmap]
        assert not fehlend, (name, fehlend)


def test_bericht_bettet_schrift_ein(familie):
    puffer = io.BytesIO()
    stil_ = ParagraphStyle("t", fontName=familie)
    tabelle = Table([[TEXT]])
    tabelle.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), familie)]))
    SimpleDocTemplate(puffer).build([Paragraph(TEXT, stil_), Paragraph(f"<b>{TEXT}</b> <i>kursiv</i>", stil_), tabelle])
    pdf = puffer.getvalue()
    assert b"/FontFile2" in pdf  # eingebettete TrueType-Schrift
    assert b"LiberationSans-Bold" in pdf and b"LiberationSans-Italic" in pdf  # <b>/<i> über die Familie


def test_laufweite_wie_helvetica(familie):
    """Liberation Sans hat die Laufweiten von Helvetica/Arial; Tabellenbreiten verschieben sich nicht."""
    text = "Restschuld 123.456,78 EUR"
    assert abs(pdfmetrics.stringWidth(text, familie, 10) - pdfmetrics.stringWidth(text, "Helvetica", 10)) < 0.5


def test_in_tests_abgeschaltet():
    # conftest setzt VERMETRIS_PDF_UNICODE=aus
    assert stil.UNICODE is False and stil.SCHRIFT == "Helvetica" and stil.SCHRIFT_MONO == "Courier"
