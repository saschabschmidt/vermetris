"""Gemeinsamer Aufbau der Schreiben an Dritte (Betriebskostenabrechnung, Zinsbescheinigung, Wohnungsgeberbestätigung).

Briefkopf mit Absender, Anschriftfeld für den Fensterumschlag, Fußzeile „Seite x von y“ und die Absatzstile.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, NextPageTemplate, PageTemplate, Paragraph, Table, TableStyle

from app.reports import stil
from app.services.anschrift import brieflich
from app.services.mietkonto import fmt_datum, fmt_euro

# Ränder und Anschriftfeld eines Geschäftsbriefs (Fensterumschlag DIN lang)
LINKS, RECHTS, OBEN, UNTEN = 25 * mm, 20 * mm, 20 * mm, 22 * mm
BREITE = A4[0] - LINKS - RECHTS
ANSCHRIFT_AB, ANSCHRIFT_HOEHE = 45 * mm, 45 * mm

TEXT = ParagraphStyle("Text", fontName=stil.SCHRIFT, fontSize=10, leading=14, textColor=stil.BRIEF_TEXT)
ABSATZ = ParagraphStyle("Absatz", parent=TEXT, spaceAfter=3 * mm)
KLEIN = ParagraphStyle("Klein", parent=TEXT, fontSize=8, leading=10.5, textColor=stil.BRIEF_GRAU)
FUSSNOTE = ParagraphStyle("Fussnote", parent=KLEIN, leading=10, spaceAfter=1.2 * mm)
ZELLE = ParagraphStyle("Zelle", parent=TEXT, fontSize=8.5, leading=11)
ZAHL = ParagraphStyle("Zahl", parent=ZELLE, alignment=TA_RIGHT)
ZELLE_FETT = ParagraphStyle("ZelleFett", parent=ZELLE, fontName=stil.SCHRIFT_FETT)
ZAHL_FETT = ParagraphStyle("ZahlFett", parent=ZAHL, fontName=stil.SCHRIFT_FETT)
KOPF = ParagraphStyle("Kopf", parent=ZELLE_FETT, fontSize=8, leading=10, textColor=stil.AKZENT)
KOPF_ZAHL = ParagraphStyle("KopfZahl", parent=KOPF, alignment=TA_RIGHT)
ERGEBNIS = ParagraphStyle("Ergebnis", parent=ZELLE_FETT, fontSize=11, leading=14, textColor=stil.AKZENT)
ERGEBNIS_ZAHL = ParagraphStyle("ErgebnisZahl", parent=ERGEBNIS, alignment=TA_RIGHT)
BETREFF = ParagraphStyle("Betreff", parent=TEXT, fontName=stil.SCHRIFT_FETT, fontSize=12, leading=16)
TITEL = ParagraphStyle("Titel", parent=BETREFF, fontSize=16, leading=20, textColor=stil.AKZENT, spaceAfter=3 * mm)
ABSENDER = ParagraphStyle("Absender", parent=TEXT, fontName=stil.SCHRIFT_FETT, fontSize=13, leading=17, textColor=stil.AKZENT)


def hochgestellt(nummer: int) -> str:
    return f'<super rise="3" size="6">{nummer}</super>'


def absatz(text: object, variante: ParagraphStyle = TEXT, *, note: int | None = None) -> Paragraph:
    """Absatz aus reinem Text; ``note`` hängt eine hochgestellte Fußnotennummer an."""
    nummer = hochgestellt(note) if note else ""
    return Paragraph(escape(str(text)).replace("\r", "").replace("\n", "<br/>") + nummer, variante)


def euro(betrag: Decimal) -> str:
    return fmt_euro(betrag).replace("-", "−" if stil.UNICODE else "-").replace(" ", "\u00a0")


class _MitSeitenzahl(Canvas):
    """Fußzeile „Seite x von y“; die Gesamtzahl steht erst am Ende fest."""

    fusszeile = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._seiten: list[dict] = []

    def showPage(self):
        self._seiten.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for nummer, seite in enumerate(self._seiten, 1):
            self.__dict__.update(seite)
            self.setStrokeColor(stil.LINIE_BLAUGRAU)
            self.setLineWidth(stil.LINIE_MITTEL)
            self.line(LINKS, 15 * mm, A4[0] - RECHTS, 15 * mm)
            self.setFont(stil.SCHRIFT, 8)
            self.setFillColor(stil.BRIEF_GRAU)
            self.drawString(LINKS, 11 * mm, self.fusszeile)
            self.drawRightString(A4[0] - RECHTS, 11 * mm, f"Seite {nummer} von {len(self._seiten)}")
            super().showPage()
        super().save()


def erzeugen(titel: str, fusszeile: str, absender: str, inhalt: list[Flowable], *, brief: bool) -> bytes:
    """Seite 1 mit Briefkopf; beim Brief beginnt der Inhalt auf Höhe des Anschriftfelds."""
    name, *anschrift = brieflich(absender).replace("\r", "").split("\n")
    kopf = [absatz(name, ABSENDER)]
    if zeile := " · ".join(z.strip() for z in anschrift if z.strip()):
        kopf.append(absatz(zeile, KLEIN))
    hoehen = [p.wrap(BREITE, A4[1])[1] for p in kopf]
    linie = A4[1] - 14 * mm - sum(hoehen) - 2.5 * mm

    def briefkopf(canvas, _dokument) -> None:
        y = A4[1] - 14 * mm
        for p, hoehe in zip(kopf, hoehen):
            y -= hoehe
            p.drawOn(canvas, LINKS, y)
        canvas.setStrokeColor(stil.AKZENT)
        canvas.setLineWidth(1)
        canvas.line(LINKS, linie, A4[0] - RECHTS, linie)

    oben = linie - 8 * mm
    if brief:
        oben = min(linie - 4 * mm, A4[1] - ANSCHRIFT_AB)

    def rahmen(ab: float) -> Frame:
        return Frame(LINKS, UNTEN, BREITE, ab - UNTEN, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    buf = BytesIO()
    dokument = BaseDocTemplate(buf, pagesize=A4, title=titel, author=name)
    dokument.addPageTemplates([
        PageTemplate("erste", [rahmen(oben)], onPage=briefkopf), PageTemplate("weitere", [rahmen(A4[1] - OBEN)]),
    ])
    dokument.build([NextPageTemplate("weitere"), *inhalt],
                   canvasmaker=type("_Seiten", (_MitSeitenzahl,), {"fusszeile": fusszeile}))
    return buf.getvalue()


def angaben(paare: list[tuple[str, str]], breite: float, beschriftung: float) -> Table:
    tabelle = Table([[absatz(k, KLEIN), absatz(w, ZELLE)] for k, w in paare],
                    colWidths=[beschriftung * mm, breite - beschriftung * mm], hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("TOPPADDING", (0, 0), (0, -1), 2),
    ]))
    return tabelle


def anschriftfeld(absender: str, empfaenger: str, datum: date, weitere: Sequence[tuple[str, str]] = ()) -> Table:
    """Rücksendezeile und Anschrift links, Datum und weitere Angaben rechts; füllt mindestens das Anschriftfeld.

    Steht die Anschrift in einer Zeile, kommen Postleitzahl und Ort in die nächste.
    """
    ruecksendezeile = " · ".join(z.strip() for z in brieflich(absender).splitlines() if z.strip())
    links = [
        absatz(ruecksendezeile, ParagraphStyle("Ruecksendung", parent=KLEIN, fontSize=7, leading=9, spaceAfter=2 * mm)),
        absatz(brieflich(empfaenger)),
    ]
    feld = Table([[links, angaben([("Datum", fmt_datum(datum)), *weitere], 55 * mm, 22)]],
                 colWidths=[85 * mm, BREITE - 85 * mm], hAlign="LEFT")
    feld.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("LEFTPADDING", (1, 0), (1, 0), 25 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    hoehe = feld.wrap(BREITE, A4[1])[1]
    feld.spaceAfter = max(ANSCHRIFT_HOEHE - hoehe, 0)
    return feld
