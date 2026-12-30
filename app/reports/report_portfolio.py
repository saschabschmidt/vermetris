"""Bankbericht: Portfolio-PDF und gemeinsame Bausteine für den Objektbericht.

Aufbau (ohne Tabelle je Objekt):
1. Kennzahlen des Portfolios (Anschaffungskosten, Wertbasis, Restschuld, LTV, Soll-Kaltmiete, Cashflow, DSCR, Nettorendite).
2. Erwerbe: Wert und Finanzierung je Erwerb (Finanzierung und Beleihung hängen am Erwerb).
3. Einheiten: Ertrag je Einheit (Status, Kaltmiete, €/m², Rückstand).
4. Entwicklung (Diagramme), 5. Darlehen je Erwerb, 6. Banktabellen mit Tabelle 1 je Erwerb.
"""
from __future__ import annotations

import io
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.geld import auf_cent
from app.models import Darlehen, Einheit, Erwerb
from app.services import darlehensplan, kennzahlen
from app.services.einheitsnamen import adressen
from app.services.finanzierung import am_objekt, beleihung, finanzierte_objekte, ltv_fussnote, ltv_kuerzel, objekt_anteile, objekt_betrag
from app.services.mietkonto import fmt_euro
from app.reports import stil as berichtsstil

# Tatsächlich verfügbare Satzspiegelbreite: A4 hoch mit 20 mm Rand bzw. A4 quer mit 15 mm Rand.
BREITE_HOCH_MM = (A4[0] - 40 * mm) / mm
BREITE_QUER_MM = (landscape(A4)[0] - 30 * mm) / mm

_ZELLE = ParagraphStyle("zelle", fontName=berichtsstil.SCHRIFT, fontSize=8, leading=10)


def _zelle(text: str, fett: bool = False) -> Paragraph:
    t = escape(text).replace("\n", "<br/>")
    return Paragraph(f"<b>{t}</b>" if fett else t, _ZELLE)


