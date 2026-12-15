"""PDF „Werte für die Anlage V“ in der Reihenfolge des amtlichen Vordrucks (Entscheidung Z-3, 15.12.2026)."""
from __future__ import annotations

import io
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import zeitbasis
from app.reports import stil as berichtsstil
from app.services import anlage_v
from app.services.mietkonto import fmt_euro

RUNDUNGSHINWEIS = ("Der Vordruck erwartet bei den meisten Beträgen volle Euro. Die Werte stehen hier centgenau. "
                   "Üblich ist, Einnahmen zu Ihren Gunsten ab- und Werbungskosten aufzurunden; bitte mit der Steuerberatung abstimmen.")


def _e(d) -> str:
    return "—" if d is None else fmt_euro(Decimal(str(d)))


def _datum(d) -> str:
    return f"{d:%d.%m.%Y}" if d else "—"


def _allgemein(a: dict, felder: dict) -> list[list[str]]:
    zeilen = []
    allgemein = a.get("allgemein") or {}
    if a.get("adresse"):
        zeilen.append([felder["lage"].zeile, "", felder["lage"].text, a["adresse"]])
    zeichen = a.get("auswahl_aktenzeichen")
    if zeichen is None:
        zeichen = "; ".join(z["aktenzeichen"] for z in a.get("aktenzeichen") or [] if z["aktenzeichen"])
    zeilen.append([felder["aktenzeichen"].zeile, "", felder["aktenzeichen"].text, zeichen or "nicht erfasst"])
    for e in allgemein.get("erwerbe") or []:
        if "kaufvertrag" in felder:
            zeilen.append([felder["kaufvertrag"].zeile, "", felder["kaufvertrag"].text, _datum(e.get("vertragsdatum"))])
        zeilen.append([felder["angeschafft"].zeile, "", felder["angeschafft"].text, _datum(e.get("uebergang"))])
    f = felder["wohnflaeche"]
    flaeche = allgemein.get("wohnflaeche")
    zeilen.append([f.zeile, f.kz or "", f.text, "nicht vollständig erfasst" if flaeche is None
                   else f"{Decimal(str(flaeche)).quantize(Decimal('0.01'))} m²".replace(".", ",")])
    return zeilen


