"""Bankumsatzimport: Standardformate CAMT (ISO 20022, XML, auch als ZIP) und MT940.

Beide Formate haben einen festen Aufbau und sind deshalb verlässlicher als bankspezifische CSV-Dateien.
- CAMT.052 (Kontobericht), CAMT.053 (Kontoauszug), CAMT.054; Versionen .001.02 bis .001.08
  (Namensräume werden ignoriert, gelesen wird nach lokalen Elementnamen).
- MT940 mit deutschem Feld :86: (?00 Buchungstext, ?20–?29/?60–?63 Verwendungszweck, ?31 IBAN, ?32/?33 Name).

Sicherheit: XML mit DOCTYPE/ENTITY wird abgelehnt (keine Entitäten, keine externen Verweise);
ZIP-Dateien werden nur im Speicher gelesen, mit Grenzen für Anzahl und entpackte Größe.
Vorgemerkte Umsätze (CAMT-Status PDNG) werden nicht importiert.
Saldo nach Buchung wird aus Anfangssaldo und Beträgen fortgeschrieben, wenn die Datei einen Anfangssaldo
enthält, und gegen den Endsaldo geprüft; er dient der sicheren Dublettenerkennung.
"""
from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional
from xml.etree import ElementTree as ET
from xml.parsers import expat

MAX_ZIP_DATEIEN = 400
MAX_ENTPACKT = 50 * 1024 * 1024


class FormatFehler(Exception):
    pass


@dataclass
class Eintrag:
    buchungstag: Optional[date] = None
    valuta: Optional[date] = None
    betrag: Optional[Decimal] = None
    waehrung: str = "EUR"
    gegenpartei: Optional[str] = None
    gegen_iban: Optional[str] = None
    verwendungszweck: Optional[str] = None
    saldo: Optional[Decimal] = None
    fehler: list[str] = field(default_factory=list)
    hinweis: Optional[str] = None


@dataclass
class Ergebnis:
    format: str
    konto_iban: Optional[str]
    eintraege: list[Eintrag]
    hinweise: list[str] = field(default_factory=list)


