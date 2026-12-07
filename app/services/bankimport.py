"""Bankumsatzimport: CSV lesen, prüfen, Dubletten erkennen.

Grundsätze:
- CSV-Inhalte sind reine Daten: keine Formeln, kein eval, keine Übertragung nach außen.
- Beträge werden streng nach dem gewählten Format gelesen; nichts wird still korrigiert.
- Datumsangaben nur in eindeutigen Formaten (kein US-Format).
- Nur EUR; andere Währungen sind Fehler, keine Umrechnung.
- Identität ist nicht Ähnlichkeit: Mit Transaktions-ID der Bank gilt sie als Schlüssel je Konto.
  Ohne ID werden gleiche Umsätze, die schon vorhanden sind, als mögliche Dublette gemeldet und
  nur auf ausdrücklichen Wunsch übernommen; gleiche Umsätze innerhalb einer Datei bleiben alle erhalten.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal, Optional

from pydantic import BaseModel, Field

MAX_BYTES = 10 * 1024 * 1024
MAX_ZEILEN = 50_000
MAX_FELD = 2_000

Feldname = Literal["buchungstag", "valuta", "betrag", "soll", "haben", "kennzeichen", "waehrung",
                   "gegenpartei", "gegen_iban", "verwendungszweck", "bank_id", "saldo"]
FELDER: tuple[str, ...] = Feldname.__args__  # type: ignore[attr-defined]

# Erkennung der Spalten anhand üblicher Bezeichnungen (Kleinschreibung, Teilwort).
ERKENNUNG: dict[str, tuple[str, ...]] = {
    "buchungstag": ("buchungstag", "buchungsdatum", "buchung", "datum", "date"),
    "valuta": ("valuta", "wertstellung"),
    "saldo": ("saldo nach buchung", "saldo"),
    "betrag": ("betrag", "umsatz", "amount"),
    "soll": ("soll", "belastung", "ausgang"),
    "haben": ("haben", "gutschrift", "eingang"),
    "waehrung": ("währung", "waehrung", "whrg", "currency"),
    "gegenpartei": ("name zahlungsbeteiligter", "zahlungsbeteiligter", "empfänger", "empfaenger", "auftraggeber",
                    "beguenstigter", "begünstigter", "name", "gegenpartei"),
    "gegen_iban": ("iban zahlungsbeteiligter", "kontonummer/iban", "gegen-iban", "iban"),
    "verwendungszweck": ("verwendungszweck", "zweck", "buchungstext", "beschreibung"),
    # Nur eindeutige Transaktions-IDs: Mandats-, Kunden- oder End-to-End-Referenzen wiederholen sich
    # (z. B. bei monatlichen Lastschriften) und würden echte Umsätze als Dubletten verwerfen.
    "bank_id": ("transaktions-id", "transaktionsid", "transaction id"),
}

DATUMSFORMATE = {"TT.MM.JJJJ": "%d.%m.%Y", "JJJJ-MM-TT": "%Y-%m-%d", "TT.MM.JJ": "%d.%m.%y"}
BETRAG_KOMMA = re.compile(r"^[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d{1,2})?$")
BETRAG_PUNKT = re.compile(r"^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d{1,2})?$")


class Profil(BaseModel):
    """Format und Spaltenzuordnung einer Datei; wird mit jedem Importlauf gespeichert."""
    format: Literal["csv", "camt", "mt940"] = "csv"  # camt/mt940: fester Aufbau, Spalten entfallen
    zeichensatz: Literal["utf-8", "cp1252", "iso-8859-1"] = "utf-8"
    trennzeichen: Literal[";", ",", "\t"] = ";"
    kopfzeile: int = Field(0, ge=0, le=50)  # Index der Kopfzeile (0 = erste Zeile)
    datumsformat: Literal["TT.MM.JJJJ", "JJJJ-MM-TT", "TT.MM.JJ"] = "TT.MM.JJJJ"
    dezimal: Literal["komma", "punkt"] = "komma"
    spalten: dict[Feldname, str] = {}  # Feld → Spaltenüberschrift


class ImportFehler(Exception):
    """Die Datei als Ganzes ist nicht lesbar (Größe, Zeichensatz, Kopfzeile, Pflichtspalten)."""


@dataclass
class Zeile:
    quellzeile: int
    buchungstag: Optional[date] = None
    valuta: Optional[date] = None
    betrag: Optional[Decimal] = None
    waehrung: str = "EUR"
    gegenpartei: Optional[str] = None
    gegen_iban: Optional[str] = None
    verwendungszweck: Optional[str] = None
    bank_id: Optional[str] = None
    saldo: Optional[Decimal] = None
    fehler: list[str] = field(default_factory=list)
    status: str = "neu"  # neu | dublette | fehler
    hinweis: Optional[str] = None
    fingerprint: str = ""


@dataclass
class Gelesen:
    profil: Profil
    spalten: list[str]
    zeilen: list[Zeile]
    konto_iban: Optional[str] = None
    hinweise: list[str] = field(default_factory=list)


# --- Lesen ---

def dekodieren(roh: bytes, zeichensatz: Optional[str]) -> tuple[str, str]:
    if len(roh) > MAX_BYTES:
        raise ImportFehler(f"Die Datei ist zu groß (höchstens {MAX_BYTES // (1024 * 1024)} MiB).")
    if zeichensatz:
        try:
            return roh.decode(zeichensatz).lstrip("﻿"), zeichensatz
        except UnicodeDecodeError:
            raise ImportFehler(f"Die Datei lässt sich nicht als {zeichensatz} lesen. Bitte einen anderen Zeichensatz wählen.")
    try:
        return roh.decode("utf-8").lstrip("﻿"), "utf-8"
    except UnicodeDecodeError:
        # Viele Banken exportieren Windows-1252; die Vorschau zeigt das Ergebnis zur Prüfung.
        return roh.decode("cp1252", errors="strict").lstrip("﻿"), "cp1252"


def _trennzeichen(text: str) -> str:
    probe = text[:4096]
    try:
        return csv.Sniffer().sniff(probe, delimiters=";,\t").delimiter
    except csv.Error:
        zaehler = {t: probe.count(t) for t in (";", "\t", ",")}
        return max(zaehler, key=zaehler.get) if any(zaehler.values()) else ";"


def _tabelle(text: str, trennzeichen: str) -> list[list[str]]:
    leser = csv.reader(io.StringIO(text, newline=""), delimiter=trennzeichen, quotechar='"', strict=False)
    zeilen: list[list[str]] = []
    try:
        for z in leser:
            zeilen.append(z)
            if len(zeilen) > MAX_ZEILEN + 51:
                raise ImportFehler(f"Die Datei hat zu viele Zeilen (höchstens {MAX_ZEILEN:,}).".replace(",", "."))
    except csv.Error as e:
        raise ImportFehler(f"Die CSV-Datei ist fehlerhaft: {e}")
    return zeilen


def _kopf_finden(tabelle: list[list[str]]) -> int:
    for i, zeile in enumerate(tabelle[:50]):
        namen = [z.strip().lower() for z in zeile]
        hat_datum = any(any(w in n for w in ERKENNUNG["buchungstag"]) for n in namen)
        hat_betrag = any(any(w in n for w in ERKENNUNG["betrag"] + ERKENNUNG["soll"] + ERKENNUNG["haben"]) for n in namen)
        if hat_datum and hat_betrag:
            return i
    return 0


def spalten_vorschlagen(kopf: list[str]) -> dict[str, str]:
    zuordnung: dict[str, str] = {}
    vergeben: set[str] = set()
    # Längere, eindeutigere Begriffe zuerst, damit „IBAN Zahlungsbeteiligter“ nicht als „Name“ endet.
    for feld in ("valuta", "saldo", "bank_id", "gegen_iban", "waehrung", "verwendungszweck", "buchungstag", "betrag", "soll", "haben", "gegenpartei"):
        # Erst exakte Spaltennamen, dann Teilwörter: „Betrag“ vor „Lastschrift Ursprungsbetrag“.
        exakt = next((k for wort in ERKENNUNG[feld] for k in kopf if k not in vergeben and k.strip().lower() == wort), None)
        if exakt is not None and not (feld == "buchungstag" and "valuta" in exakt.lower()):
            zuordnung[feld] = exakt
            vergeben.add(exakt)
            continue
        for wort in ERKENNUNG[feld]:
            treffer = next((k for k in kopf if k not in vergeben and wort in k.strip().lower()
                            and not (feld == "betrag" and "ursprung" in k.lower())), None)
            if treffer is not None:
                if feld == "buchungstag" and "valuta" in treffer.lower():
                    continue
                if feld == "gegenpartei" and "iban" in treffer.lower():
                    continue
                zuordnung[feld] = treffer
                vergeben.add(treffer)
                break
    if "betrag" in zuordnung:
        zuordnung.pop("soll", None)
        zuordnung.pop("haben", None)
    # „Soll“/„Haben“-Spalten nur gemeinsam
    if ("soll" in zuordnung) != ("haben" in zuordnung):
        zuordnung.pop("soll", None)
        zuordnung.pop("haben", None)
    return zuordnung


def _datum_erkennen(werte: list[str]) -> str:
    for name, fmt in DATUMSFORMATE.items():
        ok = 0
        for w in werte:
            try:
                datetime.strptime(w.strip(), fmt)
                ok += 1
            except ValueError:
                pass
        if werte and ok == len(werte):
            return name
    return "TT.MM.JJJJ"


def _dezimal_erkennen(werte: list[str]) -> str:
    komma = sum(1 for w in werte if BETRAG_KOMMA.match(w.strip().replace(" ", "")))
    punkt = sum(1 for w in werte if BETRAG_PUNKT.match(w.strip().replace(" ", "")))
    return "punkt" if punkt > komma else "komma"


def betrag_lesen(text: str, dezimal: str) -> Decimal:
    t = (text or "").strip().replace(" ", "").replace(" ", "")
    t = t.removesuffix("EUR").removesuffix("€")
    if t.endswith("-") and not t.startswith(("-", "+")):  # „123,45-“ (nachgestelltes Minus)
        t = "-" + t[:-1]
    muster = BETRAG_KOMMA if dezimal == "komma" else BETRAG_PUNKT
    if not muster.match(t):
        raise ValueError(f"Betrag „{text}“ passt nicht zum Format {'1.234,56' if dezimal == 'komma' else '1,234.56'}")
    if dezimal == "komma":
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "")
    try:
        return Decimal(t).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"Betrag „{text}“ ist keine Zahl")


def _datum_lesen(text: str, fmt: str, feld: str) -> date:
    try:
        return datetime.strptime((text or "").strip(), DATUMSFORMATE[fmt]).date()
    except ValueError:
        raise ValueError(f"{feld} „{text}“ passt nicht zum Format {fmt}")


def _norm(t: Optional[str]) -> str:
    return " ".join((t or "").split()).casefold()


def fingerprint(konto_id: int, z: Zeile) -> str:
    teile = [str(konto_id), z.buchungstag.isoformat() if z.buchungstag else "", z.valuta.isoformat() if z.valuta else "",
             f"{z.betrag:.2f}" if z.betrag is not None else "", z.waehrung, _norm(z.gegenpartei), _norm(z.gegen_iban).replace(" ", ""),
             _norm(z.verwendungszweck)]
    return hashlib.sha256("|".join(teile).encode("utf-8")).hexdigest()


def _standardformat(roh: bytes, fmt: str) -> Gelesen:
    from app.services import bankformate as bf

    if len(roh) > MAX_BYTES:
        raise ImportFehler(f"Die Datei ist zu groß (höchstens {MAX_BYTES // (1024 * 1024)} MiB).")
    try:
        erg = bf.camt_lesen(roh) if fmt == "camt" else bf.mt940_lesen(roh)
    except bf.FormatFehler as e:
        raise ImportFehler(str(e))
    if len(erg.eintraege) > MAX_ZEILEN:
        raise ImportFehler(f"Die Datei hat zu viele Umsätze (höchstens {MAX_ZEILEN:,}).".replace(",", "."))
    zeilen = []
    for n, e in enumerate(erg.eintraege, start=1):
        z = Zeile(quellzeile=n, buchungstag=e.buchungstag, valuta=e.valuta, betrag=e.betrag, waehrung=e.waehrung,
                  gegenpartei=(e.gegenpartei or None), gegen_iban=e.gegen_iban, verwendungszweck=e.verwendungszweck,
                  saldo=e.saldo, fehler=list(e.fehler), hinweis=e.hinweis)
        if any(len(t or "") > MAX_FELD for t in (z.gegenpartei, z.verwendungszweck)):
            z.fehler.append(f"Ein Feld ist länger als {MAX_FELD} Zeichen.")
        if z.fehler:
            z.status = "fehler"
        zeilen.append(z)
    return Gelesen(profil=Profil(format=fmt), spalten=[], zeilen=zeilen, konto_iban=erg.konto_iban, hinweise=erg.hinweise)


def lesen(roh: bytes, profil: Optional[Profil] = None, auto: bool = True) -> Gelesen:
    """Datei lesen. Ohne Profil (oder mit auto) werden fehlende Angaben erkannt und vorgeschlagen."""
    from app.services import bankformate as bf

    fmt = (bf.erkennen(roh) or "csv") if (profil is None or auto) else profil.format
    if fmt in ("camt", "mt940"):
        return _standardformat(roh, fmt)
    text, zeichensatz = dekodieren(roh, profil.zeichensatz if profil and not auto else None)
    trenn = profil.trennzeichen if profil and not auto else _trennzeichen(text)
    tabelle = _tabelle(text, trenn)
    if not tabelle:
        raise ImportFehler("Die Datei ist leer.")
    kopf_index = profil.kopfzeile if profil and not auto else _kopf_finden(tabelle)
    if kopf_index >= len(tabelle):
        raise ImportFehler("Die angegebene Kopfzeile gibt es in der Datei nicht.")
    kopf = [k.strip() for k in tabelle[kopf_index]]
    daten = [z for z in tabelle[kopf_index + 1:] if any(f.strip() for f in z)]
    if len(daten) > MAX_ZEILEN:
        raise ImportFehler(f"Die Datei hat zu viele Umsätze (höchstens {MAX_ZEILEN:,}).".replace(",", "."))
    spalten = dict(profil.spalten) if profil and profil.spalten else spalten_vorschlagen(kopf)
    if not (profil and not auto):
        probe = lambda f: [z[kopf.index(spalten[f])] for z in daten[:200] if f in spalten and spalten[f] in kopf and kopf.index(spalten[f]) < len(z) and z[kopf.index(spalten[f])].strip()]
        datumsformat = profil.datumsformat if profil and "datumsformat" in profil.model_fields_set else _datum_erkennen(probe("buchungstag"))
        betraege = probe("betrag") + probe("soll") + probe("haben")
        dezimal = profil.dezimal if profil and "dezimal" in profil.model_fields_set else _dezimal_erkennen(betraege)
        profil = Profil(zeichensatz=zeichensatz, trennzeichen=trenn, kopfzeile=kopf_index, datumsformat=datumsformat, dezimal=dezimal, spalten=spalten)
    unbekannt = [s for s in profil.spalten.values() if s not in kopf]
    if unbekannt:
        raise ImportFehler("Diese Spalten fehlen in der Datei: " + ", ".join(unbekannt) + ".")
    if "buchungstag" not in profil.spalten:
        raise ImportFehler("Bitte die Spalte mit dem Buchungstag zuordnen.")
    if "betrag" not in profil.spalten and not ("soll" in profil.spalten and "haben" in profil.spalten):
        raise ImportFehler("Bitte die Spalte mit dem Betrag zuordnen (oder die Spalten Soll und Haben).")

    index = {f: kopf.index(s) for f, s in profil.spalten.items()}
    zeilen: list[Zeile] = []
    for n, roh_zeile in enumerate(daten, start=1):
        z = Zeile(quellzeile=kopf_index + 1 + n)
        wert = lambda f: roh_zeile[index[f]].strip() if f in index and index[f] < len(roh_zeile) else ""
        if any(len(f) > MAX_FELD for f in roh_zeile):
            z.fehler.append(f"Ein Feld ist länger als {MAX_FELD} Zeichen.")
            z.status = "fehler"
            zeilen.append(z)
            continue
        try:
            z.buchungstag = _datum_lesen(wert("buchungstag"), profil.datumsformat, "Buchungstag")
        except ValueError as e:
            z.fehler.append(str(e))
        if wert("valuta"):
            try:
                z.valuta = _datum_lesen(wert("valuta"), profil.datumsformat, "Valuta")
            except ValueError as e:
                z.fehler.append(str(e))
        try:
            if "betrag" in index:
                z.betrag = betrag_lesen(wert("betrag"), profil.dezimal)
                kz = wert("kennzeichen").upper()
                if kz:
                    if kz in ("S", "SOLL", "D", "DEBIT", "DR"):
                        z.betrag = -abs(z.betrag)
                    elif kz in ("H", "HABEN", "C", "CREDIT", "CR"):
                        z.betrag = abs(z.betrag)
                    else:
                        z.fehler.append(f"Soll/Haben-Kennzeichen „{wert('kennzeichen')}“ ist unbekannt")
            else:
                soll, haben = wert("soll"), wert("haben")
                if soll and haben:
                    z.fehler.append("Soll und Haben sind beide gefüllt")
                elif soll:
                    z.betrag = -abs(betrag_lesen(soll, profil.dezimal))
                elif haben:
                    z.betrag = abs(betrag_lesen(haben, profil.dezimal))
                else:
                    z.fehler.append("Kein Betrag")
        except ValueError as e:
            z.fehler.append(str(e))
        if wert("saldo"):
            try:
                z.saldo = betrag_lesen(wert("saldo"), profil.dezimal)
            except ValueError as e:
                z.fehler.append(str(e).replace("Betrag", "Saldo", 1))
        waehrung = wert("waehrung").upper()
        if waehrung and waehrung not in ("EUR", "€"):
            z.fehler.append(f"Währung {waehrung} wird nicht unterstützt (nur EUR, keine Umrechnung)")
        z.gegenpartei = wert("gegenpartei") or None
        z.gegen_iban = wert("gegen_iban").replace(" ", "") or None
        z.verwendungszweck = wert("verwendungszweck") or None
        z.bank_id = wert("bank_id") or None
        if z.fehler:
            z.status = "fehler"
        zeilen.append(z)
    return Gelesen(profil=profil, spalten=kopf, zeilen=zeilen)


# --- Dubletten ---

Kern = tuple  # (Buchungstag, Betrag, Währung)


def kern(buchungstag: Optional[date], betrag: Optional[Decimal], waehrung: str) -> Kern:
    return (buchungstag, f"{betrag:.2f}" if betrag is not None else "", (waehrung or "EUR").upper())


def dubletten_markieren(konto_id: int, zeilen: list[Zeile], vorhandene_ids: set[str],
                        vorhandene: dict[str, list[Optional[Decimal]]],
                        vorhandene_kern: Optional[dict[Kern, list[tuple[bool, Optional[Decimal]]]]] = None) -> None:
    """Gegen vorhandene Umsätze des Kontos prüfen. Ändert Status und Hinweis der Zeilen.

    `vorhandene` ordnet jedem Fingerprint (ohne Bank-ID) die Salden der vorhandenen Umsätze zu.
    - Mit Bank-ID: dieselbe ID im Konto = bereits importiert.
    - Mit „Saldo nach Buchung“: gleicher Umsatz mit gleichem Saldo = bereits importiert; anderer Saldo
      = anderer Umsatz (sofern alle vorhandenen gleichen Umsätze einen Saldo haben).
    - Sonst: so viele gleiche Umsätze, wie schon vorhanden sind, gelten als mögliche Dublette
      (überlappender Auszug); weitere gleiche Umsätze sind neu.
    - Gleiche Umsätze innerhalb der Datei bleiben alle erhalten und bekommen einen Prüfhinweis,
      außer ihr Saldo unterscheidet sie.
    - Formatübergreifend (`vorhandene_kern`, 07.12.2026): CSV, MT940 und CAMT schreiben Namen und
      Verwendungszweck unterschiedlich, dann greift der Fingerprint nicht. Gleicher Buchungstag, Betrag
      und Währung gelten deshalb als mögliche Dublette, so oft wie solche Umsätze vorhanden und noch
      nicht durch einen genauen Treffer belegt sind. Ein abweichender Saldo schließt das aus.
    """
    in_datei: Counter = Counter()
    salden_in_datei: dict[str, set] = {}
    for z in zeilen:
        if z.status == "fehler":
            continue
        z.fingerprint = fingerprint(konto_id, z)
        if not z.bank_id:
            in_datei[z.fingerprint] += 1
            salden_in_datei.setdefault(z.fingerprint, set()).add(z.saldo)
    schon_gezaehlt: Counter = Counter()
    gesehene_ids: set[str] = set()
    for z in zeilen:
        if z.status == "fehler":
            continue
        if z.bank_id:
            if z.bank_id in vorhandene_ids:
                z.status, z.hinweis = "dublette", "Transaktions-ID ist für dieses Konto schon importiert."
            elif z.bank_id in gesehene_ids:
                z.status, z.hinweis = "dublette", "Transaktions-ID kommt in der Datei mehrfach vor."
            gesehene_ids.add(z.bank_id)
            continue
        alt = vorhandene.get(z.fingerprint, [])
        if z.saldo is not None and z.saldo in alt:
            z.status, z.hinweis = "dublette", "Gleicher Umsatz mit gleichem Saldo ist schon importiert."
            continue
        if z.saldo is not None and alt and all(s is not None for s in alt):
            pass  # anderer Saldo: anderer Umsatz
        else:
            schon_gezaehlt[z.fingerprint] += 1
            if schon_gezaehlt[z.fingerprint] <= len(alt):
                z.status, z.hinweis = "dublette", "Ein gleicher Umsatz ist schon vorhanden (z. B. überlappender Auszug). Bitte prüfen."
                continue
        salden = salden_in_datei.get(z.fingerprint, set())
        if in_datei[z.fingerprint] > 1 and not (None not in salden and len(salden) == in_datei[z.fingerprint]):
            z.hinweis = "Gleiche Buchung mehrfach in der Datei; bleibt einzeln erhalten. Bitte prüfen."
    if vorhandene_kern:
        _formatuebergreifend(zeilen, vorhandene_kern)


def _formatuebergreifend(zeilen: list[Zeile], vorhandene_kern: dict[Kern, list[tuple[bool, Optional[Decimal]]]]) -> None:
    belegt: Counter = Counter()
    for z in zeilen:
        if z.status == "dublette":
            belegt[kern(z.buchungstag, z.betrag, z.waehrung)] += 1
    for z in zeilen:
        if z.status != "neu" or z.buchungstag is None or z.betrag is None:
            continue
        k = kern(z.buchungstag, z.betrag, z.waehrung)
        # Mit Transaktions-ID: nur gegen Umsätze ohne ID vergleichen (andere ID = anderer Umsatz).
        alt = [saldo for mit_id, saldo in vorhandene_kern.get(k, []) if not (z.bank_id and mit_id)]
        if len(alt) <= belegt[k]:
            continue
        if z.saldo is not None and z.saldo in alt:
            z.status, z.hinweis = "dublette", "Gleicher Betrag, Buchungstag und Saldo sind schon importiert (anderes Dateiformat)."
        elif z.saldo is not None and all(s is not None for s in alt):
            continue  # anderer Saldo: anderer Umsatz
        else:
            z.status, z.hinweis = "dublette", ("Gleicher Betrag am gleichen Buchungstag ist schon importiert, "
                                               "vermutlich aus einer Datei in anderem Format. Bitte prüfen.")
        belegt[k] += 1
