"""Inhaltsverzeichnis und Liste der Modernisierungen im Paket für die Bank."""
from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer, Table

from app.models import Einheit, Massnahme
from app.reports.report_bank import _pdf
from app.reports.report_portfolio import BREITE_HOCH_MM, STIL, _zelle
from app.services.einheitsnamen import adressen, intern

if TYPE_CHECKING:
    from app.services.bankpaket import Datei


def _tabelle(kopf: list[str], zeilen: list[list[str]], breiten: list[float]) -> Table:
    t = Table([[_zelle(k, fett=True) for k in kopf], *[[_zelle(w) for w in z] for z in zeilen]],
              colWidths=[b * mm for b in (*breiten, BREITE_HOCH_MM - sum(breiten))], repeatRows=1, splitInRow=1)
    t.setStyle(STIL)
    return t


def _kopf(titel: str, zeile: str) -> list:
    st = getSampleStyleSheet()
    return [Paragraph(escape(titel), st["Title"]), Paragraph(escape(zeile), st["Normal"]), Spacer(1, 6 * mm)]


def inhaltsverzeichnis_pdf(dateien: list[Datei], einheiten: list[Einheit], stichtag: date) -> bytes:
    st = getSampleStyleSheet()
    haeuser: dict[int, list[Einheit]] = {}
    for e in einheiten:
        haeuser.setdefault(e.immobilie_id, []).append(e)
    story = _kopf("Unterlagen für die Bank", f"Stand {stichtag:%d.%m.%Y}")
    story += [Paragraph("Umfang", st["Heading2"]),
              _tabelle(["Objekt", "Adresse", "Einheiten"], [[alle[0].immobilie.name, adressen(alle) or "", ", ".join(intern(e) for e in alle)]
                                                         for alle in haeuser.values()], [50.0, 60.0]), Spacer(1, 6 * mm),
              Paragraph("Inhalt", st["Heading2"]),
              _tabelle(["Unterlage", "Datum", "Datei"], [[d.titel, f"{d.datum:%d.%m.%Y}" if d.datum else "", d.pfad.replace("/", "/ ")]
                                                        for d in dateien], [65.0, 22.0])]
    return _pdf(story)


def modernisierungen_pdf(massnahmen: list[Massnahme], einheiten: list[Einheit], stichtag: date) -> bytes:
    objekte = {e.immobilie_id: e.immobilie.name for e in einheiten}
    namen = {e.id: intern(e) for e in einheiten}
    zeilen = [[f"{m.erledigt_am:%m/%Y}" if m.erledigt_am else "", m.titel, objekte[m.immobilie_id], namen.get(m.einheit_id or 0, "")] for m in massnahmen]
    return _pdf([*_kopf("Modernisierungen", f"Erledigte Maßnahmen, Stand {stichtag:%d.%m.%Y}"),
                 _tabelle(["Erledigt", "Maßnahme", "Objekt", "Einheit"], zeilen, [20.0, 75.0, 40.0])])
