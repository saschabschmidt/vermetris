"""Mietaufstellung zum Stichtag als Excel-Datei und PDF."""
from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from app.services.csv_export import csv_text
from app.services.mietaufstellung import Ergebnis
from app.reports import stil as berichtsstil

# Kopf, Schlüssel, Art (text | geld | flaeche | datum), Breite im PDF [mm]
SPALTEN = [
    ("Kürzel", "kuerzel", "text", 16),
    ("Objekt", "objekt", "text", 26),
    ("Art", "typ", "text", 15),
    ("Wohnfläche [m²]", "wohnflaeche", "flaeche", 14),
    ("Mietpartei", "mietpartei", "text", 26),
    ("Mietbeginn", "mietbeginn", "datum", 16),
    ("Vertragsende", "vertragsende", "text", 20),
    ("Mietart", "mietart", "text", 15),
    ("Kaltmiete [EUR]", "kaltmiete", "geld", 17),
    ("Kaltmiete je m² [EUR]", "kaltmiete_je_qm", "geld", 13),
    ("NK-Vorauszahlung [EUR]", "nk_vorauszahlung", "geld", 16),
    ("Stellplatz [EUR]", "stellplatz", "geld", 14),
    ("Letzte Mietänderung", "letzte_mietaenderung", "datum", 16),
    ("Rückstand [EUR]", "rueckstand", "geld", 16),
    ("Besonderheit", "besonderheit", "text", 0),
]


def _geld(wert) -> str:
    return f"{Decimal(wert):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _text(wert, art: str) -> str:
    if wert is None:
        return "—"
    if art == "geld":
        return _geld(wert)
    if art == "flaeche":
        return f"{Decimal(str(wert)):.2f}".replace(".", ",")
    if art == "datum":
        return f"{wert:%d.%m.%Y}"
    return str(wert)


def titel(e: Ergebnis) -> str:
    return f"Mietaufstellung zum {e.stichtag:%d.%m.%Y}"


def summenzeilen(e: Ergebnis) -> list[str]:
    s = e.summe
    zeilen = [
        f"Einheiten: {s['einheiten']}, davon vermietet {s['vermietet']}, Leerstand {s['leerstand']}",
        f"Kaltmiete monatlich: {_geld(s['kaltmiete'])} EUR · Stellplätze: {_geld(s['stellplatz'])} EUR · "
        f"NK-Vorauszahlungen: {_geld(s['nk_vorauszahlung'])} EUR",
        f"Jahresnettokaltmiete (Kaltmiete und Stellplätze × 12): {_geld(s['jahresnettokaltmiete'])} EUR",
        f"Rückstände zum Stichtag: {_geld(s['rueckstand'])} EUR",
    ]
    if s.get("wohnflaeche"):
        quote = s.get("leerstandsquote")
        zeilen.append(f"Wohnfläche: {_text(s['wohnflaeche'], 'flaeche')} m²"
                      + (f", Leerstand nach Fläche {Decimal(quote) * 100:.1f} %".replace(".", ",") if quote is not None else ""))
    return zeilen


def fussnote(e: Ergebnis) -> str:
    teile = ["Beträge monatlich laut Mietkondition am Stichtag."]
    if not e.mieter_namen:
        teile.append("Mietparteien pseudonymisiert.")
    teile.append("Rückstand: vor dem Stichtag fällige, bis dahin nicht gezahlte Beträge, einschließlich beendeter Verträge der Einheit.")
    return " ".join(teile)


