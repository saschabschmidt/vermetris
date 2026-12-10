"""Bankbericht (5.5): Portfolio-PDF und gemeinsame Bausteine für den Objektbericht.

Inhalt: Objekte mit Anschaffungskosten, Wertbasis, Restschuld und Beleihung,
Mieterträge und Cashflow des gewählten Jahres, Darlehen mit Zinsbindung und
Restschuld zum Ende der Zinsbindung, Eigentümer.
"""
from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Darlehen, Immobilie
from app.services import darlehensplan, kennzahlen
from app.services.finanzierung import beleihung, ltv_fussnote, ltv_kuerzel
from app.services.mietkonto import fmt_euro
from app.reports import stil as berichtsstil

# Tatsächlich verfügbare Satzspiegelbreite: A4 hoch mit 20 mm Rand bzw. A4 quer mit 15 mm Rand.
BREITE_HOCH_MM = (A4[0] - 40 * mm) / mm
BREITE_QUER_MM = (landscape(A4)[0] - 30 * mm) / mm

_ZELLE = ParagraphStyle("zelle", fontName=berichtsstil.SCHRIFT, fontSize=8, leading=10)


def _zelle(text: str, fett: bool = False) -> Paragraph:
    t = escape(text).replace("\n", "<br/>")
    return Paragraph(f"<b>{t}</b>" if fett else t, _ZELLE)