def erkennen(roh: bytes) -> Optional[str]:
    kopf = roh[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    if roh[:4] == b"PK\x03\x04":
        return "camt"
    if kopf.startswith(b"<") and (b"camt" in roh[:4096] or b"BkToCstmr" in roh[:8192]):
        return "camt"
    if re.search(rb"(^|\n):20:", roh[:8192]) and re.search(rb"\n:61:", roh):
        return "mt940"
    return None


# --- CAMT ---

def _lokal(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _kinder(e: ET.Element, name: str) -> list[ET.Element]:
    return [k for k in e if _lokal(k.tag) == name]


def _kind(e: Optional[ET.Element], *pfad: str) -> Optional[ET.Element]:
    for name in pfad:
        if e is None:
            return None
        e = next((k for k in e if _lokal(k.tag) == name), None)
    return e


def _text(e: Optional[ET.Element], *pfad: str) -> Optional[str]:
    k = _kind(e, *pfad)
    return k.text.strip() if k is not None and k.text and k.text.strip() else None


def _suche(e: Optional[ET.Element], name: str) -> Optional[ET.Element]:
    if e is None:
        return None
    for k in e.iter():
        if _lokal(k.tag) == name:
            return k
    return None


def _datum_camt(e: Optional[ET.Element]) -> Optional[date]:
    t = _text(e, "Dt") or _text(e, "DtTm")
    if not t:
        return None
    try:
        return date.fromisoformat(t[:10])
    except ValueError:
        return None


def _betrag_camt(t: Optional[str]) -> Decimal:
    if not t or not re.fullmatch(r"\d+(\.\d{1,5})?", t):
        raise ValueError(f"Betrag „{t}“ ist ungültig")
    return Decimal(t).quantize(Decimal("0.01"))


class _DtdGefunden(Exception):
    pass


def _ohne_dtd_pruefen(roh: bytes) -> None:
    """Lehnt DOCTYPE und Entitätsdeklarationen im Parser selbst ab.

    Ein Textvergleich auf den ersten Bytes verfehlt UTF-16-Dateien und einen langen Prolog.
    Expat erkennt die Kodierung selbst und meldet die Deklaration, wo immer sie steht.
    """
    parser = expat.ParserCreate()

    def ablehnen(*_args) -> None:
        raise _DtdGefunden

    parser.StartDoctypeDeclHandler = ablehnen
    parser.EntityDeclHandler = ablehnen
    parser.Parse(roh, True)


def _xml_parsen(roh: bytes) -> ET.Element:
    try:
        _ohne_dtd_pruefen(roh)
        return ET.fromstring(roh)
    except _DtdGefunden:
        raise FormatFehler("XML mit DOCTYPE oder ENTITY wird aus Sicherheitsgründen nicht gelesen.") from None
    except (expat.ExpatError, ET.ParseError) as e:
        raise FormatFehler(f"Die XML-Datei ist fehlerhaft: {e}") from None


def _camt_dokument(wurzel: ET.Element) -> tuple[Optional[str], list[Eintrag], list[str]]:
    hinweise: list[str] = []
    container = None
    for name in ("BkToCstmrStmt", "BkToCstmrAcctRpt", "BkToCstmrDbtCdtNtfctn"):
        container = _kind(wurzel, name)
        if container is not None:
            break
    if container is None:
        raise FormatFehler("Kein CAMT-Kontoauszug (camt.052/053/054) erkannt.")
    eintraege: list[Eintrag] = []
    iban = None
    vorgemerkt = 0
    for bericht in [k for k in container if _lokal(k.tag) in ("Stmt", "Rpt", "Ntfctn")]:
        iban = iban or _text(bericht, "Acct", "Id", "IBAN")
        anfang = None
        ende = None
        for bal in _kinder(bericht, "Bal"):
            code = _text(bal, "Tp", "CdOrPrtry", "Cd")
            try:
                wert = _betrag_camt(_text(bal, "Amt"))
            except ValueError:
                continue
            if _text(bal, "CdtDbtInd") == "DBIT":
                wert = -wert
            if code in ("OPBD", "PRCD") and anfang is None:
                anfang = wert
            elif code == "CLBD":
                ende = wert
        laufend = anfang
        for ntry in _kinder(bericht, "Ntry"):
            status = _text(ntry, "Sts", "Cd") or _text(ntry, "Sts")
            if status and status.upper() in ("PDNG", "INFO"):
                vorgemerkt += 1
                continue
            e = Eintrag()
            amt = _kind(ntry, "Amt")
            try:
                e.betrag = _betrag_camt(amt.text.strip() if amt is not None and amt.text else None)
            except ValueError as f:
                e.fehler.append(str(f))
            waehrung = (amt.get("Ccy") if amt is not None else None) or "EUR"
            if waehrung.upper() != "EUR":
                e.fehler.append(f"Währung {waehrung} wird nicht unterstützt (nur EUR, keine Umrechnung)")
            ind = _text(ntry, "CdtDbtInd")
            if ind not in ("CRDT", "DBIT"):
                e.fehler.append("Soll/Haben-Kennzeichen fehlt")
            elif e.betrag is not None and ind == "DBIT":
                e.betrag = -e.betrag
            if _text(ntry, "RvslInd") == "true":
                e.hinweis = "Storno-/Rückbuchung laut Bank."
            e.buchungstag = _datum_camt(_kind(ntry, "BookgDt"))
            e.valuta = _datum_camt(_kind(ntry, "ValDt"))
            if e.buchungstag is None:
                e.fehler.append("Buchungstag fehlt")
            details = [tx for nd in _kinder(ntry, "NtryDtls") for tx in _kinder(nd, "TxDtls")]
            seite = "Dbtr" if ind == "CRDT" else "Cdtr"
            zwecke: list[str] = []
            for tx in details:
                parteien = _kind(tx, "RltdPties")
                partei = _kind(parteien, seite)
                name = _text(partei, "Nm") or _text(partei, "Pty", "Nm")
                konto = _kind(parteien, seite + "Acct")
                e.gegenpartei = e.gegenpartei or name
                e.gegen_iban = e.gegen_iban or _text(konto, "Id", "IBAN")
                for u in (x for rmt in _kinder(tx, "RmtInf") for x in _kinder(rmt, "Ustrd")):
                    if u.text and u.text.strip():
                        zwecke.append(u.text.strip())
            if len(details) > 1:
                e.hinweis = f"Sammelbuchung mit {len(details)} Einzelposten."
            info = _text(ntry, "AddtlNtryInf")
            if not zwecke and info:
                zwecke.append(info)
            e.verwendungszweck = " ".join(zwecke) or None
            if laufend is not None and e.betrag is not None and not e.fehler:
                laufend += e.betrag
                e.saldo = laufend
            eintraege.append(e)
        if anfang is not None and ende is not None and laufend is not None and laufend != ende:
            hinweise.append(f"Endsaldo laut Datei {ende:.2f} weicht vom berechneten Saldo {laufend:.2f} ab – "
                            "die Datei ist möglicherweise unvollständig.".replace(".", ",", 2))
            for e in eintraege:
                e.saldo = None  # nicht verlässlich
    if vorgemerkt:
        hinweise.append(f"{vorgemerkt} vorgemerkte Umsätze werden nicht importiert (erst nach Buchung).")
    return iban, eintraege, hinweise


def camt_lesen(roh: bytes) -> Ergebnis:
    dateien: list[bytes] = []
    if roh[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(roh)) as z:
                infos = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(".xml")]
                if not infos:
                    raise FormatFehler("Die ZIP-Datei enthält keine XML-Dateien.")
                if len(infos) > MAX_ZIP_DATEIEN or sum(i.file_size for i in infos) > MAX_ENTPACKT:
                    raise FormatFehler("Die ZIP-Datei ist zu groß.")
                for i in sorted(infos, key=lambda i: i.filename):
                    with z.open(i) as f:
                        daten = f.read(MAX_ENTPACKT + 1)
                    if len(daten) > MAX_ENTPACKT:
                        raise FormatFehler("Die ZIP-Datei ist zu groß.")
                    dateien.append(daten)
        except zipfile.BadZipFile:
            raise FormatFehler("Die ZIP-Datei ist beschädigt.")
    else:
        dateien.append(roh)
    alle: list[Eintrag] = []
    hinweise: list[str] = []
    iban = None
    for d in dateien:
        i, eintraege, h = _camt_dokument(_xml_parsen(d))
        if iban and i and i.replace(" ", "") != iban:
            raise FormatFehler("Die ZIP-Datei enthält Auszüge verschiedener Konten.")
        iban = iban or (i.replace(" ", "") if i else None)
        alle.extend(eintraege)
        hinweise.extend(h)
    return Ergebnis("camt", iban, alle, hinweise)


# --- MT940 ---

ZEILE_61 = re.compile(r"^(\d{6})(\d{4})?(RC|RD|C|D)([A-Z])?(\d+,\d{0,2})([NSF][A-Z0-9]{3})")


def _betrag_mt(t: str) -> Decimal:
    if not re.fullmatch(r"\d+,\d{0,2}", t):
        raise ValueError(f"Betrag „{t}“ ist ungültig")
    return Decimal(t.replace(",", ".") or "0").quantize(Decimal("0.01"))


def _datum_mt(t: str) -> date:
    return datetime.strptime(t, "%y%m%d").date()


def _felder(text: str) -> list[tuple[str, str]]:
    """MT940-Text in (Tag, Inhalt) zerlegen; Folgezeilen gehören zum vorigen Feld."""
    ergebnis: list[tuple[str, str]] = []
    for zeile in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = re.match(r"^:(\d{2}[A-Z]?):(.*)$", zeile)
        if m:
            ergebnis.append((m.group(1), m.group(2)))
        elif ergebnis and zeile.strip() not in ("-", ""):
            tag, inhalt = ergebnis[-1]
            ergebnis[-1] = (tag, inhalt + "\n" + zeile)
    return ergebnis


def _feld86(inhalt: str) -> dict[str, str]:
    """Strukturiertes Feld :86: (Geschäftsvorfallcode, dann Unterfelder ?NN); sonst Freitext."""
    flach = inhalt.replace("\n", "")
    if len(flach) < 4 or not flach[:3].isdigit():
        return {"frei": flach}
    trenner = flach[3]
    teile: dict[str, str] = {}
    letzter = None
    for stueck in flach[4:].split(trenner):
        if len(stueck) >= 2 and stueck[:2].isdigit():
            letzter = stueck[:2]
            teile[letzter] = teile.get(letzter, "") + stueck[2:]
        elif letzter is not None:  # Trennzeichen im Text
            teile[letzter] += trenner + stueck
    return teile


def _saldo_mt(inhalt: str) -> Optional[Decimal]:
    m = re.match(r"^([CD])(\d{6})([A-Z]{3})(\d+,\d{0,2})", inhalt.strip())
    if not m:
        return None
    wert = _betrag_mt(m.group(4))
    return -wert if m.group(1) == "D" else wert


def mt940_lesen(roh: bytes) -> Ergebnis:
    try:
        text = roh.decode("utf-8")
    except UnicodeDecodeError:
        text = roh.decode("cp1252", errors="replace")
    text = text.lstrip("﻿")
    felder = _felder(text)
    if not any(t == "61" for t, _ in felder):
        raise FormatFehler("Keine Umsatzzeilen (:61:) im MT940 gefunden.")
    eintraege: list[Eintrag] = []
    hinweise: list[str] = []
    iban = None
    laufend: Optional[Decimal] = None
    auszug: list[Eintrag] = []

    def abschliessen(ende: Optional[Decimal]) -> None:
        nonlocal auszug
        if ende is not None and laufend is not None and laufend != ende:
            hinweise.append(f"Endsaldo eines Auszugs ({ende:.2f}) weicht vom berechneten Saldo ({laufend:.2f}) ab – "
                            "die Datei ist möglicherweise unvollständig.")
            for e in auszug:
                e.saldo = None
        auszug = []

    for tag, inhalt in felder:
        if tag == "25":
            konto = inhalt.strip().split("/")[-1].replace(" ", "")
            if re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", konto):
                iban = iban or konto
        elif tag in ("60F", "60M"):
            laufend = _saldo_mt(inhalt)
        elif tag == "61":
            e = Eintrag()
            kopf = inhalt.split("\n", 1)[0]
            m = ZEILE_61.match(kopf)
            if not m:
                e.fehler.append(f"Umsatzzeile „{kopf[:40]}“ ist nicht lesbar")
            else:
                try:
                    e.valuta = _datum_mt(m.group(1))
                    e.buchungstag = e.valuta
                    if m.group(2):
                        tag_b = date(e.valuta.year, int(m.group(2)[:2]), int(m.group(2)[2:]))
                        # Buchungstag um den Jahreswechsel: Valuta im Januar, Buchung im Dezember (oder umgekehrt)
                        if (tag_b - e.valuta).days > 180:
                            tag_b = tag_b.replace(year=tag_b.year - 1)
                        elif (e.valuta - tag_b).days > 180:
                            tag_b = tag_b.replace(year=tag_b.year + 1)
                        e.buchungstag = tag_b
                except ValueError:
                    e.fehler.append("Datum in der Umsatzzeile ist ungültig")
                try:
                    betrag = _betrag_mt(m.group(5))
                    e.betrag = betrag if m.group(3) in ("C", "RD") else -betrag
                    if m.group(3) in ("RC", "RD"):
                        e.hinweis = "Storno-/Rückbuchung laut Bank."
                except ValueError as f:
                    e.fehler.append(str(f))
            if laufend is not None and e.betrag is not None and not e.fehler:
                laufend += e.betrag
                e.saldo = laufend
            else:
                laufend = None if e.fehler else laufend
            eintraege.append(e)
            auszug.append(e)
        elif tag == "86" and eintraege:
            e = eintraege[-1]
            f = _feld86(inhalt)
            if "frei" in f:
                e.verwendungszweck = f["frei"].strip() or None
            else:
                zweck = "".join(f.get(c, "") for c in [f"{n}" for n in range(20, 30)] + ["60", "61", "62", "63"])
                e.verwendungszweck = zweck.strip() or f.get("00", "").strip() or None
                e.gegenpartei = (f.get("32", "") + f.get("33", "")).strip() or None
                kandidat = f.get("31", "").replace(" ", "")
                e.gegen_iban = kandidat if re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", kandidat) else None
        elif tag in ("62F", "62M"):
            abschliessen(_saldo_mt(inhalt))
    return Ergebnis("mt940", iban, eintraege, hinweise)
