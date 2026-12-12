"""Anschreiben und nachvollziehbare Mieterabrechnung aus einer Berechnung."""

from datetime import date
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from app.models import Mietvertrag
from app.schemas_betriebskosten import BerechnungIn, BerechnungRead
from app.services.mietkonto import fmt_datum, fmt_euro
from app.services.vertragsparteien import namen_vertrag
from app.reports import stil as berichtsstil


def pdfs(vertrag: Mietvertrag, daten: BerechnungIn, ergebnis: BerechnungRead, datum: date, nummer: int) -> tuple[bytes, bytes]:
    stile = getSampleStyleSheet()
    textstil = stile["BodyText"]
    hell = berichtsstil.FLAECHE_HELL
    mieter = namen_vertrag(vertrag, datum)  # alle Parteien am Ausstellungstag
    periode = f"{fmt_datum(daten.von)} bis {fmt_datum(daten.bis)}"
    nutzung = f"{fmt_datum(ergebnis.nutzung_von)} bis {fmt_datum(ergebnis.nutzung_bis)}"

    def absatz(text, variante=textstil):
        return Paragraph(escape(str(text)).replace("\n", "<br/>").replace("\r", ""), variante)

    def erzeugen(titel, inhalt):
        buf = BytesIO()
        dokument = SimpleDocTemplate(buf, pagesize=A4, leftMargin=19 * mm, rightMargin=19 * mm,
                                     topMargin=19 * mm, bottomMargin=17 * mm, title=titel)
        def seitennummer(canvas, seite):
            canvas.saveState()
            canvas.setFont(berichtsstil.SCHRIFT, 8)
            canvas.drawRightString(A4[0] - 19 * mm, 12 * mm, f"Seite {seite.page}")
            canvas.restoreState()

        dokument.build([absatz(titel, stile["Title"]), *inhalt], onFirstPage=seitennummer, onLaterPages=seitennummer)
        return buf.getvalue()

    parteien = [
        absatz(daten.absender),
        Spacer(1, 5 * mm),
        absatz(f"{mieter}\n{daten.empfaengeranschrift}"),
        absatz(f"{fmt_datum(datum)} · Abrechnung {vertrag.id}/{nummer}"),
    ]
    saldoart = "Nachforderung" if ergebnis.saldo > 0 else "Guthaben" if ergebnis.saldo < 0 else "Ausgeglichen"
    saldo = f"{saldoart} {fmt_euro(abs(ergebnis.saldo))}"
    empfang = "Anlagen: Betriebskostenabrechnung"
    if daten.heizung == "messdienst":
        empfang += " und Heizkostenabrechnung"
    schreiben = [
        *parteien, Spacer(1, 6 * mm), absatz(f"Betriebskosten für den Zeitraum {periode}", stile["Heading2"]),
        absatz("Guten Tag,"),
        absatz("die beigefügte Abrechnung enthält die Betriebskosten, Ihren Anteil und Ihre angerechneten Vorauszahlungen."),
        absatz(saldo, stile["Heading3"]),
    ]
    if daten.vorschuss_neu is not None:
        schreiben.append(absatz(
            f"Ab {fmt_datum(daten.vorschuss_ab)} beträgt die monatliche Betriebskostenvorauszahlung "
            f"{fmt_euro(daten.vorschuss_neu)}. {daten.vorschuss_grund}"
        ))
    schreiben.extend([Spacer(1, 6 * mm), absatz("Mit freundlichen Grüßen"), absatz(daten.absender), absatz(empfang)])

    kopf = ("Kostenart und Einheit", "Verteilerschlüssel und Zeitraum", "Gesamtkosten", "Ihr Anteil")
    zeilen = [[absatz(k) for k in kopf]]
    for p in ergebnis.positionen:
        if not p.umlagefaehig:
            continue
        zeitraum = f"{fmt_datum(p.zeitraum_von)} bis {fmt_datum(p.zeitraum_bis)}"
        schluessel = f"{p.schluessel}\n{zeitraum}\nAnteil {fmt_euro(p.einheitsanteil)}"
        if p.abgedeckt:
            schluessel += f" · WEG-Abdeckung {fmt_euro(p.abgedeckt)}"
        if p.gesamttage != p.tage:
            schluessel += f" · {p.tage}/{p.gesamttage} Tage"
        if p.schluessel.startswith("Mieteranteil laut"):
            gesamtkosten = "siehe Anlage"
        else:
            gesamtkosten = fmt_euro(p.gesamt)
        zeilen.append([absatz(f"{p.bezeichnung}\n{p.einheit}"), absatz(schluessel),
                       absatz(gesamtkosten), absatz(fmt_euro(p.mieteranteil))])
    tabelle = LongTable(zeilen, colWidths=[42 * mm, 66 * mm, 29 * mm, 27 * mm], repeatRows=1, splitInRow=1)
    tabelle.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), hell),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.LINIE_BLAUGRAU),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    abrechnung = [
        *parteien, Spacer(1, 5 * mm),
        absatz(f"Abrechnungszeitraum {periode}"), absatz(f"Ihr Nutzungszeitraum {nutzung}"),
        absatz(f"Mietobjekt {vertrag.einheit.immobilie.adresse}"
               + (f", {vertrag.einheit.nummer_im_haus.strip()}" if (vertrag.einheit.nummer_im_haus or "").strip() else "")),
        Spacer(1, 5 * mm), tabelle, Spacer(1, 5 * mm),
        absatz(f"Ihr Betriebskostenanteil {fmt_euro(ergebnis.kosten)}"),
        absatz(f"Abzüglich angerechneter Vorauszahlungen {fmt_euro(ergebnis.anrechnung)}"),
        absatz(saldo, stile["Heading3"]),
        absatz("Sie können Einsicht in die Belege dieser Abrechnung verlangen."),
    ]
    if daten.heizung == "messdienst":
        abrechnung.append(absatz("Verbrauchsverteilung, Nutzerwechsel und CO2-Aufteilung sind in der Heizkostenanlage ausgewiesen."))
    return erzeugen("Anschreiben zur Betriebskostenabrechnung", schreiben), erzeugen("Betriebskostenabrechnung", abrechnung)