def _spaltenbreite_mm(kopf: str, mindest_mm: float = 0.0, size: float = 8.0) -> float:
    """Spaltenbreite, bei der das längste Kopf-Wort nicht mitten im Wort umbricht (Zell-Padding + Puffer)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    w = max(stringWidth(part, berichtsstil.SCHRIFT_FETT, size) for part in kopf.split())
    return max(mindest_mm, (w + 13) / mm)


def _geld_mm(size: float = 8.0) -> float:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    return (stringWidth("1.000.000,00 €", berichtsstil.SCHRIFT, size) + 13) / mm


def _datum_mm(size: float = 8.0) -> float:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    return (stringWidth("31.12.2030", berichtsstil.SCHRIFT, size) + 13) / mm


def _e(wert) -> str:
    return "—" if wert is None else fmt_euro(Decimal(str(wert)))


def _p(wert) -> str:
    return "—" if wert is None else f"{wert * 100:.1f} %".replace(".", ",")


def _p_ltv(wert, quelle) -> str:
    """LTV mit Kürzel der verwendeten Grundlage (E/G/B/K)."""
    if wert is None:
        return "—"
    k = ltv_kuerzel(quelle)
    return f"{wert * 100:.1f} %".replace(".", ",") + (f" ({k})" if k else "")


def _d(tag) -> str:
    return tag.strftime("%d.%m.%Y") if tag else "—"


STIL = TableStyle([
    ("FONTSIZE", (0, 0), (-1, -1), 8),
    ("BACKGROUND", (0, 0), (-1, 0), berichtsstil.KOPF_HINTERGRUND),
    ("FONTNAME", (0, 0), (-1, 0), berichtsstil.SCHRIFT_FETT),
    ("LINEBELOW", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.LINIE),
    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
    ("VALIGN", (0, 0), (-1, -1), "TOP"),
])


def _anteil(d, betrag: Decimal | None, immobilie_ids: list[int]) -> Decimal | None:
    """Auf die genannten Objekte entfallender Teil eines Darlehensbetrags."""
    return None if betrag is None else sum((objekt_betrag(d, betrag, i) for i in set(immobilie_ids)), Decimal(0))


def darlehen_tabelle(db: Session, immobilie_ids: list[int], stichtag: date, mit_objekt: bool = True,
                     verfuegbar_mm: float = BREITE_QUER_MM, je_erwerb: bool = False,
                     auswahl: Mapping[int, Decimal] | None = None, zusaetze: Mapping[int, str] | None = None) -> Table | None:
    """Darlehen der Objekte; je_erwerb: erste Spalte „Erwerb“ statt „Objekt“, nach Erwerb geordnet.

    Der Erwerb ergibt sich wie in Banktabelle 1 aus den Einheiten, die das Darlehen deckt (darlehen_einheiten),
    nicht aus dem Feld erwerb_id; so stimmen Darlehensliste und Erwerbstabelle zeilenweise überein.
    auswahl: nur diese Darlehen, je mit dem Anteil der gewählten Einheiten. zusaetze: Text unter dem Kreditgeber.
    """
    kopf = ((["Erwerb"] if je_erwerb else ["Objekt"]) if mit_objekt else []) + ["Kreditgeber", "Ursprung", "Restschuld", "Zinssatz", "Rate", "Zinsbindung bis", "Rest Zinsbindungsende"]
    # Spaltenbreiten so wählen, dass Kopf-Wörter und Beträge/Daten nicht mitten im Wort umbrechen;
    # der Rest des Satzspiegels geht an die umbrechende Textspalte (Objekt/Kreditgeber).
    geld, datum = _geld_mm(), _datum_mm()
    feste_kopf = ["Ursprung", "Restschuld", "Zinssatz", "Rate", "Zinsbindung bis", "Rest Zinsbindungsende"]
    feste_mm = [_spaltenbreite_mm(k, m) for k, m in zip(feste_kopf, [geld, geld, 16.0, geld, datum, geld])]
    objekt_mm = 45.0 if mit_objekt else 0.0
    text_mm = verfuegbar_mm - objekt_mm - sum(feste_mm)
    col_widths = ([objekt_mm * mm] if mit_objekt else []) + [text_mm * mm] + [w * mm for w in feste_mm]
    zeilen = [[_zelle(k, fett=True) for k in kopf]]
    bedingung = am_objekt(immobilie_ids) if auswahl is None else Darlehen.id.in_(auswahl)
    darlehen = db.query(Darlehen).filter(bedingung).order_by(Darlehen.immobilie_id, Darlehen.id).all()
    bezeichnung: dict[int, str] = {}
    if je_erwerb:
        from app.services.banktabellen import erwerb_namen
        from app.services.finanzierung import darlehen_einheiten

        gedeckt = {d.id: darlehen_einheiten(db, d) for d in darlehen}
        erwerbe = {e.erwerb.id: e.erwerb for es in gedeckt.values() for e in es if e.erwerb is not None}
        namen = erwerb_namen(list(erwerbe.values()))
        erstes: dict[int, date] = {}
        for d in darlehen:
            ids = sorted({e.erwerb_id for e in gedeckt[d.id] if e.erwerb_id is not None}, key=lambda i: (erwerbe[i].datum, i))
            teile = [namen[i] for i in ids]
            if any(e.erwerb_id is None for e in gedeckt[d.id]) or not gedeckt[d.id]:
                teile.append(f"{d.immobilie.name} (ohne Erwerb)")
            bezeichnung[d.id] = "; ".join(teile)
            erstes[d.id] = erwerbe[ids[0]].datum if ids else date.max
        darlehen.sort(key=lambda d: (erstes[d.id], bezeichnung[d.id], d.immobilie_id, d.id))
    for d in darlehen:
        plan = darlehensplan.berechnen(d)
        rate_am_stichtag = (darlehensplan.berechnen(d, bis=stichtag).rate
                            if d.abgeloest_am is not None and stichtag < d.abgeloest_am else plan.rate)
        ursprung = auf_cent(d.ursprungsbetrag or 0)
        rest = darlehensplan.restschuld_zum(d, stichtag)
        bindung = d.end_zinsbindung
        abgeloest = d.abgeloest_am is not None and stichtag >= d.abgeloest_am
        rest_zb = (darlehensplan.stichtagssaldo(d, bindung, plan)
                   if bindung and (plan.quelle != "keiner" or (d.abgeloest_am is not None and bindung >= d.abgeloest_am))
                   else None)
        satz = next((z.zinssatz for z in reversed(plan.zeilen) if z.datum <= stichtag and z.zinssatz is not None), d.zinssatz)
        erste = bezeichnung[d.id] if je_erwerb else " + ".join(o.name for o in finanzierte_objekte(d) if o.id in immobilie_ids)
        zusatz = f"\nAbgelöst am {_d(d.abgeloest_am)}" if abgeloest else ""
        if zusaetze and d.id in zusaetze:
            zusatz += f"\n{zusaetze[d.id]}"
        if auswahl is not None:
            if auswahl[d.id] != 1:
                zusatz += f"\nAnteil {_p(auswahl[d.id])} am Darlehen über {fmt_euro(ursprung)} ¹"
                ursprung = auf_cent(ursprung * auswahl[d.id])
                rest, rate_am_stichtag, rest_zb = (None if x is None else auf_cent(x * auswahl[d.id]) for x in (rest, rate_am_stichtag, rest_zb))
        elif set(objekt_anteile(d)) - set(immobilie_ids):  # finanziert auch andere Objekte: nur der Anteil
            zusatz += f"\nAnteil am Darlehen über {fmt_euro(ursprung)}"
            ursprung = _anteil(d, ursprung, immobilie_ids) or Decimal(0)
            rest, rate_am_stichtag, rest_zb = (_anteil(d, x, immobilie_ids) for x in (rest, rate_am_stichtag, rest_zb))
        zeile = ([_zelle(erste)] if mit_objekt else []) + [
            _zelle(d.kreditgeber + zusatz),
            _e(ursprung), _e(rest), f"{satz:.2f} %".replace(".", ",") if satz is not None else "—",
            _e(rate_am_stichtag), _d(bindung), _e(rest_zb)]
        zeilen.append(zeile)
    if len(zeilen) == 1:
        return None
    # splitInRow: extrem hohe Zellen dürfen zeilenweise auf Folgeseiten fortgesetzt werden.
    t = Table(zeilen, colWidths=col_widths, repeatRows=1, splitInRow=1)
    t.setStyle(STIL)
    return t


def _kennzahlen(werte: list[tuple[str, str]]) -> Table:
    """Kennzahlenblock: oben die Bezeichnungen, darunter die Werte, gleich breite Spalten."""
    marke = ParagraphStyle("kennzahl_marke", fontName=berichtsstil.SCHRIFT, fontSize=7, leading=9, textColor=berichtsstil.TEXT)
    wert = ParagraphStyle("kennzahl_wert", fontName=berichtsstil.SCHRIFT_FETT, fontSize=10, leading=12)
    breite = BREITE_QUER_MM / len(werte) * mm
    t = Table([[Paragraph(escape(m), marke) for m, _ in werte], [Paragraph(escape(w), wert) for _, w in werte]],
              colWidths=[breite] * len(werte))
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), berichtsstil.KOPF_HINTERGRUND),
                           ("LINEAFTER", (0, 0), (-2, -1), berichtsstil.LINIE_DUENN, berichtsstil.WEISS),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, 0), 4),
                           ("BOTTOMPADDING", (0, -1), (-1, -1), 5)]))
    return t


def _erwerbe_tabelle(db: Session, bank, klein) -> list:
    """Wert und Finanzierung je Erwerb aus Banktabelle 1 (je Erwerb), dazu die Anschaffungskosten."""
    kopf = ["Erwerb", "Objekt", "Einheiten", "Anschaffungskosten", "Wertbasis (LTV)", "Restschuld", "LTV",
            "Kapitaldienst p. a.", "Jahresnettokaltmiete"]
    geld = _geld_mm()
    feste = [_spaltenbreite_mm(k, m) for k, m in zip(kopf[3:], [geld, geld, geld, 24.0, geld, geld])]
    text = (BREITE_QUER_MM - sum(feste)) / 3
    zeilen = [[_zelle(k, fett=True) for k in kopf]]
    summen = {"ak": Decimal(0), "wert": Decimal(0), "rest": Decimal(0), "rate": Decimal(0), "miete": Decimal(0)}
    vollstaendig = {k: True for k in summen}
    fussnoten: list[str] = []
    for z in bank.finanzierung:
        erwerb = db.get(Erwerb, z["erwerb_id"]) if z.get("erwerb_id") else None
        einheiten = [db.get(Einheit, i) for i in z["einheit_ids"]]
        if erwerb is not None:
            ak, vorgaenger = kennzahlen.anschaffungskosten_erwerb(erwerb)
            anteil = kennzahlen.erwerbsanteil(erwerb, set(z["einheit_ids"]))  # nur ein Teil gewählt: nach Kaufpreisanteilen
            ak = auf_cent(ak * anteil) if ak is not None and anteil is not None else None
            datum = f"{erwerb.datum:%d.%m.%Y}"
            name = (z["kuerzel"] if datum in (z["kuerzel"] or "") else f"{z['kuerzel']}\n{datum}") + (" ¹" if vorgaenger else "")
            if vorgaenger and "¹" not in "".join(fussnoten):
                fussnoten.append("¹ Erbschaft oder Schenkung: Anschaffungskosten des Vorgängers (AfA-Basis).")
        else:
            ak, name = None, f"{z['kuerzel'] or '—'}\nohne Erwerb"
        wert = (z.get("ltv_details") or {}).get("betrag")
        wert = Decimal(str(wert)) if wert is not None else None
        rate = z["monatsrate"] * 12 if z["monatsrate"] is not None else None
        miete = z["jahresnettokaltmiete"]
        for schluessel, betrag in (("ak", ak), ("wert", wert), ("rest", z["restschuld"]), ("rate", rate), ("miete", miete)):
            if betrag is None:
                vollstaendig[schluessel] = False
            else:
                summen[schluessel] += Decimal(betrag)
        objekte = list(dict.fromkeys(e.immobilie for e in einheiten if e is not None))
        objekt = "\n".join(", ".join(filter(None, (o.name, adressen(e for e in einheiten if e is not None and e.immobilie is o)))) for o in objekte)
        zeilen.append([_zelle(name), _zelle(objekt), _zelle(", ".join(e.bezeichnung or e.typ for e in einheiten if e is not None)),
                       _e(ak), _e(wert), _e(z["restschuld"]), _p_ltv(z["ltv"], z["ltv_quelle"]), _e(rate),
                       _e(miete) + (" *" if z.get("miete_geschaetzt") else "")])
    if len(zeilen) == 1:
        return [Paragraph("Keine Einheiten erfasst.", klein)]
    ltv = (summen["rest"] / summen["wert"]) if vollstaendig["rest"] and vollstaendig["wert"] and summen["wert"] > 0 else None
    zeilen.append(["Summe", "", "", *(_e(summen[k] if vollstaendig[k] else None) for k in ("ak", "wert", "rest")),
                   _p_ltv(ltv, None), *(_e(summen[k] if vollstaendig[k] else None) for k in ("rate", "miete"))])
    t = Table(zeilen, colWidths=[text * mm] * 3 + [w * mm for w in feste], repeatRows=1, splitInRow=1)
    t.setStyle(STIL)
    t.setStyle(TableStyle([("FONTNAME", (0, -1), (-1, -1), berichtsstil.SCHRIFT_FETT)]))
    teile: list = [t]
    fussnoten.append("Grundlage der Wertbasis je Erwerb (Verkehrswert, Gutachten, Kaufpreis …): siehe Banktabelle 1 am Ende des Berichts.")
    if any(z.get("miete_geschaetzt") for z in bank.finanzierung):
        fussnoten.append("* Miete teils geschätzt (Leerstand).")
    teile += [Paragraph(escape(f), klein) for f in fussnoten]
    return teile


def _einheiten_tabelle(db: Session, bank, stichtag: date) -> Table:
    """Ertrag je Einheit (mitvermietete Einheiten bei der Haupteinheit), nach Erwerb geordnet."""
    from app.services.banktabellen import _hauptvertrag
    from app.services.mietaufstellung import offen_am

    kopf = ["Einheit", "Objekt", "Erwerb", "Fläche m²", "Status", "Kaltmiete mtl.", "€/m²", "Rückstand"]
    geld = _geld_mm()
    feste = [_spaltenbreite_mm(k, m) for k, m in zip(kopf[3:], [16.0, 34.0, geld, 16.0, geld])]
    text = (BREITE_QUER_MM - sum(feste)) / 3
    zeilen = [[_zelle(k, fett=True) for k in kopf]]
    for z in bank.eigentum:
        e = db.get(Einheit, z["einheit_id"])
        v = _hauptvertrag(db, e, stichtag)
        if v is None:
            status = "Leerstand" if (e.typ or "").casefold() not in ("stellplatz", "garage") else "ohne Vertrag"
            rueckstand = None
        else:
            status = (f"gekündigt zum {v.kuendigung_zum:%d.%m.%Y}" if v.kuendigung_zum
                      else f"vermietet seit {v.startdatum:%m/%Y}")
            rueckstand = sum((max(Decimal(0), offen_am(f, stichtag)) for f in v.forderungen if f.faellig_am < stichtag), Decimal(0))
        if z["kaltmiete"] is not None:
            miete = z["kaltmiete"] + (z["stellplatz"] or 0)
        else:
            miete = z["warmmiete"]  # Inklusivmiete
            if miete is not None:
                status += ", Inklusivmiete"
        flaeche = z["wohnflaeche"]
        qm = (miete / flaeche) if miete is not None and flaeche else None
        zeilen.append([_zelle(z["kuerzel"] or "—"), _zelle(e.immobilie.name), _zelle(z.get("erwerb") or "—"),
                       f"{flaeche:.2f}".replace(".", ",") if flaeche else "—", _zelle(status), _e(miete),
                       f"{qm:.2f}".replace(".", ",") if qm is not None else "—", _e(rueckstand) if rueckstand else "—"])
    t = Table(zeilen, colWidths=[text * mm] * 3 + [w * mm for w in feste], repeatRows=1, splitInRow=1)
    t.setStyle(STIL)
    return t


def portfolio_pdf(db: Session, jahr: int, stichtag: date, einheit_ids: list[int] | None = None) -> bytes:
    """Bericht über den ganzen Bestand, mit `einheit_ids` nur über diese Einheiten (als Auszug gekennzeichnet)."""
    from app.reports import diagramme
    from app.services import bankauswahl

    auswahl = bankauswahl.laden(db, stichtag, einheit_ids, je_erwerb=True) if einheit_ids is not None else None
    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=landscape(A4), leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Portfoliobericht {jahr}")
    st = getSampleStyleSheet()
    klein = st["BodyText"].clone("klein", fontSize=8, leading=10)
    if auswahl is None:
        k = kennzahlen.portfolio(db, jahr, stichtag)
        s, voll = k["summe"], bool(k["objekte"]) and all(o["vollstaendiges_jahr"] for o in k["objekte"])
        je_jahr = {jahr: s}
    else:
        je_jahr = auswahl.kennzahlen(db, list(range(jahr - diagramme.JAHRE_ZURUECK + 1, jahr + 1)))
        k = {"objekte": []}
        s, voll = je_jahr[jahr], je_jahr[jahr]["vollstaendiges_jahr"]
    teile = [Paragraph(escape(f"Portfoliobericht – Stand {stichtag:%d.%m.%Y}"), st["Title"])]
    if auswahl is not None:
        teile.append(Paragraph(escape(f"Auszug: {len(auswahl.einheiten)} von {db.query(Einheit.id).count()} Einheiten des Bestands."), klein))
    teile += [Paragraph(escape(f"Mieterträge und Cashflow für {jahr}{'' if voll else ' (bis heute)'}; Restschuld und Beleihung zum Stichtag."), klein),
              Spacer(1, 4 * mm)]
    # Restschuld und Wertbasis wie bisher je Objekt summiert (gleiche Menge wie das Diagramm „Restschuld“)
    rest_summe = ltv_summe_basis = Decimal(0)
    restschuld_vollstaendig = True
    ltv_quellen: set[str] = set()
    for o in k["objekte"]:
        b = beleihung(db, o["immobilie_id"], stichtag)
        rest_summe += b.restschuld
        restschuld_vollstaendig &= b.restschuld_vollstaendig
        ltv_summe_basis += b.ltv_basis or 0
        if b.ltv_quelle:
            ltv_quellen.add(b.ltv_quelle)
    if auswahl is not None:
        rest_summe, restschuld_vollstaendig = auswahl.restschuld or Decimal(0), auswahl.restschuld is not None
        ltv_summe_basis, ltv_quellen = auswahl.wert or Decimal(0), {auswahl.wert_quelle or ""}
    ltv_summe = float(rest_summe / ltv_summe_basis) if ltv_summe_basis > 0 and restschuld_vollstaendig else None
    k_summe = ltv_quellen.pop() if len(ltv_quellen) == 1 else None
    ueberschrift = st["Heading3"].clone("Heading3MitTabelle", keepWithNext=True)
    teile += [Paragraph("Kennzahlen", ueberschrift), _kennzahlen([
        ("Anschaffungskosten", _e(s["anschaffungskosten"])), ("Wertbasis (LTV)", _e(ltv_summe_basis)),
        ("Restschuld", _e(rest_summe if restschuld_vollstaendig else None)), ("LTV", _p_ltv(ltv_summe, k_summe)),
        (f"Soll-Kaltmiete {jahr}", _e(s["soll_kaltmiete"])), (f"Cashflow {jahr}", _e(s["cashflow"])),
        ("DSCR", f"{s['dscr']:.2f}".replace(".", ",") if s["dscr"] is not None else "—"), ("Nettorendite", _p(s["nettorendite"])),
    ]), *(Paragraph(escape(h), klein) for h in (s["hinweise_ertrag"] if auswahl is not None else [])), Spacer(1, 5 * mm)]

    from app.services.banktabellen import berechnen as banktabellen

    bank = auswahl.bank if auswahl is not None else banktabellen(db, stichtag, je_erwerb=True)
    teile += [Paragraph("Erwerbe", ueberschrift), *_erwerbe_tabelle(db, bank, klein), Spacer(1, 5 * mm)]
    teile += [Paragraph("Einheiten", ueberschrift), _einheiten_tabelle(db, bank, stichtag),
              Paragraph(escape("Mitvermietete Stellplätze stehen bei ihrer Haupteinheit. Rückstand: fällige, am Stichtag offene "
                               "Forderungen des laufenden Vertrags (Miete, Nachzahlungen, Titelkosten)."), klein),
              Spacer(1, 5 * mm)]
    halb = (BREITE_QUER_MM - 8) / 2
    # Dieselbe Objektmenge wie Restschuld und Wertbasis in den Kennzahlen
    anteile = auswahl.anteile if auswahl is not None else None
    verlauf = diagramme.daten_restschuld(db, [o["immobilie_id"] for o in k["objekte"]], stichtag, anteile)
    bilder = [diagramme.ertrag_kapitaldienst(diagramme.daten_ertrag(db, None, jahr, stichtag, je_jahr), halb),
              diagramme.restschuld_verlauf(verlauf, float(ltv_summe_basis) if ltv_summe_basis else None, halb)]
    bilder = [x for x in bilder if x is not None]
    if bilder:
        zelle = [bilder[0], ""] + bilder[1:]
        raster = Table([zelle], colWidths=[halb * mm, 8 * mm, halb * mm][:len(zelle)], hAlign="LEFT")
        raster.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                    ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        teile += [Paragraph("Entwicklung", ueberschrift), raster]
        teile += [Paragraph(escape(h), klein) for h in verlauf["hinweise"]]
        teile.append(Spacer(1, 5 * mm))
    dt = darlehen_tabelle(db, [o["immobilie_id"] for o in k["objekte"]], stichtag, je_erwerb=True, auswahl=anteile)
    teile += [Paragraph("Darlehen", ueberschrift), dt if dt is not None else Paragraph("Keine Darlehen erfasst.", klein)]
    if auswahl is not None:
        from app.reports.report_bankauswahl import anteil_fussnoten

        teile += [Paragraph(escape(t), klein) for t in anteil_fussnoten(db, auswahl)]
    teile.append(Spacer(1, 4 * mm))
    # Banktabellen: alle (gewählten) Einheiten, IBAN gekürzt; Tabelle 1 je Erwerb.
    from app.reports.banktabellen import pdf_teile

    teile += pdf_teile(bank, st)
    teile.append(Paragraph(escape("DSCR = (Einnahmen − nicht umlagefähige Bewirtschaftungskosten) / (Zinsen + Tilgung). "
                                  "Nettorendite = (Soll-Kaltmiete − Bewirtschaftungskosten) / Anschaffungskosten inkl. Nebenkosten. "
                                  "Erstellt mit Vermetris; Angaben ohne Gewähr."), klein))
    teile.append(Paragraph(escape(ltv_fussnote(db)), klein))
    doc.build(teile)
    return puffer.getvalue()
