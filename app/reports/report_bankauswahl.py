"""Bankbericht für gewählte Einheiten: Positionen je Erwerb, Einheit oder Haus, auch aus mehreren Objekten.

Aufbau: Überblick mit Summen, je Position Eckdaten, Eigentümer, Kaufpreis und Beleihung, danach Ertrag des
letzten vollen Jahres, Darlehen, Diagramme und je Einheit Foto und Grundriss. Keine Mieterdaten.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Darlehen, Einheit, Immobilie
from app.models_bankunterlagen import Energieausweis
from app.reports import diagramme
from app.reports import stil as berichtsstil
from app.reports.report_bank import _pdf, einheiten_abschnitt, ertrag_tabelle, objekt_mit_hinweisen, titelbild
from app.reports.report_portfolio import BREITE_HOCH_MM, STIL, _e, _geld_mm, _p_ltv, _zelle, darlehen_tabelle
from app.services import bankauswahl
from app.services.bankcheckliste import energieausweis_text
from app.services.banktabellen import OHNE_ANSATZ
from app.services.einheitsnamen import adressen, intern
from app.services.finanzierung import darlehen_einheiten, ltv_fussnote, restschuld_zum
from app.services.mietkonto import STELLPLATZ_TYPEN


def umfang_text(a: bankauswahl.Auswahl) -> str:
    n, m = len(a.einheiten), len(a.objekte)
    return f"{n} {'Einheit' if n == 1 else 'Einheiten'} in {m} {'Objekt' if m == 1 else 'Objekten'}"


def anteil_fussnoten(db: Session, a: bankauswahl.Auswahl) -> list[str]:
    """Gesamtbetrag der Darlehen, die auch nicht gewählte Einheiten finanzieren."""
    texte = []
    gewaehlt = {e.id for e in a.einheiten}
    for d, anteil, grundlage in a.darlehen.values():
        if anteil == 1:
            continue
        weitere = len([e for e in darlehen_einheiten(db, d) if e.id not in gewaehlt])
        rest = restschuld_zum(d, a.stichtag) if a.restschuld is not None else None
        texte.append(f"¹ {d.kreditgeber}: Das Darlehen über {_e(auf_cent(d.ursprungsbetrag or 0))}"
                     + (f" (Restschuld {_e(rest)})" if rest is not None else "")
                     + f" finanziert auch {weitere} {'Einheit, die' if weitere == 1 else 'Einheiten, die'} nicht zu dieser Auswahl "
                     f"{'gehört' if weitere == 1 else 'gehören'}. Die Beträge stehen anteilig"
                     + (f" nach {grundlage}" if grundlage and grundlage != "gleichen Teilen" else " zu gleichen Teilen" if grundlage else "") + ".")
    return texte


def finanzierte_auswahl(db: Session, a: bankauswahl.Auswahl) -> dict[int, str]:
    """Je Darlehen die gewählten Einheiten, die es finanziert; leer bei nur einer gewählten Einheit."""
    if len(a.einheiten) < 2:
        return {}
    gewaehlt = {e.id for e in a.einheiten}

    def namen(d: Darlehen) -> str:
        return ", ".join(intern(e) for e in darlehen_einheiten(db, d) if e.id in gewaehlt)

    return {i: f"für {namen(d)}" for i, (d, _, _) in a.darlehen.items()}


def _einheit_text(e: Einheit) -> str:
    art = [e.typ] if e.bezeichnung and e.typ else []
    if e.flaeche:
        art.append(f"{e.flaeche:.2f} m²".replace(".", ","))
    return intern(e) + (f" ({', '.join(art)})" if art else "")


def _ueberblick(a: bankauswahl.Auswahl) -> Table:
    kopf = ["Position", "Kaufpreis", "Wertbasis (LTV)", "Restschuld", "LTV", "Jahresnettokaltmiete"]
    geld = _geld_mm()
    breiten = [geld, geld, geld, 20.0, 34.0]
    zeilen = [[_zelle(k, fett=True) for k in kopf]]
    for p in a.positionen:
        z = p.tabelle
        zeilen.append([_zelle(p.name), _e(p.kaufpreis), _e(p.wert), _e(z["restschuld"]), _p_ltv(z["ltv"], z["ltv_quelle"]),
                       _e(z["jahresnettokaltmiete"]) + (" *" if z["miete_geschaetzt"] else "")])
    if len(a.positionen) > 1:
        kauf = [p.kaufpreis for p in a.positionen]
        zeilen.append(["Summe", _e(None if any(k is None for k in kauf) else sum((k for k in kauf if k is not None), Decimal(0))),
                       _e(a.wert), _e(a.restschuld), _p_ltv(a.ltv, a.wert_quelle), _e(a.jahresmiete)])
    t = Table(zeilen, colWidths=[(BREITE_HOCH_MM - sum(breiten)) * mm] + [b * mm for b in breiten], repeatRows=1, splitInRow=1)
    t.setStyle(STIL)
    if len(a.positionen) > 1:
        t.setStyle(TableStyle([("FONTNAME", (0, -1), (-1, -1), berichtsstil.SCHRIFT_FETT)]))
    return t


def _energieausweise(db: Session, objekte: list[Immobilie]) -> dict[int, str]:
    return {a.immobilie_id: text for a in db.query(Energieausweis).filter(Energieausweis.immobilie_id.in_([o.id for o in objekte]))
            if (text := energieausweis_text(a))}


def _position(p: bankauswahl.Position, energie: dict[int, str], styles) -> list:
    def wert(text: str) -> Paragraph:
        return Paragraph(escape(text), styles["Normal"])

    z = p.tabelle
    objekte = list(dict.fromkeys(e.immobilie for e in p.einheiten))
    zeilen: list[tuple[str, str]] = [
        ("Objekt", ", ".join(o.name for o in objekte)),
        ("Adresse", adressen(p.einheiten) or "—"),
        ("Einheiten" if len(p.einheiten) > 1 else "Einheit", ", ".join(_einheit_text(e) for e in p.einheiten)),
        ("Eigentümer", "\n".join(f"{e}: {text}" if e else text for e, text in p.eigentuemer)),
        ("Erwerb", ", ".join(f"{x.datum:%d.%m.%Y}" for x in p.erwerbe) or "—"),
        ("Kaufpreis", _e(p.kaufpreis)),
    ]
    # Der Energieausweis betrifft Gebäude; ein Stellplatz braucht keinen.
    haeuser = [o for o in objekte if o.id in energie and any((e.typ or "").lower() not in STELLPLATZ_TYPEN for e in p.einheiten if e.immobilie_id == o.id)]
    if haeuser:
        zeilen.insert(3, ("Energieausweis", "\n".join((f"{o.name}: " if len(objekte) > 1 else "") + energie[o.id] for o in haeuser)))
    if p.kaufpreis is not None:
        zeilen.append(("Nebenkosten", _e(p.nebenkosten) if p.nebenkosten is not None else "nicht erfasst"))
    if p.vorgaengerbasis is not None:
        zeilen.append(("Anschaffungskosten des Vorgängers", f"{_e(p.vorgaengerbasis)} (unentgeltlicher Erwerb)"))
    grundlage = z["ltv_details"].get("text")
    zeilen += [
        ("Wertbasis (LTV)", _e(p.wert) + (f" ({grundlage})" if grundlage else "")),
        ("Restschuld", _e(z["restschuld"])),
        ("Verschuldungsgrad (LTV)", _p_ltv(z["ltv"], z["ltv_quelle"])),
        ("Monatsrate", _e(z["monatsrate"])),
        ("Jahresnettokaltmiete", _e(z["jahresnettokaltmiete"]) + (" *" if z["miete_geschaetzt"] else "")),
    ]
    t = Table([[wert(k), [wert(teil) for teil in w.split("\n")]] for k, w in zeilen], colWidths=[50 * mm, 115 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.GITTER), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BACKGROUND", (0, 0), (0, -1), berichtsstil.KOPF_HINTERGRUND)]))
    teile = [Paragraph(escape(p.name), styles["Heading3"]), t]
    teile += [Paragraph(escape(h), styles["Italic"]) for h in p.hinweise]
    return [KeepTogether(teile), Spacer(1, 5 * mm)]


def bankbericht_auswahl(db: Session, stichtag: date, einheit_ids: list[int] | None = None, haeuser: list[int] | None = None,
                        je_erwerb: bool = True) -> bytes:
    a = bankauswahl.laden(db, stichtag, einheit_ids, haeuser, je_erwerb)
    styles = getSampleStyleSheet()
    jahr = stichtag.year - 1
    story: list = [Paragraph("Bankbericht", styles["Title"]),
                   Paragraph(escape(f"{umfang_text(a)}, Stand {stichtag:%d.%m.%Y}"), styles["Normal"])]
    for o in a.objekte:
        gefunden = objekt_mit_hinweisen(db, o.id)
        vorsatz = f"{o.name}: " if len(a.objekte) > 1 else ""
        story += [Paragraph(escape(vorsatz + text), styles["Normal"]) for text in (gefunden[1] if gefunden else [])]
    story.append(Spacer(1, 6 * mm))
    foto = titelbild(db, a.objekte[0]) if len(a.objekte) == 1 else None
    if foto is not None:
        story += [foto, Spacer(1, 6 * mm)]

    geschaetzt = any(p.tabelle["miete_geschaetzt"] for p in a.positionen)
    story += [Paragraph("Überblick", styles["Heading2"]), _ueberblick(a)]
    if geschaetzt:
        story.append(Paragraph("* Miete teils geschätzt (Leerstand).", styles["Italic"]))
    summe = sum((p.wert for p in a.positionen if p.wert is not None), Decimal(0))
    if len(a.positionen) > 1 and a.wert is not None and abs(a.wert - summe) >= 1:
        story.append(Paragraph("Die Summe der Wertbasis folgt der Bewertung der ganzen Häuser und weicht deshalb von der Summe der Zeilen ab.", styles["Italic"]))
    story += [Spacer(1, 6 * mm), Paragraph("Positionen", styles["Heading2"])]
    energie = _energieausweise(db, a.objekte)
    for p in a.positionen:
        story += _position(p, energie, styles)

    # Ertrag: letztes volles Jahr vor dem Stichtag
    k = a.kennzahlen(db, list(range(jahr - diagramme.JAHRE_ZURUECK + 1, jahr + 1)))
    story += [Paragraph(f"Mieterträge und Cashflow {jahr}", styles["Heading2"]), ertrag_tabelle(k[jahr])]
    story += [Paragraph(escape(h), styles["Italic"]) for h in k[jahr]["hinweise_ertrag"]]
    ohne_kosten: list[int] = []
    bild = diagramme.ertrag_kapitaldienst(diagramme.daten_ertrag(db, bis_jahr=jahr, stichtag=stichtag, vorhanden=k, ohne_kosten=ohne_kosten), BREITE_HOCH_MM)
    if bild is not None:
        story += [Spacer(1, 4 * mm), bild]
        if ohne_kosten:
            story.append(Paragraph(f"Ohne Werte, weil sich gemeinsame Kosten nicht aufteilen lassen: {', '.join(map(str, ohne_kosten))}.", styles["Italic"]))
    story.append(Spacer(1, 6 * mm))

    story.append(Paragraph("Darlehen", styles["Heading2"]))
    dt = darlehen_tabelle(db, [], stichtag, mit_objekt=False, verfuegbar_mm=BREITE_HOCH_MM, auswahl=a.anteile, zusaetze=finanzierte_auswahl(db, a))
    story.append(dt if dt is not None else Paragraph("Keine Darlehen erfasst.", styles["Italic"]))
    story += [Paragraph(escape(t), styles["Italic"]) for t in anteil_fussnoten(db, a)]
    verlauf = diagramme.daten_restschuld(db, None, stichtag, anteile=a.anteile)
    bild = diagramme.restschuld_verlauf(verlauf, float(a.wert) if a.wert is not None else None, BREITE_HOCH_MM)
    if bild is not None:
        story += [Spacer(1, 4 * mm), bild]
        story += [Paragraph(escape(h), styles["Italic"]) for h in verlauf["hinweise"]]

    story += [Spacer(1, 6 * mm), Paragraph("Einheiten", styles["Heading2"])]
    mehrere = len(a.objekte) > 1
    for o in a.objekte:
        if mehrere:
            story.append(Paragraph(escape(o.name), styles["Heading3"]))
        eigene = sorted((e for e in a.einheiten if e.immobilie_id == o.id), key=lambda e: (e.bezeichnung or "", e.id))
        story += einheiten_abschnitt(db, eigene, styles)
    story.append(Spacer(1, 6 * mm))
    story += [Paragraph(escape(h), styles["Italic"]) for h in a.bank.hinweise if not h.endswith(OHNE_ANSATZ)]
    story.append(Paragraph(escape(ltv_fussnote(db)), styles["Italic"]))
    return _pdf(story)
