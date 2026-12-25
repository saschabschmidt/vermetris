"""Anschreiben und nachvollziehbare Mieterabrechnung aus einer Berechnung.

Beide Schreiben gehen an den Mieter: Briefkopf, Beträge rechtsbündig, jede Angabe einmal. Umrechnungen und
Abzüge stehen gesammelt unter „Erläuterungen“, nicht als Vermerk an jeder Zeile.
"""

import re
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate, Flowable, Frame, KeepTogether, LongTable, NextPageTemplate, PageTemplate, Paragraph, Spacer, Table, TableStyle,
)

from app.models import Mietvertrag
from app.reports import stil
from app.schemas_betriebskosten import BerechnungIn, BerechnungRead, KostenzeileRead
from app.services.mietkonto import fmt_datum, fmt_euro
from app.services.vertragsparteien import namen_vertrag

NULL = Decimal("0.00")
# Ränder und Anschriftfeld eines Geschäftsbriefs (Fensterumschlag DIN lang)
LINKS, RECHTS, OBEN, UNTEN = 25 * mm, 20 * mm, 20 * mm, 22 * mm
BREITE = A4[0] - LINKS - RECHTS
ANSCHRIFT_AB, ANSCHRIFT_HOEHE = 45 * mm, 45 * mm
CO2 = "CO₂" if stil.UNICODE else "CO2"  # die Ersatzschrift Helvetica kennt keine tiefgestellte Zwei

TEXT = ParagraphStyle("Text", fontName=stil.SCHRIFT, fontSize=10, leading=14, textColor=stil.BRIEF_TEXT)
ABSATZ = ParagraphStyle("Absatz", parent=TEXT, spaceAfter=3 * mm)
KLEIN = ParagraphStyle("Klein", parent=TEXT, fontSize=8, leading=10.5, textColor=stil.BRIEF_GRAU)
ZELLE = ParagraphStyle("Zelle", parent=TEXT, fontSize=9, leading=12)
ZAHL = ParagraphStyle("Zahl", parent=ZELLE, alignment=TA_RIGHT)
ZELLE_FETT = ParagraphStyle("ZelleFett", parent=ZELLE, fontName=stil.SCHRIFT_FETT)
ZAHL_FETT = ParagraphStyle("ZahlFett", parent=ZAHL, fontName=stil.SCHRIFT_FETT)
KOPF = ParagraphStyle("Kopf", parent=ZELLE_FETT, fontSize=8, leading=10, textColor=stil.AKZENT)
KOPF_ZAHL = ParagraphStyle("KopfZahl", parent=KOPF, alignment=TA_RIGHT)
ERGEBNIS = ParagraphStyle("Ergebnis", parent=ZELLE_FETT, fontSize=11, leading=14, textColor=stil.AKZENT)
ERGEBNIS_ZAHL = ParagraphStyle("ErgebnisZahl", parent=ERGEBNIS, alignment=TA_RIGHT)
BETREFF = ParagraphStyle("Betreff", parent=TEXT, fontName=stil.SCHRIFT_FETT, fontSize=12, leading=16)
TITEL = ParagraphStyle("Titel", parent=BETREFF, fontSize=17, leading=22, textColor=stil.AKZENT, spaceAfter=4 * mm)
ABSCHNITT = ParagraphStyle("Abschnitt", parent=BETREFF, fontSize=11, leading=14, textColor=stil.AKZENT,
                           spaceBefore=7 * mm, spaceAfter=2 * mm, keepWithNext=True)
UNTERABSCHNITT = ParagraphStyle("Unterabschnitt", parent=ZELLE_FETT, spaceBefore=3 * mm, spaceAfter=1 * mm, keepWithNext=True)
ERLAEUTERUNG = ParagraphStyle("Erlaeuterung", parent=ZELLE, leading=12.5, spaceAfter=2 * mm)
ABSENDER = ParagraphStyle("Absender", parent=TEXT, fontName=stil.SCHRIFT_FETT, fontSize=13, leading=17, textColor=stil.AKZENT)


def _absatz(text: object, variante: ParagraphStyle = TEXT) -> Paragraph:
    return Paragraph(escape(str(text)).replace("\r", "").replace("\n", "<br/>"), variante)


def _euro(betrag: Decimal) -> str:
    return fmt_euro(betrag).replace("-", "−" if stil.UNICODE else "-")


def _zahl(wert: Decimal) -> str:
    return f"{wert:.2f}".replace(".", ",")


