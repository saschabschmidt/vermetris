"""Übergabepaket je Steuerjahr für die Steuerberatung (ZIP).

Inhalt: Aufstellung als PDF und CSV, Einzelposten mit Belegnummern, AfA-Verzeichnis, die hinterlegten
Belege und eine Liesmich-Datei mit Stand, Hinweisen und fehlenden Belegen. Mieternamen enthält das
Paket nicht: Einnahmen sind nur mit Einheit und Vertragsnummer bezeichnet.
"""
from __future__ import annotations

import csv
import io
import re
import tempfile
import zipfile
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app import zeitbasis
from app.services.csv_export import csv_text

BEREICHE = ("Einnahmen", "Werbungskosten", "Nicht abgezogen")


def _zahl(wert) -> str:
    return "" if wert is None else f"{Decimal(str(wert)):.2f}".replace(".", ",")


def _datum(wert) -> str:
    return f"{wert:%d.%m.%Y}" if isinstance(wert, date) else ""


def _sicher(text: str, laenge: int = 40) -> str:
    """Dateinamen-tauglich: Buchstaben, Ziffern, Bindestrich, Unterstrich und Komma."""
    text = re.sub(r"[^\w,\-]+", "_", text or "", flags=re.UNICODE).strip("_")
    return text[:laenge] or "beleg"


def _csv(zeilen: list[list[str]]) -> bytes:
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", lineterminator="\r\n")
    for z in zeilen:
        w.writerow(z)
    return ("﻿" + puffer.getvalue()).encode("utf-8")


def _belege_zuordnen(posten: list[dict]) -> dict[int, str]:
    """Belegnummer je Dokument in der Reihenfolge des ersten Auftretens (B0001, B0002, …)."""
    nummern: dict[int, str] = {}
    for p in sorted(posten, key=lambda p: (BEREICHE.index(p["bereich"]), p["datum"] or date.min, p["quelle"])):
        d = p.get("dokument_id")
        if d is not None and d not in nummern:
            nummern[d] = f"B{len(nummern) + 1:04d}"
    return nummern


def einzelposten_csv(posten: list[dict], belegnummern: dict[int, str], dateien: dict[int, str]) -> bytes:
    kopf = ["Belegnr.", "Bereich", "Zeile der Aufstellung", "Gruppe", "Datum", "Betrag (EUR)", "Objekt", "Einheit",
            "Gegenseite / Text", "Rechnungsnummer", "Quelle in Vermetris", "Beleg-Datei"]
    zeilen = [kopf]
    for p in sorted(posten, key=lambda p: (BEREICHE.index(p["bereich"]), p["zeile"], p["datum"] or date.min, p["quelle"])):
        d = p.get("dokument_id")
        nummer = belegnummern.get(d, "") if d else ""
        if nummer and d not in dateien:
            nummer += " (Datei fehlt)"
        zeilen.append([nummer, p["bereich"], csv_text(p["zeile"]), csv_text(p["gruppe"] or ""),
                       _datum(p["datum"]), _zahl(p["betrag"]), csv_text(p["objekt"]), csv_text(p["einheit"] or ""),
                       csv_text(p["text"] or ""), csv_text(p["rechnungsnummer"] or ""), p["quelle"],
                       dateien.get(d, "") if d else ""])
    for bereich in BEREICHE:
        summe = sum((Decimal(str(p["betrag"])) for p in posten if p["bereich"] == bereich), Decimal(0))
        if any(p["bereich"] == bereich for p in posten):
            zeilen.append(["", bereich, "Summe", "", "", _zahl(summe), "", "", "", "", "", ""])
    return _csv(zeilen)


def afa_csv(a: dict) -> bytes:
    zeilen = [["Erwerb", "Methode Gebäudeanteil", "Gebäudeanteil (%)", "Bemessungsgrundlage (EUR)", "AfA-Satz (%)",
               "AfA-Beginn", "Anteil dieser Aufstellung", f"AfA {a['jahr']} (EUR)", "Restwert (EUR)", "Hinweise"]]
    for z in a["afa"]:
        anteil = z.get("anteil_objekt")
        zeilen.append([csv_text(z["bezeichnung"]), z.get("methode") or "", _zahl(z.get("gebaeudeanteil")),
                       _zahl(z.get("bemessungsgrundlage")), _zahl(z.get("afa_satz")), _datum(z.get("afa_beginn")),
                       _zahl(Decimal(str(anteil)) * 100) + " %" if anteil is not None else "", _zahl(z.get("betrag")),
                       _zahl(z.get("restwert")), csv_text(" ".join(z.get("hinweise") or []))])
    zeilen.append(["Summe", "", "", "", "", "", "", _zahl(a["afa_summe"]), "", ""])
    return _csv(zeilen)


