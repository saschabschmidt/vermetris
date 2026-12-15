"""Ausgabe der drei Banktabellen als CSV, Excel und Abschnitt im Portfolio-Bankbericht."""
from __future__ import annotations

import csv
import io
from decimal import Decimal
from xml.sax.saxutils import escape

from app.services.banktabellen import Ergebnis
from app.services.csv_export import csv_text
from app.reports import stil as berichtsstil

TITEL = {1: "Finanzierung und Marktwert", 2: "Eigentum und Mietkonditionen", 3: "Adressen und Mieter"}


def _faktor(f: Decimal) -> str:
    return f"{f.normalize():f}".replace(".", ",")


def tabelle(ergebnis: Ergebnis, nr: int) -> tuple[list[str], list[str], list[list]]:
    """Kopfzeile, Spaltenarten (text | geld | flaeche | prozent) und Zeilen einer Tabelle."""
    if nr == 1:
        faktor = f" (Faktor {_faktor(ergebnis.faktor_einheitlich)})" if ergebnis.faktor_einheitlich else ""
        kopf = ["Erwerb / Kürzel" if ergebnis.je_erwerb else "Kürzel", f"Geschätzter Marktwert [EUR]{faktor}", "Wohnfläche [m²]", "Darlehen gesamt [EUR]",
                f"Restschuld [EUR] (Stand {ergebnis.stichtag:%d.%m.%Y})", "LTV", "Zins fest bis",
                "Monatsrate [EUR]", "Jahresnettokaltmiete [EUR]", "Besonderheit"]
        arten = ["text", "geld", "flaeche", "geld", "geld", "text", "text", "geld", "geld", "text"]
        zeilen = [[z["kuerzel"], z["marktwert"], z["wohnflaeche"], z["darlehen_gesamt"], z["restschuld"],
                   _ltv_zelle(z), "; ".join(z["zinsbindung"]) or None, z["monatsrate"],
                   z["jahresnettokaltmiete"], z["besonderheit"]] for z in ergebnis.finanzierung]
    elif nr == 2:
        kopf = ["Kürzel", "Eigentümer", "Wohnfläche [m²]", "Mieteingang IBAN", "Kaltmiete [EUR]", "Warmmiete [EUR]",
                "Stellplatz [EUR]", "Besonderheit"]
        arten = ["text", "text", "flaeche", "text", "geld", "geld", "geld", "text"]
        zeilen = [[z["kuerzel"], z["eigentuemer"], z["wohnflaeche"], z["iban"], z["kaltmiete"], z["warmmiete"],
                   z["stellplatz"], z["besonderheit"]] for z in ergebnis.eigentum]
    else:
        kopf = ["Kürzel", "Adresse", "Mieter"]
        arten = ["text", "text", "text"]
        zeilen = [[z["kuerzel"], z["adresse"], z["mieter"]] for z in ergebnis.adressen]
    if ergebnis.je_erwerb and nr in (2, 3):
        # Tabellen 2 und 3 bleiben je Einheit; die Spalte „Erwerb“ verbindet sie mit Tabelle 1.
        quelle = ergebnis.eigentum if nr == 2 else ergebnis.adressen
        kopf.insert(1, "Erwerb")
        arten.insert(1, "text")
        zeilen = [[z[0], q.get("erwerb"), *z[1:]] for z, q in zip(zeilen, quelle)]
    return kopf, arten, zeilen


def _ltv_zelle(z: dict) -> str | None:
    """LTV als Prozentwert mit Kürzel der Quelle (E/G/B/K); None bleibt None."""
    if z.get("ltv") is None:
        return None
    from app.services.finanzierung import ltv_kuerzel
    k = ltv_kuerzel(z.get("ltv_quelle"))
    pct = f"{Decimal(z['ltv']) * 100:.2f} %".replace(".", ",")
    return f"{pct} ({k})" if k else pct


def _text(wert, art: str) -> str:
    if wert is None:
        return ""
    if art == "geld":
        return f"{Decimal(wert):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if art == "flaeche":
        return f"{Decimal(wert):.2f}".replace(".", ",")
    if art == "prozent":
        return f"{Decimal(wert) * 100:.2f} %".replace(".", ",")
    return str(wert)


def ltv_grundlagen(ergebnis: Ergebnis) -> list[str]:
    """Verwendete Grundlage (Faktor/Gutachten/Kaufpreis) je Position aus ltv_details."""
    zeilen = []
    for z in ergebnis.finanzierung:
        d = z.get("ltv_details") or {}
        if isinstance(d, dict) and d.get("text"):
            zeilen.append(f"{z.get('kuerzel') or '?'}: {d['text']}")
    return zeilen


def csv_bytes(ergebnis: Ergebnis, nr: int) -> bytes:
    kopf, arten, zeilen = tabelle(ergebnis, nr)
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    w.writerow(kopf)
    for zeile in zeilen:
        w.writerow([csv_text(_text(wert, art)) if art == "text" else _text(wert, art) for wert, art in zip(zeile, arten)])
    if nr == 1:
        if ergebnis.ltv_fussnote:
            w.writerow([csv_text(ergebnis.ltv_fussnote)] + [""] * (len(kopf) - 1))
        for g in ltv_grundlagen(ergebnis):
            w.writerow([csv_text(g)] + [""] * (len(kopf) - 1))
    return ("﻿" + puffer.getvalue()).encode("utf-8")