def _spaltenbreite_mm(kopf: str, mindest_mm: float = 0.0, size: float = 8.0) -> float:
    """Spaltenbreite, bei der das längste Kopf-Wort nicht mitten im Wort umbricht (Zell-Padding + Puffer)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    w = max(stringWidth(part, berichtsstil.SCHRIFT_FETT, size) for part in kopf.split())
    return max(mindest_mm, (w + 13) / mm)


def _geld_mm(size: float = 8.0) -> float:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    return (stringWidth("1.000.000,00 €", berichtsstil.SCHRIFT, size) + 13) / mm


def _datum_mm(size: float = 8.0) -> float:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    return (stringWidth("31.12.2030", berichtsstil.SCHRIFT, size) + 13) / mm


def _e(wert) -> str:
    return "—" if wert is None else fmt_euro(Decimal(str(wert)))


def _p(wert) -> str:
    return "—" if wert is None else f"{wert * 100:.1f} %".replace(".", ",")


def _p_ltv(wert, quelle) -> str:
    """LTV mit Kürzel der verwendeten Grundlage (E/G/B/K)."""
    if wert is None:
        return "—"
    k = ltv_kuerzel(quelle)
    return f"{wert * 100:.1f} %".replace(".", ",") + (f" ({k})" if k else "")


def _d(tag) -> str:
    return tag.strftime("%d.%m.%Y") if tag else "—"


STIL = TableStyle([
    ("FONTSIZE", (0, 0), (-1, -1), 8),
    ("BACKGROUND", (0, 0), (-1, 0), berichtsstil.KOPF_HINTERGRUND),
    ("FONTNAME", (0, 0), (-1, 0), berichtsstil.SCHRIFT_FETT),
    ("LINEBELOW", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.LINIE),
    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
])


def darlehen_tabelle(db: Session, immobilie_ids: list[int], stichtag: date, mit_objekt: bool = True,
                     verfuegbar_mm: float = BREITE_QUER_MM) -> Table | None:
    kopf = (["Objekt"] if mit_objekt else []) + ["Kreditgeber", "Ursprung", "Restschuld", "Zinssatz", "Rate", "Zinsbindung bis", "Rest Zinsbindungsende"]
    # Spaltenbreiten so wählen, dass Kopf-Wörter und Beträge/Daten nicht mitten im Wort umbrechen;
    # der Rest des Satzspiegels geht an die umbrechende Textspalte (Objekt/Kreditgeber).
    geld, datum = _geld_mm(), _datum_mm()
    feste_kopf = ["Ursprung", "Restschuld", "Zinssatz", "Rate", "Zinsbindung bis", "Rest Zinsbindungsende"]
    feste_mm = [_spaltenbreite_mm(k, m) for k, m in zip(feste_kopf, [geld, geld, 16.0, geld, datum, geld])]
    objekt_mm = 45.0 if mit_objekt else 0.0
    text_mm = verfuegbar_mm - objekt_mm - sum(feste_mm)
    col_widths = ([objekt_mm * mm] if mit_objekt else []) + [text_mm * mm] + [w * mm for w in feste_mm]
    zeilen = [[_zelle(k, fett=True) for k in kopf]]
    for d in db.query(Darlehen).filter(Darlehen.immobilie_id.in_(immobilie_ids)).order_by(Darlehen.immobilie_id, Darlehen.id):
        plan = darlehensplan.berechnen(d)
        rate_am_stichtag = (darlehensplan.berechnen(d, bis=stichtag).rate
                            if d.abgeloest_am is not None and stichtag < d.abgeloest_am else plan.rate)
        ursprung = auf_cent(d.ursprungsbetrag or 0)
        rest = darlehensplan.restschuld_zum(d, stichtag)
        bindung = d.end_zinsbindung
        abgeloest = d.abgeloest_am is not None and stichtag >= d.abgeloest_am
        rest_zb = (darlehensplan.stichtagssaldo(d, bindung, plan)
                   if bindung and (plan.quelle != "keiner" or (d.abgeloest_am is not None and bindung >= d.abgeloest_am))
                   else None)
        satz = next((z.zinssatz for z in reversed(plan.zeilen) if z.datum <= stichtag and z.zinssatz is not None), d.zinssatz)
        zeile = ([_zelle(d.immobilie.name)] if mit_objekt else []) + [
            _zelle(d.kreditgeber + (f"\nAbgelöst am {_d(d.abgeloest_am)}" if abgeloest else "")),
            _e(ursprung), _e(rest), f"{satz:.2f} %".replace(".", ",") if satz is not None else "—",
            _e(rate_am_stichtag), _d(bindung), _e(rest_zb)]
        zeilen.append(zeile)
    if len(zeilen) == 1:
        return None
    # splitInRow: extrem hohe Zellen dürfen zeilenweise auf Folgeseiten fortgesetzt werden.
    t = Table(zeilen, colWidths=col_widths, repeatRows=1, splitInRow=1)
    t.setStyle(STIL)
    return t


def portfolio_pdf(db: Session, jahr: int, stichtag: date) -> bytes:
    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Portfoliobericht {jahr}")
    st = getSampleStyleSheet()
    klein = st["BodyText"].clone("klein", fontSize=8, leading=10)
    k = kennzahlen.portfolio(db, jahr, stichtag)
    teile = [Paragraph(escape(f"Portfoliobericht – Stand {stichtag:%d.%m.%Y}"), st["Title"]),
             Paragraph(escape(f"Mieterträge und Cashflow für {jahr}{'' if k['objekte'] and all(o['vollstaendiges_jahr'] for o in k['objekte']) else ' (bis heute)'}; Restschuld und Beleihung zum Stichtag."), klein),
             Spacer(1, 4 * mm)]
    kopf_objekte = ["Objekt", "Anschaffungskosten", "Wertbasis (LTV)", "Restschuld", "LTV", "Soll-Kaltmiete", "Cashflow", "DSCR", "Nettorendite"]
    zeilen = [[_zelle(k, fett=True) for k in kopf_objekte]]
    geld = _geld_mm()
    spalten_mm = [_spaltenbreite_mm(k, geld) for k in kopf_objekte]
    spalten_mm[0] += BREITE_QUER_MM - sum(spalten_mm)  # Textspalte Objekt bekommt den Rest
    rest_summe = ltv_summe_basis = Decimal(0)
    restschuld_vollstaendig = True
    ltv_quellen: set[str] = set()
    grundlagen: list[tuple[str, str]] = []  # verwendete Faktoren/Grundlagen je Objekt aus ltv_details
    for o in k["objekte"]:
        immo = db.get(Immobilie, o["immobilie_id"])
        b = beleihung(db, o["immobilie_id"], stichtag)
        rest_summe += b.restschuld
        restschuld_vollstaendig &= b.restschuld_vollstaendig
        ltv_summe_basis += b.ltv_basis or 0
        if b.ltv_quelle:
            ltv_quellen.add(b.ltv_quelle)
        g = b.ltv_details.get("text") if isinstance(b.ltv_details, dict) else None
        if g:
            grundlagen.append((immo.name, g))
        # neben dem LTV steht die LTV-Wertbasis (ltv_basis), nicht die alte wert_basis.
        zeilen.append([Paragraph(escape(f"{immo.name}<br/>{immo.adresse}").replace("&lt;br/&gt;", "<br/>"), klein), _e(o["anschaffungskosten"]), _e(b.ltv_basis),
                       _e(b.restschuld_anzeige), _p_ltv(b.ltv, b.ltv_quelle), _e(o["soll_kaltmiete"]), _e(o["cashflow"]), f"{o['dscr']:.2f}".replace(".", ",") if o["dscr"] is not None else "—", _p(o["nettorendite"])])
    s = k["summe"]
    ltv_summe = float(rest_summe / ltv_summe_basis) if ltv_summe_basis > 0 and restschuld_vollstaendig else None
    k_summe = ltv_quellen.pop() if len(ltv_quellen) == 1 else None
    zeilen.append(["Summe", _e(s["anschaffungskosten"]), _e(ltv_summe_basis), _e(rest_summe if restschuld_vollstaendig else None), _p_ltv(ltv_summe, k_summe),
                   _e(s["soll_kaltmiete"]), _e(s["cashflow"]), f"{s['dscr']:.2f}".replace(".", ",") if s["dscr"] is not None else "—", _p(s["nettorendite"])])
    t = Table(zeilen, colWidths=[w * mm for w in spalten_mm], repeatRows=1, splitInRow=1)
    t.setStyle(STIL)
    t.setStyle(TableStyle([("FONTNAME", (0, -1), (-1, -1), berichtsstil.SCHRIFT_FETT)]))
    ueberschrift = st["Heading3"].clone("Heading3MitTabelle", keepWithNext=True)
    teile += [Paragraph("Objekte", ueberschrift), t]
    for name, g in grundlagen:
        teile.append(Paragraph(escape(f"Grundlage {name}: {g}"), klein))
    teile.append(Spacer(1, 5 * mm))
    from app.reports import diagramme

    halb = (BREITE_QUER_MM - 8) / 2
    # Dieselbe Objektmenge wie die Summenzeile „Restschuld“ und „Wertbasis“ der Tabelle
    verlauf = diagramme.daten_restschuld(db, [o["immobilie_id"] for o in k["objekte"]], stichtag)
    bilder = [diagramme.ertrag_kapitaldienst(diagramme.daten_ertrag(db, None, jahr, stichtag, {jahr: k["summe"]}), halb),
              diagramme.restschuld_verlauf(verlauf, float(ltv_summe_basis) if ltv_summe_basis else None, halb)]
    bilder = [x for x in bilder if x is not None]
    if bilder:
        zelle = [bilder[0], ""] + bilder[1:]
        raster = Table([zelle], colWidths=[halb * mm, 8 * mm, halb * mm][:len(zelle)], hAlign="LEFT")
        raster.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                    ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        teile += [Paragraph("Entwicklung", ueberschrift), raster]
        teile += [Paragraph(escape(h), klein) for h in verlauf["hinweise"]]
        teile.append(Spacer(1, 5 * mm))
    dt = darlehen_tabelle(db, [o["immobilie_id"] for o in k["objekte"]], stichtag)
    teile += [Paragraph("Darlehen", ueberschrift), dt if dt is not None else Paragraph("Keine Darlehen erfasst.", klein), Spacer(1, 4 * mm)]
    # Banktabellen (30.11.2026): alle Einheiten, IBAN gekürzt, keine Hauszusammenfassung.
    from app.reports.banktabellen import pdf_teile
    from app.services.banktabellen import berechnen as banktabellen

    teile += pdf_teile(banktabellen(db, stichtag), st)
    teile.append(Paragraph(escape("DSCR = (Einnahmen − nicht umlagefähige Bewirtschaftungskosten) / (Zinsen + Tilgung). "
                                  "Nettorendite = (Soll-Kaltmiete − Bewirtschaftungskosten) / Anschaffungskosten inkl. Nebenkosten. "
                                  "Erstellt mit Vermetris; Angaben ohne Gewähr.").replace("−", "-"), klein))
    teile.append(Paragraph(escape(ltv_fussnote(db)), klein))
    doc.build(teile)
    return puffer.getvalue()