def xlsx_bytes(e: Ergebnis) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    mappe = Workbook()
    blatt = mappe.active
    blatt.title = "Mietaufstellung"
    blatt.append([titel(e)])
    blatt["A1"].font = Font(bold=True, size=13)
    blatt.append([fussnote(e)])
    blatt.append([])
    kopf_zeile = 4
    blatt.append([k for k, *_ in SPALTEN])
    for zelle in blatt[kopf_zeile]:
        zelle.font = Font(bold=True)
        zelle.alignment = Alignment(wrap_text=True, vertical="top")
    for z in e.zeilen:
        werte = []
        for _, schluessel, art, _ in SPALTEN:
            w = z.get(schluessel)
            if w is None:
                werte.append(None)
            elif art == "text":
                werte.append(csv_text(w))  # Text nie als Formel lesen lassen
            elif art == "datum":
                werte.append(w)
            else:
                werte.append(float(w))
        blatt.append(werte)
    letzte = kopf_zeile + len(e.zeilen)
    s = e.summe
    summe = [None] * len(SPALTEN)
    summe[0] = "Summe"
    for i, (_, schluessel, _, _) in enumerate(SPALTEN):
        if schluessel in ("kaltmiete", "nk_vorauszahlung", "stellplatz", "rueckstand"):
            summe[i] = float(s[schluessel])
        elif schluessel == "wohnflaeche" and s.get("wohnflaeche"):
            summe[i] = float(s["wohnflaeche"])
    blatt.append(summe)
    for zelle in blatt[letzte + 1]:
        zelle.font = Font(bold=True)
    blatt.append([])
    for zeile in summenzeilen(e) + e.hinweise:
        blatt.append([csv_text(zeile)])
    formate = {"geld": "#,##0.00", "flaeche": "0.00", "datum": "DD.MM.YYYY"}
    for spalte, (_, _, art, _) in enumerate(SPALTEN, 1):
        buchstabe = blatt.cell(kopf_zeile, spalte).column_letter
        blatt.column_dimensions[buchstabe].width = 14 if art != "text" else 24
        if art in formate:
            for z in range(kopf_zeile + 1, letzte + 2):
                blatt.cell(z, spalte).number_format = formate[art]
    blatt.freeze_panes = blatt.cell(kopf_zeile + 1, 2)
    puffer = io.BytesIO()
    mappe.save(puffer)
    return puffer.getvalue()


def pdf_bytes(e: Ergebnis) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=titel(e))
    st = getSampleStyleSheet()
    klein = st["BodyText"].clone("ma_klein", fontSize=7, leading=9)
    kopf_stil = klein.clone("ma_kopf", fontName=berichtsstil.SCHRIFT_FETT)
    rechts = klein.clone("ma_rechts", alignment=2)
    from reportlab.pdfbase.pdfmetrics import stringWidth

    verfuegbar = (landscape(A4)[0] - 30 * mm) / mm
    # Mindestens so breit, dass kein Kopfwort mitten im Wort umbricht; die Besonderheit bekommt den Rest.
    pdf_kopf = [k.replace("Vorauszahlung", "Voraus-\nzahlung") for k, *_ in SPALTEN]
    breiten = [max(b, (max(stringWidth(w, berichtsstil.SCHRIFT_FETT, 7) for w in k.split()) + 6) / mm) if b else 0
               for k, (_, _, _, b) in zip(pdf_kopf, SPALTEN)]
    breiten[-1] = max(24, verfuegbar - sum(breiten))
    if sum(breiten) > verfuegbar:  # zur Not die Objektspalte schmaler machen
        breiten[1] = max(18, breiten[1] - (sum(breiten) - verfuegbar))
    kopf_rechts = kopf_stil.clone("ma_kopf_rechts", alignment=2)
    daten = [[Paragraph(escape(k).replace("\n", "<br/>"), kopf_rechts if a in ("geld", "flaeche") else kopf_stil)
              for k, (_, _, a, _) in zip(pdf_kopf, SPALTEN)]]
    for z in e.zeilen:
        daten.append([Paragraph(escape(_text(z.get(s), a)), rechts if a in ("geld", "flaeche") else klein)
                      for _, s, a, _ in SPALTEN])
    summe = e.summe
    zeile = []
    for _, s, a, _ in SPALTEN:
        if s == "kuerzel":
            zeile.append(Paragraph("<b>Summe</b>", klein))
        elif s in ("kaltmiete", "nk_vorauszahlung", "stellplatz", "rueckstand") or (s == "wohnflaeche" and summe.get("wohnflaeche")):
            zeile.append(Paragraph(f"<b>{escape(_text(summe[s], a))}</b>", rechts))
        else:
            zeile.append("")
    daten.append(zeile)
    t = Table(daten, colWidths=[b * mm for b in breiten], repeatRows=1, splitInRow=1)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), berichtsstil.LINIE_STARK, berichtsstil.LINIE_KRAEFTIG),
        ("LINEABOVE", (0, -1), (-1, -1), berichtsstil.LINIE_STARK, berichtsstil.LINIE_KRAEFTIG),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, berichtsstil.ZEILE_WECHSEL]),
        ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    teile = [Paragraph(escape(titel(e)), st["Title"]), Paragraph(escape(fussnote(e)), klein), Spacer(1, 4 * mm), t,
             Spacer(1, 4 * mm)]
    teile += [Paragraph(escape(z), klein) for z in summenzeilen(e)]
    if e.hinweise:
        teile += [Spacer(1, 2 * mm), Paragraph(escape("Hinweise: " + " ".join(e.hinweise)), klein)]
    teile += [Spacer(1, 3 * mm), Paragraph(escape(f"Erstellt am {date.today():%d.%m.%Y} mit Vermetris."), klein)]
    doc.build(teile)
    return puffer.getvalue()