def xlsx_bytes(ergebnis: Ergebnis) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    mappe = Workbook()
    mappe.remove(mappe.active)
    formate = {"geld": "#,##0.00", "flaeche": "0.00", "prozent": "0.00%"}
    for nr in (1, 2, 3):
        kopf, arten, zeilen = tabelle(ergebnis, nr)
        blatt = mappe.create_sheet(f"{nr} {TITEL[nr]}"[:31])
        blatt.append(kopf)
        for zelle in blatt[1]:
            zelle.font = Font(bold=True)
            zelle.alignment = Alignment(wrap_text=True, vertical="top")
        for zeile in zeilen:
            # Text beginnt nie mit einem Formelzeichen; Excel liest Zellen sonst als Formel.
            blatt.append([csv_text(w) if art == "text" and w is not None else (float(w) if w is not None else None)
                          for w, art in zip(zeile, arten)])
        if nr == 1:
            if ergebnis.ltv_fussnote:
                blatt.append([csv_text(ergebnis.ltv_fussnote)])
            for g in ltv_grundlagen(ergebnis):
                blatt.append([csv_text(g)])
        for spalte, art in enumerate(arten, 1):
            breite = 16 if art != "text" else 28
            blatt.column_dimensions[blatt.cell(1, spalte).column_letter].width = breite
            if art in formate:
                for z in range(2, len(zeilen) + 2):
                    blatt.cell(z, spalte).number_format = formate[art]
        blatt.freeze_panes = "B2"
    puffer = io.BytesIO()
    mappe.save(puffer)
    return puffer.getvalue()


def pdf_teile(ergebnis: Ergebnis, stile, verfuegbar_mm: float | None = None) -> list:
    """Abschnitt „Banktabellen“ für den Portfolio-Bankbericht (reportlab-Flowables)."""
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table

    from reportlab.pdfbase.pdfmetrics import stringWidth

    from app.reports.report_portfolio import BREITE_QUER_MM, STIL, _spaltenbreite_mm

    if verfuegbar_mm is None:
        verfuegbar_mm = BREITE_QUER_MM
    klein = stile["BodyText"].clone("bank_klein", fontSize=7, leading=9)

    def _mindest_mm(text: str) -> float:
        return (stringWidth(text, berichtsstil.SCHRIFT, 7) + 13) / mm

    geld, flaeche, datum, ltv = _mindest_mm("1.000.000,00"), _mindest_mm("999,99"), _mindest_mm("31.12.2030"), _mindest_mm("99,99 % (G)")
    # Mindestbreiten je Spalte (Kürzel, Kennzahlen, Beträge); Kopf-Wörter bestimmen die Breite,
    # damit sie nicht mitten im Wort umbrechen. Die letzte (Text-)Spalte bekommt den Rest.
    mindest = {1: [12.0, geld, flaeche, geld, geld, ltv, datum, geld, geld, 0.0],
               2: [12.0, 0.0, flaeche, 0.0, geld, geld, geld, 0.0],
               3: [12.0, 0.0, 0.0]}
    ueberschrift = stile["Heading3"].clone("BankTabellenkopf", keepWithNext=True)
    teile = [Paragraph("Banktabellen", stile["Heading2"])]
    if ergebnis.fehler:
        teile.append(Paragraph(escape("Die Banktabellen fehlen, weil die Kürzel nicht eindeutig sind: "
                                      + " ".join(ergebnis.fehler)), klein))
        return teile
    for nr in (1, 2, 3):
        kopf, arten, zeilen = tabelle(ergebnis, nr)
        daten = [[Paragraph(escape(k), klein) for k in kopf]]
        daten += [[Paragraph(escape(_text(w, a)), klein) if a == "text" else _text(w, a) or "—" for w, a in zip(z, arten)]
                  for z in zeilen]
        spalten_mindest = list(mindest[nr])
        if len(kopf) > len(spalten_mindest):  # Spalte „Erwerb“ (je Erwerb) nach dem Kürzel
            spalten_mindest.insert(1, 0.0)
        breite = [_spaltenbreite_mm(k, m, size=7) for k, m in zip(kopf, spalten_mindest)]
        # Restbreite gleichmäßig auf alle Textspalten verteilen (sonst schrumpft z. B. die Adressspalte)
        rest_mm = verfuegbar_mm - sum(breite)
        text_spalten = [i for i, a in enumerate(arten) if a == "text"]
        if rest_mm > 0 and text_spalten:
            for i in text_spalten:
                breite[i] += rest_mm / len(text_spalten)
        breite_pt = [w * mm for w in breite]
        # splitInRow: extrem hohe Zellen (z. B. viele Zinsbindungen) dürfen zeilenweise auf
        # Folgeseiten fortgesetzt werden, statt mit LayoutError abzubrechen.
        t = Table(daten, colWidths=breite_pt, repeatRows=1, splitInRow=1)
        t.setStyle(STIL)
        teile += [Paragraph(f"{nr}. {TITEL[nr]}", ueberschrift), t, Spacer(1, 4 * mm)]
    if ergebnis.hinweise:
        teile.append(Paragraph(escape("Hinweise: " + " ".join(ergebnis.hinweise)), klein))
    if ergebnis.ltv_fussnote:
        teile.append(Paragraph(escape(ergebnis.ltv_fussnote), klein))
    for g in ltv_grundlagen(ergebnis):
        teile.append(Paragraph(escape(g), klein))
    return teile
