"""Startet den Browser-Testserver mit einer frischen DB und synthetischem Admin."""

import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config
import uvicorn

from app.security import password_hash


def main() -> None:
    with TemporaryDirectory(prefix="vermetris-e2e-") as ordner:
        wurzel = Path(ordner)
        dokumente = wurzel / "dokumente"
        dokumente.mkdir()
        os.environ.update(
            VERMETRIS_DATABASE_URL=f"sqlite:///{wurzel / 'vermetris.db'}",
            VERMETRIS_DOCUMENTS_DIR=str(dokumente),
            VERMETRIS_DATA_DIR=str(wurzel),
            VERMETRIS_PLANER="aus",
            VERMETRIS_AUTH_MODE="required",
            VERMETRIS_OEFFENTLICH="false",
            VERMETRIS_TRUSTED_PROXIES="",
            VERMETRIS_ADMIN_USER=os.environ["VERMETRIS_TEST_LOGIN"],
            VERMETRIS_ADMIN_PASSWORD_HASH=password_hash(os.environ["VERMETRIS_TEST_PASSWORT"]),
            VERMETRIS_SESSION_SECRET=secrets.token_urlsafe(48),
            VERMETRIS_COOKIE_SECURE="false",
        )
        command.upgrade(Config("alembic.ini"), "head")
        port = int(os.environ.get("VERMETRIS_E2E_BACKEND_PORT", "8000"))
        uvicorn.run("app.main:app", host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
