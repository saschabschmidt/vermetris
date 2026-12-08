"""Haltefrist für private Veräußerungsgeschäfte (§ 23 Abs. 1 Satz 1 Nr. 1 EStG) je Erwerb.

Vermetris zeigt die Frist nur als Hinweis an und trifft keine steuerliche
Entscheidung. Maßgeblich ist das Datum des schuldrechtlichen Vertrags
(notarielle Beurkundung), nicht der Übergang von Nutzen und Lasten.

- Art „kauf“: Anschaffung = vertragsdatum; fehlt es, vorläufig datum.
- Art „erbschaft“/„schenkung“: unentgeltlicher Erwerb; dem Rechtsnachfolger
  wird die Anschaffung des Rechtsvorgängers zugerechnet (§ 23 Abs. 1 Satz 3 EStG).
- Art „neubau“: maßgeblich ist die Anschaffung des Grundstücks.
- Die Frist endet nach §§ 187, 188 BGB mit Ablauf des Tages, der durch seine
  Zahl dem Anschaffungstag entspricht, zehn Jahre später; gibt es diesen Tag
  im Monat nicht (29.02.), endet sie am letzten Tag des Monats.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

HALTEFRIST_JAHRE = 10

UNENTGELTLICH = ("erbschaft", "schenkung")

HINWEIS_STEUER = (
    "Eine Veräußerung innerhalb der Frist kann ein steuerpflichtiges privates "
    "Veräußerungsgeschäft sein, außer bei Nutzung zu eigenen Wohnzwecken im Zeitraum "
    "zwischen Anschaffung und Veräußerung oder im Jahr der Veräußerung und den beiden "
    "vorangegangenen Jahren. Maßgeblich sind die notariellen Verträge. Dies ist keine "
    "Steuerberatung."
)


@dataclass
class HaltefristErgebnis:
    anschaffung_am: Optional[date]
    quelle: str  # vertragsdatum | erwerbsdatum | vorgaenger | keine
    frist_endet_am: Optional[date]
    ausserhalb_ab: Optional[date]  # Folgetag des Fristendes
    status: str  # laeuft | abgelaufen | unbekannt
    restmonate: Optional[int]  # volle Monate bis Fristende; None bei unbekannt
    hinweise: list[str] = field(default_factory=list)


def frist_ende(anschaffung: date) -> date:
    """Fristende nach §§ 187, 188 BGB: derselbe Kalendertag zehn Jahre später;
    existiert der Tag nicht (29.02.), der letzte Tag des Monats."""
    jahr = anschaffung.year + HALTEFRIST_JAHRE
    try:
        return date(jahr, anschaffung.month, anschaffung.day)
    except ValueError:
        if anschaffung.month == 12:
            return date(jahr, 12, 31)
        return date(jahr, anschaffung.month + 1, 1) - timedelta(days=1)


def restmonate_berechnen(heute: date, frist_endet_am: date) -> int:
    """Volle Monate zwischen heute und Fristende (am Fristende selbst 0)."""
    monate = (frist_endet_am.year - heute.year) * 12 + (frist_endet_am.month - heute.month)
    if heute.day > frist_endet_am.day:
        monate -= 1
    return max(monate, 0)


def haltefrist_fuer_erwerb(erwerb, heute: date) -> HaltefristErgebnis:
    """Reine Funktion ohne Datenbankzugriff: Ergebnis zur Haltefrist eines Erwerbs."""
    art = erwerb.art or "kauf"
    hinweise: list[str] = []
    anschaffung: Optional[date] = None
    quelle = "keine"
    if art == "kauf":
        # § 23 Abs. 1 Satz 1 Nr. 1 EStG: Anschaffung ist der schuldrechtliche Vertrag
        if erwerb.vertragsdatum is not None:
            anschaffung, quelle = erwerb.vertragsdatum, "vertragsdatum"
        else:
            anschaffung, quelle = erwerb.datum, "erwerbsdatum"
            hinweise.append("Beurkundungsdatum fehlt, vorläufig nach Erwerbsdatum berechnet")
    elif art in UNENTGELTLICH:
        # § 23 Abs. 1 Satz 3 EStG: Zurechnung der Anschaffung des Rechtsvorgängers
        if erwerb.vorgaenger_anschaffung_am is not None:
            anschaffung, quelle = erwerb.vorgaenger_anschaffung_am, "vorgaenger"
        else:
            hinweise.append("Anschaffungsdatum des Rechtsvorgängers fehlt")
    elif art == "neubau":
        # Bei Neubau zählt die Anschaffung des Grundstücks (§ 23 Abs. 1 Satz 1 Nr. 1 EStG)
        if erwerb.vertragsdatum is not None:
            anschaffung, quelle = erwerb.vertragsdatum, "vertragsdatum"
        else:
            hinweise.append("Bei Neubau zählt die Anschaffung des Grundstücks; Datum fehlt")
    else:
        hinweise.append("Anschaffungsdatum fehlt")
    if anschaffung is None:
        return HaltefristErgebnis(None, "keine", None, None, "unbekannt", None, hinweise + [HINWEIS_STEUER])
    ende = frist_ende(anschaffung)
    if heute <= ende:
        status, rest = "laeuft", restmonate_berechnen(heute, ende)
    else:
        status, rest = "abgelaufen", 0
    return HaltefristErgebnis(anschaffung, quelle, ende, ende + timedelta(days=1), status, rest,
                              hinweise + [HINWEIS_STEUER])
