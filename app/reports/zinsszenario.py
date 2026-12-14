"""Zinsszenarien zum Ende der Zinsbindung als PDF."""
from __future__ import annotations

import io
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from app import zeitbasis
from app.services.zinsszenario import Ergebnis
from app.reports import stil as berichtsstil


def _geld(wert) -> str:
    if wert is None:
        return "—"
    return f"{Decimal(wert):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _prozent(wert) -> str:
    if wert is None:
        return "—"
    return f"{Decimal(wert):.2f} %".replace(".", ",")


def _zahl(wert) -> str:
    if wert is None:
        return "—"
    return f"{Decimal(wert):.2f}".replace(".", ",")


def _datum(wert: date | None) -> str:
    return f"{wert:%d.%m.%Y}" if wert else "—"


def _differenz(wert) -> str:
    if wert is None:
        return ""
    return ("+" if wert > 0 else "") + _geld(wert)


def pdf_bytes(e: Ergebnis) -> bytes:
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    puffer = io.BytesIO()
    titel = f"Zinsszenarien zum Ende der Zinsbindung – Stand {e.stichtag:%d.%m.%Y}"
    doc = SimpleDocTemplate(puffer, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=titel)
    st = getSampleStyleSheet()
    klein = st["BodyText"].clone("zs_klein", fontSize=7.5, leading=9.5)
    fett = klein.clone("zs_fett", fontName=berichtsstil.SCHRIFT_FETT)
    rechts = klein.clone("zs_rechts", alignment=2)
    fett_rechts = fett.clone("zs_fett_rechts", alignment=2)
    breite = (landscape(A4)[0] - 30 * mm) / mm
    tabellenstil = TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), berichtsstil.LINIE_STARK, berichtsstil.LINIE_KRAEFTIG),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [berichtsstil.WEISS, berichtsstil.ZEILE_WECHSEL]),
        ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ])
    p = lambda t, s=klein: Paragraph(escape(t).replace("\n", "<br/>"), s)  # noqa: E731
    szenario_koepfe = [f"bei {_prozent(z)}" for z in e.zinssaetze]

    teile = [Paragraph(escape(titel), st["Title"]),
             p(f"Annahmen: Anschlusszinsen {', '.join(_prozent(z) for z in e.zinssaetze)}; "
               f"anfängliche Tilgung {_prozent(e.tilgung)}; Ertrag aus {e.basisjahr}."),
             Spacer(1, 4 * mm), Paragraph("Anschlussraten je Darlehen", st["Heading3"])]

    kopf = ["Darlehen", "Zins fest bis", "Zins heute", "Rate heute [EUR]", "Restschuld Ende Zinsbindung [EUR]"] + \
           [f"Rate {k} [EUR]" for k in szenario_koepfe]
    daten = [[p(k, fett if i < 3 else fett_rechts) for i, k in enumerate(kopf)]]
    for z in e.darlehen:
        zeile = [p(z["bezeichnung"] + ("\n" + " ".join(z["hinweise"]) if z["hinweise"] else "")),
                 p(_datum(z["end_zinsbindung"])), p(_prozent(z["zinssatz"])), p(_geld(z["rate_heute"]), rechts),
                 p(_geld(z["restschuld_zinsbindungsende"]), rechts)]
        if z["im_szenario"]:
            zeile += [p(f"{_geld(s['rate'])}\n{_differenz(s['differenz'])}", rechts) for s in z["szenarien"]]
        else:
            zeile += [p("unverändert", rechts) for _ in e.zinssaetze]
        daten.append(zeile)
    # Szenariospalten teilen sich den Platz, der nach den festen Spalten bleibt (bis zu sechs Szenarien).
    n = max(1, len(e.zinssaetze))
    feste = [22, 16, 22, 30]
    spalte = min(24.0, (breite - 50 - sum(feste)) / n)
    feste += [spalte] * len(e.zinssaetze)
    t = Table(daten, colWidths=[(breite - sum(feste)) * mm] + [b * mm for b in feste], repeatRows=1, splitInRow=1)
    t.setStyle(tabellenstil)
    teile += [t, Spacer(1, 5 * mm), Paragraph("Kapitaldienst und Kapitaldienstdeckung (DSCR)", st["Heading3"])]

    kopf = ["Objekt", f"Ertrag {e.basisjahr} Zahlungsfluss / Nettokaltmiete [EUR]", "Kapitaldienst heute p. a. [EUR]",
            "DSCR heute"] + [f"{k}: Kapitaldienst p. a. / DSCR" for k in szenario_koepfe]
    daten = [[p(k, fett if i == 0 else fett_rechts) for i, k in enumerate(kopf)]]
    eintraege = list(e.objekte) + ([e.portfolio] if e.portfolio else [])
    for o in eintraege:
        name = o["name"] + ("\n" + " ".join(o["hinweise"]) if o["hinweise"] else "")
        zeile = [p(name, fett if o is e.portfolio else klein),
                 p(f"{_geld(o['ertrag_zahlungsfluss'])}\n{_geld(o['ertrag_kaltmiete'])}", rechts),
                 p(_geld(o["kapitaldienst_heute"]), rechts),
                 p(f"{_zahl(o['dscr_zahlungsfluss_heute'])} / {_zahl(o['dscr_kaltmiete_heute'])}", rechts)]
        zeile += [p(f"{_geld(s['kapitaldienst'])}\n{_zahl(s['dscr_zahlungsfluss'])} / {_zahl(s['dscr_kaltmiete'])}", rechts)
                  for s in o["szenarien"]]
        daten.append(zeile)
    feste = [30, 26, 20]
    spalte = min(30.0, (breite - 40 - sum(feste)) / n)
    feste += [spalte] * len(e.zinssaetze)
    t = Table(daten, colWidths=[(breite - sum(feste)) * mm] + [b * mm for b in feste], repeatRows=1, splitInRow=1)
    t.setStyle(tabellenstil)
    teile += [t, Spacer(1, 2 * mm), p("DSCR: Zahlungsfluss / Nettokaltmiete.")]
    teile += [Spacer(1, 3 * mm)] + [p(h) for h in e.hinweise]
    teile += [Spacer(1, 3 * mm), p(f"Erstellt am {zeitbasis.heute():%d.%m.%Y} mit Vermetris.")]
    doc.build(teile)
    return puffer.getvalue()
