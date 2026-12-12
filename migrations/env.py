from logging.config import fileConfig
import pathlib
import sys

from alembic import context
from sqlalchemy import create_engine, pool

# Projektstamm in den Suchpfad, damit `app` importierbar ist.
BASE_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.config import ensure_sqlite_directory, get_database_url  # noqa: E402
from app.models import Base  # noqa: E402
import app.models_auth  # noqa: E402,F401
import app.models_extensions  # noqa: E402,F401  (registriert die Erweiterungsmodelle)
import app.models_mahnwesen  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """Eine explizit gesetzte sqlalchemy.url (z. B. aus Tests) hat Vorrang,
    sonst gilt dieselbe Konfiguration wie für die App (app/config.py)."""
    return config.get_main_option("sqlalchemy.url") or get_database_url()


def run_migrations_offline() -> None:
    """Migrationen als SQL-Skript ausgeben, ohne Datenbankverbindung."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Migrationen gegen die konfigurierte Datenbank ausführen."""
    url = _database_url()
    ensure_sqlite_directory(url)
    connectable = create_engine(url, poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            # SQLite kann Spalten nur per Tabellen-Neuaufbau ändern; autogenerate
            # erzeugt dafür batch_alter_table-Blöcke.
            render_as_batch=True,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
