from __future__ import annotations

from functools import lru_cache
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import MIGRATIONS_DIR, ensure_sqlite_directory, get_database_url, is_sqlite
from app.models import Base  # noqa: F401  (wird von Tests und Skripten über app.db importiert)
# registriert alle Erweiterungsmodelle auf Base.metadata
import app.models_auth  # noqa: F401
import app.models_extensions  # noqa: F401
import app.models_mahnwesen  # noqa: F401

SQLALCHEMY_DATABASE_URL = get_database_url()


def make_engine(url: str) -> Engine:
    ensure_sqlite_directory(url)
    # check_same_thread ist ein reiner SQLite-Parameter; andere Treiber lehnen ihn ab.
    # timeout = SQLite busy_timeout in Sekunden: parallele Anfragen warten auf eine
    # Schreibsperre, statt sofort mit "database is locked" abzubrechen.
    connect_args = {"check_same_thread": False, "timeout": 15} if is_sqlite(url) else {}
    engine = create_engine(url, connect_args=connect_args, hide_parameters=True)
    if is_sqlite(url):
        # SQLite prüft Fremdschlüssel nur, wenn es pro Verbindung eingeschaltet wird.
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def sqlite_schreibsperre(db: Session) -> None:
    """Reserviert die SQLite-Schreibsperre vor dem Lesen zu ändernder Daten."""
    if db.get_bind().dialect.name == "sqlite":
        conn = db.connection()
        if not conn.connection.driver_connection.in_transaction:
            conn.exec_driver_sql("BEGIN IMMEDIATE")


engine = make_engine(SQLALCHEMY_DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Einzige Session-Dependency für alle Router (in Tests per dependency_overrides ersetzbar)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class DatabaseNotMigratedError(RuntimeError):
    """Die Datenbank steht nicht auf dem aktuellen Alembic-Stand."""


@lru_cache(maxsize=None)
def _alembic_head(migrationsordner: str) -> str:
    """Ermittelt die Head-Revision des Migrationsordners (pro Prozess nur einmal)."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    cfg = Config()
    # ConfigParser interpretiert "%" als Interpolation.
    cfg.set_main_option("script_location", migrationsordner.replace("%", "%%"))
    return ScriptDirectory.from_config(cfg).get_current_head()


def assert_database_at_head(bind: Engine | None = None) -> str:
    """Prüft, ob die Datenbank auf der neuesten Alembic-Revision steht.

    Das Schema wird ausschließlich über Alembic verwaltet; die App legt keine
    Tabellen an. Gibt die Head-Revision zurück oder wirft DatabaseNotMigratedError.
    """
    from alembic.runtime.migration import MigrationContext

    bind = bind if bind is not None else engine
    head = _alembic_head(str(MIGRATIONS_DIR))

    with bind.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()

    if current != head:
        raise DatabaseNotMigratedError(
            f"Datenbank {bind.url.render_as_string(hide_password=True)} steht auf Revision "
            f"{current or '(keine)'}, erwartet wird {head}. "
            "Bitte im Projektordner `alembic upgrade head` ausführen."
        )
    return head
