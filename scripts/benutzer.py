"""Offline-Wege für Benutzerkonten: Admin-Notfall und Einmalcode für die Ersteinrichtung.

`einmalcode LOGIN` gibt einen kurz gültigen Einmalcode aus, mit dem der Kontoinhaber unter
„Passwort festlegen“ sein Passwort setzt. Im öffentlichen Modus öffnet erst diese Einlösung die
Einrichtung des zweiten Faktors (M-10a), etwa für das erste Admin-Konto einer neuen Instanz.
"""
from __future__ import annotations

import argparse
import getpass

from app import security
from app.db import SessionLocal, assert_database_at_head
from app.models_auth import Benutzer
from app.services.benutzer import BenutzerKonflikt, admin_notfall, ruecksetzung_erteilen, schreibsperre


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    befehle = parser.add_subparsers(dest="aktion", required=True)
    reset = befehle.add_parser("admin-zuruecksetzen")
    reset.add_argument("login")
    einmal = befehle.add_parser("einmalcode", help="Einmalcode zum Festlegen des Passworts und zur Faktoreinrichtung")
    einmal.add_argument("login")
    args = parser.parse_args()

    assert_database_at_head()
    if args.aktion == "einmalcode":
        einmalcode(args.login)
        return
    passwort = getpass.getpass("Neues Admin-Passwort: ")
    if passwort != getpass.getpass("Passwort wiederholen: "):
        raise SystemExit("Die Passwörter stimmen nicht überein.")
    try:
        security.neues_passwort_validieren(passwort)
        wert = security.password_hash(passwort)
        with SessionLocal() as db:
            admin_notfall(db, args.login, wert)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print("Admin-Passwort geändert. Frühere Sitzungen und Rücksetz-Tokens sind widerrufen.")


def einmalcode(login: str) -> None:
    try:
        schluessel = security.login_validieren(login)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    with SessionLocal() as db:
        schreibsperre(db)
        konto = db.query(Benutzer).filter(Benutzer.login_schluessel == schluessel).one_or_none()
        if konto is None:
            raise SystemExit("Für diesen Benutzernamen wurde kein Konto gefunden.")
        try:
            token, ablauf = ruecksetzung_erteilen(db, konto, konto.id)
        except BenutzerKonflikt as exc:
            raise SystemExit(str(exc)) from None
        db.commit()
    print(f"Einmalcode (gültig bis {ablauf:%d.%m.%Y %H:%M} UTC, nur einmal verwendbar):")
    print(token)
    print("Unter „Passwort festlegen“ einlösen. Frühere Sitzungen des Kontos sind widerrufen.")


if __name__ == "__main__":
    main()
