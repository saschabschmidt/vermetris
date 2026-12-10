"""Zinsbescheinigung für private Darlehen als PDF (04.12.2026).

Stil wie die vorhandenen PDFs (z. B. Betriebskostenabrechnung): A4, Ränder 19 mm, Seitenzahl.
Die Bescheinigung bescheinigt Fakten; sie enthält keine Aussage zum anzuwendenden Steuersatz.
Offene Hinweise aus der Auswertung erscheinen nicht im PDF (sie werden vorher in der Oberfläche
angezeigt, mit der Frage „Trotzdem erstellen?“).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from app.services.mietkonto import fmt_datum, fmt_euro
from app.services.zinsbescheinigung import HINWEIS_STEUERABZUG
from app.reports import stil as berichtsstil

HELL = berichtsstil.FLAECHE_HELL


def _eur(wert) -> str:
    return fmt_euro(Decimal(str(wert))) if wert is not None else "–"


def pdf(daten: dict, datum: date) -> bytes:
    """PDF der Zinsbescheinigung aus der Auswertung (app.services.zinsbescheinigung)."""
    stile = getSampleStyleSheet()
    textstil = stile["BodyText"]
    jahr = daten["jahr"]
    titel = f"Bescheinigung über gezahlte Darlehenszinsen {jahr}"

    def absatz(text, variante=textstil):
        return Paragraph(escape(str(text)).replace("\n", "<br/>").replace("\r", ""), variante)

    buf = BytesIO()
    dokument = SimpleDocTemplate(buf, pagesize=A4, leftMargin=19 * mm, rightMargin=19 * mm,
                                 topMargin=19 * mm, bottomMargin=17 * mm, title=titel)

    def seitennummer(canvas, seite):
        canvas.saveState()
        canvas.setFont(berichtsstil.SCHRIFT, 8)
        canvas.drawRightString(A4[0] - 19 * mm, 12 * mm, f"Seite {seite.page}")
        canvas.restoreState()

    nehmer = daten["darlehensnehmer"]
    geber = daten["darlehensgeber"]
    objekt = daten["objekt"]

    def partei(partei_dict, label):
        zeilen = [f"{label}: {partei_dict['name'] or '–'}"]
        if partei_dict.get("anschrift"):
            zeilen.append(partei_dict["anschrift"])
        return absatz("\n".join(zeilen))

    kopf = [
        partei(nehmer, "Darlehensnehmer"),
        Spacer(1, 5 * mm),
        partei(geber, "an den Darlehensgeber"),
        absatz(f"{objekt['adresse']} · {fmt_datum(datum)}"),
    ]

    darlehen_zeilen = [
        ("Objekt", f"{objekt['name']} · {objekt['adresse']}"),
        ("Vertragsdatum", fmt_datum(daten["vertragsdatum"]) if daten.get("vertragsdatum") else "–"),
        ("Darlehensbetrag", _eur(daten["darlehensbetrag"])),
        ("Zinssatz", f"{daten['zinssatz']:.2f} % p. a.".replace(".", ",") if daten.get("zinssatz") is not None else "–"),
        ("Darlehensgeber", geber["name"]),
    ]
    summen_zeilen = [
        ("Gezahlte Zinsen im Jahr", _eur(daten["summe_zinsen"])),
        ("Gezahlte Tilgung im Jahr", _eur(daten["summe_tilgung"])),
        ("Zahlungen gesamt im Jahr", _eur(daten["summe_zahlungen"])),
        (f"Restschuld zum 01.01.{jahr} ({daten['restschuld_01_01']['quelle']})", _eur(daten["restschuld_01_01"]["wert"])),
        (f"Restschuld zum 31.12.{jahr} ({daten['restschuld_31_12']['quelle']})", _eur(daten["restschuld_31_12"]["wert"])),
    ]

    def tabelle(zeilen, kopf=None):
        data = []
        if kopf:
            data.append([absatz(k, stile["Heading4"]) for k in kopf])
        for name, wert in zeilen:
            data.append([absatz(name), absatz(wert, stile["BodyText"])])
        t = LongTable(data, colWidths=[95 * mm, 77 * mm] if not kopf else None, repeatRows=1 if kopf else 0)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), HELL),
            ("GRID", (0, 0), (-1, -1), berichtsstil.LINIE_MITTEL, berichtsstil.LINIE_BLAUGRAU),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        return t

    zahlungskopf = ("Datum", "Betrag", "Zinsen", "Tilgung")
    zahlung_zeilen = [(fmt_datum(z["datum"]), _eur(z["betrag"]), _eur(z["zinsen"]), _eur(z["tilgung"])) for z in daten["zahlungen"]]
    zahlung_tabelle = LongTable(
        [[absatz(k, stile["Heading4"]) for k in zahlungskopf]] + [[absatz(a), absatz(b), absatz(c), absatz(d)] for a, b, c, d in zahlung_zeilen],
        colWidths=[35 * mm, 45 * mm, 45 * mm, 45 * mm], repeatRows=1)
    zahlung_tabelle.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HELL),
        ("GRID", (0, 0), (-1, -1), berichtsstil.LINIE_MITTEL, berichtsstil.LINIE_BLAUGRAU),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))

    hinweis = LongTable([[absatz(HINWEIS_STEUERABZUG)]], colWidths=[172 * mm])
    hinweis.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), berichtsstil.RAHMEN, berichtsstil.HINWEIS_RAHMEN),
        ("BACKGROUND", (0, 0), (-1, -1), berichtsstil.HINWEIS_FLAECHE),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    inhalt = [
        *kopf,
        Spacer(1, 8 * mm),
        absatz(titel, stile["Title"]),
        Spacer(1, 4 * mm),
        absatz(f"Hiermit bescheinigt der Darlehensnehmer dem Darlehensgeber die im Jahr {jahr} "
               f"tatsächlich gezahlten Zinsen und Tilgungen für das Darlehen „{objekt['name']}“."),
        Spacer(1, 5 * mm),
        absatz("Darlehen", stile["Heading2"]),
        tabelle(darlehen_zeilen),
        Spacer(1, 5 * mm),
        absatz("Summen", stile["Heading2"]),
        tabelle(summen_zeilen),
        Spacer(1, 5 * mm),
        absatz(f"Zahlungen im Jahr {jahr}", stile["Heading2"]),
    ]
    if zahlung_zeilen:
        inhalt.append(zahlung_tabelle)
    else:
        inhalt.append(absatz(f"Keine Zahlungen im Jahr {jahr} erfasst."))
    inhalt.extend([
        Spacer(1, 6 * mm),
        hinweis,
        Spacer(1, 14 * mm),
        absatz("_______________________________"),
        absatz("(Unterschrift Darlehensnehmer)"),
    ])
    dokument.build([*inhalt], onFirstPage=seitennummer, onLaterPages=seitennummer)
    return buf.getvalue()
