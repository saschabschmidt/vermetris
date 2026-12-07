"""Prüft die konfigurierte Datenbank: alle Tabellen vorhanden, Migrationsstand aktuell.

Aufruf im Projektordner:  python scripts/smoke_check.py
Die Datenbank kommt aus VERMETRIS_DATABASE_URL bzw. dem Standard data/vermetris.db.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import inspect  # noqa: E402

from app.db import Base, DatabaseNotMigratedError, assert_database_at_head, engine  # noqa: E402

print("Datenbank:", engine.url.render_as_string(hide_password=True))

vorhanden = set(inspect(engine).get_table_names())
erwartet = set(Base.metadata.tables)
fehlend = sorted(erwartet - vorhanden)
if fehlend:
    print("FEHLENDE TABELLEN:", fehlend)
    raise SystemExit(1)

try:
    head = assert_database_at_head()
except DatabaseNotMigratedError as exc:
    print(exc)
    raise SystemExit(1)

print(f"Schema-Smoke-Test: OK ({len(erwartet)} Tabellen, Revision {head})")
