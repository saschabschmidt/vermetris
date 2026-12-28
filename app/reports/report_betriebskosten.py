"""Anschreiben und nachvollziehbare Mieterabrechnung aus einer Berechnung.

Beide Schreiben gehen an den Mieter: Briefkopf, Beträge rechtsbündig, jede Angabe einmal. Eine Position braucht
in der Regel eine Zeile, damit rund 20 Positionen auf eine Seite passen; Rechenwege stehen als Fußnoten darunter.
"""

import re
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
from app.models_extensions import Bankkonto
from app.reports import stil
from app.schemas_betriebskosten import BerechnungIn, BerechnungRead, KostenzeileRead
from app.services.banktabellen import iban_anzeige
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
FUSSNOTE = ParagraphStyle("Fussnote", parent=KLEIN, leading=10, spaceAfter=1.2 * mm)
ZELLE = ParagraphStyle("Zelle", parent=TEXT, fontSize=8.5, leading=11)
ZAHL = ParagraphStyle("Zahl", parent=ZELLE, alignment=TA_RIGHT)
ZELLE_FETT = ParagraphStyle("ZelleFett", parent=ZELLE, fontName=stil.SCHRIFT_FETT)
ZAHL_FETT = ParagraphStyle("ZahlFett", parent=ZAHL, fontName=stil.SCHRIFT_FETT)
KOPF = ParagraphStyle("Kopf", parent=ZELLE_FETT, fontSize=8, leading=10, textColor=stil.AKZENT)
KOPF_ZAHL = ParagraphStyle("KopfZahl", parent=KOPF, alignment=TA_RIGHT)
ERGEBNIS = ParagraphStyle("Ergebnis", parent=ZELLE_FETT, fontSize=11, leading=14, textColor=stil.AKZENT)
ERGEBNIS_ZAHL = ParagraphStyle("ErgebnisZahl", parent=ERGEBNIS, alignment=TA_RIGHT)
BETREFF = ParagraphStyle("Betreff", parent=TEXT, fontName=stil.SCHRIFT_FETT, fontSize=12, leading=16)
TITEL = ParagraphStyle("Titel", parent=BETREFF, fontSize=16, leading=20, textColor=stil.AKZENT, spaceAfter=3 * mm)
ABSENDER = ParagraphStyle("Absender", parent=TEXT, fontName=stil.SCHRIFT_FETT, fontSize=13, leading=17, textColor=stil.AKZENT)


def _hochgestellt(nummer: int) -> str:
    return f'<super rise="3" size="6">{nummer}</super>'


def _absatz(text: object, variante: ParagraphStyle = TEXT, *, note: int | None = None) -> Paragraph:
    """Absatz aus reinem Text; ``note`` hängt eine hochgestellte Fußnotennummer an."""
    hochgestellt = _hochgestellt(note) if note else ""
    return Paragraph(escape(str(text)).replace("\r", "").replace("\n", "<br/>") + hochgestellt, variante)


def _euro(betrag: Decimal) -> str:
    return fmt_euro(betrag).replace("-", "−" if stil.UNICODE else "-").replace(" ", "\u00a0")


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


def _saldoart(ergebnis: BerechnungRead) -> str:
    return "Nachzahlung" if ergebnis.saldo > 0 else "Ihr Guthaben" if ergebnis.saldo < 0 else "Ausgeglichen"