def _liesmich(a: dict, posten: list[dict], fehlend_ohne: list[dict], fehlend_datei: list[str], anzahl_belege: int) -> str:
    teile = [
        f"Übergabepaket Vermietung und Verpachtung {a['jahr']}",
        f"{a['name']}",
        f"Erstellt am {zeitbasis.ortszeit():%d.%m.%Y um %H:%M} mit Vermetris.",
        "",
        "Inhalt",
        "- aufstellung.pdf / aufstellung.csv: Aufstellung der Einnahmen und Werbungskosten (Anlage V) mit AfA.",
        "- einzelposten.csv: jeder Posten, der in die Summen eingeht, mit Datum, Betrag, Quelle und Belegnummer.",
        "- afa-verzeichnis.csv: Bemessungsgrundlagen, AfA-Sätze, AfA des Jahres und Restwerte je Erwerb.",
        f"- belege/: {anzahl_belege} hinterlegte Belege, benannt nach Belegnummer, Datum, Posten und Betrag.",
        "",
        "Einnahmen sind nach Zufluss, Werbungskosten nach Abfluss erfasst (§ 11 EStG). Beträge von Kosten ohne",
        "Einheitsbezug sind bereits nach dem gewählten Schlüssel aufgeteilt. Mieternamen sind nicht enthalten.",
        "",
        "Summen der Einzelposten",
    ]
    for bereich in BEREICHE:
        summe = sum((Decimal(str(p["betrag"])) for p in posten if p["bereich"] == bereich), Decimal(0))
        teile.append(f"- {bereich}: {_zahl(summe)} EUR")
    teile.append(f"- AfA: {_zahl(a['afa_summe'])} EUR (siehe afa-verzeichnis.csv)")
    if fehlend_ohne:
        teile += ["", f"Ohne hinterlegten Beleg ({len(fehlend_ohne)} Posten der Werbungskosten bzw. nicht abgezogenen Kosten):"]
        teile += [f"- {_datum(p['datum'])} {p['zeile']}: {_zahl(p['betrag'])} EUR ({p['text'] or p['quelle']})" for p in fehlend_ohne]
    if fehlend_datei:
        teile += ["", "Beleg hinterlegt, aber Datei nicht im Ablageort gefunden:"] + [f"- {x}" for x in fehlend_datei]
    if a.get("hinweise"):
        teile += ["", "Hinweise aus der Aufstellung"] + [f"- {h}" for h in a["hinweise"]]
    teile += ["", "Die Aufstellung ist eine Arbeitshilfe für die Steuererklärung, keine Steuerberatung."]
    return "\r\n".join(teile) + "\r\n"


def paket(db: Session, a: dict, posten: list[dict], aufstellung_pdf: bytes, aufstellung_csv: bytes):
    """Erzeugt das ZIP in einer temporären Datei (große Belege bleiben nicht im Speicher) und gibt sie zurück."""
    from fastapi import HTTPException

    from app.models_extensions import Dokument
    from app.services.dokumente import datei_pfad

    belegnummern = _belege_zuordnen(posten)
    dateien: dict[int, str] = {}
    fehlend_datei: list[str] = []
    datei = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(datei, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("aufstellung.pdf", aufstellung_pdf)
        z.writestr("aufstellung.csv", aufstellung_csv)
        z.writestr("afa-verzeichnis.csv", afa_csv(a))
        erster = {}
        for p in posten:
            d = p.get("dokument_id")
            if d is not None and d not in erster:
                erster[d] = p
        for dok_id, nummer in belegnummern.items():
            dok = db.get(Dokument, dok_id)
            p = erster[dok_id]
            if dok is None or dok.geloescht_am is not None:
                fehlend_datei.append(f"{nummer}: Dokument gelöscht ({p['zeile']}, {_datum(p['datum'])})")
                continue
            endung = (dok.dateiname.rsplit(".", 1)[-1].lower() if "." in dok.dateiname else "pdf")[:5]
            name = f"belege/{nummer}_{p['datum']:%Y-%m-%d}_{_sicher(p['zeile'], 30)}_{_zahl(p['betrag'])}.{_sicher(endung, 5)}" \
                if isinstance(p["datum"], date) else f"belege/{nummer}_{_sicher(p['zeile'], 30)}.{_sicher(endung, 5)}"
            try:
                pfad = datei_pfad(dok)
            except HTTPException:
                fehlend_datei.append(f"{nummer}: {dok.dateiname}")
                continue
            z.write(pfad, name)
            dateien[dok_id] = name
        z.writestr("einzelposten.csv", einzelposten_csv(posten, belegnummern, dateien))
        fehlend_ohne = [p for p in posten if p["bereich"] != "Einnahmen" and not p.get("dokument_id")]
        z.writestr("liesmich.txt", _liesmich(a, posten, fehlend_ohne, fehlend_datei, len(dateien)))
    datei.seek(0)
    return datei
