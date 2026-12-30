"""Immobilienaufstellung als PDF, Excel und CSV (Rechnung: app/services/immobilienaufstellung.py)."""
from __future__ import annotations

import csv
import io
from collections.abc import Callable
from decimal import Decimal
from xml.sax.saxutils import escape

from app import zeitbasis
from app.reports import stil as berichtsstil
from app.services.csv_export import csv_text
from app.services.finanzierung import ltv_kuerzel
from app.services.immobilienaufstellung import Aufstellung

Spalte = tuple[str, str, str, bool]  # Kopf, Schlüssel, Art (text | geld | flaeche | prozent | datum), nimmt im PDF freie Breite auf

DARLEHEN: list[Spalte] = [
    ("Position", "position", "text", True),
    ("Kreditgeber", "kreditgeber", "text", True),
    ("Darlehen [EUR]", "ursprung", "geld", False),
    ("Restschuld [EUR]", "restschuld", "geld", False),
    ("Rate im Monat [EUR]", "rate", "geld", False),
    ("Zinssatz", "zinssatz", "prozent", False),
    ("Zinsbindung bis", "zinsbindung", "datum", False),
    ("Grundschuld [EUR]", "grundschuld", "geld", False),
    ("Anteil", "anteil_text", "text", True),
]


def spalten(e: Aufstellung) -> list[Spalte]:
    kosten: list[Spalte] = [(f"Nicht umlegbare Kosten {e.kosten_jahr} [EUR]", "kosten", "geld", False)] if e.kosten_jahr else []
    return [
        ("Position", "name", "text", True),
        ("Anschrift", "anschrift", "text", True),
        ("Eigentümer (Anteil)", "eigentuemer", "text", True),
        ("Objektart", "objektart", "text", False),
        ("Baujahr", "baujahr", "text", False),
        ("Wohnfläche [m²]", "wohnflaeche", "flaeche", False),
        ("Grundstück [m²]", "grundstueck", "flaeche", False),
        ("Verkehrswert [EUR]", "verkehrswert", "geld", False),
        ("Kaltmiete im Monat [EUR]", "kaltmiete", "geld", False),
        *kosten,
        ("Kreditgeber", "kreditgeber", "text", True),
        ("Restschuld [EUR]", "restschuld", "geld", False),
        ("Rate im Monat [EUR]", "rate", "geld", False),
        ("Zinssatz", "zinssaetze", "text", False),
        ("Zinsbindung bis", "zinsbindungen", "text", False),
        ("Grundschuld [EUR]", "grundschuld", "geld", False),
    ]


def _zahl(wert, stellen: int = 2) -> str:
    return f"{Decimal(str(wert)):,.{stellen}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _text(wert, art: str) -> str:
    if wert is None:
        return ""
    if art in ("geld", "flaeche"):
        return _zahl(wert)
    if art == "prozent":
        return f"{_zahl(wert)} %"
    return f"{wert:%d.%m.%Y}" if art == "datum" else str(wert)


def _kreditgeber(d: dict) -> str:
    return d["kreditgeber"] + (" ¹" if d["auch_andere"] else "")


def zeile(z: dict) -> dict:
    """Position mit den Angaben ihrer Darlehen in gleicher Reihenfolge."""
    d = z["darlehen"]
    return {**z, "kreditgeber": "; ".join(_kreditgeber(x) for x in d) or None,
            "zinssaetze": "; ".join(_text(x["zinssatz"], "prozent") or "–" for x in d) or None,
            "zinsbindungen": "; ".join(_text(x["zinsbindung"], "datum") or "–" for x in d) or None}


def darlehenszeilen(e: Aufstellung) -> list[dict]:
    return [{**d, "position": z["name"], "kreditgeber": _kreditgeber(d), "anteil_text": None if d["anteil"] == 1 else f"{_zahl(d['anteil'] * 100, 1)} % von {_zahl(d['gesamt'])} EUR"}
            for z in e.zeilen for d in z["darlehen"]]


def darlehensspalten(zeilen: list[dict]) -> list[Spalte]:
    return DARLEHEN if any(z["anteil_text"] for z in zeilen) else DARLEHEN[:-1]


def titel(e: Aufstellung) -> str:
    return f"Immobilienaufstellung zum {e.stichtag:%d.%m.%Y}"


