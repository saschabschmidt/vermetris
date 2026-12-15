"""Übergabepaket je Steuerjahr für die Steuerberatung (ZIP).

Inhalt: Aufstellung als PDF und CSV, Einzelposten mit Belegnummern, AfA-Verzeichnis, die hinterlegten
Belege, Bescheinigungen des Jahres, ein Auszug der zugeordneten Bankumsätze und eine Liesmich-Datei mit
Stand, Hinweisen und fehlenden Belegen. Mieternamen enthält das Paket nicht: Einnahmen sind nur mit
Einheit und Vertragsnummer bezeichnet.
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
from app.reports.steuerpaket_anlagen import Bescheinigung, Umfang, bankumsaetze, bescheinigungen, kontoauszug_zeilen
from app.services import anlage_v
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


def _vordruck(p: dict, jahr: int) -> str:
    if p["bereich"] == "Einnahmen":
        return anlage_v.vordruck_kurz(anlage_v.fuer_einnahme(p.get("art"), jahr))
    if p["bereich"] == "Werbungskosten":
        return anlage_v.vordruck_kurz(anlage_v.fuer_kategorie(p.get("kategorie"), jahr))
    return ""


def einzelposten_csv(posten: list[dict], belegnummern: dict[int, str], dateien: dict[int, str],
                     jahr: int | None = None) -> bytes:
    """Mit `jahr` (Formularjahr der Anlage V) kommt eine Spalte mit Zeile und Kennzahl des Vordrucks hinzu."""
    kopf = ["Belegnr.", "Bereich", "Zeile der Aufstellung", "Gruppe", "Datum", "Betrag (EUR)", "Objekt", "Einheit",
            "Gegenseite / Text", "Rechnungsnummer", "Quelle in Vermetris", "Beleg-Datei"]
    if jahr is not None:
        kopf.append(f"Zeile/Kz. Anlage V {jahr}")
    zeilen = [kopf]
    for p in sorted(posten, key=lambda p: (BEREICHE.index(p["bereich"]), p["zeile"], p["datum"] or date.min, p["quelle"])):
        d = p.get("dokument_id")
        nummer = belegnummern.get(d, "") if d else ""
        if nummer and d not in dateien:
            nummer += " (Datei fehlt)"
        zeilen.append([nummer, p["bereich"], csv_text(p["zeile"]), csv_text(p["gruppe"] or ""),
                       _datum(p["datum"]), _zahl(p["betrag"]), csv_text(p["objekt"]), csv_text(p["einheit"] or ""),
                       csv_text(p["text"] or ""), csv_text(p["rechnungsnummer"] or ""), p["quelle"],
                       dateien.get(d, "") if d else ""] + ([_vordruck(p, jahr)] if jahr is not None else []))
    for bereich in BEREICHE:
        summe = sum((Decimal(str(p["betrag"])) for p in posten if p["bereich"] == bereich), Decimal(0))
        if any(p["bereich"] == bereich for p in posten):
            zeilen.append(["", bereich, "Summe", "", "", _zahl(summe), "", "", "", "", "", ""] + ([""] if jahr is not None else []))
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


def _liesmich(a: dict, posten: list[dict], fehlend_ohne: list[dict], fehlend_datei: list[str], anzahl_belege: int,
              bescheinigt: list[str] | None = None, anzahl_umsaetze: int | None = None, werte_anlage_v: bool = False) -> str:
    teile = [
        f"Übergabepaket Vermietung und Verpachtung {a['jahr']}",
        f"{a['name']}",
        f"Erstellt am {zeitbasis.ortszeit():%d.%m.%Y um %H:%M} mit Vermetris.",
        "",
        "Inhalt",
        "- aufstellung.pdf / aufstellung.csv: Aufstellung der Einnahmen und Werbungskosten (Anlage V) mit AfA.",
    ]
    if werte_anlage_v:
        teile += [
            f"- werte-anlage-v.pdf: Werte in der Reihenfolge des amtlichen Vordrucks Anlage V {a['jahr']} mit Zeile und",
            "  Kennzahl. Die Zuordnung ist ein Vorschlag von Vermetris; bitte gegenprüfen.",
        ]
    teile += [
        "- einzelposten.csv: jeder Posten, der in die Summen eingeht, mit Datum, Betrag, Quelle und Belegnummer.",
        "- afa-verzeichnis.csv: Bemessungsgrundlagen, AfA-Sätze, AfA des Jahres und Restwerte je Erwerb.",
        f"- belege/: {anzahl_belege} hinterlegte Belege, benannt nach Belegnummer, Datum, Posten und Betrag.",
    ]
    if bescheinigt is not None:
        teile.append(f"- bescheinigungen/: {len(bescheinigt)} Bescheinigungen und Abrechnungen des Jahres (Liste unten).")
    if anzahl_umsaetze is not None:
        teile.append(f"- kontoauszug-auszug.csv: {anzahl_umsaetze} Bankumsätze, die einem Posten dieses Pakets zugeordnet sind."
                     if anzahl_umsaetze else "- kontoauszug-auszug.csv: keine Bankumsätze zu den Posten dieses Pakets zugeordnet.")
    teile += [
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
    if bescheinigt is not None:
        teile += ["", "Bescheinigungen und Abrechnungen"]
        teile += [f"- {x}" for x in bescheinigt] or ["- keine hinterlegt"]
        teile += ["Zugeordnet werden Grundsteuerbescheide nach Leistungszeitraum, Zinsbescheinigungen und Abrechnungen nach",
                  "den Jahreszahlen in der Beschreibung, sonst nach dem Datum des Schreibens (1.12. des Jahres bis 30.11. des",
                  "Folgejahres). Abrechnungen an Mieter sind nicht enthalten, weil sie Namen enthalten."]
    if anzahl_umsaetze:
        teile += ["", "Im Kontoauszug-Auszug stehen Beträge mit dem Vorzeichen des Kontoauszugs (Eingang positiv, Ausgang",
                  "negativ). Bei Mieteinnahmen und Rückzahlungen an Mieter stehen statt Gegenpartei und Verwendungszweck",
                  "nur die Vertragsnummern. Darlehensraten enthalten Zins und Tilgung."]
    if a.get("hinweise"):
        teile += ["", "Hinweise aus der Aufstellung"] + [f"- {h}" for h in a["hinweise"]]
    teile += ["", "Die Aufstellung ist eine Arbeitshilfe für die Steuererklärung, keine Steuerberatung."]
    return "\r\n".join(teile) + "\r\n"


def _endung(dateiname: str) -> str:
    return _sicher((dateiname.rsplit(".", 1)[-1].lower() if "." in dateiname else "pdf")[:5], 5)


def _bescheinigungen_schreiben(db: Session, z: zipfile.ZipFile, liste: list[Bescheinigung],
                               belegnummern: dict[int, str]) -> list[str]:
    """Legt die Dateien unter bescheinigungen/ ab; Dateinamen ohne Namen von Personen oder Banken."""
    from fastapi import HTTPException

    from app.models_extensions import Dokument
    from app.services.dokumente import datei_pfad

    zeilen: list[str] = []
    for nr, b in enumerate(liste, start=1):
        beschreibung = f"{b.art}, {b.bezug}" + (f", {_datum(b.datum)}" if b.datum else "")
        if b.dokument_id in belegnummern:
            zeilen.append(f"{beschreibung}: liegt als Beleg {belegnummern[b.dokument_id]} unter belege/")
            continue
        dok = db.get(Dokument, b.dokument_id)
        if dok is None or dok.geloescht_am is not None:
            zeilen.append(f"{beschreibung}: Dokument gelöscht")
            continue
        try:
            pfad = datei_pfad(dok)
        except HTTPException:
            zeilen.append(f"{beschreibung}: Datei nicht im Ablageort gefunden")
            continue
        tag = f"_{b.datum:%Y-%m-%d}" if b.datum else ""
        name = f"bescheinigungen/S{nr:02d}_{_sicher(b.art, 30)}{tag}.{_endung(dok.dateiname)}"
        z.write(pfad, name)
        zeilen.append(f"{name.removeprefix('bescheinigungen/')}: {beschreibung} (zugeordnet nach {b.regel})")
    return zeilen


def paket(db: Session, a: dict, posten: list[dict], aufstellung_pdf: bytes, aufstellung_csv: bytes,
          umfang: Umfang | None = None, werte_anlage_v_pdf: bytes | None = None):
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
        if werte_anlage_v_pdf is not None:
            z.writestr("werte-anlage-v.pdf", werte_anlage_v_pdf)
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
            endung = _endung(dok.dateiname)
            name = f"belege/{nummer}_{p['datum']:%Y-%m-%d}_{_sicher(p['zeile'], 30)}_{_zahl(p['betrag'])}.{endung}" \
                if isinstance(p["datum"], date) else f"belege/{nummer}_{_sicher(p['zeile'], 30)}.{endung}"
            try:
                pfad = datei_pfad(dok)
            except HTTPException:
                fehlend_datei.append(f"{nummer}: {dok.dateiname}")
                continue
            z.write(pfad, name)
            dateien[dok_id] = name
        z.writestr("einzelposten.csv", einzelposten_csv(posten, belegnummern, dateien, a.get("formularjahr")))
        bescheinigt: list[str] | None = None
        anzahl_umsaetze: int | None = None
        if umfang is not None:
            bescheinigt = _bescheinigungen_schreiben(db, z, bescheinigungen(db, a["jahr"], umfang, _darlehen(db, posten)),
                                                     belegnummern)
            umsaetze = bankumsaetze(db, posten, belegnummern, a["jahr"])
            z.writestr("kontoauszug-auszug.csv", _csv(kontoauszug_zeilen(umsaetze)))
            anzahl_umsaetze = len(umsaetze)
        fehlend_ohne = [p for p in posten if p["bereich"] != "Einnahmen" and not p.get("dokument_id")]
        z.writestr("liesmich.txt", _liesmich(a, posten, fehlend_ohne, fehlend_datei, len(dateien), bescheinigt, anzahl_umsaetze,
                                             werte_anlage_v_pdf is not None))
    datei.seek(0)
    return datei


def _darlehen(db: Session, posten: list[dict]) -> set[int]:
    """Darlehen, deren Zinsen als Ausgabe in den Posten stehen."""
    from app.models import Ausgabe

    ids = {int(q.partition(":")[2]) for q in (p.get("quelle") or "" for p in posten)
           if q.startswith("ausgabe:") and q.partition(":")[2].isdigit()}
    if not ids:
        return set()
    return {d for (d,) in db.query(Ausgabe.darlehen_id).filter(Ausgabe.id.in_(sorted(ids)), Ausgabe.darlehen_id.isnot(None))}
