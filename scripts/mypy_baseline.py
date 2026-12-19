"""Typprüfung mit Baseline: mypy darf keine neuen Befunde melden.

Der Altbestand hat noch viele mypy-Befunde. Damit die Typprüfung trotzdem verbindlich ist,
steht der bekannte Stand in `mypy-baseline.txt`: je Datei und Fehlercode die Anzahl der Befunde.

- Mehr Befunde als in der Baseline (auch in neuen Dateien, die dort nicht stehen) → Fehler.
  Neue Dateien sind damit von Anfang an frei von Befunden, geänderte Dateien können nicht schlechter werden.
- Weniger Befunde als in der Baseline → ebenfalls Fehler mit dem Hinweis, die Baseline zu verkleinern.
  So sinkt die Zahl nur, und behobene Befunde kommen nicht unbemerkt zurück.

Aufruf:
    python scripts/mypy_baseline.py                 # prüfen (wie in der CI)
    python scripts/mypy_baseline.py --aktualisieren # Baseline auf den aktuellen Stand setzen

Die Baseline nur verkleinern. Wer sie für neue Befunde vergrößert, begründet das im Pull Request.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
BASELINE = PROJEKT / "mypy-baseline.txt"
ZEILE = re.compile(r"^(?P<datei>[^:\s]+\.pyi?):(?P<zeile>\d+):(?:\d+:)? error: (?P<text>.*?)(?:\s+\[(?P<code>[a-z0-9-]+)\])?$")

Schluessel = tuple[str, str]


def mypy_ausfuehren() -> tuple[int, str]:
    ergebnis = subprocess.run(
        [sys.executable, "-m", "mypy", "app", "--no-error-summary", "--no-pretty", "--show-error-codes"],
        cwd=PROJEKT, capture_output=True, text=True,
    )
    return ergebnis.returncode, ergebnis.stdout + ergebnis.stderr


def befunde_lesen(ausgabe: str) -> tuple[Counter[Schluessel], dict[Schluessel, list[str]]]:
    zaehler: Counter[Schluessel] = Counter()
    zeilen: dict[Schluessel, list[str]] = {}
    for zeile in ausgabe.splitlines():
        treffer = ZEILE.match(zeile.strip())
        if not treffer:
            continue
        schluessel = (treffer["datei"].replace(os.sep, "/"), treffer["code"] or "ohne-code")
        zaehler[schluessel] += 1
        zeilen.setdefault(schluessel, []).append(zeile.strip())
    return zaehler, zeilen


def baseline_lesen() -> Counter[Schluessel]:
    zaehler: Counter[Schluessel] = Counter()
    if not BASELINE.exists():
        return zaehler
    for zeile in BASELINE.read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        datei, code, anzahl = zeile.split()
        zaehler[(datei, code)] = int(anzahl)
    return zaehler


def baseline_schreiben(zaehler: Counter[Schluessel]) -> None:
    kopf = [
        "# Bekannte mypy-Befunde je Datei und Fehlercode (Datei, Code, Anzahl).",
        "# Erzeugt mit: python scripts/mypy_baseline.py --aktualisieren",
        "# Nur verkleinern; neue Befunde gehören behoben, nicht in diese Liste.",
    ]
    inhalt = [f"{datei} {code} {anzahl}" for (datei, code), anzahl in sorted(zaehler.items()) if anzahl]
    BASELINE.write_text("\n".join(kopf + inhalt) + "\n", encoding="utf-8")


def zusammenfassung_schreiben(text: str) -> None:
    ziel = os.environ.get("GITHUB_STEP_SUMMARY")
    if ziel:
        with open(ziel, "a", encoding="utf-8") as datei:
            datei.write(text + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--aktualisieren", action="store_true", help="Baseline auf den aktuellen Stand setzen")
    args = parser.parse_args()

    rueckgabe, ausgabe = mypy_ausfuehren()
    aktuell, zeilen = befunde_lesen(ausgabe)
    if rueckgabe not in (0, 1) or (rueckgabe == 1 and not aktuell):
        # mypy ist abgebrochen (z. B. Syntax- oder Konfigurationsfehler), statt Befunde zu melden.
        print(ausgabe)
        print("mypy ist nicht regulär durchgelaufen.")
        return 2

    if args.aktualisieren:
        baseline_schreiben(aktuell)
        print(f"Baseline geschrieben: {sum(aktuell.values())} Befunde in {len({d for d, _ in aktuell})} Dateien.")
        return 0

    baseline = baseline_lesen()
    neu = {k: aktuell[k] - baseline[k] for k in aktuell if aktuell[k] > baseline[k]}
    weniger = {k: baseline[k] - aktuell[k] for k in baseline if baseline[k] > aktuell[k]}
    gesamt, gesamt_baseline = sum(aktuell.values()), sum(baseline.values())

    print(f"mypy: {gesamt} Befunde, Baseline {gesamt_baseline}.")
    if neu:
        print("\nNeue Befunde (mehr als in der Baseline):")
        for (datei, code), anzahl in sorted(neu.items()):
            print(f"\n{datei} [{code}]: {anzahl} mehr als erlaubt")
            for zeile in zeilen[(datei, code)]:
                print(f"  {zeile}")
    if weniger:
        print("\nWeniger Befunde als in der Baseline, bitte verkleinern mit"
              " `python scripts/mypy_baseline.py --aktualisieren`:")
        for (datei, code), anzahl in sorted(weniger.items()):
            print(f"  {datei} [{code}]: {anzahl} weniger")

    if neu:
        zusammenfassung_schreiben(f"### mypy\n\n{gesamt} Befunde, Baseline {gesamt_baseline}: "
                                  f"{sum(neu.values())} neue Befunde.")
        return 1
    if weniger:
        zusammenfassung_schreiben(f"### mypy\n\n{gesamt} Befunde, Baseline {gesamt_baseline}: "
                                  "Baseline bitte verkleinern.")
        return 1
    zusammenfassung_schreiben(f"### mypy\n\n{gesamt} Befunde, entspricht der Baseline.")
    print("Keine neuen Befunde.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
