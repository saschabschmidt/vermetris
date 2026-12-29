"""Anschreiben und nachvollziehbare Mieterabrechnung aus einer Berechnung.

Beide Schreiben gehen an den Mieter: Briefkopf, Beträge rechtsbündig, jede Angabe einmal. Eine Position braucht
in der Regel eine Zeile, damit rund 20 Positionen auf eine Seite passen; Rechenwege stehen als Fußnoten darunter.
"""

import re
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, LongTable, Paragraph, Spacer, Table, TableStyle

from app.models import Mietvertrag
from app.models_extensions import Bankkonto
from app.reports import stil
from app.reports.brief import (
    ABSATZ, BETREFF, BREITE, ERGEBNIS, ERGEBNIS_ZAHL, FUSSNOTE, KLEIN, KOPF, KOPF_ZAHL, TITEL, ZAHL, ZAHL_FETT, ZELLE, ZELLE_FETT,
    absatz, angaben, anschriftfeld, erzeugen, euro, hochgestellt,
)
from app.schemas_betriebskosten import BerechnungIn, BerechnungRead, KostenzeileRead
from app.services.banktabellen import iban_anzeige
from app.services.mietkonto import fmt_datum
from app.services.vertragsparteien import namen_vertrag

NULL = Decimal("0.00")
CO2 = "CO₂" if stil.UNICODE else "CO2"  # die Ersatzschrift Helvetica kennt keine tiefgestellte Zwei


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


def _saldoart(ergebnis: BerechnungRead) -> str:
    return "Nachzahlung" if ergebnis.saldo > 0 else "Ihr Guthaben" if ergebnis.saldo < 0 else "Ausgeglichen"


def _ergebnis(ergebnis: BerechnungRead) -> Table:
    tabelle = Table([
        [absatz("Ihr Anteil an den Betriebskosten", ZELLE), absatz(euro(ergebnis.kosten), ZAHL)],
        [absatz("abzüglich Ihrer Vorauszahlungen", ZELLE), absatz(euro(-ergebnis.anrechnung), ZAHL)],
        [absatz(_saldoart(ergebnis), ERGEBNIS), absatz(euro(abs(ergebnis.saldo)), ERGEBNIS_ZAHL)],
    ], colWidths=[BREITE - 40 * mm, 40 * mm], hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), stil.LINIE_DUENN, stil.LINIE_BLAUGRAU),
        ("BACKGROUND", (0, 2), (-1, 2), stil.FLAECHE_HELL), ("LINEABOVE", (0, 2), (-1, 2), stil.LINIE_STARK, stil.AKZENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, 1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, 1), 3.5),
        ("TOPPADDING", (0, 2), (-1, 2), 5), ("BOTTOMPADDING", (0, 2), (-1, 2), 6),
    ]))
    return tabelle