def pdf(a: dict) -> bytes:
    felder = anlage_v.vordruck(a["jahr"])
    werte = anlage_v.werte(a)  # ValueError ohne Formularjahr
    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Werte für die Anlage V {a['jahr']} – {a['name']}")
    st = getSampleStyleSheet()
    klein = st["BodyText"].clone("klein", fontSize=8.5, leading=11)
    winzig = st["BodyText"].clone("winzig", fontSize=7.5, leading=9.5, textColor=berichtsstil.TEXT)
    teile = [
        Paragraph(escape(f"Werte für die Anlage V {a['jahr']}"), st["Title"]),
        Paragraph(escape(a["name"] + (f" · {a['adresse']}" if a.get("adresse") and "objekte" not in a else "")), st["BodyText"]),
        Paragraph(escape(f"In der Reihenfolge des amtlichen Vordrucks „Anlage V {a['jahr']}“, erstellt am "
                         f"{zeitbasis.heute():%d.%m.%Y}. Hilfsmittel, keine Steuerberatung."), klein),
        Spacer(1, 3 * mm),
        Paragraph(escape(anlage_v.PRUEFHINWEIS), klein),
        Spacer(1, 5 * mm),
        Paragraph("Allgemeine Angaben", st["Heading4"]),
    ]
    kopf = ["Zeile", "Kz.", "Bezeichnung laut Vordruck", "Wert"]
    tab = [kopf] + [[z, k, Paragraph(escape(t), klein), Paragraph(escape(w), klein)] for z, k, t, w in _allgemein(a, felder)]
    teile.append(_tabelle(tab, [14 * mm, 12 * mm, 100 * mm, 52 * mm], rechts=False))

    teile += [Spacer(1, 5 * mm), Paragraph("Einnahmen und Werbungskosten", st["Heading4"])]
    tab = [["Zeile", "Kz.", "Bezeichnung laut Vordruck / enthaltene Posten der Aufstellung", "EUR"]]
    stark = []
    for z in werte["zeilen"]:
        text = [Paragraph(escape(z["text"]), klein)]
        if z["enthaelt"]:
            text.append(Paragraph(escape("enthält: " + "; ".join(z["enthaelt"])), winzig))
        kz = z["kz"] or ""
        if z["kz_zeile"]:
            # Wert in der Eintragungszeile, die Kennzahl steht in der Summenzeile
            tab.append([z["zeile"], "", text, _e(z["betrag"])])
            tab.append([z["kz_zeile"], kz, Paragraph(escape(z["kz_text"] or ""), klein), _e(z["betrag"])])
        else:
            tab.append([z["zeile"], kz, text, _e(z["betrag"])])
        if z["summe"]:
            stark.append(len(tab) - 1)
    teile.append(_tabelle(tab, [14 * mm, 12 * mm, 122 * mm, 30 * mm], stark=stark))

    hinweise = []
    if werte["ohne_zuordnung"]:
        hinweise.append("Ohne Zuordnung zum Vordruck und daher oben nicht enthalten: "
                        + "; ".join(f"{x['zeile']} ({_e(x['betrag'])})" for x in werte["ohne_zuordnung"])
                        + ". Bitte zuordnen bzw. mit der Steuerberatung klären.")
    if werte["pruefen"]:
        hinweise.append("Zuordnung besonders prüfen: " + "; ".join(werte["pruefen"]) + ".")
    if Decimal(str(a["einnahmen_summe"])) != werte["einnahmen"] or Decimal(str(a["werbungskosten_gesamt"])) != werte["werbungskosten"]:
        hinweise.append(f"Die Summen weichen von der Aufstellung ab (Einnahmen {_e(a['einnahmen_summe'])}, Werbungskosten "
                        f"einschließlich AfA {_e(a['werbungskosten_gesamt'])}), weil Posten ohne Zuordnung fehlen.")
    hinweise.append(RUNDUNGSHINWEIS)
    hinweise.append("Werbungskosten stehen in der Zeile „durch direkte Zuordnung ermittelt“. Kosten ohne Einheitsbezug sind "
                    "in der Aufstellung bereits nach dem gewählten Schlüssel aufgeteilt. Die Kennzahl steht in der Zeile "
                    "„Abzugsfähige Werbungskosten“ des Abschnitts.")
    hinweise += [h for h in a["hinweise"] if h.startswith("Anlage V:")]
    teile += [Spacer(1, 4 * mm), Paragraph("Hinweise", st["Heading4"])]
    teile += [Paragraph(escape("• " + h), klein) for h in hinweise]
    teile += [Spacer(1, 2 * mm), Paragraph(escape(
        "Grundlage: amtlicher Vordruck Anlage V des Formularjahres, Formular-Management-System der Bundesfinanzverwaltung. "
        "Weitere Hinweise und Einzelheiten stehen in der Aufstellung zur Anlage V."), winzig)]
    doc.build(teile)
    return puffer.getvalue()


def _tabelle(daten, breiten, rechts: bool = True, stark: list[int] | None = None) -> Table:
    t = Table(daten, colWidths=breiten, repeatRows=1)
    stil = [("FONTSIZE", (0, 0), (-1, -1), 8.5), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("FONTNAME", (0, 0), (-1, 0), berichtsstil.SCHRIFT_FETT),
            ("BACKGROUND", (0, 0), (-1, 0), berichtsstil.KOPF_HINTERGRUND),
            ("LINEBELOW", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.LINIE)]
    if rechts:
        stil.append(("ALIGN", (-1, 0), (-1, -1), "RIGHT"))
    for i in stark or []:
        stil.append(("FONTNAME", (0, i), (-1, i), berichtsstil.SCHRIFT_FETT))
        stil.append(("BACKGROUND", (0, i), (-1, i), berichtsstil.KOPF_HINTERGRUND))
    t.setStyle(TableStyle(stil))
    return t
