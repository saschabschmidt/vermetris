"""Anschreiben und nachvollziehbare Mieterabrechnung aus einer Berechnung."""

from datetime import date
from decimal import Decimal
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

NULL = Decimal("0.00")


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
        h = p.heizkosten
        einheitsanteil = p.einheitsanteil if h is None else h.heizkosten
        schluessel = f"{p.schluessel}\n{zeitraum}\nAnteil {fmt_euro(einheitsanteil)}"
        if p.abgedeckt:
            schluessel += f" · WEG-Abdeckung {fmt_euro(p.abgedeckt)}"
        if p.gesamttage != p.tage and p.umrechnung is None:
            schluessel += f" · {p.tage}/{p.gesamttage} Tage"
        if p.schluessel.startswith("Mieteranteil laut"):
            gesamtkosten = "siehe Anlage"
        else:
            gesamtkosten = fmt_euro(p.gesamt if h is None else h.heizkosten)
        zeilen.append([absatz(f"{p.bezeichnung}\n{p.einheit}"), absatz(schluessel),
                       absatz(gesamtkosten), absatz(fmt_euro(p.mieteranteil if h is None else h.heizkosten_anteil))])
        if h is not None and h.kaltwasser:
            # Wasser ist eine eigene Betriebskostenart, auch wenn der Messdienst es mit abrechnet
            schluessel = f"{p.schluessel}\n{zeitraum}\nAnteil {fmt_euro(h.kaltwasser)}"
            if p.umrechnung is not None:
                schluessel += f" · {p.umrechnung.tage}/{p.umrechnung.gesamttage} Tage"
            zeilen.append([absatz(f"Kaltwasser\n{p.einheit}"), absatz(schluessel),
                           absatz(gesamtkosten if p.umrechnung is None else fmt_euro(h.kaltwasser)),
                           absatz(fmt_euro(h.kaltwasser_anteil))])
    tabellenstil = TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), hell),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.LINIE_BLAUGRAU),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ])

    def tabelle_aus(inhalt, breiten=(42, 66, 29, 27)):
        tabelle = LongTable(inhalt, colWidths=[b * mm for b in breiten], repeatRows=1, splitInRow=1)
        tabelle.setStyle(tabellenstil)
        return tabelle

    def zahl(wert):
        return f"{wert:.2f}".replace(".", ",")

    aufteilungen = []
    for p in ergebnis.positionen:
        h = p.heizkosten
        if h is None or not (h.kaltwasser or h.nicht_umlagefaehig or h.co2_vermieter):
            continue
        abzug = h.co2_heizung + h.co2_warmwasser
        rechnung = [("Gesamtbetrag laut beigefügter Heizkostenabrechnung", p.gesamt)]
        if h.nicht_umlagefaehig:
            rechnung.append((f"Trägt der Vermieter: {h.nicht_umlagefaehig_grund}", -h.nicht_umlagefaehig))
        if abzug:
            rechnung.append(("Vermieteranteil an den CO2-Kosten", -abzug))
        rechnung.append(("Umlagefähig: Heizung und Warmwasser", h.heizkosten))
        if h.kaltwasser:
            rechnung.append(("Umlagefähig: Kaltwasser", h.kaltwasser))
        aufteilungen.extend([
            absatz(f"Beträge aus der Heizkostenabrechnung ({p.einheit})", stile["Heading3"]),
            tabelle_aus([[absatz("Bestandteil"), absatz("Betrag")],
                         *([absatz(text), absatz(fmt_euro(betrag))] for text, betrag in rechnung)], (137, 27)),
            *([Spacer(1, 2 * mm), absatz(f"Der Vermieteranteil an den CO2-Kosten von {fmt_euro(h.co2_vermieter)} "
                                         "ist im Gesamtbetrag bereits abgezogen.")]
              if h.co2_abgezogen and h.co2_vermieter else []),
            Spacer(1, 5 * mm),
        ])

    umrechnungen = []
    for p in ergebnis.positionen:
        u = p.umrechnung
        if u is None:
            continue
        grundlage = ("Maßstab ist § 9b Abs. 3 der Heizkostenverordnung: Heizung nach Gradtagszahlen, Warmwasser nach Tagen."
                     if u.nutzerwechsel else "Heizung ist nach Gradtagszahlen aufgeteilt, Warmwasser nach Tagen.")
        h = p.heizkosten
        co2 = h.co2_heizung + h.co2_warmwasser if h is not None else NULL
        rechenweg = [[absatz(k) for k in ("Kostenteil", "Maßstab", "Nach CO2-Abzug" if co2 else "Laut Anlage", "Ihr Anteil")]]
        if u.heizung:
            rechenweg.append([absatz("Heizung"), absatz(f"{zahl(u.gradtage)} von {zahl(u.gradtage_gesamt)} Promille Gradtagszahlen"),
                              absatz(fmt_euro(u.heizung)), absatz(fmt_euro(u.heizung_anteil))])
        if u.warmwasser:
            rechenweg.append([absatz("Warmwasser"), absatz(f"{u.tage} von {u.gesamttage} Tagen"),
                              absatz(fmt_euro(u.warmwasser)), absatz(fmt_euro(u.warmwasser_anteil))])
        if h is not None and h.kaltwasser:
            rechenweg.append([absatz("Kaltwasser"), absatz(f"{u.tage} von {u.gesamttage} Tagen"),
                              absatz(fmt_euro(h.kaltwasser)), absatz(fmt_euro(h.kaltwasser_anteil))])
        umrechnungen.extend([
            absatz(f"Schätzung: Heizkosten auf Ihre Mietzeit umgerechnet ({p.einheit})", stile["Heading3"]),
            absatz(f"Die Heizkostenabrechnung umfasst {fmt_datum(p.zeitraum_von)} bis {fmt_datum(p.zeitraum_bis)}, "
                   f"Ihre Mietzeit {nutzung}. Für Ihre Mietzeit liegt kein verwertbarer Zählerstand vor. Grund: {u.grund}"),
            *([absatz("Den Verbrauch in der beigefügten Heizkostenabrechnung hat der Messdienst geschätzt.")]
              if u.verbrauch_geschaetzt else []),
            absatz(grundlage),
            *([absatz(f"Der Vermieteranteil an den CO2-Kosten ist im Verhältnis der Kosten abgezogen: Heizung {fmt_euro(h.co2_heizung)}, "
                      f"Warmwasser {fmt_euro(h.co2_warmwasser)}.")] if h is not None and co2 else []),
            *([absatz("Kaltwasser ist nach Tagen aufgeteilt.")] if h is not None and h.kaltwasser else []),
            Spacer(1, 2 * mm), tabelle_aus(rechenweg), Spacer(1, 2 * mm),
            absatz("Gradtagszahlen in Promille: Januar 170, Februar 150, März 130, April 80, Mai 40, Juni bis August zusammen 40, "
                   "September 30, Oktober 80, November 120, Dezember 160. Angefangene Monate zählen nach Tagen."),
            Spacer(1, 5 * mm),
        ])
    abrechnung = [
        *parteien, Spacer(1, 5 * mm),
        absatz(f"Abrechnungszeitraum {periode}"), absatz(f"Ihr Nutzungszeitraum {nutzung}"),
        absatz(f"Mietobjekt {vertrag.einheit.immobilie.adresse}"
               + (f", {wohnungsnummer}" if (wohnungsnummer := (vertrag.einheit.nummer_im_haus or "").strip()) else "")),
        Spacer(1, 5 * mm), tabelle_aus(zeilen), Spacer(1, 5 * mm), *aufteilungen, *umrechnungen,
        absatz(f"Ihr Betriebskostenanteil {fmt_euro(ergebnis.kosten)}"),
        absatz(f"Abzüglich angerechneter Vorauszahlungen {fmt_euro(ergebnis.anrechnung)}"),
        absatz(saldo, stile["Heading3"]),
        absatz("Sie können Einsicht in die Belege dieser Abrechnung verlangen."),
    ]
    if daten.heizung == "messdienst":
        ausgewiesen = "Verbrauchsverteilung" if umrechnungen else "Verbrauchsverteilung, Nutzerwechsel"
        abrechnung.append(absatz(f"{ausgewiesen} und CO2-Aufteilung sind in der Heizkostenanlage ausgewiesen."))
    return erzeugen("Anschreiben zur Betriebskostenabrechnung", schreiben), erzeugen("Betriebskostenabrechnung", abrechnung)