def _schluesselzahl(wert: Decimal) -> str:
    """„70“, „123,45“ oder „10.000“ statt der Rohform aus der Eingabe."""
    ganz, _, rest = f"{wert:f}".partition(".")
    rest = rest.rstrip("0")
    return f"{int(ganz):,}".replace(",", ".") + (f",{rest}" if rest else "")


def _aufzaehlung(namen: list[str]) -> str:
    return " und ".join(filter(None, (", ".join(namen[:-1]), *namen[-1:])))


def _empfaenger(anschrift: str, namen: list[str], nachnamen: list[str]) -> str:
    """Anschrift mit Namen; ergänzt die Namen nur, wenn die eingegebene Anschrift noch keine Namenszeile hat."""
    anschrift = anschrift.replace(" / ".join(namen), "\n".join(namen))
    namenszeilen = [z for z in anschrift.splitlines() if not re.search(r"\d", z)]
    if any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", z, re.IGNORECASE) for n in nachnamen if n for z in namenszeilen):
        return anschrift
    return "\n".join([*namen, anschrift])


class _MitSeitenzahl(Canvas):
    """Fußzeile „Seite x von y“; die Gesamtzahl steht erst am Ende fest."""

    fusszeile = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._seiten: list[dict] = []

    def showPage(self):
        self._seiten.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        for nummer, seite in enumerate(self._seiten, 1):
            self.__dict__.update(seite)
            self.setStrokeColor(stil.LINIE_BLAUGRAU)
            self.setLineWidth(stil.LINIE_MITTEL)
            self.line(LINKS, 15 * mm, A4[0] - RECHTS, 15 * mm)
            self.setFont(stil.SCHRIFT, 8)
            self.setFillColor(stil.BRIEF_GRAU)
            self.drawString(LINKS, 11 * mm, self.fusszeile)
            self.drawRightString(A4[0] - RECHTS, 11 * mm, f"Seite {nummer} von {len(self._seiten)}")
            super().showPage()
        super().save()


def _erzeugen(titel: str, fusszeile: str, absender: str, inhalt: list[Flowable], *, brief: bool) -> bytes:
    """Seite 1 mit Briefkopf; beim Brief beginnt der Inhalt auf Höhe des Anschriftfelds."""
    name, *anschrift = absender.replace("\r", "").split("\n")
    kopf = [_absatz(name, ABSENDER)]
    if zeile := " · ".join(z.strip() for z in anschrift if z.strip()):
        kopf.append(_absatz(zeile, KLEIN))
    hoehen = [p.wrap(BREITE, A4[1])[1] for p in kopf]
    linie = A4[1] - 14 * mm - sum(hoehen) - 2.5 * mm

    def briefkopf(canvas, _dokument) -> None:
        y = A4[1] - 14 * mm
        for p, hoehe in zip(kopf, hoehen):
            y -= hoehe
            p.drawOn(canvas, LINKS, y)
        canvas.setStrokeColor(stil.AKZENT)
        canvas.setLineWidth(1)
        canvas.line(LINKS, linie, A4[0] - RECHTS, linie)

    oben = linie - 8 * mm
    if brief:
        oben = min(linie - 4 * mm, A4[1] - ANSCHRIFT_AB)

    def rahmen(ab: float) -> Frame:
        return Frame(LINKS, UNTEN, BREITE, ab - UNTEN, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)

    buf = BytesIO()
    dokument = BaseDocTemplate(buf, pagesize=A4, title=titel, author=name)
    dokument.addPageTemplates([
        PageTemplate("erste", [rahmen(oben)], onPage=briefkopf), PageTemplate("weitere", [rahmen(A4[1] - OBEN)]),
    ])
    dokument.build([NextPageTemplate("weitere"), *inhalt],
                   canvasmaker=type("_Seiten", (_MitSeitenzahl,), {"fusszeile": fusszeile}))
    return buf.getvalue()


