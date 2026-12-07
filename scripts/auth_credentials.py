"""Erzeugt Werte für den einmaligen .env-Admin-Bootstrap, ohne das Passwort auszugeben.

Aufrufen: python -m scripts.auth_credentials
Nur Standardbibliothek plus app.security.
"""
from __future__ import annotations

import getpass
import secrets

from app.security import MIN_PASSWORD_LENGTH, neues_passwort_validieren, password_hash


def main() -> None:
    one = getpass.getpass(f"Admin-Passwort (mindestens {MIN_PASSWORD_LENGTH} Zeichen): ")
    two = getpass.getpass("Passwort wiederholen: ")
    if one != two:
        raise SystemExit("Die Passwörter stimmen nicht überein.")
    try:
        neues_passwort_validieren(one)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print()
    print("# Diese Werte unter .env eintragen und Datei vor anderen Nutzern schützen:")
    print("VERMETRIS_ADMIN_USER=admin")
    print(f"VERMETRIS_ADMIN_PASSWORD_HASH={password_hash(one)}")
    print(f"VERMETRIS_SESSION_SECRET={secrets.token_urlsafe(48)}")
    print("VERMETRIS_COOKIE_SECURE=false")
    print("# Bei HTTPS unbedingt VERMETRIS_COOKIE_SECURE=true verwenden.")


if __name__ == "__main__":
    main()
