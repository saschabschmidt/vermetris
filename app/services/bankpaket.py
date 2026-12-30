"""Paket für die Bank: Berichte und ausgewählte Unterlagen der Checkliste als ZIP.

Zuerst entsteht die Liste aller möglichen Dateien, daraus wählt der Benutzer. Personenbezogene und veraltete
Dateien sind nicht vorgewählt. Dateinamen im Paket enthalten keine Namen von Personen und nicht den
ursprünglichen Dateinamen; der Inhalt der Dokumente bleibt unverändert. Jedes Paket steht im Journal.
"""
from __future__ import annotations

import json
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import IO

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import zeitbasis
from app.models import Einheit, Erwerb, Massnahme
from app.models_extensions import AuditEreignis, Dokument
from app.reports.steuerpaket import _endung, _sicher
from app.services import bankcheckliste, banktabellen, immobilienaufstellung, mietaufstellung
from app.services.dokumente import datei_pfad
from app.services.einheitsnamen import intern

QUELLE, AKTION = "bankunterlagen", "paket_erstellt"
KURZ = {
    "grundbuch": "Grundbuchauszug", "teilungserklaerung": "Teilungserklaerung", "weg_protokoll": "Protokoll_Eigentuemerversammlung",
    "flurkarte": "Flurkarte", "gebaeudeversicherung": "Gebaeudeversicherung", "wohnflaeche": "Wohnflaechenberechnung",
    "wirtschaftsplan": "Wirtschaftsplan_WEG", "weg_abrechnung": "Jahresabrechnung_WEG",
}


@dataclass(frozen=True)
class Umfang:
    stichtag: date
    einheit_ids: list[int] | None = None
    haeuser: list[int] | None = None
    je_erwerb: bool = True
    mieter_namen: bool = False
    iban_voll: bool = False
    nur_auszug: bool = False
    mit_kosten: bool = False


@dataclass
class Datei:
    schluessel: str
    titel: str
    pfad: str  # Name im Paket
    datum: date | None = None
    hinweis: str | None = None
    personenbezogen: bool = False
    vorausgewaehlt: bool = True
    verfuegbar: bool = True
    groesse: int | None = None  # nur bei abgelegten Dokumenten
    original: str | None = None  # Dateiname in der Ablage, nur für die Oberfläche
    dokument_id: int | None = None
    erzeugen: Callable[[], bytes] | None = field(default=None, repr=False)


def einheiten(db: Session, u: Umfang) -> list[Einheit]:
    bedingung = [Einheit.id.in_(u.einheit_ids)] if u.einheit_ids is not None else []
    return list(db.scalars(select(Einheit).where(*bedingung).order_by(Einheit.immobilie_id, Einheit.id)))


