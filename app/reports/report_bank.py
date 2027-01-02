from datetime import date
from decimal import Decimal
from typing import List, Tuple
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet
import io
from typing import Optional

from reportlab.platypus import Image, KeepTogether, SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models import Darlehen, Einheit, Immobilie
from app.services.objektaenderungen import abloesedatum_im_vorschlag, auszahlungen_im_vorschlag, erwerbswechsel_ziel, offene_aenderungen
from app.reports import stil as berichtsstil


# --------- Helpers ---------

def _fmt_eur(value: float | Decimal | None) -> str:
    if value is None:
        return "—"
    try:
        return f"{value:,.2f} €".replace(",", "_").replace(".", ",").replace("_", ".")
    except Exception:
        return f"{value} €"


def _current_beteiligungen(db: Session, immobilie_id: int) -> List[Tuple[str, str]]:
    """Heutige Eigentümer aus den Anteilen je Einheit."""
    from app.services.eigentum import aktuelle_eigentuemer

    return aktuelle_eigentuemer(db, immobilie_id, zeitbasis.heute())


def beleihung_zeilen(db: Session, immobilie_id: int, stichtag: Optional[date] = None) -> list[dict]:
    """Bereitet die bestehende Beleihung je Einheit für den Objektbericht auf."""
    from app.services.finanzierung import beleihung_je_einheit

    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immobilie_id).order_by(Einheit.bezeichnung, Einheit.id).all()
    if not einheiten:
        return []

    je = {x.einheit_id: x for x in beleihung_je_einheit(db, stichtag) if x.immobilie_id == immobilie_id}
    zeilen = []
    for e in einheiten:
        x = je.get(e.id)
        if x is None:
            continue
        zeilen.append({
            "einheit_id": e.id,
            "name": e.bezeichnung or e.typ or f"Einheit {e.id}",
            "wert_basis": x.wert_basis,
            "restschuld": x.restschuld if x.restschuld_vollstaendig else None,
            "ltv": x.ltv,
            "ltv_basis": x.ltv_basis,
            "ltv_quelle": x.ltv_quelle,
            "ltv_details": x.ltv_details,
            "anteilig": x.anteilig,
            "hinweise": x.hinweise,
        })
    return zeilen


def _bild(db: Session, dokument_id: Optional[int], max_b: float, max_h: float) -> Optional[Image]:
    """Verkleinertes Foto als Bild im PDF (Originale bleiben unverändert); None, wenn nicht verfügbar."""
    from app.models_extensions import Dokument
    from app.services import dokumente as dokumente_service

    if dokument_id is None:
        return None
    dok = db.get(Dokument, dokument_id)
    if dok is None or dok.geloescht_am is not None or not (dok.mime_typ or "").startswith("image/"):
        return None
    try:
        daten = dokumente_service.vorschau(dok, 1200)
    except Exception:  # noqa: BLE001 – fehlende Datei/NAS: Bericht trotzdem erstellen
        return None
    bild = Image(io.BytesIO(daten))
    faktor = min(max_b / bild.imageWidth, max_h / bild.imageHeight)
    bild.drawWidth, bild.drawHeight = bild.imageWidth * faktor, bild.imageHeight * faktor
    return bild


def _bilder_der_einheit(db: Session, einheit) -> tuple[Optional[int], Optional[int], bool]:
    """(Foto, Grundriss als Bild, Grundriss nur als PDF): Titelbild, sonst erstes Foto; erster Grundriss."""
    from app.models_extensions import Dokument

    doks = (db.query(Dokument).filter(Dokument.objekt_typ == "einheit", Dokument.objekt_id == einheit.id, Dokument.geloescht_am.is_(None),
                                      Dokument.kategorie.in_(("foto", "grundriss"))).order_by(Dokument.id).all())
    foto = einheit.titelbild_dokument_id or next((d.id for d in doks if d.kategorie == "foto" and (d.mime_typ or "").startswith("image/")), None)
    grundriss = next((d.id for d in doks if d.kategorie == "grundriss" and (d.mime_typ or "").startswith("image/")), None)
    grundriss_pdf = grundriss is None and any(d.kategorie == "grundriss" for d in doks)
    return foto, grundriss, grundriss_pdf