def _tabelle(kopf: list[str], zeilen: list[list], breiten: list[float], *, zahlen: set[int], summe: bool = False) -> LongTable:
    """Spalten in ``zahlen`` rechtsbündig, letzte Zeile bei ``summe`` hervorgehoben."""
    daten: list[list] = [[_absatz(k, KOPF_ZAHL if i in zahlen else KOPF) for i, k in enumerate(kopf)]]
    for nr, zeile in enumerate(zeilen, 1):
        fett = summe and nr == len(zeilen)
        rechts, links = (ZAHL_FETT, ZELLE_FETT) if fett else (ZAHL, ZELLE)
        daten.append([z if isinstance(z, list) else _absatz(z, rechts if i in zahlen else links) for i, z in enumerate(zeile)])
    tabelle = LongTable(daten, colWidths=[b * mm for b in breiten], repeatRows=1, splitInRow=1, hAlign="LEFT")
    format_: list[tuple] = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("VALIGN", (0, 0), (-1, 0), "BOTTOM"),
        ("BACKGROUND", (0, 0), (-1, 0), stil.FLAECHE_HELL),
        ("LINEBELOW", (0, 0), (-1, -1), stil.LINIE_DUENN, stil.LINIE_BLAUGRAU),
        ("LINEBELOW", (0, 0), (-1, 0), stil.LINIE_STARK, stil.AKZENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]
    if summe:
        format_.append(("LINEABOVE", (0, -1), (-1, -1), stil.LINIE_STARK, stil.AKZENT))
    tabelle.setStyle(TableStyle(format_))
    return tabelle


def _ergebnis(ergebnis: BerechnungRead) -> Table:
    saldoart = "Nachzahlung" if ergebnis.saldo > 0 else "Ihr Guthaben" if ergebnis.saldo < 0 else "Ausgeglichen"
    tabelle = Table([
        [_absatz("Ihr Anteil an den Betriebskosten", ZELLE), _absatz(_euro(ergebnis.kosten), ZAHL)],
        [_absatz("abzüglich Ihrer Vorauszahlungen", ZELLE), _absatz(_euro(-ergebnis.anrechnung), ZAHL)],
        [_absatz(saldoart, ERGEBNIS), _absatz(_euro(abs(ergebnis.saldo)), ERGEBNIS_ZAHL)],
    ], colWidths=[BREITE - 40 * mm, 40 * mm], hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), stil.LINIE_DUENN, stil.LINIE_BLAUGRAU),
        ("BACKGROUND", (0, 2), (-1, 2), stil.FLAECHE_HELL), ("LINEABOVE", (0, 2), (-1, 2), stil.LINIE_STARK, stil.AKZENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, 1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, 1), 3.5),
        ("TOPPADDING", (0, 2), (-1, 2), 5), ("BOTTOMPADDING", (0, 2), (-1, 2), 6),
    ]))
    return tabelle


def _angaben(paare: list[tuple[str, str]], breite: float, beschriftung: float) -> Table:
    tabelle = Table([[_absatz(k, KLEIN), _absatz(w, ZELLE)] for k, w in paare],
                    colWidths=[beschriftung * mm, breite - beschriftung * mm], hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("TOPPADDING", (0, 0), (0, -1), 2),
    ]))
    return tabelle


def _aufteilung(p: KostenzeileRead) -> list[Flowable]:
    """Vom Endbetrag der Heizkostenabrechnung zu den umlagefähigen Beträgen."""
    h = p.heizkosten
    if h is None or not (h.kaltwasser or h.nicht_umlagefaehig or h.co2_vermieter):
        return []
    abzug = h.co2_heizung + h.co2_warmwasser
    zeilen = [["Gesamtbetrag laut Heizkostenabrechnung (Anlage)", _euro(p.gesamt)]]
    if h.nicht_umlagefaehig:
        zeilen.append([f"Vom Vermieter getragen: {h.nicht_umlagefaehig_grund}", _euro(-h.nicht_umlagefaehig)])
    if abzug:
        zeilen.append([f"Vermieteranteil an den {CO2}-Kosten", _euro(-abzug)])
    if h.kaltwasser:
        zeilen.append(["Kaltwasser, als eigene Position abgerechnet", _euro(-h.kaltwasser)])
    zeilen.append(["Heizung und Warmwasser", _euro(h.heizkosten)])
    inhalt: list[Flowable] = [
        _absatz("Beträge aus der Heizkostenabrechnung", UNTERABSCHNITT),
        _tabelle(["Bestandteil", "Betrag"], zeilen, [135, 30], zahlen={1}, summe=True), Spacer(1, 2 * mm),
    ]
    if h.co2_abgezogen and h.co2_vermieter:
        inhalt.append(_absatz(f"Der Vermieteranteil an den {CO2}-Kosten von {_euro(h.co2_vermieter)} ist im Gesamtbetrag "
                              "bereits abgezogen.", ERLAEUTERUNG))
    return inhalt