def umfang(e: Aufstellung) -> str:
    if e.auszug:
        return f"Auszug: {e.einheiten} von {e.einheiten_gesamt} Einheiten des Bestands."
    return f"Gesamter Bestand: {e.einheiten} {'Einheit' if e.einheiten == 1 else 'Einheiten'}."


def notizen(e: Aufstellung) -> list[str]:
    jahr = [f"Jahresnettokaltmiete: {_zahl(e.summe['jahresnettokaltmiete'])} EUR."] if e.summe["jahresnettokaltmiete"] is not None else []
    return jahr + [f"{z['name']}: {z['bemerkung']}." for z in e.zeilen if z["bemerkung"]] + e.fussnoten


def csv_bytes(e: Aufstellung) -> bytes:
    sp = [*spalten(e), ("Grundlage Verkehrswert", "quelle", "text", True), ("Bemerkung", "bemerkung", "text", True)]
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    w.writerow([k for k, *_ in sp])

    def schreiben(werte: dict) -> None:
        w.writerow([csv_text(_text(werte.get(s), a)) if a == "text" else _text(werte.get(s), a) for _, s, a, _ in sp])

    for z in e.zeilen:
        schreiben({**zeile(z), "quelle": ltv_kuerzel(z["wert_quelle"])})
    schreiben({"name": "Summe", **e.summe})
    for text in [umfang(e), *e.fussnoten]:
        w.writerow([csv_text(text)] + [""] * (len(sp) - 1))
    return ("\ufeff" + puffer.getvalue()).encode("utf-8")


def xlsx_bytes(e: Aufstellung) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    formate = {"geld": "#,##0.00", "flaeche": "#,##0.00", "prozent": '0.00" %"', "datum": "DD.MM.YYYY"}
    mappe = Workbook()
    mappe.remove(mappe.active)

    def blatt(name: str, sp: list[Spalte], zeilen: list[dict], summe: dict | None, texte: list[str]) -> None:
        b = mappe.create_sheet(name)
        b.append([titel(e)])
        b["A1"].font = Font(bold=True, size=13)
        b.append([umfang(e)])
        b.append([])
        b.append([k for k, *_ in sp])
        for zelle in b[4]:
            zelle.font = Font(bold=True)
            zelle.alignment = Alignment(wrap_text=True, vertical="top")
        for z in [*zeilen, *([{sp[0][1]: "Summe", **summe}] if summe else [])]:
            b.append([None if (w := z.get(s)) is None else csv_text(w) if a == "text" else w if a == "datum" else float(w) for _, s, a, _ in sp])
        letzte = b.max_row
        if summe:
            for zelle in b[letzte]:
                zelle.font = Font(bold=True)
        for i, (_, _, art, _) in enumerate(sp, 1):
            b.column_dimensions[b.cell(4, i).column_letter].width = 24 if art == "text" else 15
            for n in range(5, letzte + 1):
                if art in formate:
                    b.cell(n, i).number_format = formate[art]
        b.append([])
        for text in texte:
            b.append([csv_text(text)])
        b.freeze_panes = "B5"

    blatt("Immobilienaufstellung", [*spalten(e), ("Grundlage Verkehrswert", "quelle", "text", True), ("Bemerkung", "bemerkung", "text", True)],
          [{**zeile(z), "quelle": ltv_kuerzel(z["wert_quelle"])} for z in e.zeilen], e.summe, notizen(e))
    darlehen = darlehenszeilen(e)
    blatt("Darlehen", darlehensspalten(darlehen), darlehen, None, [])
    puffer = io.BytesIO()
    mappe.save(puffer)
    return puffer.getvalue()


