"""PDF der steuerlichen Aufstellung."""
from __future__ import annotations

import io
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import zeitbasis
from app.services import anlage_v
from app.services.mietkonto import fmt_euro
from app.reports import stil as berichtsstil


def _e(d) -> str:
    return "—" if d is None else fmt_euro(Decimal(str(d)))


def pdf(a: dict) -> bytes:
    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Aufstellung Vermietung {a['jahr']} – {a['name']}")
    st = getSampleStyleSheet()
    klein = st["BodyText"].clone("klein", fontSize=8.5, leading=11)
    untertitel = a["name"] if "objekte" in a else f"{a['name']} · {a['adresse']}"
    teile = [
        Paragraph(escape(f"Einkünfte aus Vermietung und Verpachtung {a['jahr']}"), st["Title"]),
        Paragraph(escape(untertitel), st["BodyText"]),
        Paragraph(escape(f"Aufstellung zur Anlage V, erstellt am {zeitbasis.heute():%d.%m.%Y}. Hilfsmittel, keine Steuerberatung."), klein),
        Spacer(1, 6 * mm),
    ]
    mit_vordruck = a.get("formularjahr") is not None
    kz = (lambda x: anlage_v.vordruck_kurz(x.get("vordruck"))) if mit_vordruck else (lambda x: "")
    # Spalten: Posten, Zeile/Kz. im Vordruck der Anlage V (Z-3, 15.12.2026), Betrag
    zeilen: list[list[str]] = [["Einnahmen", "", ""]]
    stark: list[int] = [0]
    for x in a["einnahmen"]:
        zeilen.append(["   " + x["zeile"], kz(x), _e(x["betrag"])])
    zeilen.append(["Summe Einnahmen", "32" if mit_vordruck else "", _e(a["einnahmen_summe"])]); stark.append(len(zeilen) - 1)
    zeilen.append(["Werbungskosten", "", ""]); stark.append(len(zeilen) - 1)
    for g in a["werbungskosten"]:
        zeilen.append(["  " + g["gruppe"], "", _e(g["summe"])])
        for p in g["posten"]:
            zeilen.append(["      " + p["zeile"], kz(p), _e(p["betrag"])])
    for z in a["afa"]:
        text = f"  AfA {z['bezeichnung']}"
        if z["afa_satz"] is not None and z["bemessungsgrundlage"] is not None:
            text += f" ({str(z['afa_satz']).replace('.', ',')} % von {_e(z['bemessungsgrundlage'])})"
        zeilen.append([text, kz(z), _e(z["betrag"])])
    zeilen.append(["Summe Werbungskosten einschließlich AfA", "83" if mit_vordruck else "", _e(a["werbungskosten_gesamt"])])
    stark.append(len(zeilen) - 1)
    zeilen.append(["Überschuss (+) / Verlust (-)", "85" if mit_vordruck else "", _e(a["ergebnis"])]); stark.append(len(zeilen) - 1)
    if mit_vordruck:
        kopf = [["Posten", f"Zeile/Kz. Anlage V {a['formularjahr']}", "EUR"]]
        t = Table(kopf + [[Paragraph(escape(l), klein), k, r] for l, k, r in zeilen], colWidths=[100 * mm, 34 * mm, 36 * mm],
                  repeatRows=1)
        stark = [0] + [i + 1 for i in stark]
    else:
        t = Table([[Paragraph(escape(l), klein), r] for l, _, r in zeilen], colWidths=[130 * mm, 40 * mm])
    tabellenstil = [("ALIGN", (-1, 0), (-1, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("LINEBELOW", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.LINIE), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    for i in stark:
        tabellenstil.append(("FONTNAME", (1, i), (-1, i), berichtsstil.SCHRIFT_FETT))
        tabellenstil.append(("BACKGROUND", (0, i), (-1, i), berichtsstil.KOPF_HINTERGRUND))
    t.setStyle(TableStyle(tabellenstil))
    teile.append(t)
    if a["nicht_abziehbar"]:
        teile += [Spacer(1, 4 * mm), Paragraph("Nicht als Werbungskosten abgezogen", st["Heading4"])]
        for x in a["nicht_abziehbar"]:
            teile.append(Paragraph(escape(f"{x['zeile']}: {_e(x['betrag'])}"), klein))
    hinweise = list(a["hinweise"]) + [h for z in a["afa"] for h in z["hinweise"]]
    if mit_vordruck:
        hinweise.append(anlage_v.PRUEFHINWEIS + " Die Werte in der Reihenfolge des Vordrucks stehen im PDF „Werte für die Anlage V“.")
    if hinweise:
        teile += [Spacer(1, 4 * mm), Paragraph("Hinweise", st["Heading4"])]
        for h in dict.fromkeys(hinweise):
            teile.append(Paragraph(escape("• " + h), klein))
    doc.build(teile)
    return puffer.getvalue()