def _umrechnung(p: KostenzeileRead, nutzung: str) -> list[Flowable]:
    """Verteilung auf die Mietzeit: einmal Zeitraum, Maßstab, Anlass und Rechenweg."""
    u, h = p.umrechnung, p.heizkosten
    if u is None:
        return []
    kaltwasser = h is not None and h.kaltwasser
    co2 = h.co2_heizung + h.co2_warmwasser if h is not None else NULL
    nach_tagen = "Warmwasser und Kaltwasser" if kaltwasser else "Warmwasser"
    text = (f"Die beigefügte Heizkostenabrechnung umfasst den Zeitraum {fmt_datum(p.zeitraum_von)} bis {fmt_datum(p.zeitraum_bis)}. "
            f"Sie tragen davon nur den Anteil für Ihre Mietzeit vom {nutzung}. ")
    text += ("Die Aufteilung folgt den Maßstäben des § 9b Abs. 3 der Heizkostenverordnung für den Nutzerwechsel: "
             if u.nutzerwechsel else "Aufgeteilt ist ")
    text += f"Heizung nach Gradtagszahlen, {nach_tagen} nach Tagen."
    herkunft = f"Anlass der Aufteilung: {u.grund}"
    if u.verbrauch_geschaetzt:
        herkunft += ("" if herkunft.endswith((".", "!", "?")) else ".") + " Den Verbrauch in der Anlage hat der Messdienst geschätzt."
    zeilen, summe = [], NULL
    tage = f"{u.tage} von {u.gesamttage} Tagen"
    for name, massstab, betrag, anteil in (
        ("Heizung", f"{_zahl(u.gradtage)} von {_zahl(u.gradtage_gesamt)} Promille", u.heizung, u.heizung_anteil),
        ("Warmwasser", tage, u.warmwasser, u.warmwasser_anteil),
        ("Kaltwasser", tage, h.kaltwasser if h is not None else NULL, h.kaltwasser_anteil if h is not None else NULL),
    ):
        if betrag:
            zeilen.append([name, _euro(betrag), massstab, _euro(anteil)])
            summe += anteil
    zeilen.append(["Summe", "", "", _euro(summe)])
    inhalt: list[Flowable] = [
        _absatz("Heizkosten für Ihre Mietzeit", UNTERABSCHNITT), _absatz(text, ERLAEUTERUNG), _absatz(herkunft, ERLAEUTERUNG),
        _tabelle(["Kostenteil", f"Kosten nach {CO2}-Abzug" if co2 else "Kosten laut Anlage", "Anteil Ihrer Mietzeit", "Ihr Anteil"],
                 zeilen, [45, 38, 52, 30], zahlen={1, 3}, summe=True), Spacer(1, 2 * mm),
    ]
    if h is not None and co2:
        inhalt.append(_absatz(f"Der Vermieteranteil an den {CO2}-Kosten ist im Verhältnis der Kosten abgezogen: "
                              f"Heizung {_euro(h.co2_heizung)}, Warmwasser {_euro(h.co2_warmwasser)}.", KLEIN))
    if u.heizung:
        inhalt.append(_absatz("Gradtagszahlen in Promille des Jahres: Januar 170, Februar 150, März 130, April 80, Mai 40, Juni bis August "
                              "zusammen 40, September 30, Oktober 80, November 120, Dezember 160; angefangene Monate nach Tagen.", KLEIN))
    return inhalt


