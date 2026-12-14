"""Abruf des Verbraucherpreisindex bei GENESIS-Online (Statistisches Bundesamt), Tabelle 61111-0002 (23.11.2026).

- Zugang: persönlicher API-Token des eigenen GENESIS-Kontos, verschlüsselt in der Geheimnisablage (nie im Repository).
- Schnittstelle: RESTful/JSON, POST `data/tablefile`, Anmeldedaten im HTTP-Kopf (`username` = Token, `password` leer),
  Parameter im Formular-Body. Ergebnis: Flat-File-CSV (`ffcsv`), ggf. als ZIP.
- Vorsichtig: Was der Parser nicht sicher erkennt (Spalten, Basisjahr), wird nicht gespeichert. Vorhandene Werte werden
  nie überschrieben; Abweichungen werden nur gemeldet. Ein neues Basisjahr wird erkannt und als eigene Reihe gespeichert.
- Automatisch: ab dem 16. eines Monats einmal täglich, bis der Wert des Vormonats vorliegt.

Daten: © Statistisches Bundesamt (Destatis), Datenlizenz Deutschland – Namensnennung – Version 2.0.
"""
from __future__ import annotations

import csv
import io
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

from sqlalchemy.orm import Session

from app import zeitbasis
from app.models_extensions import Verbraucherpreisindex, VpiAbruf
from app.services import geheim

URL = "https://genesis.destatis.de/genesisWS/rest/2020/data/tablefile"
TABELLE = "61111-0002"
QUELLE = "Statistisches Bundesamt (Destatis), GENESIS-Online, Tabelle 61111-0002; Datenlizenz Deutschland – Namensnennung – Version 2.0"
MAX_BYTES = 20 * 1024 * 1024
ABRUF_TAG = 16
STARTJAHR_HAND = 2010  # Abruf von Hand: Standard ab 2010 (Wunsch 23.11.2026); automatisch genügen die letzten Jahre
MONATE = {"januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8,
          "september": 9, "oktober": 10, "november": 11, "dezember": 12}


class GenesisFehler(RuntimeError):
    pass


def token() -> Optional[str]:
    return geheim.holen("genesis", "token") if geheim.eingerichtet() else None


# --- Abruf ---