def _heizkosten_fussnote(p: KostenzeileRead) -> str:
    """Rechenweg vom Endbetrag der Heizkostenabrechnung zum Anteil des Mieters; leer ohne Abzüge und Umrechnung."""
    u, h = p.umrechnung, p.heizkosten
    saetze = []
    if h is not None:
        abzuege = []
        if h.kaltwasser:
            abzuege.append(f"Kaltwasser {euro(h.kaltwasser)}")
        if co2 := h.co2_heizung + h.co2_warmwasser:
            teile = f" (Heizung {euro(h.co2_heizung)}, Warmwasser {euro(h.co2_warmwasser)})" if u is not None else ""
            abzuege.append(f"Vermieteranteil an den {CO2}-Kosten {euro(co2)}{teile}")
        if h.nicht_umlagefaehig:
            abzuege.append(f"vom Vermieter getragene Kosten {euro(h.nicht_umlagefaehig)} ({h.nicht_umlagefaehig_grund})")
        if abzuege:
            saetze.append(f"Gesamtbetrag laut Anlage {euro(p.gesamt)} abzüglich {_aufzaehlung(abzuege)} = {euro(h.heizkosten)}.")
        if h.co2_abgezogen and h.co2_vermieter:
            saetze.append(f"Der Vermieteranteil an den {CO2}-Kosten von {euro(h.co2_vermieter)} ist im Gesamtbetrag bereits abgezogen.")
    if u is not None:
        rechnung = []
        if u.heizung:
            rechnung.append(f"Heizung {euro(u.heizung)} × {_zahl(u.gradtage)}/{_zahl(u.gradtage_gesamt)} "
                            f"Gradtagszahlen = {euro(u.heizung_anteil)}")
        if u.warmwasser:
            rechnung.append(f"Warmwasser {euro(u.warmwasser)} × {u.tage}/{u.gesamttage} Tage = {euro(u.warmwasser_anteil)}")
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
    zeilen: list[list] = [[absatz(k, KOPF_ZAHL if i in rechts else KOPF, note=1 if teilzeit and i == len(kopf) - 1 else None)
                           for i, k in enumerate(kopf)]]
    for eingabe, p in positionen:
        zusatz = [p.einheit] if mehrere_einheiten else []
        if (p.zeitraum_von, p.zeitraum_bis) != (daten.von, daten.bis) and p.umrechnung is None:
            zusatz.append(f"{fmt_datum(p.zeitraum_von)} bis {fmt_datum(p.zeitraum_bis)}")
        if p.abgedeckt:
            zusatz.append(f"ohne {euro(p.abgedeckt)}, bereits in den Kosten der WEG enthalten")
        gesamt, schluessel, tage = euro(p.gesamt), eingabe.schluessel or "direkt zugeordnet", f"{p.tage}/{p.gesamttage}"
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
                [absatz(name, ZELLE, note=nummer), *(absatz(z, KLEIN) for z in zusatz)], absatz(gesamt, ZAHL), absatz(massstab, ZELLE),
                absatz(euro(einheitsanteil), ZAHL), *([absatz(tage, ZAHL)] if mit_tagen else []), absatz(euro(anteil), ZAHL),
            ])
    leer = [""] * (len(kopf) - 3)
    for text, betrag, links, zahl in (
        ("Ihr Anteil an den Betriebskosten", ergebnis.kosten, ZELLE_FETT, ZAHL_FETT),
        ("abzüglich Ihrer Vorauszahlungen", -ergebnis.anrechnung, ZELLE, ZAHL),
        (_saldoart(ergebnis), abs(ergebnis.saldo), ERGEBNIS, ERGEBNIS_ZAHL),
    ):
        # Betrag über die letzten beiden Spalten, damit auch große Summen in eine Zeile passen
        zeilen.append([absatz(text, links), *leer, absatz(euro(betrag), zahl), ""])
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
    brieffeld = anschriftfeld(daten.absender, _empfaenger(daten.empfaengeranschrift, namen, nachnamen), datum, einheitszeile)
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
            kontodaten = [angaben([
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
        brieffeld, Spacer(1, 8 * mm),
        absatz(titel, BETREFF), absatz(f"{zeitraum}\n{mietobjekt}", ABSATZ), Spacer(1, 3 * mm),
        absatz(f"Guten Tag {_aufzaehlung(namen)}," if namen else "Guten Tag,", ABSATZ),
        absatz("mit diesem Schreiben erhalten Sie die Abrechnung Ihrer Betriebskosten. Zusammengefasst ergibt sich:", ABSATZ),
        _ergebnis(ergebnis), Spacer(1, 5 * mm), absatz(zahlung, ABSATZ), *kontodaten,
    ]
    if daten.vorschuss_neu is not None:
        schreiben.append(absatz(
            f"Ab dem {fmt_datum(daten.vorschuss_ab)} beträgt Ihre monatliche Betriebskostenvorauszahlung "
            f"{euro(daten.vorschuss_neu)}. Grundlage: {daten.vorschuss_grund}", ABSATZ))
    anlagen = ["Betriebskostenabrechnung", *(["Heizkostenabrechnung"] if daten.heizung == "messdienst" else [])]
    schreiben.append(KeepTogether([
        absatz("Wie sich die einzelnen Beträge zusammensetzen, zeigt die beigefügte Abrechnung. Bei Fragen melden Sie sich gern.", ABSATZ),
        Spacer(1, 2 * mm), absatz("Mit freundlichen Grüßen"), Spacer(1, 15 * mm), absatz(daten.absender.splitlines()[0]),
        Spacer(1, 8 * mm), absatz(f"Anlagen: {', '.join(anlagen)}" if len(anlagen) > 1 else f"Anlage: {anlagen[0]}", KLEIN),
    ]))

    # Abrechnung
    tabelle, fussnoten = _kostentabelle(daten, ergebnis)
    belege = "Die Belege zu dieser Abrechnung können Sie einsehen."
    if daten.heizung == "messdienst":
        belege = f"Anlage: Heizkostenabrechnung des Messdienstes mit Verbrauch und {CO2}-Kosten. {belege}"
    links = angaben([("Mieter", _aufzaehlung(namen)), ("Mietobjekt", adresse), *einheitszeile], 82 * mm, 19)
    rechts = angaben([
        ("Abrechnungszeitraum", periode), *([("Ihre Mietzeit", nutzung)] if nutzung != periode else []),
        ("Abrechnung vom", fmt_datum(datum)),
    ], BREITE - 82 * mm, 33)
    kopfangaben = Table([[links, rechts]], colWidths=[82 * mm, BREITE - 82 * mm], hAlign="LEFT")
    kopfangaben.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), *((seite, (0, 0), (-1, -1), 0) for seite in (
        "LEFTPADDING", "RIGHTPADDING", "TOPPADDING", "BOTTOMPADDING"))]))
    abrechnung: list[Flowable] = [
        absatz(titel, TITEL), kopfangaben, Spacer(1, 5 * mm), tabelle, Spacer(1, 4 * mm),
        *(Paragraph(hochgestellt(nr) + " " + escape(text).replace("\n", "<br/>"), FUSSNOTE) for nr, text in enumerate(fussnoten, 1)),
        absatz(belege, FUSSNOTE),
    ]
    return (erzeugen(f"Anschreiben zur {titel}", fusszeile, daten.absender, schreiben, brief=True),
            erzeugen(titel, fusszeile, daten.absender, abrechnung, brief=False))