def _digitaler_grundriss(db: Session, einheit_id: int, max_b: float, max_h: float) -> Optional[tuple[Drawing, str]]:
    """Zeichnung der heute gültigen, geprüften Fassung mit Bildunterschrift; None ohne Zeichnung.

    Entwürfe kommen nicht in den Bericht. Eine Fassung, deren Räume nur Maße und keine Lage im
    Plan haben, ergibt keine Zeichnung; dann bleibt es beim hochgeladenen Plan.
    """
    from app.models_grundriss import Grundriss
    from app.reports.grundriss_zeichnung import als_drawing
    from app.schemas_grundriss import GrundrissModell
    from app.services import grundriss_svg

    fassung = db.scalars(select(Grundriss).where(Grundriss.einheit_id == einheit_id, Grundriss.gueltig_ab <= zeitbasis.heute())
                         .order_by(Grundriss.gueltig_ab.desc(), Grundriss.id.desc())).first()
    if fassung is None or fassung.status != "geprueft":
        return None
    faktor = "0.5" if Decimal(str(fassung.faktor_aussenflaechen)) == Decimal("0.5") else "0.25"
    try:
        szene = grundriss_svg.szene(GrundrissModell.model_validate(fassung.modell), faktor)
    except ValueError:  # Modell einer älteren, nicht mehr lesbaren Fassung: Bericht trotzdem erstellen
        return None
    if szene is None:
        return None
    unterschrift = f"Digitaler Grundriss, gültig ab {fassung.gueltig_ab:%d.%m.%Y}"
    return als_drawing(szene, max_b, max_h), unterschrift


# --------- Public API ---------

def objekt_mit_hinweisen(db: Session, immobilie_id: int) -> Optional[tuple[Immobilie, list[str]]]:
    """Objekt und Hinweise auf noch nicht bestätigte Änderungen; None, wenn es das Objekt nicht gibt."""
    darlehen_offen = offene_aenderungen(Immobilie.id, "darlehen")
    zielerwerb = erwerbswechsel_ziel(db)
    abloesedatum = abloesedatum_im_vorschlag(db)
    auszahlungen = auszahlungen_im_vorschlag(db)
    zeile = db.execute(
        select(
            Immobilie,
            offene_aenderungen(Immobilie.id, "stammdaten").exists(),
            darlehen_offen.where(zielerwerb.is_(None), abloesedatum.is_(None), auszahlungen.is_(None)).exists(),
            darlehen_offen.where(zielerwerb.is_not(None)).exists(),
            darlehen_offen.where(abloesedatum.is_not(None)).exists(),
            darlehen_offen.where(auszahlungen.is_not(None)).exists(),
            offene_aenderungen(Immobilie.id, "darlehen_anlegen").exists(),
        ).where(Immobilie.id == immobilie_id)
    ).one_or_none()
    if zeile is None:
        return None
    texte = ("Änderung der Objektstammdaten unbestätigt.", "Änderung der Darlehenskonditionen unbestätigt.",
             "Änderung der Darlehenszuordnung unbestätigt.", "Darlehensablösung unbestätigt.",
             "Änderung der Darlehensauszahlungen unbestätigt.", "Neuanlage eines Darlehens unbestätigt.")
    return zeile[0], [text for text, offen in zip(texte, zeile[1:]) if offen]


def titelbild(db: Session, immo: Immobilie) -> Optional[Image]:
    """Titelbild des Objekts, sonst sein erstes Foto."""
    from app.models_extensions import Dokument as _Dok

    titel_id = immo.titelbild_dokument_id or next(
        (d.id for d in db.query(_Dok).filter(_Dok.objekt_typ == "immobilie", _Dok.objekt_id == immo.id, _Dok.geloescht_am.is_(None),
                                             _Dok.kategorie == "foto").order_by(_Dok.id) if (d.mime_typ or "").startswith("image/")), None)
    return _bild(db, titel_id, 170 * mm, 80 * mm)


