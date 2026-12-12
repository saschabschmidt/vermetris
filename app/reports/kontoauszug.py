"""Kontoauszug zum Mietkonto als CSV und PDF (11.12.2026)."""
from __future__ import annotations

import csv
import io
from datetime import date
from xml.sax.saxutils import escape

from app.reports import stil as berichtsstil
from app.services.csv_export import csv_text


def _geld(wert: float) -> str:
    return f"{wert:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if wert else ""


def _saldo(wert: float) -> str:
    return f"{wert:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _datum(d) -> str:
    return d.strftime("%d.%m.%Y") if d else ""


def titel(a: dict) -> str:
    return f"Kontoauszug Mietkonto – {a['mieter'] or 'Vertrag ' + str(a['mietvertrag_id'])}"


def zeitraum(a: dict) -> str:
    return (f"Zeitraum {_datum(a['von'])} bis {_datum(a['bis'])}" if a["von"]
            else f"Alle Buchungen bis {_datum(a['bis'])}")


def _details(z: dict) -> list[str]:
    return [*z["details"], *(f"tituliert – {v['bezeichnung']} (Vorgang {v['id']})" for v in z.get("mahnvorgaenge", ()))]


def csv_bytes(a: dict) -> bytes:
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";")
    w.writerow(["Datum", "Vorgang", "Soll (EUR)", "Haben (EUR)", "Saldo (EUR)", "Einzelheiten"])
    for z in a["zeilen"]:
        w.writerow([_datum(z["datum"]), csv_text(z["text"]), _geld(z["soll"]), _geld(z["haben"]),
                    _saldo(z["saldo"]), csv_text(" | ".join(_details(z)))])
    s = a["summen"]
    w.writerow(["", "Summe des Zeitraums / Endsaldo", _geld(s["soll"]), _geld(s["haben"]), _saldo(s["saldo"]), ""])
    for h in a["hinweise"]:
        w.writerow(["", csv_text(h), "", "", "", ""])
    return puffer.getvalue().encode("utf-8-sig")


def pdf_bytes(a: dict) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=titel(a))
    st = getSampleStyleSheet()
    klein = st["BodyText"].clone("ka_klein", fontSize=8, leading=10)
    detail = klein.clone("ka_detail", fontSize=6.5, leading=8, textColor=berichtsstil.TEXT)
    kopf = klein.clone("ka_kopf", fontName=berichtsstil.SCHRIFT_FETT)
    kopf_rechts = kopf.clone("ka_kopf_rechts", alignment=2)
    rechts = klein.clone("ka_rechts", alignment=2)

    daten = [[Paragraph("Datum", kopf), Paragraph("Vorgang", kopf), Paragraph("Soll", kopf_rechts),
              Paragraph("Haben", kopf_rechts), Paragraph("Saldo", kopf_rechts)]]
    for z in a["zeilen"]:
        vorgang = [Paragraph(escape(z["text"]), klein)]
        vorgang += [Paragraph(escape(d), detail) for d in _details(z)]
        daten.append([Paragraph(_datum(z["datum"]), klein), vorgang, Paragraph(_geld(z["soll"]), rechts),
                      Paragraph(_geld(z["haben"]), rechts), Paragraph(_saldo(z["saldo"]), rechts)])
    s = a["summen"]
    daten.append(["", Paragraph("<b>Summe / Endsaldo</b>", klein), Paragraph(f"<b>{_geld(s['soll'])}</b>", rechts),
                  Paragraph(f"<b>{_geld(s['haben'])}</b>", rechts),
                  Paragraph(f"<b>{_saldo(s['saldo'])}</b>", rechts)])
    t = Table(daten, colWidths=[20 * mm, 96 * mm, 22 * mm, 22 * mm, 22 * mm], repeatRows=1, splitInRow=1)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), berichtsstil.LINIE_STARK, berichtsstil.LINIE_KRAEFTIG),
        ("LINEABOVE", (0, -1), (-1, -1), berichtsstil.LINIE_STARK, berichtsstil.LINIE_KRAEFTIG),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [berichtsstil.WEISS, berichtsstil.ZEILE_WECHSEL]),
        ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    teile = [Paragraph(escape(titel(a)), st["Title"])]
    if a["objekt"]:
        teile.append(Paragraph(escape(f"Mietobjekt: {a['objekt']}"), klein))
    teile += [Paragraph(escape(zeitraum(a) + ". Saldo positiv: Forderung gegen den Mieter; negativ: Guthaben des Mieters."),
                        klein), Spacer(1, 4 * mm), t, Spacer(1, 4 * mm)]
    teile += [Paragraph(escape(h), klein) for h in a["hinweise"]]
    teile += [Spacer(1, 3 * mm), Paragraph(escape(f"Erstellt am {date.today():%d.%m.%Y} mit Vermetris."), klein)]
    doc.build(teile)
    return puffer.getvalue()
