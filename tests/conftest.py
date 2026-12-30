# tests/conftest.py
from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path

# Tests dürfen nie eine Entwicklungs- oder Produktivdatenbank berühren.
# Deshalb wird VOR jedem Import aus `app` auf eine eigene, temporäre Datenbank
# umgestellt; eine bereits gesetzte Variable wird bewusst überschrieben.
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="vermetris-tests-"))
os.environ["VERMETRIS_AUTH_MODE"] = "required"
os.environ["VERMETRIS_ADMIN_USER"] = "TEST-Admin"
os.environ["VERMETRIS_SESSION_SECRET"] = "TEST-Sitzungsschluessel-nur-fuer-temporaere-Tests"
os.environ["VERMETRIS_COOKIE_SECURE"] = "false"
os.environ.pop("VERMETRIS_TRUST_NGINX_REAL_IP", None)
os.environ.pop("VERMETRIS_TRUSTED_PROXIES", None)
os.environ["VERMETRIS_OEFFENTLICH"] = "false"
TEST_PASSWORT = "TEST-Passwort-lang-genug-Admin"
os.environ["VERMETRIS_DATABASE_URL"] = f"sqlite:///{(_TEST_DB_DIR / 'app.sqlite').as_posix()}"
# Ebenso für Dokumente: nie in data/dokumente des Projektordners schreiben.
_TEST_DOK_DIR = _TEST_DB_DIR / "dokumente"
_TEST_DOK_DIR.mkdir()
os.environ["VERMETRIS_DOCUMENTS_DIR"] = str(_TEST_DOK_DIR)
# Kein Planer der Datensicherung im Hintergrund während der Tests.
os.environ["VERMETRIS_PLANER"] = "aus"
# Zeitzone der Tests: zeitbasis.heute() und date.today() in Tests liefern denselben Kalendertag,
# auch wenn lokal z. B. in Europe/Berlin getestet wird.
os.environ["VERMETRIS_TZ"] = "UTC"
os.environ["TZ"] = "UTC"
# PDF-Tests suchen Text im Inhaltsstrom; mit eingebetteten TrueType-Schriften ist er dort nicht lesbar.
# tests/test_pdf_schrift.py prüft die Unicode-Schrift gesondert.
os.environ["VERMETRIS_PDF_UNICODE"] = "aus"
if hasattr(time, "tzset"):
    time.tzset()

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402

from app import security  # noqa: E402
from app.models_auth import AuthZustand, Rolle  # noqa: E402
from app.services import benutzer  # noqa: E402
from app.config import MIGRATIONS_DIR, get_database_url  # noqa: E402
# Wichtig: Modelle importieren, damit Base.metadata alle Tabellen kennt
from app.db import Base, get_db, make_engine  # noqa: E402
import app.models  # noqa: E402,F401
import app.models_extensions  # noqa: E402,F401
from app.main import app  # noqa: E402

# PBKDF2 mit Produktiv-Runden (600.000) ist pro Hash zu langsam für ~800 Anmeldungen
# in der Testsuite. Die Tests arbeiten deshalb mit dieser klar benannten, niedrigen
# Rundenzahl; Produktivcode liest weiterhin security.ITERATIONS (Standard:
# security.ITERATIONS_PRODUKTIV). Tests, die Hashing/Rehash/Rundenzahl selbst prüfen,
# setzen security.ITERATIONS per monkeypatch wieder auf den Produktivwert.
TEST_PBKDF2_RUNDEN = 1_000
security.ITERATIONS = TEST_PBKDF2_RUNDEN

# Leere Schema-Vorlage: einmal pro Testprozess wird die Datei mit allen Tabellen
# erzeugt; db_session kopiert sie je Test per shutil.copyfile nach tmp_path.
_SCHEMA_VORLAGE = _TEST_DB_DIR / "schema-vorlage.sqlite"


@pytest.fixture(scope="session", autouse=True)
def _schema_vorlage():
    engine = make_engine(f"sqlite:///{_SCHEMA_VORLAGE.as_posix()}")
    Base.metadata.create_all(bind=engine)
    engine.dispose()
    yield


@pytest.fixture(scope="session", autouse=True)
def _migrierte_app_datenbank():
    """Bringt die App-Datenbank der Testsitzung per Alembic auf head – wie im Betrieb.

    Der App-Start prüft den Migrationsstand; ohne diesen Schritt schlüge jeder
    TestClient-Start fehl.
    """
    os.environ["VERMETRIS_ADMIN_PASSWORD_HASH"] = security.password_hash(TEST_PASSWORT)
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", get_database_url())
    command.upgrade(cfg, "head")
    yield
    shutil.rmtree(_TEST_DB_DIR, ignore_errors=True)


@pytest.fixture()
def db_session(tmp_path) -> Session:
    db_path = tmp_path / "test.sqlite"
    shutil.copyfile(_SCHEMA_VORLAGE, db_path)
    # Wie im Betrieb: SQLite mit aktiven Fremdschlüsseln.
    engine = make_engine(f"sqlite:///{db_path}")
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def auth_unangemeldet(db_session, monkeypatch):
    db_session.add_all([Rolle(schluessel="admin"), AuthZustand(id=1)])
    db_session.commit()
    benutzer.bootstrap(db_session)

    def _override_get_db():
        try:
            yield db_session
        except Exception:
            db_session.rollback()
            raise

    monkeypatch.setitem(app.dependency_overrides, get_db, _override_get_db)
    monkeypatch.setattr(app.state, "auth_session_factory", sessionmaker(bind=db_session.get_bind()), raising=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def client(auth_unangemeldet):
    login = auth_unangemeldet.post("/auth/login", json={
        "benutzername": "TEST-Admin", "passwort": TEST_PASSWORT,
    })
    assert login.status_code == 200
    auth_unangemeldet.headers["X-Vermetris-CSRF"] = login.json()["csrf_token"]
    return auth_unangemeldet


def _pdf_texte(teil) -> list[str]:
    from reportlab.platypus import KeepTogether, Paragraph, Table

    if isinstance(teil, str):
        return [teil]
    if isinstance(teil, Table):
        return [t for zeile in teil._cellvalues for zelle in zeile for t in _pdf_texte(zelle)]
    if isinstance(teil, (list, tuple)):
        return [t for x in teil for t in _pdf_texte(x)]
    if isinstance(teil, KeepTogether):
        return _pdf_texte(teil._content)
    return [teil.getPlainText()] if isinstance(teil, Paragraph) else []


@pytest.fixture
def pdf_text(monkeypatch):
    """Text eines PDF-Berichts aus seinen Bausteinen (Absätze und Tabellenzellen in Lesereihenfolge)."""
    from reportlab.platypus import SimpleDocTemplate

    gelesen: list[str] = []
    bauen = SimpleDocTemplate.build

    def mitlesen(self, story, *args, **kw):
        gelesen[:] = _pdf_texte(list(story))
        return bauen(self, story, *args, **kw)

    monkeypatch.setattr(SimpleDocTemplate, "build", mitlesen)

    def lesen(antwort) -> str:
        assert antwort.status_code == 200, antwort.text
        assert antwort.content.startswith(b"%PDF")
        return " ".join(" ".join(gelesen).split())

    return lesen
