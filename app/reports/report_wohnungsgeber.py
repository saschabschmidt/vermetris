"""Wohnungsgeberbestätigung nach § 19 BMG als PDF zum Ausdrucken und Unterschreiben.

Das Gesetz verlangt gegenüber dem Mieter die Schriftform. Ort, Datum und Unterschrift bleiben deshalb
frei; so lässt sich das Blatt auch schon vor dem Einzug vorbereiten und erst danach unterschreiben.
"""
from __future__ import annotations

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, KeepTogether, Spacer, Table, TableStyle

from app.reports import stil
from app.reports.brief import ABSATZ, BREITE, KLEIN, TEXT, TITEL, absatz, erzeugen
from app.schemas_wohnungsgeber import WohnungsgeberEingabe
from app.services.mietkonto import fmt_datum

NAME = "Wohnungsgeberbestätigung"


def _angaben(d: WohnungsgeberEingabe) -> Table:
    geber = f"{d.wohnungsgeber}\n{d.wohnungsgeber_anschrift}"
    paare = [
        ("Anschrift der Wohnung", "\n".join(filter(None, (d.wohnung, d.lage)))),
        ("Tag des Einzugs", fmt_datum(d.einzug)),
        ("Eingezogene Person" if len(d.personen) == 1 else "Eingezogene Personen", "\n".join(d.personen)),
        *([("Wohnungsgeber", geber), ("Eigentümer der Wohnung", d.eigentuemer)] if d.eigentuemer
          else [("Wohnungsgeber und Eigentümer der Wohnung", geber)]),
    ]
    tabelle = Table([[absatz(k, KLEIN), absatz(w, TEXT)] for k, w in paare], colWidths=[50 * mm, BREITE - 50 * mm], hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEABOVE", (0, 0), (-1, 0), stil.LINIE_STARK, stil.AKZENT),
        ("LINEBELOW", (0, 0), (-1, -1), stil.LINIE_DUENN, stil.LINIE_BLAUGRAU),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (0, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return tabelle


def _unterschrift() -> Table:
    luecke = 10 * mm
    breite = (BREITE - luecke) / 2
    tabelle = Table([[absatz("Ort, Datum", KLEIN), "", absatz("Unterschrift des Wohnungsgebers oder der beauftragten Person", KLEIN)]],
                    colWidths=[breite, luecke, breite], hAlign="LEFT")
    tabelle.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        *(("LINEABOVE", (spalte, 0), (spalte, 0), stil.LINIE_MITTEL, stil.BRIEF_TEXT) for spalte in (0, 2)),
    ]))
    return tabelle


def pdf(d: WohnungsgeberEingabe) -> bytes:
    wer = "der unten genannten Person" if len(d.personen) == 1 else "der unten genannten Personen"
    inhalt: list[Flowable] = [
        absatz(NAME, TITEL),
        absatz("nach § 19 des Bundesmeldegesetzes (BMG) zur Vorlage bei der Meldebehörde", KLEIN), Spacer(1, 6 * mm),
        absatz(f"Hiermit wird der Einzug {wer} in die folgende Wohnung bestätigt.", ABSATZ), Spacer(1, 2 * mm),
        _angaben(d), KeepTogether([Spacer(1, 24 * mm), _unterschrift()]),
    ]
    absender = f"{d.wohnungsgeber}\n{d.wohnungsgeber_anschrift}"
    return erzeugen(NAME, NAME, absender, inhalt, brief=False)