def _berichte(db: Session, u: Umfang, gewaehlt: list[Einheit], modernisiert: list[Massnahme]) -> list[Datei]:
    from app.reports import banktabellen as tabellen
    from app.reports import immobilienaufstellung as aufstellung_ausgabe
    from app.reports import mietaufstellung as miet_ausgabe
    from app.reports.bankpaket import modernisierungen_pdf
    from app.reports.report_bankauswahl import bankbericht_auswahl

    def aufstellung() -> bytes:
        return aufstellung_ausgabe.pdf_bytes(immobilienaufstellung.berechnen(
            db, u.stichtag, u.einheit_ids if u.nur_auszug else None, u.haeuser, u.je_erwerb, u.mit_kosten))

    eigene = set(immobilienaufstellung.eigene_einheiten(db, u.stichtag)[0])
    if u.nur_auszug and u.einheit_ids is not None:
        eigene &= set(u.einheit_ids)
    bank = banktabellen.berechnen(db, u.stichtag, u.einheit_ids, u.haeuser, u.iban_voll, je_erwerb=u.je_erwerb)
    dateien = [Datei("bankbericht", "Bankbericht", "Bankbericht.pdf",
                     erzeugen=lambda: bankbericht_auswahl(db, u.stichtag, u.einheit_ids, u.haeuser, u.je_erwerb))]
    if eigene:
        dateien.append(Datei("immobilienaufstellung", "Immobilienaufstellung", "Immobilienaufstellung.pdf", erzeugen=aufstellung,
                             hinweis="Auszug: nur die gewählten Einheiten" if u.nur_auszug else "Gesamter Bestand"))
    dateien.append(Datei(
        "mietaufstellung", "Mietaufstellung", "Mietaufstellung.pdf", personenbezogen=u.mieter_namen, vorausgewaehlt=not u.mieter_namen,
        hinweis="Mit Mieternamen" if u.mieter_namen else "Ohne Mieternamen",
        erzeugen=lambda: miet_ausgabe.pdf_bytes(mietaufstellung.berechnen(db, u.stichtag, u.einheit_ids, u.mieter_namen))))
    dateien.append(Datei(
        "banktabellen", "Banktabellen (Excel)", "Banktabellen.xlsx", personenbezogen=True, vorausgewaehlt=False, verfuegbar=not bank.fehler,
        hinweis="Zuerst die Kürzel der Einheiten korrigieren" if bank.fehler
        else "Mit Mieternamen und " + ("vollständiger IBAN" if u.iban_voll else "gekürzter IBAN"),
        erzeugen=lambda: tabellen.xlsx_bytes(bank)))
    if modernisiert:
        dateien.append(Datei("modernisierungen", "Modernisierungen", "Modernisierungen.pdf", hinweis="Aus den erledigten Maßnahmen",
                             erzeugen=lambda: modernisierungen_pdf(modernisiert, gewaehlt, u.stichtag)))
    return [_nummeriert(d, nr) for nr, d in enumerate(dateien, start=1)]


def _nummeriert(d: Datei, nr: int) -> Datei:
    d.pfad = f"{nr:02d}_{d.pfad}"
    return d


def _dokumente(db: Session, zeilen: list[bankcheckliste.Unterlage]) -> list[Datei]:
    """Je Dokument eine Datei, auch wenn es für mehrere Einheiten gilt."""
    je_dokument: dict[int, list[bankcheckliste.Unterlage]] = {}
    for z in zeilen:
        for d in z.dokumente:
            je_dokument.setdefault(d["id"], []).append(z)
    erwerbe = {k.id: k for k in db.scalars(select(Erwerb).where(Erwerb.id.in_([z.ort_id for z in zeilen if z.ort_typ == "erwerb"])))}
    vergeben: set[str] = set()
    dateien = []
    for dok_id, treffer in je_dokument.items():
        dok = db.get(Dokument, dok_id)
        if dok is None:
            continue
        z = treffer[0]
        # Die Bezeichnung eines Erwerbs ist frei gewählt und kann Namen enthalten, deshalb das Datum.
        orte = [f"Erwerb_{erwerbe[x.ort_id].datum:%Y-%m-%d}" if x.ort_typ == "erwerb" else x.ort for x in treffer if x.ort_typ != "immobilie"]
        teile = [KURZ.get(z.art, z.titel), _sicher(", ".join(dict.fromkeys(orte)), 60) if orte else "",
                 f"{dok.dokument_datum:%Y-%m-%d}" if dok.dokument_datum else ""]
        stamm = f"Unterlagen/{_sicher(z.objekt, 60)}/" + "_".join(t for t in teile if t)
        endung = _endung(dok.dateiname)
        pfad, nr = f"{stamm}.{endung}", 2
        while pfad.lower() in vergeben:
            pfad, nr = f"{stamm}_{nr}.{endung}", nr + 1
        vergeben.add(pfad.lower())
        try:
            datei_pfad(dok)
            verfuegbar = True
        except HTTPException:
            verfuegbar = False
        veraltet = all(x.status == "veraltet" for x in treffer)
        dateien.append(Datei(
            f"dokument-{dok_id}", f"{z.titel.split(' (')[0]}, {', '.join(dict.fromkeys(x.ort for x in treffer))}", pfad, datum=dok.dokument_datum,
            hinweis="Datei fehlt im Ablageort" if not verfuegbar else "veraltet" if veraltet else None, personenbezogen=z.personenbezogen,
            vorausgewaehlt=not (veraltet or z.personenbezogen), verfuegbar=verfuegbar, groesse=dok.groesse, original=dok.dateiname, dokument_id=dok_id))
    return dateien


