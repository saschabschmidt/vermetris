"""Forderungsaufstellung als CSV und PDF."""
from __future__ import annotations

import csv
from collections.abc import Iterator
from decimal import Decimal
from io import BytesIO, StringIO
from typing import Literal
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.reports import stil
from app.services.basiszins import QUELLE
from app.services.csv_export import csv_text
from app.services.mahnwesen import Aufstellung, Variante, NULL, VOLLSTRECKUNGSKOSTEN
from app.services.mietkonto import fmt_euro

Variantenname = Literal["laut_titel", "berichtigt"]
VARIANTEN = {"laut_titel": "Laut Titel", "berichtigt": "Berichtigt"}
QUELLEN = {"mitgeliefert": f"{QUELLE} (mitgeliefert)", "bundesbank": f"{QUELLE} (abgerufen)", "manuell": "manuelle Erfassung"}

POSTENKOPF = ["Posten", "Eröffnung laut Titel", "Eröffnung berichtigt", "Differenz Eröffnung",
              "Stichtag laut Titel", "Stichtag berichtigt", "Differenz Stichtag", "Teilverzicht"]
EREIGNISKOPF = ["Datum", "Ereignis / Posten", "Zahlung", "Neue Zinsen", "Anrechnung", "Stand danach", "Überzahlung"]


def _variante(a: Aufstellung, name: Variantenname) -> Variante:
    return a.laut_titel if name == "laut_titel" else a.berichtigt


def _fussnote(a: Aufstellung) -> str:
    quellen = ", ".join(sorted({QUELLEN[s.quelle] for s in a.basiszinssaetze.values()})) or "kein Basiszinssatz verwendet"
    return f"Berechnung ohne Gewähr; ersetzt keine Rechtsberatung. Grundlage: Zinsmethode {a.zinsmethode}, {quellen}."


def _posten(a: Aufstellung, *, mit_begruendungen: bool = True) -> Iterator[list[str | Decimal]]:
    vollstreckung = False
    for p in a.posten:
        if p.vollstreckungskosten_id is not None and not vollstreckung:
            yield [VOLLSTRECKUNGSKOSTEN, *([""] * (len(POSTENKOPF) - 1))]
            vollstreckung = True
        bezeichnung = p.bezeichnung
        if mit_begruendungen and p.berechtigt_begruendung:
            bezeichnung += f"\n{p.berechtigt_begruendung}"
        yield [bezeichnung, p.eroeffnung_laut_titel, p.eroeffnung_berichtigt, p.eroeffnung_differenz,
               p.stand_laut_titel, p.stand_berichtigt, p.stand_differenz, p.teilverzicht]
    t, b = a.laut_titel, a.berichtigt
    yield ["Gesamt", t.eroeffnung_gesamt, b.eroeffnung_gesamt, t.eroeffnung_gesamt - b.eroeffnung_gesamt,
           t.stand_gesamt, b.stand_gesamt, t.stand_gesamt - b.stand_gesamt, a.teilverzicht]
    yield ["Überzahlung", "", "", "", t.ueberzahlung, b.ueberzahlung, t.ueberzahlung - b.ueberzahlung, ""]


def _ereignisse(a: Aufstellung, variante: Variante) -> Iterator[list[str | Decimal]]:
    namen = {p.schluessel: p.bezeichnung for p in a.posten}
    for e in variante.ereignisse:
        bezeichnung = e.bezeichnung or ("Zahlung" if e.zahlung_id is not None else "Zinsabschluss")
        yield [e.datum.strftime("%d.%m.%Y"), bezeichnung, e.zahlung if e.zahlung_id or e.rueckzahlung_id else "",
               sum(e.zinsen.values(), NULL), sum(e.anrechnung.values(), NULL), e.gesamtsaldo, e.ueberzahlung]
        for schluessel, name in namen.items():
            if schluessel in e.stand:
                yield ["", name, "", e.zinsen.get(schluessel, ""), e.anrechnung.get(schluessel, ""),
                       e.stand[schluessel], ""]


def _kopf(a: Aufstellung) -> str:
    return (f"Stichtag {a.stichtag:%d.%m.%Y} · Eröffnung {a.eroeffnung_am:%d.%m.%Y} · "
            f"Maßgebliche Stufe vom {a.stufe_datum:%d.%m.%Y}")


def csv_bytes(a: Aufstellung, bezeichnung: str, name: Variantenname) -> bytes:
    puffer = StringIO()
    schreiben = csv.writer(puffer, delimiter=";")
    variante = _variante(a, name)
    schreiben.writerow(["Forderungsaufstellung", csv_text(bezeichnung)])
    schreiben.writerow([_kopf(a)])
    schreiben.writerow([])
    schreiben.writerow(POSTENKOPF)
    for zeile in _posten(a):
        schreiben.writerow([str(wert).replace(".", ",") if isinstance(wert, Decimal) else csv_text(wert) for wert in zeile])
    schreiben.writerow([])
    schreiben.writerow(["Ereignisse", VARIANTEN[name]])
    schreiben.writerow(EREIGNISKOPF)
    for zeile in _ereignisse(a, variante):
        schreiben.writerow([str(wert).replace(".", ",") if isinstance(wert, Decimal) else csv_text(wert) for wert in zeile])
    schreiben.writerow([])
    for hinweis in [*a.hinweise, *variante.hinweise]:
        schreiben.writerow(["Hinweis", csv_text(hinweis)])
    schreiben.writerow([_fussnote(a)])
    return puffer.getvalue().encode("utf-8-sig")