def _kostentabelle(daten: BerechnungIn, ergebnis: BerechnungRead) -> LongTable:
    # berechnen() liefert je Eingabezeile genau eine Position in gleicher Reihenfolge
    positionen = [(e, p) for e, p in zip(daten.positionen, ergebnis.positionen, strict=True) if p.umlagefaehig]
    mehrere_einheiten = len({p.einheit for _, p in positionen}) > 1
    mit_tagen = any(p.umrechnung is None and p.tage != p.gesamttage for _, p in positionen)
    zeilen = []
    for eingabe, p in positionen:
        zusatz = [p.einheit] if mehrere_einheiten else []
        if (p.zeitraum_von, p.zeitraum_bis) != (daten.von, daten.bis):
            zusatz.append(f"{fmt_datum(p.zeitraum_von)} bis {fmt_datum(p.zeitraum_bis)}")
        if p.abgedeckt:
            zusatz.append(f"ohne {_euro(p.abgedeckt)}, bereits in den Kosten der WEG enthalten")

        def bezeichnung(name: str, zusatz: list[str] = zusatz) -> list[Flowable]:
            return [_absatz(name, ZELLE), *(_absatz(z, KLEIN) for z in zusatz)]

        h = p.heizkosten
        if eingabe.quelle == "messdienst":
            gesamt = "siehe Anlage"
            schluessel = "laut Heizkosten\u00adabrechnung" if p.umrechnung is None else "siehe Erläuterungen"
        else:
            gesamt, schluessel = _euro(p.gesamt), eingabe.schluessel or "direkt zugeordnet"
            if eingabe.schluessel and eingabe.zaehler is not None and eingabe.nenner is not None:
                schluessel = f"{eingabe.schluessel}\n{_schluesselzahl(eingabe.zaehler)} von {_schluesselzahl(eingabe.nenner)}"
        tage = f"{p.tage}/{p.gesamttage}" if p.umrechnung is None and p.tage != p.gesamttage else ""
        betraege = [(p.bezeichnung, p.einheitsanteil, p.mieteranteil)]
        if h is not None:
            betraege = [(p.bezeichnung, h.heizkosten, h.heizkosten_anteil)]
            if h.kaltwasser:  # eigene Betriebskostenart, auch wenn der Messdienst es mit abrechnet
                betraege.append(("Kaltwasser", h.kaltwasser, h.kaltwasser_anteil))
        for name, einheitsanteil, anteil in betraege:
            zeilen.append([bezeichnung(name), gesamt, schluessel, _euro(einheitsanteil), *([tage] if mit_tagen else []), _euro(anteil)])
    zeilen.append(["Summe", "", "", "", *([""] if mit_tagen else []), _euro(ergebnis.kosten)])
    kopf = ["Kostenart", "Gesamtkosten", "Verteilerschlüssel", "Anteil Einheit", "Tage", "Ihr Anteil"]
    breiten: list[float] = [44, 25, 36, 23, 16, 21]
    if not mit_tagen:
        del kopf[4]
        breiten = [50, 27, 38, 25, 25]
    return _tabelle(kopf, zeilen, breiten, zahlen={1, *range(3, len(kopf))}, summe=True)