def dateiliste(db: Session, u: Umfang) -> tuple[list[Datei], list[str]]:
    """Alle Dateien, die ins Paket können, und Hinweise für die Oberfläche."""
    gewaehlt = einheiten(db, u)
    if not gewaehlt:
        raise HTTPException(422, "Es ist keine Einheit ausgewählt.")
    liste = bankcheckliste.berechnen(db, u.stichtag, u.einheit_ids)
    zeilen = [z for z in liste.zeilen if z.aktiv]
    haeuser = {z.ort_id for z in zeilen if z.art == "modernisierungen"}
    dateien = _berichte(db, u, gewaehlt, bankcheckliste.erledigte_massnahmen(db, haeuser, [e.id for e in gewaehlt], u.stichtag))
    dateien += _dokumente(db, zeilen)
    fehlt = [z for z in zeilen if z.status == "fehlt" and z.kategorie is not None]
    hinweise = [f"{len(fehlt)} {'Unterlage' if len(fehlt) == 1 else 'Unterlagen'} der Checkliste {'fehlt' if len(fehlt) == 1 else 'fehlen'} noch."] if fehlt else []
    if any(z.art == "grundriss" and z.status == "vorhanden" and not z.dokumente for z in zeilen):
        hinweise.append("Digitale Grundrisse stehen im Bankbericht.")
    return dateien, hinweise


def erstellen(db: Session, u: Umfang, gewaehlt: list[str]) -> tuple[IO[bytes], dict]:
    """Schreibt das ZIP in eine temporäre Datei (große Dokumente bleiben nicht im Speicher); dazu der Eintrag fürs Journal."""
    from app.reports.bankpaket import inhaltsverzeichnis_pdf

    moeglich, _ = dateiliste(db, u)
    unbekannt = set(gewaehlt) - {d.schluessel for d in moeglich if d.verfuegbar}
    if unbekannt:
        raise HTTPException(409, "Die Dateiliste hat sich geändert. Bitte die Auswahl prüfen und das Paket neu erstellen.")
    dateien = [d for d in moeglich if d.schluessel in set(gewaehlt)]
    gewaehlte_einheiten = einheiten(db, u)
    datei = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(datei, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("00_Inhaltsverzeichnis.pdf", inhaltsverzeichnis_pdf(dateien, gewaehlte_einheiten, u.stichtag))
        for d in dateien:
            if d.erzeugen is not None:
                z.writestr(d.pfad, d.erzeugen())
            elif (dok := db.get(Dokument, d.dokument_id)) is not None:
                z.write(datei_pfad(dok), d.pfad)
    datei.seek(0)
    return datei, {
        "stichtag": u.stichtag.isoformat(), "einheiten": [intern(e) for e in gewaehlte_einheiten], "einheit_ids": [e.id for e in gewaehlte_einheiten],
        "mieter_namen": u.mieter_namen, "iban_voll": u.iban_voll,
        "dateien": [{"pfad": d.pfad, "dokument_id": d.dokument_id} for d in dateien],
    }


def vermerken(db: Session, eintrag: dict, akteur: int) -> None:
    anzahl = len(eintrag["dateien"])
    db.add(AuditEreignis(
        quelle=QUELLE, quelle_id=0, aktion=AKTION, zeitpunkt=zeitbasis.jetzt(), vorher_json="{}", nachher_json=json.dumps(eintrag, ensure_ascii=False),
        begruendung=f"Paket für die Bank mit {anzahl} {'Datei' if anzahl == 1 else 'Dateien'} erstellt", akteur_benutzer_id=akteur))


def bisherige(db: Session, anzahl: int = 20) -> list[dict]:
    q = select(AuditEreignis).where(AuditEreignis.quelle == QUELLE, AuditEreignis.aktion == AKTION).order_by(AuditEreignis.id.desc()).limit(anzahl)
    ergebnis = []
    for e in db.scalars(q):
        daten = json.loads(e.nachher_json or "{}")
        ergebnis.append(dict(id=e.id, erstellt_am=e.zeitpunkt, stichtag=daten["stichtag"], einheiten=daten["einheiten"],
                             dateien=[d["pfad"] for d in daten["dateien"]]))
    return ergebnis