def herunterladen(tok: str, startjahr: Optional[int], zeitlimit: int = 90, endjahr: Optional[int] = None,
                  zeitscheiben: Optional[int] = None, format: str = "ffcsv") -> bytes:
    """Tabelle als ffcsv (oder datencsv); Zeitraum über startyear/endyear, über timeslices (letzte n Jahre) oder gar nicht eingeschränkt."""
    # Ohne „compress“/„transpose“ (GENESIS-Standardwerte). Am 23./24.11.2026 meldete GENESIS für Vermetris-Abrufe
    # Code 7000 („kein Datenquader“); die Ursache ist offen – eine spätere Diagnose lieferte mit und ohne diese
    # Felder Daten, vermutlich war es eine vorübergehende Störung auf GENESIS-Seite.
    felder = {"name": TABELLE, "format": format, "language": "de"}
    if startjahr is not None:
        felder["startyear"] = str(startjahr)
    if endjahr is not None:
        felder["endyear"] = str(endjahr)
    if zeitscheiben is not None:
        felder["timeslices"] = str(zeitscheiben)
    daten = urllib.parse.urlencode(felder).encode()
    anfrage = urllib.request.Request(URL, data=daten, method="POST", headers={
        "username": tok, "password": "", "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Vermetris"})
    try:
        with urllib.request.urlopen(anfrage, timeout=zeitlimit) as antwort:  # noqa: S310 – feste https-Adresse
            inhalt = antwort.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        text = exc.read(2000).decode("utf-8", "replace")
        raise GenesisFehler(f"GENESIS antwortet mit HTTP {exc.code}: {_kurz(_genesis_meldung(text) or text)}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GenesisFehler(f"GENESIS nicht erreichbar: {getattr(exc, 'reason', exc)}") from exc
    if len(inhalt) > MAX_BYTES:
        raise GenesisFehler("Antwort von GENESIS ist unerwartet groß.")
    return inhalt


def _kurz(text: str, n: int = 400) -> str:
    text = " ".join(text.split())
    return text[:n] + ("…" if len(text) > n else "")


def _genesis_meldung(text: str) -> Optional[str]:
    """Fehler- oder Statusmeldung aus einer JSON-Antwort (z. B. falscher Token), sonst None."""
    import json
    try:
        d = json.loads(text)
    except ValueError:
        return None
    status = d.get("Status") if isinstance(d, dict) else None
    if isinstance(status, dict):
        return f"{status.get('Content') or ''} (Code {status.get('Code')})".strip()
    return None


def entpacken(inhalt: bytes) -> str:
    if inhalt[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(inhalt)) as z:
            namen = [n for n in z.namelist() if n.lower().endswith(".csv")]
            if not namen:
                raise GenesisFehler("ZIP von GENESIS enthält keine CSV-Datei.")
            info = z.getinfo(namen[0])
            if info.file_size > MAX_BYTES:
                raise GenesisFehler("CSV-Datei von GENESIS ist unerwartet groß.")
            roh = z.read(namen[0])
    else:
        roh = inhalt
    meldung = _genesis_meldung(roh.decode("utf-8", "replace"))
    if meldung is not None:
        raise GenesisFehler(f"GENESIS meldet: {_kurz(meldung)}")
    for kodierung in ("utf-8-sig", "cp1252"):
        try:
            return roh.decode(kodierung)
        except UnicodeDecodeError:
            continue
    raise GenesisFehler("CSV von GENESIS hat eine unbekannte Zeichenkodierung.")


# --- Auswerten ---

def _zahl(text: str) -> Optional[Decimal]:
    t = text.strip().replace(" ", "")
    if not t or t in {"...", ".", "-", "x", "/", "–"}:
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        d = Decimal(t)
    except InvalidOperation:
        return None
    return d if Decimal("10") <= d <= Decimal("1000") else None  # plausibler Indexbereich


def _monat_aus(text: str) -> Optional[int]:
    t = text.strip().lower()
    m = re.fullmatch(r"monat(0[1-9]|1[0-2])", t)
    if m:
        return int(m.group(1))
    return MONATE.get(t)


def basisjahr_erkennen(text: str) -> Optional[int]:
    treffer = {int(j) for j in re.findall(r"(?<!\d)((?:19|20)\d\d)\s*=\s*100(?![\d,.])", text)}
    return treffer.pop() if len(treffer) == 1 else None


@dataclass
class Auswertung:
    basisjahr: int
    werte: dict[date, Decimal] = field(default_factory=dict)
    nicht_abgerufen: list[int] = field(default_factory=list)  # Jahre, für die der Zeitrahmen nicht mehr reichte


def auswerten(text: str) -> Auswertung:
    """Flat-File-CSV (oder notfalls datencsv) auswerten: Jahr, Monat und Indexwert je Zeile."""
    basisjahr = basisjahr_erkennen(text)
    if basisjahr is None:
        raise GenesisFehler("Das Basisjahr (z. B. „2020 = 100“) ist in der Antwort nicht eindeutig erkennbar. Es wird nichts gespeichert.")
    trenner = ";" if text.count(";") >= text.count(",") else ","
    zeilen = list(csv.reader(io.StringIO(text), delimiter=trenner))
    werte = _flatfile(zeilen) or _tabelle(zeilen)
    if not werte:
        kopf = next((z for z in zeilen if any(s.strip() for s in z)), [])
        raise GenesisFehler("Monatswerte in der Antwort nicht erkannt. Es wird nichts gespeichert. "
                            f"Erste Spalten: {_kurz(';'.join(kopf[:14]), 300)}")
    return Auswertung(basisjahr=basisjahr, werte=werte)


def _flatfile(zeilen: list[list[str]]) -> dict[date, Decimal]:
    """Flat-File: Kopfzeile mit Spalte für das Jahr (time), eine mit MONATxx und eine Wertspalte (value)."""
    if not zeilen:
        return {}
    kopf = [k.strip().lower() for k in zeilen[0]]
    daten = zeilen[1:]
    try:
        wert_i = next(i for i, k in enumerate(kopf) if k in ("value", "wert"))
    except StopIteration:
        return {}
    jahr_i = next((i for i, k in enumerate(kopf) if k in ("time", "zeit", "jahr")), None)
    if jahr_i is None:
        return {}
    monat_i = None
    for i in range(len(kopf)):
        spalte = [z[i] for z in daten if len(z) > i and z[i].strip()]
        if spalte and all(re.fullmatch(r"MONAT(0[1-9]|1[0-2])", s.strip(), re.I) for s in spalte):
            monat_i = i
            break
    if monat_i is None:
        return {}
    # Nur der Indexwert, keine Veränderungsraten: Spalte mit dem Inhaltscode, falls vorhanden
    code_i = next((i for i, k in enumerate(kopf) if k in ("value_variable_code", "content_code", "merkmal_code")), None)
    werte: dict[date, Decimal] = {}
    for z in daten:
        if len(z) <= max(wert_i, jahr_i, monat_i):
            continue
        if code_i is not None and len(z) > code_i and z[code_i].strip() and z[code_i].strip().upper() != "PREIS1":
            continue
        if not re.fullmatch(r"(19|20)\d\d", z[jahr_i].strip()):
            continue
        monat = _monat_aus(z[monat_i])
        wert = _zahl(z[wert_i])
        if monat and wert is not None:
            werte[date(int(z[jahr_i].strip()), monat, 1)] = wert
    return werte


def _tabelle(zeilen: list[list[str]]) -> dict[date, Decimal]:
    """Notfall für das klassische Tabellenformat: Zeilen „Jahr;Monatsname;Indexwert;…“."""
    werte: dict[date, Decimal] = {}
    for z in zeilen:
        if len(z) >= 3 and re.fullmatch(r"(19|20)\d\d", z[0].strip()):
            monat = _monat_aus(z[1])
            wert = _zahl(z[2])
            if monat and wert is not None:
                werte[date(int(z[0].strip()), monat, 1)] = wert
    return werte


# --- Vorschau und Übernahme ---

def vergleichen(db: Session, a: Auswertung) -> dict:
    neu, abweichend, gleich = [], [], 0
    vorhanden = {x.monat: Decimal(x.wert) for x in db.query(Verbraucherpreisindex).filter(Verbraucherpreisindex.basisjahr == a.basisjahr)}
    for monat, wert in sorted(a.werte.items()):
        alt = vorhanden.get(monat)
        if alt is None:
            neu.append({"monat": monat, "wert": float(wert)})
        elif alt != wert:
            abweichend.append({"monat": monat, "wert": float(wert), "vorhanden": float(alt)})
        else:
            gleich += 1
    hinweise = []
    bekannte = {j for (j,) in db.query(Verbraucherpreisindex.basisjahr).distinct()}
    if bekannte and a.basisjahr not in bekannte and a.basisjahr > max(bekannte):
        hinweise.append(f"Neues Basisjahr {a.basisjahr} = 100 (bisher {max(bekannte)}). Die Werte werden als eigene Reihe gespeichert; "
                        "Indexanpassungen rechnen künftig auf der neuen Basis.")
    if abweichend:
        hinweise.append("Einige Monate haben bei GENESIS einen anderen Wert als bisher erfasst. Sie werden nicht automatisch überschrieben – "
                        "bitte prüfen und bei Bedarf von Hand korrigieren.")
    return {"basisjahr": a.basisjahr, "neu": neu, "abweichend": abweichend, "unveraendert": gleich,
            "neuester_monat": max(a.werte) if a.werte else None, "hinweise": hinweise}


def _kein_datenquader(exc: Exception) -> bool:
    text = str(exc)
    return "Code 7000" in text or "Datenquader" in text


# Zeitrahmen für einen Abruf samt Ausweichversuchen: unter dem Lese-Zeitlimit von nginx (120 s, frontend/nginx.conf),
# damit bei einer GENESIS-Störung eine verständliche Meldung statt „502 Bad Gateway“ ankommt.
GESAMTZEIT = 100
EINZELZEIT = 60      # höchstens je Anfrage
MINDESTZEIT = 8      # weniger Restzeit lohnt keinen weiteren Versuch
_uhr = time.monotonic


def laden(tok: str, startjahr: int) -> tuple[Auswertung, list[int]]:
    """Abruf ab `startjahr`. Meldet GENESIS „kein Datenquader“ (Code 7000, 23.11.2026 auf dem Pi beobachtet – auch für
    nur das laufende Jahr), werden der Reihe nach weitere Formen der Anfrage versucht: letzte n Jahre (timeslices),
    ohne Zeiteinschränkung (danach gefiltert), zuletzt Jahr für Jahr. Liefert die Auswertung und die Jahre ohne Daten."""
    heute = zeitbasis.heute().year
    ende = _uhr() + GESAMTZEIT

    def rest() -> Optional[int]:
        r = int(ende - _uhr())
        return min(EINZELZEIT, r) if r >= MINDESTZEIT else None

    def zeit_vorbei(erster: Exception) -> GenesisFehler:
        return GenesisFehler(f"{erster} – Die Ausweichversuche wurden nach etwa {GESAMTZEIT} Sekunden abgebrochen. "
                             "GENESIS ist vermutlich gerade gestört; bitte später erneut versuchen.")
    try:
        return auswerten(entpacken(herunterladen(tok, startjahr, zeitlimit=EINZELZEIT))), []
    except GenesisFehler as exc:
        if not _kein_datenquader(exc):
            raise
        erster_fehler = exc
    for variante in ({"startjahr": startjahr, "format": "datencsv"}, {"startjahr": None, "zeitscheiben": heute - startjahr + 1},
                     {"startjahr": None}):
        if (zl := rest()) is None:
            raise zeit_vorbei(erster_fehler)
        try:
            a = auswerten(entpacken(herunterladen(tok, zeitlimit=zl, **variante)))
        except GenesisFehler as exc:
            if _kein_datenquader(exc):
                continue
            raise
        a.werte = {m: w for m, w in a.werte.items() if m.year >= startjahr}
        if a.werte:
            return a, []
    gesamt: Optional[Auswertung] = None
    fehlend: list[int] = []
    for jahr in range(startjahr, heute + 1):
        if (zl := rest()) is None:
            if gesamt is None:
                raise zeit_vorbei(erster_fehler)
            gesamt.nicht_abgerufen = list(range(jahr, heute + 1))
            break
        try:
            a = auswerten(entpacken(herunterladen(tok, jahr, zeitlimit=zl, endjahr=jahr)))
        except GenesisFehler as exc:
            if _kein_datenquader(exc):
                fehlend.append(jahr)
                continue
            raise
        if gesamt is None:
            gesamt = a
        elif a.basisjahr != gesamt.basisjahr:
            raise GenesisFehler(f"GENESIS liefert für {jahr} Basis {a.basisjahr} = 100, für frühere Jahre Basis {gesamt.basisjahr} = 100. "
                                "Bitte ein späteres Startjahr wählen.")
        else:
            gesamt.werte.update(a.werte)
    if gesamt is None:
        raise GenesisFehler(f"{erster_fehler} – Alle Abrufvarianten (Startjahr, letzte Jahre, ohne Einschränkung, Jahr für Jahr) "
                            "lieferten keine Daten. Ist die Tabelle 61111-0002 in GENESIS-Online gerade abrufbar?") from erster_fehler
    return gesamt, fehlend


def abrufen(db: Session, uebernehmen: bool, ausloeser: str = "hand", startjahr: Optional[int] = None,
            einmal_token: Optional[str] = None) -> dict:
    """Abruf mit Vorschau; mit `uebernehmen` werden nur neue Monate gespeichert. Jeder Abruf wird protokolliert.

    `einmal_token` wird nur für diesen Abruf verwendet – nie gespeichert und aus Meldungen entfernt.
    """
    tok = einmal_token or token()
    if not tok:
        raise GenesisFehler("Kein GENESIS-Token hinterlegt.")
    startjahr = startjahr or (STARTJAHR_HAND if ausloeser == "hand" else zeitbasis.heute().year - 3)
    if startjahr > zeitbasis.heute().year:
        raise GenesisFehler("Das Startjahr liegt in der Zukunft.")
    try:
        a, fehlend = laden(tok, startjahr)
        ergebnis = vergleichen(db, a)
        if fehlend:
            ergebnis["hinweise"].append("Für " + ", ".join(map(str, fehlend)) + " lieferte GENESIS keine Daten; die übrigen Jahre wurden einzeln abgerufen.")
        if a.nicht_abgerufen:
            ergebnis["hinweise"].append("Der Zeitrahmen reichte nicht für " + ", ".join(map(str, a.nicht_abgerufen))
                                        + "; diese Jahre fehlen noch. Bitte den Abruf später wiederholen.")
    except GenesisFehler as exc:
        meldung = str(exc).replace(tok, "***")
        db.add(VpiAbruf(zeitpunkt=zeitbasis.jetzt(), ausloeser=ausloeser, status="fehler", meldung=meldung))
        db.commit()
        raise GenesisFehler(meldung) from exc
    if uebernehmen:
        jetzt = zeitbasis.jetzt()
        for w in ergebnis["neu"]:
            db.add(Verbraucherpreisindex(monat=w["monat"], basisjahr=a.basisjahr, wert=Decimal(str(w["wert"])), quelle="genesis", erfasst_am=jetzt))
        db.add(VpiAbruf(zeitpunkt=jetzt, ausloeser=ausloeser, status="ok", basisjahr=a.basisjahr, neue=len(ergebnis["neu"]),
                        abweichungen=len(ergebnis["abweichend"]),
                        meldung=f"{len(ergebnis['neu'])} neue Monatswerte übernommen, {ergebnis['unveraendert']} unverändert"
                                + (f", {len(ergebnis['abweichend'])} abweichend (nicht überschrieben)" if ergebnis["abweichend"] else "") + "."))
        db.commit()
    return ergebnis


def abruf_faellig(db: Session, jetzt: datetime) -> bool:
    """Ab dem 16.: einmal am Tag, bis der Vormonat vorliegt."""
    lokal = zeitbasis.ortszeit(jetzt)
    if lokal.day < ABRUF_TAG or not token():
        return False
    vormonat = (lokal.date().replace(day=1) - timedelta(days=1)).replace(day=1)
    if db.query(Verbraucherpreisindex).filter(Verbraucherpreisindex.monat >= vormonat).first() is not None:
        return False
    heute = zeitbasis.nach_utc(datetime.combine(lokal.date(), datetime.min.time()))
    return db.query(VpiAbruf).filter(VpiAbruf.ausloeser == "plan", VpiAbruf.zeitpunkt >= heute).first() is None


def planer_schritt(db: Session, jetzt: Optional[datetime] = None) -> bool:
    jetzt = jetzt or zeitbasis.jetzt()
    try:
        if not abruf_faellig(db, jetzt):
            return False
    except geheim.GeheimFehler:
        return False
    try:
        abrufen(db, uebernehmen=True, ausloeser="plan")
    except GenesisFehler:
        pass  # steht im Abrufprotokoll
    return True
