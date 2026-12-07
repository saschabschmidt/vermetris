"""Zentrale Konfiguration von Vermetris.

Alle Einstellungen kommen aus Umgebungsvariablen. Die Standardwerte sind für die
lokale Entwicklung gedacht; ein Betrieb in Docker oder auf einem Server setzt sie
explizit. Neue Einstellungen gehören hierher, nicht verstreut in einzelne Module.
"""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy.engine import make_url

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"

DATABASE_URL_ENV = "VERMETRIS_DATABASE_URL"
# Absoluter Pfad: unabhängig davon, aus welchem Ordner die App gestartet wird.
DEFAULT_DATABASE_URL = f"sqlite:///{(PROJECT_ROOT / 'data' / 'vermetris.db').as_posix()}"


def get_database_url() -> str:
    """Datenbank-URL aus VERMETRIS_DATABASE_URL, sonst data/vermetris.db im Projektordner."""
    return os.environ.get(DATABASE_URL_ENV) or DEFAULT_DATABASE_URL


def sitzung_leerlauf_minuten() -> int:
    """Leerlaufgrenze in Minuten (Standard 30, zulässig sind 5 bis 480)."""
    try:
        minuten = int(os.environ.get("VERMETRIS_SITZUNG_LEERLAUF_MINUTEN", "30"))
        if 5 <= minuten <= 480:
            return minuten
    except ValueError:
        pass
    raise RuntimeError("VERMETRIS_SITZUNG_LEERLAUF_MINUTEN muss eine ganze Zahl zwischen 5 und 480 sein.")


def is_sqlite(url: str) -> bool:
    return make_url(url).get_backend_name() == "sqlite"


def ensure_sqlite_directory(url: str) -> None:
    """Legt bei dateibasiertem SQLite den Elternordner an; SQLite tut das nicht selbst."""
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite":
        return
    database = parsed.database
    if not database or database == ":memory:" or database.startswith("file:"):
        return
    Path(database).parent.mkdir(parents=True, exist_ok=True)


DOCUMENTS_DIR_ENV = "VERMETRIS_DOCUMENTS_DIR"
DEFAULT_DOCUMENTS_DIR = PROJECT_ROOT / "data" / "dokumente"
# Obergrenze je Datei; größere Uploads werden mit HTTP 413 abgelehnt.
MAX_DOCUMENT_BYTES = 25 * 1024 * 1024


def get_documents_dir() -> Path:
    """Ablageort der Dokumente: VERMETRIS_DOCUMENTS_DIR, sonst data/dokumente im Projektordner.

    Ein eigener Ort (z. B. eine eingebundene NAS-Freigabe) wird nie automatisch
    angelegt: Fehlt er, ist vermutlich die Freigabe nicht eingebunden.
    """
    eigener = os.environ.get(DOCUMENTS_DIR_ENV)
    return Path(eigener).expanduser() if eigener else DEFAULT_DOCUMENTS_DIR


def documents_dir_is_custom() -> bool:
    return bool(os.environ.get(DOCUMENTS_DIR_ENV))


def get_data_dir() -> Path:
    """Datenordner (Datenbank, Geheimnisablage, Arbeitsordner der Datensicherung).

    VERMETRIS_DATA_DIR, sonst der Ordner der SQLite-Datenbank, sonst data/ im Projektordner.
    """
    eigener = os.environ.get("VERMETRIS_DATA_DIR")
    if eigener:
        return Path(eigener).expanduser()
    url = make_url(get_database_url())
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:" and not url.database.startswith("file:"):
        return Path(url.database).expanduser().resolve().parent
    return PROJECT_ROOT / "data"


def get_sqlite_path() -> Path | None:
    """Pfad der SQLite-Datenbankdatei, sonst None (andere Datenbank)."""
    url = make_url(get_database_url())
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:" or url.database.startswith("file:"):
        return None
    return Path(url.database).expanduser().resolve()