def pdf_bytes(a: Aufstellung, bezeichnung: str, name: Variantenname) -> bytes:
    puffer = BytesIO()
    dokument = SimpleDocTemplate(puffer, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm,
                                 topMargin=13 * mm, bottomMargin=14 * mm, title="Forderungsaufstellung")
    variante = _variante(a, name)
    text = ParagraphStyle("Text", fontName=stil.SCHRIFT, textColor=stil.TEXT, fontSize=9, leading=12)
    zahl = ParagraphStyle("Betrag", parent=text, alignment=TA_RIGHT)
    fett = ParagraphStyle("Tabellenkopf", parent=text, fontName=stil.SCHRIFT_FETT)
    titel = ParagraphStyle("Titel", parent=fett, fontSize=19, leading=23, spaceAfter=5)
    abschnitt = ParagraphStyle("Abschnitt", parent=fett, fontSize=12, leading=16, spaceAfter=4)
    tabellentitel = ParagraphStyle("Tabellentitel", parent=abschnitt, keepWithNext=True)

    def zelle(wert: str | Decimal, stil_text: ParagraphStyle) -> Paragraph:
        inhalt = fmt_euro(wert) if isinstance(wert, Decimal) else wert
        return Paragraph(escape(inhalt).replace("\n", "<br/>"), stil_text)

    def tabelle(kopf: list[str], zeilen: Iterator[list[str | Decimal]], breiten: list[int],
                ueberschrift: str | None = None) -> Table:
        daten = [[zelle(k, fett) for k in kopf]]
        gruppenzeilen = []
        for zeile in zeilen:
            if zeile[0] == VOLLSTRECKUNGSKOSTEN and all(wert == "" for wert in zeile[1:]):
                gruppenzeilen.append(len(daten))
                daten.append([zelle(zeile[0], fett), *zeile[1:]])
            else:
                daten.append([zelle(w, zahl if isinstance(w, Decimal) else text) for w in zeile])
        kopfzeile = 0
        if ueberschrift:
            daten.insert(0, [zelle(ueberschrift, abschnitt), *([""] * (len(kopf) - 1))])
            kopfzeile = 1
        t = Table(daten, colWidths=[b * mm for b in breiten], repeatRows=kopfzeile + 1,
                  splitByRow=1, splitInRow=0, hAlign="LEFT")
        formatierung = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ("BACKGROUND", (0, kopfzeile), (-1, kopfzeile), stil.KOPF_HINTERGRUND),
            ("LINEBELOW", (0, kopfzeile), (-1, kopfzeile), stil.LINIE_STARK, stil.LINIE_KRAEFTIG),
            ("ROWBACKGROUNDS", (0, kopfzeile + 1), (-1, -1), [stil.WEISS, stil.ZEILE_WECHSEL]),
        ]
        if ueberschrift:
            formatierung.append(("SPAN", (0, 0), (-1, 0)))
        for nr in gruppenzeilen:
            nr += kopfzeile
            formatierung.extend([
                ("SPAN", (0, nr), (-1, nr)),
                ("BACKGROUND", (0, nr), (-1, nr), stil.KOPF_HINTERGRUND),
                ("NOSPLIT", (0, nr), (-1, nr + 1)),
            ])
        t.setStyle(TableStyle(formatierung))
        return t

    inhalt = [zelle("Forderungsaufstellung", titel), zelle(bezeichnung, abschnitt), zelle(_kopf(a), text), Spacer(1, 5 * mm)]
    for hinweis in [*a.hinweise, *variante.hinweise]:
        inhalt.append(zelle(hinweis, text))
    if a.hinweise or variante.hinweise:
        inhalt.append(Spacer(1, 3 * mm))
    inhalt.append(tabelle(POSTENKOPF, _posten(a, mit_begruendungen=False), [65, 27, 27, 27, 27, 27, 27, 27]))
    begruendungen = [p for p in a.posten if p.berechtigt_begruendung]
    if begruendungen:
        inhalt.extend([Spacer(1, 4 * mm), zelle("Begründungen der Berichtigung", tabellentitel)])
        inhalt.extend(zelle(f"{p.bezeichnung} · {p.berechtigt_begruendung}", text) for p in begruendungen)
    inhalt.extend([
        Spacer(1, 6 * mm),
        tabelle(EREIGNISKOPF, _ereignisse(a, variante), [28, 93, 26, 26, 26, 28, 27],
                ueberschrift=f"Ereignisse · {VARIANTEN[name]}"),
        Spacer(1, 5 * mm),
        zelle(_fussnote(a), text),
    ])

    def seitenzahl(canvas, doc):
        canvas.setFont(stil.SCHRIFT, 8)
        canvas.setFillColor(stil.TEXT)
        canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 7 * mm, f"Seite {doc.page}")

    dokument.build(inhalt, onFirstPage=seitenzahl, onLaterPages=seitenzahl)
    return puffer.getvalue()