def pdfs(vertrag: Mietvertrag, daten: BerechnungIn, ergebnis: BerechnungRead, datum: date, nummer: int) -> tuple[bytes, bytes]:
    namen = [n for n in namen_vertrag(vertrag, datum).split(" / ") if n]  # alle Parteien am Ausstellungstag
    nachnamen = [p.mieter.nachname for p in vertrag.parteien if p.mieter is not None]
    periode = f"{fmt_datum(daten.von)} bis {fmt_datum(daten.bis)}"
    nutzung = f"{fmt_datum(ergebnis.nutzung_von)} bis {fmt_datum(ergebnis.nutzung_bis)}"
    ganzes_jahr = (daten.von.month, daten.von.day, daten.bis.month, daten.bis.day) == (1, 1, 12, 31) and daten.von.year == daten.bis.year
    titel = f"Betriebskostenabrechnung {daten.von.year}" if ganzes_jahr else "Betriebskostenabrechnung"
    kennung = f"{vertrag.id}/{nummer}"
    fusszeile = f"{titel} · Abrechnung {kennung}"
    wohnungsnummer = (vertrag.einheit.nummer_im_haus or "").strip()
    mietobjekt = vertrag.einheit.immobilie.adresse + (f", {wohnungsnummer}" if wohnungsnummer else "")

    # Anschreiben
    ruecksendezeile = " · ".join(z.strip() for z in daten.absender.splitlines() if z.strip())
    anschriftfeld = [
        _absatz(ruecksendezeile, ParagraphStyle("Ruecksendung", parent=KLEIN, fontSize=7, leading=9, spaceAfter=2 * mm)),
        _absatz(_empfaenger(daten.empfaengeranschrift, namen, nachnamen)),
    ]
    brieffeld = Table([[anschriftfeld, _angaben([("Datum", fmt_datum(datum)), ("Abrechnung", kennung)], 55 * mm, 22)]],
                      colWidths=[85 * mm, BREITE - 85 * mm], hAlign="LEFT")
    brieffeld.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("LEFTPADDING", (1, 0), (1, 0), 25 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                   ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    hoehe = brieffeld.wrap(BREITE, A4[1])[1]
    ausgezogen = vertrag.enddatum is not None and vertrag.enddatum < datum
    if ergebnis.saldo > 0:
        zahlung = ("Bitte überweisen Sie die Nachzahlung auf das Konto, auf das Sie auch Ihre Miete "
                   + ("gezahlt haben." if ausgezogen else "zahlen."))
    elif ergebnis.saldo < 0:
        zahlung = "Ihr Guthaben wird Ihnen überwiesen" + ("." if ausgezogen else " oder mit Ihrer Miete verrechnet.")
    else:
        zahlung = "Es ist keine Zahlung erforderlich."
    schreiben: list[Flowable] = [
        brieffeld, Spacer(1, max(ANSCHRIFT_HOEHE - hoehe, 0) + 8 * mm),
        _absatz(titel, BETREFF), _absatz(f"Abrechnungszeitraum {periode}\n{mietobjekt}", ABSATZ), Spacer(1, 3 * mm),
        _absatz(f"Guten Tag {_aufzaehlung(namen)}," if namen else "Guten Tag,", ABSATZ),
        _absatz("mit diesem Schreiben erhalten Sie die Abrechnung Ihrer Betriebskosten. Zusammengefasst ergibt sich:", ABSATZ),
        _ergebnis(ergebnis), Spacer(1, 5 * mm), _absatz(zahlung, ABSATZ),
    ]
    if daten.vorschuss_neu is not None:
        schreiben.append(_absatz(
            f"Ab dem {fmt_datum(daten.vorschuss_ab)} beträgt Ihre monatliche Betriebskostenvorauszahlung "
            f"{_euro(daten.vorschuss_neu)}. Grundlage: {daten.vorschuss_grund}", ABSATZ))
    anlagen = ["Betriebskostenabrechnung", *(["Heizkostenabrechnung"] if daten.heizung == "messdienst" else [])]
    schreiben.append(KeepTogether([
        _absatz("Wie sich die einzelnen Beträge zusammensetzen, zeigt die beigefügte Abrechnung. Bei Fragen melden Sie sich gern.", ABSATZ),
        Spacer(1, 2 * mm), _absatz("Mit freundlichen Grüßen"), Spacer(1, 15 * mm), _absatz(daten.absender.splitlines()[0]),
        Spacer(1, 8 * mm), _absatz(f"Anlagen: {', '.join(anlagen)}" if len(anlagen) > 1 else f"Anlage: {anlagen[0]}", KLEIN),
    ]))

    # Abrechnung
    erlaeuterungen: list[Flowable] = []
    umlagefaehig = [p for p in ergebnis.positionen if p.umlagefaehig]
    if any(p.umrechnung is None and p.tage != p.gesamttage for p in umlagefaehig):
        erlaeuterungen.append(_absatz("Kosten für einen längeren Zeitraum als Ihre Mietzeit sind nach Tagen aufgeteilt; "
                                      "die Spalte „Tage“ nennt Ihre Miettage und die Tage des Kostenzeitraums.", ERLAEUTERUNG))
    abschnitte: tuple[Callable[[KostenzeileRead], list[Flowable]], ...] = (_aufteilung, lambda p: _umrechnung(p, nutzung))
    for p in umlagefaehig:
        for abschnitt in abschnitte:
            erlaeuterungen.extend(abschnitt(p))
    belege = "Die Belege zu dieser Abrechnung können Sie einsehen."
    if daten.heizung == "messdienst":
        belege = f"Verbrauch und {CO2}-Kosten sind in der beigefügten Heizkostenabrechnung ausgewiesen. {belege}"
    erlaeuterungen.append(_absatz(belege, ParagraphStyle("Belege", parent=ERLAEUTERUNG, spaceBefore=2 * mm)))
    abrechnung: list[Flowable] = [
        _absatz(titel, TITEL),
        _angaben([
            ("Mieter", _aufzaehlung(namen)), ("Mietobjekt", mietobjekt), ("Abrechnungszeitraum", periode),
            *([("Ihre Mietzeit", nutzung)] if nutzung != periode else []),
            ("Abrechnung vom", f"{fmt_datum(datum)}, Nr. {kennung}"),
        ], BREITE, 38),
        # ohne keepWithNext, sonst rückt eine mehrseitige Tabelle als Ganzes auf Seite 2
        _absatz("Betriebskosten", ParagraphStyle("Kosten", parent=ABSCHNITT, keepWithNext=False)), _kostentabelle(daten, ergebnis),
        KeepTogether([_absatz("Ergebnis", ABSCHNITT), _ergebnis(ergebnis)]),
        _absatz("Erläuterungen", ABSCHNITT), *erlaeuterungen,
    ]
    return (_erzeugen(f"Anschreiben zur {titel}", fusszeile, daten.absender, schreiben, brief=True),
            _erzeugen(titel, fusszeile, daten.absender, abrechnung, brief=False))