def pdf_bytes(e: Aufstellung) -> bytes:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    puffer = io.BytesIO()
    rand = 9 * mm
    doc = SimpleDocTemplate(puffer, pagesize=landscape(A4), leftMargin=rand, rightMargin=rand, topMargin=12 * mm, bottomMargin=12 * mm, title=titel(e))
    st = getSampleStyleSheet()
    notiz = st["BodyText"].clone("ia_notiz", fontSize=7.5, leading=9.5, spaceBefore=0, spaceAfter=2)
    verfuegbar = (landscape(A4)[0] - 2 * rand - 12) / mm  # der Rahmen hat 6 pt Innenabstand

    def tabelle(sp: list[Spalte], zeilen: list[dict], summe: dict | None, marke: Callable[[dict, str], str]) -> Table:
        nach_zahl = [i for i in range(1, len(sp)) if sp[i][2] in ("text", "datum") and sp[i - 1][2] in ("geld", "flaeche", "prozent")]

        def bedarf(schrift: float) -> list[float]:
            """Breite je Spalte, damit das längste Wort und der längste Betrag nicht umbrechen."""
            breiten = []
            for i, (k, s, a, _) in enumerate(sp):
                inhalt = [_text(z.get(s), a) + marke(z, s) for z in [*zeilen, summe or {}]]
                woerter = [*k.split(), *(w for t in inhalt for w in (t.split() if a == "text" else [t]))]
                breiten.append((max(stringWidth(w, berichtsstil.SCHRIFT_FETT, schrift) for w in woerter) + (11 if i in nach_zahl else 6.5)) / mm)
            return breiten

        schrift = next((g for g in (7.0, 6.5, 6.0) if sum(bedarf(g)) <= verfuegbar), 5.5)
        klein = st["BodyText"].clone("ia_klein", fontSize=schrift, leading=schrift * 1.25)
        rechts = klein.clone("ia_rechts", alignment=2)
        kopf, kopf_rechts = (x.clone(f"{x.name}_kopf", fontName=berichtsstil.SCHRIFT_FETT) for x in (klein, rechts))

        def zelle(z: dict, schluessel: str, art: str, fett: bool = False):
            text = escape(_text(z.get(schluessel), art)).replace("; ", "<br/>") or "–"
            text += marke(z, schluessel) if text != "–" else ""
            return Paragraph(f"<b>{text}</b>" if fett else text, rechts if art in ("geld", "flaeche", "prozent") else klein)

        daten = [[Paragraph(escape(k), kopf_rechts if a in ("geld", "flaeche", "prozent") else kopf) for k, _, a, _ in sp]]
        daten += [[zelle(z, s, a) for _, s, a, _ in sp] for z in zeilen]
        if summe:
            erste = sp[0][1]
            daten.append([Paragraph("<b>Summe</b>", klein) if s == erste else zelle(summe, s, a, True) if s in summe else "" for _, s, a, _ in sp])
        breiten = bedarf(schrift)
        frei = [i for i, (*_, nimmt_rest) in enumerate(sp) if nimmt_rest]
        rest = (verfuegbar - sum(breiten)) / len(frei)
        for i in frei:
            breiten[i] = max(14.0, breiten[i] + rest)
        t = Table(daten, colWidths=[b * mm for b in breiten], repeatRows=1, splitInRow=1)
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, 0), berichtsstil.LINIE_STARK, berichtsstil.LINIE_KRAEFTIG),
            *([("LINEABOVE", (0, -1), (-1, -1), berichtsstil.LINIE_STARK, berichtsstil.LINIE_KRAEFTIG)] if summe else []),
            ("ROWBACKGROUNDS", (0, 1), (-1, -2 if summe else -1), [berichtsstil.WEISS, berichtsstil.ZEILE_WECHSEL]),
            ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            *[("LEFTPADDING", (i, 0), (i, -1), 7) for i in nach_zahl],
        ]))
        return t

    def marke(z: dict, schluessel: str) -> str:
        if schluessel == "verkehrswert" and (k := ltv_kuerzel(z.get("wert_quelle"))):
            return f" ({k})"
        return " *" if schluessel == "kaltmiete" and z.get("miete_geschaetzt") else ""

    teile = [Paragraph(escape(titel(e)), st["Title"]), Paragraph(escape(umfang(e)), notiz), Spacer(1, 2 * mm),
             tabelle(spalten(e), [zeile(z) for z in e.zeilen], e.summe, marke), Spacer(1, 3 * mm)]
    teile += [Paragraph(escape(t), notiz) for t in notizen(e)]
    if darlehen := darlehenszeilen(e):
        teile += [Spacer(1, 3 * mm), KeepTogether([Paragraph("Darlehen", st["Heading2"]), tabelle(darlehensspalten(darlehen), darlehen, None, lambda *_: "")])]
    teile += [Spacer(1, 3 * mm), Paragraph(escape(f"Erstellt am {zeitbasis.heute():%d.%m.%Y} mit Vermetris."), notiz)]
    doc.build(teile)
    return puffer.getvalue()
