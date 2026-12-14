"""Schreiben an den Mieter mit Abrechnung eines Mahnvorgangs (Berichtsstil aus stil.py)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.reports import stil
from app.services.mieterabrechnung import Mieterabrechnung
from app.services.mietkonto import fmt_euro

RAND = 17 * mm
ARTEN = {"hauptforderung": "Hauptforderung", "zinsen": "Zinsen", "kosten": "Kosten", "sonstiges": "Sonstiges"}


def pdf_bytes(d: Mieterabrechnung, *, absender: str, anschrift: str, datum: date, schlusstext: str) -> bytes:
    puffer = BytesIO()
    dokument = SimpleDocTemplate(puffer, pagesize=A4, leftMargin=RAND, rightMargin=RAND, topMargin=17 * mm,
                                 bottomMargin=16 * mm, title="Abrechnung zum Titel")
    text = ParagraphStyle("Text", fontName=stil.SCHRIFT, textColor=stil.TEXT, fontSize=9.5, leading=13)
    klein = ParagraphStyle("Klein", parent=text, fontSize=8, leading=10.5)
    zahl = ParagraphStyle("Zahl", parent=klein, alignment=TA_RIGHT)
    fett = ParagraphStyle("Fett", parent=klein, fontName=stil.SCHRIFT_FETT)
    fett_zahl = ParagraphStyle("FettZahl", parent=fett, alignment=TA_RIGHT)
    betreff = ParagraphStyle("Betreff", parent=text, fontName=stil.SCHRIFT_FETT, fontSize=11, leading=15)
    abschnitt = ParagraphStyle("Abschnitt", parent=text, fontName=stil.SCHRIFT_FETT, fontSize=10.5, leading=14,
                               spaceBefore=6, spaceAfter=3, keepWithNext=True)

    def absatz(wert: str, stil_text: ParagraphStyle = text) -> Paragraph:
        return Paragraph(escape(wert).replace("\n", "<br/>"), stil_text)

    def betrag(wert: Decimal | None, *, summe: bool = False) -> Paragraph | str:
        return "" if wert is None else absatz(fmt_euro(wert), fett_zahl if summe else zahl)

    def tabelle(kopf: list[str], zeilen: list[list], breiten: list[float], *, summenzeile: bool = False,
                zahlen_ab: int = 1) -> Table:
        daten = [[absatz(k, fett_zahl if i >= zahlen_ab else fett) for i, k in enumerate(kopf)], *zeilen]
        t = Table(daten, colWidths=[b * mm for b in breiten], repeatRows=1, splitByRow=1, splitInRow=0, hAlign="LEFT")
        format_ = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ("BACKGROUND", (0, 0), (-1, 0), stil.KOPF_HINTERGRUND),
            ("LINEBELOW", (0, 0), (-1, 0), stil.LINIE_STARK, stil.LINIE_KRAEFTIG),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [stil.WEISS, stil.ZEILE_WECHSEL]),
        ]
        if summenzeile:
            format_.append(("LINEABOVE", (0, -1), (-1, -1), stil.LINIE_STARK, stil.LINIE_KRAEFTIG))
        t.setStyle(TableStyle(format_))
        return t

    inhalt: list = [
        absatz(absender, klein), Spacer(1, 8 * mm), absatz(anschrift), Spacer(1, 8 * mm),
        Paragraph(escape(f"{datum:%d.%m.%Y}"), ParagraphStyle("Datum", parent=text, alignment=TA_RIGHT)),
        Spacer(1, 4 * mm),
        absatz(f"Abrechnung zum {d.titel}", betreff),
        absatz(f"Stand {d.stichtag:%d.%m.%Y}", text), Spacer(1, 4 * mm),
        absatz("Guten Tag,"), Spacer(1, 2 * mm),
        absatz("nachfolgend erhalten Sie die Abrechnung der Forderung aus dem Titel mit den angefallenen Kosten, "
               "Ihren Zahlungen und deren Verrechnung."),
    ]

    # 1. Forderung laut Titel
    inhalt.append(absatz("1. Forderung laut Titel", abschnitt))
    def postentext(p) -> str:
        art = ARTEN.get(p.art, p.art)
        return p.bezeichnung if art.casefold() in p.bezeichnung.casefold() else f"{p.bezeichnung} ({art})"

    zeilen = [[absatz(postentext(p), klein), betrag(p.laut_titel), betrag(p.angesetzt)] for p in d.titelposten]
    titel_summe = sum((p.laut_titel for p in d.titelposten), Decimal("0"))
    angesetzt_summe = sum((p.angesetzt for p in d.titelposten), Decimal("0"))
    zeilen.append([absatz("Summe", fett), betrag(titel_summe, summe=True), betrag(angesetzt_summe, summe=True)])
    inhalt.append(tabelle(["Posten", "laut Titel", "verlangt"], zeilen, [116, 30, 30], summenzeile=True))
    if titel_summe != angesetzt_summe:
        inhalt.append(absatz(f"Von der Forderung laut Titel verlange ich {fmt_euro(titel_summe - angesetzt_summe)} "
                             "nicht.", klein))

    # 2. Kosten der Zwangsvollstreckung
    if d.vollstreckung:
        inhalt.append(absatz("2. Kosten der Zwangsvollstreckung (§ 788 ZPO)", abschnitt))
        vorher = any(p.vorher_bezahlt for p in d.vollstreckung)
        zeilen = []
        for p in d.vollstreckung:
            erstattet = ""
            if p.erstattet:
                erstattet = fmt_euro(p.erstattet) + (f"\nam {p.erstattet_am:%d.%m.%Y}" if p.erstattet_am else "")
            zeilen.append([absatz(p.bezeichnung, klein),
                           absatz(f"{p.entstanden_am:%d.%m.%Y}" if p.entstanden_am else "", klein),
                           betrag(p.betrag), absatz(erstattet, zahl), betrag(p.angesetzt),
                           *([betrag(p.vorher_bezahlt or None)] if vorher else [])])
        summe = lambda feld: sum((getattr(p, feld) for p in d.vollstreckung), Decimal("0"))  # noqa: E731
        zeilen.append([absatz("Summe", fett), "", betrag(summe("betrag"), summe=True),
                       betrag(summe("erstattet"), summe=True), betrag(summe("angesetzt"), summe=True),
                       *([betrag(summe("vorher_bezahlt"), summe=True)] if vorher else [])])
        kopf = ["Kosten", "entstanden am", "Betrag", "erstattet", "verlangt"]
        breiten = [76, 25, 25, 25, 25]
        if vorher:
            kopf.append("vor dem Titel bezahlt")
            breiten = [56, 22, 22, 24, 24, 28]
        inhalt.append(tabelle(kopf, zeilen, breiten, summenzeile=True, zahlen_ab=2))
        if any(p.erstattet for p in d.vollstreckung):
            inhalt.append(absatz("Erstattete Vorschüsse sind von Anfang an nicht als Kosten berücksichtigt.", klein))
        if vorher:
            inhalt.append(absatz("Vor dem Titel bezahlte Kosten sind in der folgenden Verrechnung bereits abgezogen.",
                                 klein))

    # 3. Zahlungen und Verrechnung
    nr = 3 if d.vollstreckung else 2
    inhalt.append(absatz(f"{nr}. Zahlungen und Verrechnung", abschnitt))
    inhalt.append(absatz("Zahlungen werden zuerst auf die Kosten, dann auf die Zinsen und zuletzt auf die "
                         "Hauptforderung angerechnet (§ 367 BGB), soweit Sie nichts anderes bestimmt haben. "
                         f"Zinsen laufen ab dem {d.eroeffnung_am:%d.%m.%Y} nur auf die Hauptforderung "
                         f"(Zinstage nach {d.zinsmethode}).", klein))
    inhalt.append(Spacer(1, 2 * mm))
    zeilen = [[absatz(f"{b.datum:%d.%m.%Y}", klein), absatz(b.text, klein), betrag(b.zahlung),
               betrag(b.neue_zinsen or None), betrag(b.auf_kosten or None), betrag(b.auf_zinsen or None),
               betrag(b.auf_hauptforderung or None), betrag(b.stand)] for b in d.buchungen]
    inhalt.append(tabelle(["Datum", "Vorgang", "Betrag", "neue Zinsen", "auf Kosten", "auf Zinsen",
                           "auf Hauptforderung", "Rest danach"], zeilen, [20, 32, 18, 17, 17, 17, 27, 20],
                          zahlen_ab=2))

    # Ergebnis
    nr += 1
    ergebnis = [[absatz("Offen zum Stichtag", klein), betrag(d.offen)]]
    if d.ueberzahlung or d.zurueckgezahlt:
        ergebnis.append([absatz("Mehr gezahlt als geschuldet", klein), betrag(d.ueberzahlung + d.zurueckgezahlt)])
    if d.zurueckgezahlt:
        ergebnis.append([absatz("bereits an Sie zurückgezahlt", klein), betrag(-d.zurueckgezahlt)])
    for x in d.aufrechnungen:
        ergebnis.append([absatz(f"aufgerechnet am {x.erklaert_am:%d.%m.%Y} gegen {x.forderung}", klein),
                         betrag(-x.betrag)])
    if d.ueberzahlung:
        ergebnis.append([absatz("Ihr Guthaben", fett), betrag(d.zu_erstatten, summe=True)])
    inhalt.append(KeepTogether([absatz(f"{nr}. Ergebnis", abschnitt),
                                tabelle(["", "Betrag"], ergebnis, [116, 30], summenzeile=bool(d.ueberzahlung))]))

    inhalt.extend([Spacer(1, 5 * mm), absatz(schlusstext), Spacer(1, 6 * mm), absatz("Mit freundlichen Grüßen"),
                   Spacer(1, 8 * mm), absatz(absender.split("\n")[0])])

    def seitenzahl(canvas, doc):
        canvas.setFont(stil.SCHRIFT, 8)
        canvas.setFillColor(stil.TEXT)
        canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 8 * mm, f"Seite {doc.page}")

    dokument.build(inhalt, onFirstPage=seitenzahl, onLaterPages=seitenzahl)
    return puffer.getvalue()
