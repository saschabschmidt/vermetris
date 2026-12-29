"""Zinsbescheinigung für private Darlehen als PDF.

Gestaltet wie die Betriebskostenabrechnung (app/reports/brief.py). Jede Angabe steht einmal, die Summen stehen in der
Zahlungsliste; so passt ein Jahr mit monatlichen Raten auf eine Seite.
Die Bescheinigung bescheinigt Fakten; sie enthält keine Aussage zum anzuwendenden Steuersatz.
Offene Hinweise aus der Auswertung erscheinen nicht im PDF (sie werden vorher in der Oberfläche
angezeigt, mit der Frage „Trotzdem erstellen?“).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, HRFlowable, KeepTogether, LongTable, Spacer, Table, TableStyle

from app.reports import stil
from app.reports.brief import (
    ABSATZ, BREITE, ERGEBNIS, ERGEBNIS_ZAHL, KLEIN, KOPF, KOPF_ZAHL, TITEL, ZAHL, ZAHL_FETT, ZELLE, ZELLE_FETT,
    absatz, angaben, anschriftfeld, erzeugen, euro,
)
from app.services.mietkonto import fmt_datum
from app.services.zinsbescheinigung import HINWEIS_STEUERABZUG, QUELLEN_TEXT

GEPFLEGT = QUELLEN_TEXT["keiner"]
ABSCHNITT = ParagraphStyle("Abschnitt", parent=ZELLE_FETT, fontSize=10, leading=13, textColor=stil.AKZENT, spaceAfter=1.5 * mm)


def _eur(wert: float | None) -> str:
    return euro(Decimal(str(wert))) if wert is not None else "–"


def _restschuld(daten: dict) -> list[tuple[str, str]]:
    """Restschuld zu den Stichtagen; ohne Plan ist nur ein Stand ohne Datum bekannt, der keinem Stichtag zugeschrieben wird."""
    jahr, beginn, ende = daten["jahr"], daten["restschuld_01_01"], daten["restschuld_31_12"]
    if beginn["quelle"] == GEPFLEGT:
        zeilen = [("Restschuld, zuletzt erfasst", _eur(beginn["wert"]))] if beginn["wert"] is not None else []
        if ende["wert"] != beginn["wert"]:  # abgelöst: der Stand am Jahresende steht fest
            zeilen.append((f"Restschuld 31.12.{jahr}", _eur(ende["wert"])))
        return zeilen
    return [(f"Restschuld 01.01.{jahr}", f"{_eur(beginn['wert'])} ({beginn['quelle']})"),
            (f"Restschuld 31.12.{jahr}", f"{_eur(ende['wert'])} ({ende['quelle']})")]


def _zinsen(daten: dict) -> Table:
    """Hervorgehobene Zeile mit dem Betrag, um den es geht."""
    tabelle = Table([[absatz(f"Gezahlte Zinsen {daten['jahr']}", ERGEBNIS), absatz(_eur(daten["summe_zinsen"]), ERGEBNIS_ZAHL)]],
                    colWidths=[BREITE - 45 * mm, 45 * mm], hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), stil.FLAECHE_HELL), ("LINEABOVE", (0, 0), (-1, 0), stil.LINIE_STARK, stil.AKZENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return tabelle


def _darlehen(daten: dict) -> Table:
    links_breite = 90 * mm
    zinssatz = f"{daten['zinssatz']:.2f}".replace(".", ",") + " % p. a." if daten.get("zinssatz") is not None else "–"
    links = angaben([
        ("Objekt", daten["objekt"]["adresse"] or daten["objekt"]["name"]),
        *([("Vertrag vom", fmt_datum(daten["vertragsdatum"]))] if daten.get("vertragsdatum") else []),
        ("Darlehensbetrag", _eur(daten["darlehensbetrag"])),
    ], links_breite, 26)
    rechts = angaben([("Zinssatz", zinssatz), *_restschuld(daten)], BREITE - links_breite, 36)
    tabelle = Table([[links, rechts]], colWidths=[links_breite, BREITE - links_breite], hAlign="LEFT")
    tabelle.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), *((seite, (0, 0), (-1, -1), 0) for seite in (
        "LEFTPADDING", "RIGHTPADDING", "TOPPADDING", "BOTTOMPADDING"))]))
    return tabelle


def _zahlungen(daten: dict) -> LongTable:
    kopf = ("Datum", "Zahlung", "davon Zinsen", "davon Tilgung")
    zeilen = [[absatz(k, KOPF_ZAHL if i else KOPF) for i, k in enumerate(kopf)]]
    for z in daten["zahlungen"]:
        zeilen.append([absatz(fmt_datum(z["datum"]), ZELLE), *(absatz(_eur(z[feld]), ZAHL) for feld in ("betrag", "zinsen", "tilgung"))])
    zeilen.append([absatz(f"Summe {daten['jahr']}", ZELLE_FETT),
                   *(absatz(_eur(daten[feld]), ZAHL_FETT) for feld in ("summe_zahlungen", "summe_zinsen", "summe_tilgung"))])
    tabelle = LongTable(zeilen, colWidths=[36 * mm, *[(BREITE - 36 * mm) / 3] * 3], repeatRows=1, hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), stil.FLAECHE_HELL),
        ("LINEBELOW", (0, 0), (-1, -2), stil.LINIE_DUENN, stil.LINIE_BLAUGRAU),
        ("LINEBELOW", (0, 0), (-1, 0), stil.LINIE_STARK, stil.AKZENT), ("LINEABOVE", (0, -1), (-1, -1), stil.LINIE_STARK, stil.AKZENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ("NOSPLIT", (0, -2), (-1, -1)),
    ]))
    return tabelle


def pdf(daten: dict, datum: date) -> bytes:
    """PDF der Zinsbescheinigung aus der Auswertung (app.services.zinsbescheinigung)."""
    jahr, nehmer, geber = daten["jahr"], daten["darlehensnehmer"], daten["darlehensgeber"]
    titel = f"Bescheinigung über gezahlte Darlehenszinsen {jahr}"
    absender = "\n".join(filter(None, (nehmer["name"] or "Darlehensnehmer", nehmer.get("anschrift"))))
    anschrift = geber.get("anschrift") or ""
    empfaenger = anschrift if geber["name"] in anschrift else "\n".join(filter(None, (geber["name"], anschrift)))

    inhalt: list[Flowable] = [
        anschriftfeld(absender, empfaenger, datum), absatz(titel, TITEL),
        absatz(f"Hiermit wird bescheinigt: Im Jahr {jahr} wurden für das unten genannte Darlehen von {nehmer['name'] or '–'} (Darlehensnehmer) "
               f"an {geber['name']} (Darlehensgeber) folgende Zinsen gezahlt.", ABSATZ),
        _zinsen(daten), Spacer(1, 4 * mm),
        absatz("Darlehen", ABSCHNITT), _darlehen(daten), Spacer(1, 4 * mm),
        absatz(f"Zahlungen im Jahr {jahr}", ABSCHNITT),
        _zahlungen(daten) if daten["zahlungen"] else absatz(f"Keine Zahlungen im Jahr {jahr} erfasst.", ZELLE),
        Spacer(1, 4 * mm),
        KeepTogether([
            absatz(HINWEIS_STEUERABZUG, ZELLE), Spacer(1, 13 * mm),
            HRFlowable(width=70 * mm, thickness=stil.LINIE_MITTEL, color=stil.BRIEF_TEXT, hAlign="LEFT", spaceBefore=0, spaceAfter=1 * mm),
            absatz("Unterschrift Darlehensnehmer", KLEIN),
        ]),
    ]
    return erzeugen(titel, titel, absender, inhalt, brief=True)
