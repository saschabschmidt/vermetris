"""Diagnose des GENESIS-Abrufs (24.11.2026): probiert mehrere Anfrageformen und zeigt die Antworten.

Nutzt den in Vermetris gespeicherten Token (oder GENESIS_TOKEN aus der Umgebung). Der Token wird in der Ausgabe
durch *** ersetzt; die Ausgabe kann also weitergegeben werden. Es wird nichts gespeichert.

    docker compose exec backend python -m scripts.genesis_diagnose
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from app import zeitbasis
from app.services import vpi_genesis as g

BASIS = "https://genesis.destatis.de/genesisWS/rest/2020/"


def _post(pfad: str, tok: str, felder: dict[str, str]) -> tuple[int, bytes]:
    anfrage = urllib.request.Request(BASIS + pfad, data=urllib.parse.urlencode(felder).encode(), method="POST", headers={
        "username": tok, "password": "", "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "Vermetris-Diagnose"})
    try:
        with urllib.request.urlopen(anfrage, timeout=90) as antwort:  # noqa: S310
            return antwort.status, antwort.read(g.MAX_BYTES)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(4000)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, str(getattr(exc, "reason", exc)).encode()


def main() -> None:
    tok = os.environ.get("GENESIS_TOKEN") or g.token()
    if not tok:
        raise SystemExit("Kein Token: in Vermetris speichern oder GENESIS_TOKEN setzen.")
    jahr = str(zeitbasis.heute().year - 1)
    tests = [
        ("Anmeldung prüfen (helloworld/logincheck)", "helloworld/logincheck", {"language": "de"}),
        ("Tabelle suchen (catalogue/tables 61111-0002)", "catalogue/tables", {"selection": g.TABELLE, "area": "all", "language": "de"}),
        ("tablefile ffcsv ab Vorjahr", "data/tablefile", {"name": g.TABELLE, "startyear": jahr, "format": "ffcsv", "language": "de"}),
        ("tablefile ffcsv ab Vorjahr mit compress/transpose=false (Anfrage bis 24.11.2026)", "data/tablefile",
         {"name": g.TABELLE, "compress": "false", "transpose": "false", "startyear": jahr, "format": "ffcsv", "language": "de"}),
        ("tablefile ffcsv ab 2010", "data/tablefile", {"name": g.TABELLE, "startyear": "2010", "format": "ffcsv", "language": "de"}),
        ("tablefile datencsv ab Vorjahr", "data/tablefile", {"name": g.TABELLE, "startyear": jahr, "format": "datencsv", "language": "de"}),
        ("tablefile csv ab Vorjahr", "data/tablefile", {"name": g.TABELLE, "startyear": jahr, "format": "csv", "language": "de"}),
        ("tablefile ffcsv ohne Zeitraum", "data/tablefile", {"name": g.TABELLE, "format": "ffcsv", "language": "de"}),
        ("tablefile ffcsv timeslices=1", "data/tablefile", {"name": g.TABELLE, "timeslices": "1", "format": "ffcsv", "language": "de"}),
        ("table (JSON) ab Vorjahr", "data/table", {"name": g.TABELLE, "startyear": jahr, "language": "de"}),
        ("tablefile ffcsv area=all ab Vorjahr", "data/tablefile", {"name": g.TABELLE, "area": "all", "startyear": jahr, "format": "ffcsv", "language": "de"}),
    ]
    for titel, pfad, felder in tests:
        status, inhalt = _post(pfad, tok, felder)
        auswertung = ""
        try:
            a = g.auswerten(g.entpacken(inhalt))
            auswertung = f" → {len(a.werte)} Monatswerte, Basis {a.basisjahr}, neuester {max(a.werte):%m/%Y}"
        except Exception as exc:  # noqa: BLE001 – Diagnose
            auswertung = f" → nicht auswertbar: {exc}"
        roh = inhalt[:400].decode("utf-8", "replace") if inhalt[:2] != b"PK" else "(ZIP-Datei)"
        try:
            d = json.loads(inhalt)
            if isinstance(d, dict) and isinstance(d.get("Status"), dict):
                roh = f"Status {d['Status'].get('Code')}: {d['Status'].get('Content')}"
        except ValueError:
            pass
        print(f"== {titel}\n   HTTP {status}{auswertung}\n   {' '.join(roh.split())[:400]}".replace(tok, "***"))


if __name__ == "__main__":
    main()