def _ergebnis(ergebnis: BerechnungRead) -> Table:
    tabelle = Table([
        [_absatz("Ihr Anteil an den Betriebskosten", ZELLE), _absatz(_euro(ergebnis.kosten), ZAHL)],
        [_absatz("abzüglich Ihrer Vorauszahlungen", ZELLE), _absatz(_euro(-ergebnis.anrechnung), ZAHL)],
        [_absatz(_saldoart(ergebnis), ERGEBNIS), _absatz(_euro(abs(ergebnis.saldo)), ERGEBNIS_ZAHL)],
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


def _heizkosten_fussnote(p: KostenzeileRead) -> str:
    """Rechenweg vom Endbetrag der Heizkostenabrechnung zum Anteil des Mieters; leer ohne Abzüge und Umrechnung."""
    u, h = p.umrechnung, p.heizkosten
    saetze = []
    if h is not None:
        abzuege = []
        if h.kaltwasser:
            abzuege.append(f"Kaltwasser {_euro(h.kaltwasser)}")
        if co2 := h.co2_heizung + h.co2_warmwasser:
            teile = f" (Heizung {_euro(h.co2_heizung)}, Warmwasser {_euro(h.co2_warmwasser)})" if u is not None else ""
            abzuege.append(f"Vermieteranteil an den {CO2}-Kosten {_euro(co2)}{teile}")
        if h.nicht_umlagefaehig:
            abzuege.append(f"vom Vermieter getragene Kosten {_euro(h.nicht_umlagefaehig)} ({h.nicht_umlagefaehig_grund})")
        if abzuege:
            saetze.append(f"Gesamtbetrag laut Anlage {_euro(p.gesamt)} abzüglich {_aufzaehlung(abzuege)} = {_euro(h.heizkosten)}.")
        if h.co2_abgezogen and h.co2_vermieter:
            saetze.append(f"Der Vermieteranteil an den {CO2}-Kosten von {_euro(h.co2_vermieter)} ist im Gesamtbetrag bereits abgezogen.")
    if u is not None:
        rechnung = []
        if u.heizung:
            rechnung.append(f"Heizung {_euro(u.heizung)} × {_zahl(u.gradtage)}/{_zahl(u.gradtage_gesamt)} "
                            f"Gradtagszahlen = {_euro(u.heizung_anteil)}")
        if u.warmwasser:
            rechnung.append(f"Warmwasser {_euro(u.warmwasser)} × {u.tage}/{u.gesamttage} Tage = {_euro(u.warmwasser_anteil)}")
        massstab = " nach § 9b Abs. 3 Heizkostenverordnung" if u.nutzerwechsel else ""
        anlass = f"Anlass: {u.grund}" + ("" if u.grund.endswith((".", "!", "?")) else ".")
        if u.verbrauch_geschaetzt:
            anlass += " Den Verbrauch in der Anlage hat der Messdienst geschätzt."
        saetze.append(f"Anteil Ihrer Mietzeit am Zeitraum {fmt_datum(p.zeitraum_von)} bis {fmt_datum(p.zeitraum_bis)}{massstab}: "
                      f"{_aufzaehlung(rechnung)}. {anlass}")
        if u.heizung:
            saetze.append("Gradtagszahlen in Promille: Jan. 170, Feb. 150, März 130, April 80, Mai 40, Juni bis Aug. zusammen 40, "
                          "Sept. 30, Okt. 80, Nov. 120, Dez. 160; angefangene Monate nach Tagen.")
    return "\n".join(saetze)


def _kostentabelle(daten: BerechnungIn, ergebnis: BerechnungRead) -> tuple[LongTable, list[str]]:
    """Positionen, Summe und Ergebnis in einer Tabelle, dazu die Texte der Fußnoten 1, 2, …"""
    # berechnen() liefert je Eingabezeile genau eine Position in gleicher Reihenfolge
    positionen = [(e, p) for e, p in zip(daten.positionen, ergebnis.positionen, strict=True) if p.umlagefaehig]
    mehrere_einheiten = len({p.einheit for _, p in positionen}) > 1
    fussnoten: list[str] = []
    # Gilt für alle Kosten außer der Heizung dieselbe Mietzeit, genügt eine Fußnote statt einer Spalte „Tage“
    zeitanteile = {(p.tage, p.gesamttage) for e, p in positionen if e.quelle != "messdienst"}
    mit_tagen = len(zeitanteile) > 1
    teilzeit = next(((t, g) for t, g in zeitanteile if t != g), None) if not mit_tagen else None
    if teilzeit is not None:
        fussnoten.append(f"Anteil Einheit × {teilzeit[0]}/{teilzeit[1]} Tage Ihrer Mietzeit"
                         + (", Heizkosten gesondert." if daten.heizung == "messdienst" else "."))

    kopf = ["Kostenart", "Gesamtkosten", "Verteilerschlüssel", "Anteil Einheit", *(["Tage"] if mit_tagen else []), "Ihr Anteil"]
    breiten = [38, 24, 48, 21, 15, 19] if mit_tagen else [47, 24, 51, 22, 21]
    rechts = {1, *range(3, len(kopf))}
    zeilen: list[list] = [[_absatz(k, KOPF_ZAHL if i in rechts else KOPF, note=1 if teilzeit and i == len(kopf) - 1 else None)
                           for i, k in enumerate(kopf)]]
    for eingabe, p in positionen:
        zusatz = [p.einheit] if mehrere_einheiten else []
        if (p.zeitraum_von, p.zeitraum_bis) != (daten.von, daten.bis) and p.umrechnung is None:
            zusatz.append(f"{fmt_datum(p.zeitraum_von)} bis {fmt_datum(p.zeitraum_bis)}")
        if p.abgedeckt:
            zusatz.append(f"ohne {_euro(p.abgedeckt)}, bereits in den Kosten der WEG enthalten")
        gesamt, schluessel, tage = _euro(p.gesamt), eingabe.schluessel or "direkt zugeordnet", f"{p.tage}/{p.gesamttage}"
        if eingabe.schluessel and eingabe.zaehler is not None and eingabe.nenner is not None:
            schluessel = f"{eingabe.schluessel} {_schluesselzahl(eingabe.zaehler)}/{_schluesselzahl(eingabe.nenner)}"
        note, h, u = None, p.heizkosten, p.umrechnung
        if eingabe.quelle == "messdienst":
            gesamt, schluessel, tage = "siehe Anlage", "laut Heizkostenabrechnung" if u is None else "Gradtagszahlen, Tage", ""
            if text := _heizkosten_fussnote(p):
                fussnoten.append(text)
                note = len(fussnoten)
        betraege = [(p.bezeichnung, schluessel, p.einheitsanteil, p.mieteranteil, note)]
        if h is not None:
            betraege = [(p.bezeichnung, schluessel, h.heizkosten, h.heizkosten_anteil, note)]
            if h.kaltwasser:  # eigene Betriebskostenart, auch wenn der Messdienst es mit abrechnet
                betraege.append(("Kaltwasser", schluessel if u is None else f"{u.tage}/{u.gesamttage} Tage", h.kaltwasser, h.kaltwasser_anteil, None))
        for name, massstab, einheitsanteil, anteil, nummer in betraege:
            zeilen.append([
                [_absatz(name, ZELLE, note=nummer), *(_absatz(z, KLEIN) for z in zusatz)], _absatz(gesamt, ZAHL), _absatz(massstab, ZELLE),
                _absatz(_euro(einheitsanteil), ZAHL), *([_absatz(tage, ZAHL)] if mit_tagen else []), _absatz(_euro(anteil), ZAHL),
            ])
    leer = [""] * (len(kopf) - 3)
    for text, betrag, links, zahl in (
        ("Ihr Anteil an den Betriebskosten", ergebnis.kosten, ZELLE_FETT, ZAHL_FETT),
        ("abzüglich Ihrer Vorauszahlungen", -ergebnis.anrechnung, ZELLE, ZAHL),
        (_saldoart(ergebnis), abs(ergebnis.saldo), ERGEBNIS, ERGEBNIS_ZAHL),
    ):
        # Betrag über die letzten beiden Spalten, damit auch große Summen in eine Zeile passen
        zeilen.append([_absatz(text, links), *leer, _absatz(_euro(betrag), zahl), ""])
    tabelle = LongTable(zeilen, colWidths=[b * mm for b in breiten], repeatRows=1, splitInRow=1, hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, 0), stil.FLAECHE_HELL), ("BACKGROUND", (0, -1), (-1, -1), stil.FLAECHE_HELL),
        ("LINEBELOW", (0, 0), (-1, -2), stil.LINIE_DUENN, stil.LINIE_BLAUGRAU),
        ("LINEBELOW", (0, 0), (-1, 0), stil.LINIE_STARK, stil.AKZENT),
        ("LINEABOVE", (0, -3), (-1, -3), stil.LINIE_STARK, stil.AKZENT), ("LINEABOVE", (0, -1), (-1, -1), stil.LINIE_STARK, stil.AKZENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 1.8), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
        ("TOPPADDING", (0, -1), (-1, -1), 4), ("BOTTOMPADDING", (0, -1), (-1, -1), 5),
        ("NOSPLIT", (0, -3), (-1, -1)),
        *(("SPAN", (0, z), (-3, z)) for z in (-3, -2, -1)), *(("SPAN", (-2, z), (-1, z)) for z in (-3, -2, -1)),
    ]))
    return tabelle, fussnoten


