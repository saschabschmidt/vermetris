"""Die App verwaltet kein Schema mehr selbst, sondern prüft beim Start den Alembic-Stand."""
import asyncio

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

import app.main as main_module
from app.config import MIGRATIONS_DIR
from app.db import DatabaseNotMigratedError, assert_database_at_head, make_engine


def _url(tmp_path, name):
    return f"sqlite:///{(tmp_path / name).as_posix()}"


def _upgrade(url):
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


def test_leere_datenbank_wird_abgelehnt(tmp_path):
    engine = make_engine(_url(tmp_path, "leer.sqlite"))
    try:
        with pytest.raises(DatabaseNotMigratedError, match="alembic upgrade head"):
            assert_database_at_head(engine)
    finally:
        engine.dispose()


def test_veraltete_datenbank_wird_mit_revision_abgelehnt(tmp_path):
    url = _url(tmp_path, "alt.sqlite")
    _upgrade(url)
    engine = make_engine(url)
    try:
        # Eine vorhandene Versionszeile genügt für die Startprüfung.
        with engine.begin() as conn:
            conn.exec_driver_sql("UPDATE alembic_version SET version_num = ?", ("zb1a20261204",))
        with pytest.raises(DatabaseNotMigratedError, match="zb1a20261204"):
            assert_database_at_head(engine)
    finally:
        engine.dispose()


def test_migrierte_datenbank_wird_akzeptiert(tmp_path):
    url = _url(tmp_path, "aktuell.sqlite")
    _upgrade(url)
    engine = make_engine(url)
    try:
        head = assert_database_at_head(engine)
    finally:
        engine.dispose()
    assert head


def test_app_start_legt_keine_tabellen_mehr_an(tmp_path, monkeypatch):
    engine = make_engine(_url(tmp_path, "start.sqlite"))
    monkeypatch.setattr("app.db.engine", engine)
    try:
        with pytest.raises(DatabaseNotMigratedError):
            asyncio.run(main_module.on_startup())
        assert inspect(engine).get_table_names() == []
    finally:
        engine.dispose()


def test_sqlite_ordner_wird_beim_engine_aufbau_angelegt(tmp_path):
    ziel = tmp_path / "data" / "vermetris.db"
    engine = make_engine(f"sqlite:///{ziel.as_posix()}")
    engine.dispose()
    assert ziel.parent.is_dir()