def ertrag_tabelle(k: dict) -> Table:
    """Miete, Kosten, Kapitaldienst, Cashflow und DSCR eines Jahres."""
    zeilen = [
        ["Soll-Kaltmiete", _fmt_eur(k["soll_kaltmiete"])],
        ["Einnahmen (Ist)", _fmt_eur(k["einnahmen"])],
        ["Nicht umlagefähige Kosten", _fmt_eur(k["bewirtschaftungskosten"])],
        ["Kapitaldienst (Zins und Tilgung)", _fmt_eur(k["kapitaldienst"])],
        ["Cashflow nach Kapitaldienst", _fmt_eur(k["cashflow"])],
        ["Kapitaldienstdeckung (DSCR)", f"{k['dscr']:.2f}".replace(".", ",") if k["dscr"] is not None else "—"],
    ]
    tabelle = Table(zeilen, colWidths=[60 * mm, 105 * mm])
    tabelle.setStyle(TableStyle([('GRID', (0,0), (-1,-1), berichtsstil.LINIE_DUENN, berichtsstil.GITTER), ('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))
    return tabelle


def einheiten_abschnitt(db: Session, einheiten: list[Einheit], styles) -> list:
    """Je Einheit Art, Fläche, Zimmer, Foto und Grundriss; keine Mieterdaten."""
    story: list = []
    for e in einheiten:
        teile = [e.typ or "Einheit"]
        if e.flaeche:
            teile.append(f"{str(e.flaeche).replace('.', ',')} m²")
        if e.zimmeranzahl:
            teile.append(f"{e.zimmeranzahl:g}".replace(".", ",") + " Zimmer")
        name = escape(e.bezeichnung or e.typ or "Einheit")
        details = escape(" · ".join(teile))
        kopf = Paragraph(f"<b>{name}</b> · {details}", styles["Normal"])
        foto_id, grundriss_id, grundriss_pdf = _bilder_der_einheit(db, e)
        block = [kopf]
        zelle = TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)])
        # Digitaler Grundriss vor dem hochgeladenen Plan, breiter als ein Foto, damit Raumnamen lesbar bleiben
        digital = _digitaler_grundriss(db, e.id, (100 if foto_id else 170) * mm, 85 * mm)
        if digital is not None:
            zeichnung, unterschrift = digital
            foto = _bild(db, foto_id, 65 * mm, 55 * mm)
            inhalt = [zeichnung, Paragraph(escape(unterschrift), styles["Italic"])]
            block.append(Spacer(1, 2 * mm))
            block.append(Table([[foto, inhalt]], colWidths=[70 * mm, 100 * mm], style=zelle) if foto else KeepTogether(inhalt))
            grundriss_pdf = False
        else:
            foto, grundriss = _bild(db, foto_id, 80 * mm, 60 * mm), _bild(db, grundriss_id, 80 * mm, 60 * mm)
            if foto is not None or grundriss is not None:
                block.append(Spacer(1, 2 * mm))
                block.append(Table([[foto or "", grundriss or ""]], colWidths=[85 * mm, 85 * mm], style=zelle))
        if grundriss_pdf:
            block.append(Paragraph("Grundriss liegt als PDF in den Unterlagen.", styles["Italic"]))
        block.append(Spacer(1, 4 * mm))
        story.append(KeepTogether(block))
    return story


def generate_bank_report(db: Session, immobilie_id: int) -> bytes:
    gefunden = objekt_mit_hinweisen(db, immobilie_id)
    if gefunden is None:
        raise ValueError("Immobilie nicht gefunden.")
    immo, unbestaetigt = gefunden

    from app.services.finanzierung import am_objekt, beleihung, ltv_fussnote, ltv_kuerzel

    b = beleihung(db, immobilie_id)
    owners = _current_beteiligungen(db, immobilie_id)
    # neben dem LTV steht die LTV-Wertbasis (ltv_basis), nicht die alte wert_basis.
    ltv_basis_wert = float(b.ltv_basis) if b.ltv_basis is not None else None
    sum_rest = float(b.restschuld_anzeige) if b.restschuld_anzeige is not None else None
    ltv = b.ltv
    ltv_k = ltv_kuerzel(b.ltv_quelle)  # Kuerzel der LTV-Grundlage (E/G/B/K)
    ltv_text = (f"{ltv*100:.1f}%".replace(".", ",") + (f" ({ltv_k})" if ltv_k else "")) if ltv is not None else "—"

    # Build document
    styles = getSampleStyleSheet()
    story = []

    title = f"Objektbericht – {immo.name}"
    subtitle = f"Erstellt am {zeitbasis.heute().strftime('%d.%m.%Y')}"
    story.append(Paragraph(escape(title), styles["Title"]))
    story.append(Paragraph(subtitle, styles["Normal"]))
    story += [Paragraph(text, styles["Normal"]) for text in unbestaetigt]
    story.append(Spacer(1, 6 * mm))
    foto = titelbild(db, immo)
    if foto is not None:
        story.append(foto)
        story.append(Spacer(1, 6 * mm))

    # Objekt-Basisdaten; variable Werte als umbrechende, maskierte Zellen
    def _wert(text: str) -> Paragraph:
        return Paragraph(escape(text), styles["Normal"])

    data_obj = [
        ["Adresse", _wert(immo.adresse)],
        ["Erster Erwerb", _wert(b.erstes_kaufdatum.strftime('%d.%m.%Y') if b.erstes_kaufdatum else "—")],
        ["Kaufpreis", _wert(_fmt_eur(float(b.kaufpreis) if b.kaufpreis is not None else None))],
        ["Finanziert", _wert("Ja" if db.query(Darlehen.id).filter(am_objekt([immo.id])).first() else "Nein")],
    ]
    table_obj = Table(data_obj, colWidths=[45 * mm, 120 * mm])
    table_obj.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), berichtsstil.LINIE_DUENN, berichtsstil.GITTER),
        ('BACKGROUND', (0,0), (-1,0), berichtsstil.KOPF_HINTERGRUND),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))
    story.append(Paragraph("Objektdaten", styles["Heading2"]))
    story.append(table_obj)
    story.append(Spacer(1, 6 * mm))

    # Eigentümerstruktur (heutig)
    story.append(Paragraph("Eigentümerstruktur (aktuell)", styles["Heading2"]))
    if owners:
        owners_tbl = Table([[_wert(n), _wert(p)] for n, p in owners], colWidths=[120 * mm, 45 * mm])
        owners_tbl.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), berichtsstil.LINIE_DUENN, berichtsstil.GITTER),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ]))
        story.append(owners_tbl)
    else:
        story.append(Paragraph("Keine Eigentümer erfasst.", styles["Italic"]))
    story.append(Spacer(1, 6 * mm))

    # Bewertung & Verschuldung: Objektsummen und Beleihung je Einheit
    story.append(Paragraph("Bewertung & Verschuldung", styles["Heading2"]))
    zeilen_einheiten = beleihung_zeilen(db, immobilie_id, b.stichtag)
    grundlage = b.ltv_details.get("text") if isinstance(b.ltv_details, dict) else None
    data_fin = [
        ["Wertbasis (LTV)", _wert(_fmt_eur(ltv_basis_wert) + (f" ({grundlage})" if grundlage else ""))],
        ["Restschuld gesamt", _wert(_fmt_eur(sum_rest))],
    ]
    if not zeilen_einheiten:
        data_fin.append(["Verschuldungsgrad (LTV)", _wert(ltv_text)])
    table_fin = Table(data_fin, colWidths=[60 * mm, 105 * mm])
    table_fin.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), berichtsstil.LINIE_DUENN, berichtsstil.GITTER),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))
    story.append(table_fin)
    if zeilen_einheiten:
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph("Beleihung je Einheit", styles["Heading3"]))
        data_e = [[Paragraph(f"<b>{escape(h)}</b>", styles["Normal"])
                   for h in ["Einheit", "Wertbasis (LTV)", "Restschuld", "LTV", "Hinweis"]]]
        for z in zeilen_einheiten:
            data_e.append([
                Paragraph(escape(z["name"]), styles["Normal"]),
                _fmt_eur(z.get("ltv_basis") if z.get("ltv_basis") is not None else z["wert_basis"]),
                _fmt_eur(z["restschuld"]),
                ((f"{z['ltv']*100:.1f}%".replace(".", ",") + (f" ({ltv_kuerzel(z['ltv_quelle'])})" if ltv_kuerzel(z['ltv_quelle']) else "")) if z["ltv"] is not None else "—"),
                Paragraph("anteilig (Vorschlag)", styles["Normal"]) if z["anteilig"] else "",
            ])
        table_e = Table(data_e, colWidths=[55 * mm, 30 * mm, 30 * mm, 24 * mm, 26 * mm], repeatRows=1)
        table_e.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), berichtsstil.LINIE_DUENN, berichtsstil.GITTER),
            ('BACKGROUND', (0,0), (-1,0), berichtsstil.KOPF_HINTERGRUND),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('ALIGN', (1,0), (3,-1), 'RIGHT'),
        ]))
        story.append(table_e)
        for z in zeilen_einheiten:
            g = z.get("ltv_details") or {}
            if isinstance(g, dict) and g.get("text"):
                story.append(Paragraph(escape(f"Grundlage {z['name']}: {g['text']}"), styles["Italic"]))
        for h in dict.fromkeys(h for z in zeilen_einheiten for h in z["hinweise"]):
            story.append(Paragraph(escape(h), styles["Italic"]))
    story.append(Spacer(1, 6 * mm))

    # Mieterträge und Cashflow: letztes volles Jahr
    from app.reports.report_portfolio import BREITE_HOCH_MM, darlehen_tabelle
    from app.services.kennzahlen import objekt_kennzahlen

    jahr = zeitbasis.heute().year - 1
    k = objekt_kennzahlen(db, immo, jahr, zeitbasis.heute())
    story.append(Paragraph(f"Mieterträge und Cashflow {jahr}", styles["Heading2"]))
    story.append(ertrag_tabelle(k))
    from app.reports import diagramme

    bild = diagramme.ertrag_kapitaldienst(diagramme.daten_ertrag(db, immo), BREITE_HOCH_MM)
    if bild is not None:
        story.append(Spacer(1, 4 * mm))
        story.append(bild)
    story.append(Spacer(1, 6 * mm))

    # Darlehen mit Zinsbindung
    story.append(Paragraph("Darlehen", styles["Heading2"]))
    dt = darlehen_tabelle(db, [immo.id], zeitbasis.heute(), mit_objekt=False, verfuegbar_mm=BREITE_HOCH_MM)
    story.append(dt if dt is not None else Paragraph("Keine Darlehen erfasst.", styles["Italic"]))
    verlauf = diagramme.daten_restschuld(db, [immo.id])
    bild = diagramme.restschuld_verlauf(verlauf, ltv_basis_wert, BREITE_HOCH_MM)
    if bild is not None:
        story.append(Spacer(1, 4 * mm))
        story.append(bild)
        for h in verlauf["hinweise"]:
            story.append(Paragraph(escape(h), styles["Italic"]))

    # Einheiten mit Foto und Grundriss; keine Mieterdaten
    einheiten = db.query(Einheit).filter(Einheit.immobilie_id == immo.id).order_by(Einheit.bezeichnung, Einheit.id).all()
    if einheiten:
        story.append(Spacer(1, 6 * mm))
        story.append(Paragraph("Einheiten", styles["Heading2"]))
        story += einheiten_abschnitt(db, einheiten, styles)

    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(escape(ltv_fussnote(db)), styles["Italic"]))
    return _pdf(story)


