from pathlib import Path

from app import config

ROOT = Path(__file__).resolve().parents[1]


def test_standardpfad_liegt_im_projektordner_unabhaengig_vom_arbeitsverzeichnis(monkeypatch, tmp_path):
    monkeypatch.delenv(config.DATABASE_URL_ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    assert config.get_database_url() == f"sqlite:///{(ROOT / 'data' / 'vermetris.db').as_posix()}"


def test_umgebungsvariable_ueberschreibt_den_standard(monkeypatch):
    monkeypatch.setenv(config.DATABASE_URL_ENV, "postgresql://user:pass@localhost/vermetris")
    assert config.get_database_url() == "postgresql://user:pass@localhost/vermetris"


def test_testsitzung_nutzt_eigene_datenbank():
    # conftest.py stellt vor jedem App-Import auf eine temporäre Datenbank um.
    url = config.get_database_url()
    assert url != config.DEFAULT_DATABASE_URL
    assert "vermetris-tests-" in url


def test_sqlite_erkennung():
    assert config.is_sqlite("sqlite:////tmp/x.db")
    assert not config.is_sqlite("postgresql://user:pass@localhost/vermetris")


def test_sqlite_elternordner_wird_angelegt(tmp_path):
    ziel = tmp_path / "neu" / "unter" / "x.sqlite"
    config.ensure_sqlite_directory(f"sqlite:///{ziel.as_posix()}")
    assert ziel.parent.is_dir()


def test_keine_ordner_fuer_nicht_dateibasierte_urls(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config.ensure_sqlite_directory("sqlite://")
    config.ensure_sqlite_directory("postgresql://user:pass@localhost/vermetris")
    assert list(tmp_path.iterdir()) == []