def pdfs(vertrag: Mietvertrag, daten: BerechnungIn, ergebnis: BerechnungRead, datum: date,
         konto: Bankkonto | None = None) -> tuple[bytes, bytes]:
    """Anschreiben und Abrechnung; ``konto`` nennt bei einer Nachzahlung die IBAN, sonst verweist der Brief auf das Mietkonto."""
    namen = [n for n in namen_vertrag(vertrag, datum).split(" / ") if n]  # alle Parteien am Ausstellungstag
    nachnamen = [p.mieter.nachname for p in vertrag.parteien if p.mieter is not None]
    periode = f"{fmt_datum(daten.von)} bis {fmt_datum(daten.bis)}"
    nutzung = f"{fmt_datum(ergebnis.nutzung_von)} bis {fmt_datum(ergebnis.nutzung_bis)}"
    ganzes_jahr = (daten.von.month, daten.von.day, daten.bis.month, daten.bis.day) == (1, 1, 12, 31) and daten.von.year == daten.bis.year
    titel = f"Betriebskostenabrechnung {daten.von.year}" if ganzes_jahr else "Betriebskostenabrechnung"
    # Der Mieter kennt nur die Nummer im Haus; Bezeichnung und Vertragsnummer des Vermieters bleiben intern
    einheitstyp, hausnummer = vertrag.einheit.typ or "Einheit", (vertrag.einheit.nummer_im_haus or "").strip()
    einheit = f"{einheitstyp} {hausnummer}" if hausnummer[:1].isdigit() else hausnummer
    einheitszeile = [(einheitstyp, hausnummer)] if hausnummer else []
    adresse = vertrag.einheit.immobilie.adresse
    mietobjekt = f"{adresse}, {einheit}" if einheit else adresse
    fusszeile = f"{titel} · {mietobjekt}"

    # Anschreiben: nennt bei Ein- oder Auszug im Jahr nur die Mietzeit; beide Zeiträume stehen in der Abrechnung
    zeitraum = f"Abrechnungszeitraum {periode}" if nutzung == periode else f"Mietzeitraum {nutzung}"
    ruecksendezeile = " · ".join(z.strip() for z in daten.absender.splitlines() if z.strip())
    anschriftfeld = [
        _absatz(ruecksendezeile, ParagraphStyle("Ruecksendung", parent=KLEIN, fontSize=7, leading=9, spaceAfter=2 * mm)),
        _absatz(_empfaenger(daten.empfaengeranschrift, namen, nachnamen)),
    ]
    brieffeld = Table([[anschriftfeld, _angaben([("Datum", fmt_datum(datum)), *einheitszeile], 55 * mm, 22)]],
                      colWidths=[85 * mm, BREITE - 85 * mm], hAlign="LEFT")
    brieffeld.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("LEFTPADDING", (1, 0), (1, 0), 25 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                   ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    hoehe = brieffeld.wrap(BREITE, A4[1])[1]
    ausgezogen = vertrag.enddatum is not None and vertrag.enddatum < datum
    kontodaten: list[Flowable] = []
    if ergebnis.saldo > 0:
        frist = daten.zahlungsfrist_tage
        zahlung = "Bitte überweisen Sie die Nachzahlung "
        if frist is not None:
            zahlung += f"innerhalb von {frist} {'Tag' if frist == 1 else 'Tagen'} nach Erhalt dieses Schreibens "
        if konto is not None:
            zahlung += "auf folgendes Konto:"
            inhaber = _aufzaehlung([e.name for e in konto.inhaber])
            kontodaten = [_angaben([
                *([("Kontoinhaber", inhaber)] if inhaber else []), ("IBAN", iban_anzeige(konto.iban, voll=True) or ""),
                ("Verwendungszweck", f"{titel}, {einheit}" if einheit else titel),
            ], BREITE, 33), Spacer(1, 4 * mm)]
        else:
            zahlung += "auf das Konto, auf das Sie auch Ihre Miete " + ("gezahlt haben." if ausgezogen else "zahlen.")
    elif ergebnis.saldo < 0:
        # Mehrere Vermieter oder eine Gesellschaft schreiben in der Mehrzahl
        mehrere = re.search(r"\b(und|GbR|GmbH|mbH|UG|KG|OHG|AG)\b|&", daten.absender.splitlines()[0])
        mir, darf = ("uns", "wir den Betrag überweisen dürfen") if mehrere else ("mir", "ich den Betrag überweisen darf")
        zahlung = f"Bitte teilen Sie {mir} schriftlich mit, auf welches Konto {darf}."
    else:
        zahlung = "Es ist keine Zahlung erforderlich."
    schreiben: list[Flowable] = [
        brieffeld, Spacer(1, max(ANSCHRIFT_HOEHE - hoehe, 0) + 8 * mm),
        _absatz(titel, BETREFF), _absatz(f"{zeitraum}\n{mietobjekt}", ABSATZ), Spacer(1, 3 * mm),
        _absatz(f"Guten Tag {_aufzaehlung(namen)}," if namen else "Guten Tag,", ABSATZ),
        _absatz("mit diesem Schreiben erhalten Sie die Abrechnung Ihrer Betriebskosten. Zusammengefasst ergibt sich:", ABSATZ),
        _ergebnis(ergebnis), Spacer(1, 5 * mm), _absatz(zahlung, ABSATZ), *kontodaten,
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
    tabelle, fussnoten = _kostentabelle(daten, ergebnis)
    belege = "Die Belege zu dieser Abrechnung können Sie einsehen."
    if daten.heizung == "messdienst":
        belege = f"Anlage: Heizkostenabrechnung des Messdienstes mit Verbrauch und {CO2}-Kosten. {belege}"
    links = _angaben([("Mieter", _aufzaehlung(namen)), ("Mietobjekt", adresse), *einheitszeile], 82 * mm, 19)
    rechts = _angaben([
        ("Abrechnungszeitraum", periode), *([("Ihre Mietzeit", nutzung)] if nutzung != periode else []),
        ("Abrechnung vom", fmt_datum(datum)),
    ], BREITE - 82 * mm, 33)
    angaben = Table([[links, rechts]], colWidths=[82 * mm, BREITE - 82 * mm], hAlign="LEFT")
    angaben.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), *((seite, (0, 0), (-1, -1), 0) for seite in (
        "LEFTPADDING", "RIGHTPADDING", "TOPPADDING", "BOTTOMPADDING"))]))
    abrechnung: list[Flowable] = [
        _absatz(titel, TITEL), angaben, Spacer(1, 5 * mm), tabelle, Spacer(1, 4 * mm),
        *(Paragraph(_hochgestellt(nr) + " " + escape(text).replace("\n", "<br/>"), FUSSNOTE) for nr, text in enumerate(fussnoten, 1)),
        _absatz(belege, FUSSNOTE),
    ]
    return (_erzeugen(f"Anschreiben zur {titel}", fusszeile, daten.absender, schreiben, brief=True),
            _erzeugen(titel, fusszeile, daten.absender, abrechnung, brief=False))