def generate_eigentuemer_bank_report(
    *, name: str, adresse: str, stichtag: date, jahr: int, unbestaetigt: bool, miete: dict, ausgaben: dict,
) -> bytes:
    """Rendert ausschließlich die vom Aufrufer freigegebenen Berichtsfelder."""
    styles = getSampleStyleSheet()
    story = [
        Paragraph(escape(f"Objektbericht – {name}"), styles["Title"]),
        Paragraph(escape(adresse), styles["Normal"]),
        Paragraph(f"Erstellt am {stichtag:%d.%m.%Y}", styles["Normal"]),
        Paragraph("Freigegebener Ausschnitt des Objekts", styles["Heading2"]),
    ]
    if unbestaetigt:
        story.append(Paragraph("Änderung unbestätigt.", styles["Normal"]))
    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(f"Freigegebene Positionen vom 01.01.{jahr} bis 31.12.{jahr}", styles["Heading3"]))
    zeilen = [
        ["Positionen", "Anzahl", "Betrag"],
        ["Mietforderungen nach Leistungszeitraum", miete["forderungen_anzahl"], _fmt_eur(miete["forderungen_summe"])],
        ["Mietzahlungsanteile nach Buchungstag", miete["zahlungsanteile_anzahl"], _fmt_eur(miete["zahlungsanteile_summe"])],
        ["Bezahlte Ausgabenpositionen", ausgaben["ausgaben_anzahl"], _fmt_eur(ausgaben["ausgaben_summe"])],
    ]
    story.append(Table(zeilen, colWidths=[95 * mm, 25 * mm, 45 * mm], style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), berichtsstil.KOPF_HINTERGRUND),
        ("GRID", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.GITTER),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
    ])))
    return _pdf(story)


def _pdf(story) -> bytes:
    mem = io.BytesIO()
    doc = SimpleDocTemplate(mem, pagesize=A4, leftMargin=20*mm, rightMargin=20*mm, topMargin=20*mm, bottomMargin=20*mm)
    doc.build(story)
    return mem.getvalue()
