"""Export der steuerlichen Zuordnung: dieselbe Zeilenstruktur für CSV und PDF, keine Neuberechnung."""
import csv
import io
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from app.api.steuer import _csv_text, _zahl
from app.services.q5.regeln import HINWEIS
from app.reports import stil as berichtsstil

SPALTEN = ["Bereich", "Person", "Quelle", "Quelle-ID", "Datum ISO", "Art", "Kategorie", "Betrag"]
FELDER = {"einnahmen": "Gemeinsame Einnahmen", "werbungskosten": "Gemeinsame Werbungskosten",
          "afa": "Gemeinsame AfA", "sondereinnahmen": "Sondereinnahmen",
          "sonderwerbungskosten": "Sonderwerbungskosten", "afa_individuell": "Individuelle AfA",
          "ergaenzung": "Ergänzung (Abzug)", "nicht_abziehbar": "Nicht abziehbar", "ergebnis": "Ergebnis"}


def struktur(a, kreisname, namen, eigentuemer_id=None, aktenzeichen=None):
    zeilen = []
    def meta(art, wert):
        zeilen.append(["Metadaten", "", "", "", "", art, str(wert or ""), ""])
    meta("Methode", a["methode"])
    meta("Status", a["status"])
    meta("Jahr", a["jahr"])
    meta("Kreis", kreisname)
    meta("Version", a["version"])
    meta("Bestätigt am", a["bestaetigt_am"])
    if aktenzeichen:
        meta("Feststellungsaktenzeichen", aktenzeichen)
    if eigentuemer_id is not None:
        meta("Persönliche Sicht", namen.get(eigentuemer_id, str(eigentuemer_id)))
    if a["status"] == "vollstaendig_zur_pruefung":
        if eigentuemer_id is None:
            daten = [("Gemeinschaft gesamt", a["gemeinsam"], "FE-V / FE-V-Objekt" if a["verfahren"] == "feststellung" else "Anlage V")]
            daten.extend((p["name"], p, p["orientierung"]) for p in a["beteiligte"])
        else:
            daten = [(p["name"], p, p["orientierung"]) for p in a["beteiligte"] if p["eigentuemer_id"] == eigentuemer_id]
        for name, s, orientierung in daten:
            zeilen.append(["Orientierung", name, "", "", "", "", orientierung, ""])
            if s.get("pool_rundung") is not None:
                zeilen.append(["Aufstellung",name,"","","","Jahrespool-Rundungsdifferenz","",_zahl(s["pool_rundung"])])
            for k, text in FELDER.items():
                zeilen.append(["Ergebnis" if k == "ergebnis" else "Aufstellung", name, "", "", "", text, "", _zahl(s[k])])
    else:
        meta("Prüfliste", "Prüfliste – keine fertige steuerliche Ergebnissumme")
    for p in a["pruefliste"]:
        for z in p["zuordnungen"]:
            pid = z["eigentuemer_id"]
            if eigentuemer_id is not None and pid not in (eigentuemer_id, None):
                continue
            zeilen.append(["Prüfliste (objektweiter Rest)" if p["objektweiter_rest"] else "Prüfliste",
                           namen.get(pid, str(pid)) if pid is not None else "Unbestimmt",
                           p["quelle"], str(p["quelle_id"]), p["datum"], p["art"], p.get("kategorie") or "",
                           _zahl(z["betrag"])])
    for h in dict.fromkeys([*a["hinweise"], HINWEIS]):
        zeilen.append(["Hinweis", "", "", "", "", "", h, ""])
    return zeilen


def csv_bytes(zeilen):
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    w.writerow(SPALTEN)
    for row in zeilen:
        w.writerow([_csv_text(x) if i < 7 else x for i, x in enumerate(row)])
    return puffer.getvalue().encode("utf-8-sig")


def pdf_bytes(zeilen):
    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title="Steuerliche Zuordnung")
    st = getSampleStyleSheet()
    klein = st["BodyText"].clone("q5_klein", fontSize=8, leading=10, splitLongWords=True)
    story = [Paragraph("Steuerliche Zuordnung je Beteiligtem", st["Title"]),
             Paragraph(escape(HINWEIS), klein), Spacer(1, 4 * mm)]
    # Metadaten und Hinweise als Fließtext, damit auch längere Hinweise umbrochen werden.
    for row in zeilen:
        if row[0] in {"Metadaten", "Hinweis"}:
            story.append(Paragraph(escape(" · ".join(x for x in (row[0], row[5], row[6]) if x)), klein))
    story.append(Spacer(1, 4 * mm))
    daten = [SPALTEN, *[row for row in zeilen if row[0] not in {"Metadaten", "Hinweis"}]]
    table = LongTable([[Paragraph(escape(str(x)), klein) for x in row] for row in daten],
                      colWidths=[35*mm, 36*mm, 34*mm, 16*mm, 27*mm, 41*mm, 55*mm, 23*mm], repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), berichtsstil.KOPF_HINTERGRUND),
                              ("VALIGN", (0, 0), (-1, -1), "TOP"),
                              ("LINEBELOW", (0, 0), (-1, -1), berichtsstil.LINIE_DUENN, berichtsstil.LINIE)]))
    story.append(table)
    doc.build(story)
    return puffer.getvalue()
