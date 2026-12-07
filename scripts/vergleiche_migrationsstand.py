"""Vergleicht zwei frische SQLite-Datenbanken aus Alembic-Läufen."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3


def _json_wert(wert: bytes) -> dict[str, str]:
    return {"blob": wert.hex()}


def _json(wert) -> str:
    return json.dumps(wert, ensure_ascii=False, sort_keys=True, default=_json_wert)


def _sql_normalisiert(sql: str | None) -> str | None:
    if sql is None:
        return None  # Implizite SQLite-Indizes haben keinen CREATE-Ausdruck.
    return "\n".join(zeile.strip() for zeile in sql.strip().splitlines())


def datenbankstand(pfad: Path) -> dict:
    """Liest Schema, PRAGMAs und sämtliche Tabellenzeilen ohne Schreibzugriff."""
    with closing(sqlite3.connect(pfad.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        objekte = {}
        tabellen = {}
        daten = {}
        for art, name, tabelle, sql in db.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
        ):
            objekte[art, name] = (tabelle, _sql_normalisiert(sql))
            if art == "table":
                tabellen[name] = {
                    pragma: db.execute(f"SELECT * FROM pragma_{pragma}(?)", (name,)).fetchall()
                    for pragma in ("table_info", "index_list", "foreign_key_list")
                }
                bezeichner = '"' + name.replace('"', '""') + '"'
                daten[name] = sorted(_json(zeile) for zeile in db.execute(f"SELECT * FROM {bezeichner}"))
        return {
            "sqlite_master": objekte,
            "Tabellen-PRAGMAs": tabellen,
            "Tabellendaten": daten,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("referenz", type=Path, help="Über die alte Kette migrierte, frische SQLite-Datei")
    parser.add_argument("basis", type=Path, help="Über die Basis migrierte, frische SQLite-Datei")
    args = parser.parse_args()
    referenz = datenbankstand(args.referenz)
    basis = datenbankstand(args.basis)

    ok = True
    for bereich, erwartet in referenz.items():
        erhalten = basis[bereich]
        abweichend = [name for name in sorted(erwartet.keys() | erhalten.keys())
                      if erwartet.get(name) != erhalten.get(name)]
        if abweichend:
            ok = False
            print(f"{bereich}: abweichend bei " + ", ".join(map(str, abweichend)))
        else:
            pruefsumme = hashlib.sha256(_json(sorted(erwartet.items())).encode()).hexdigest()
            print(f"{bereich}: identisch ({len(erwartet)} Einträge), SHA-256 {pruefsumme}")

    anzahl = Counter(art for art, _ in referenz["sqlite_master"])
    print("Schema (Referenz): " + ", ".join(
        f"{anzahl[art]} {bezeichnung}"
        for art, bezeichnung in (("table", "Tabellen"), ("index", "Indizes"),
                                 ("trigger", "Trigger"), ("view", "Views"))
    ))
    print("Befüllte Tabellen (Referenz): " + ", ".join(
        f"{name}={len(zeilen)}" for name, zeilen in referenz["Tabellendaten"].items() if zeilen
    ))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
