"""Wiederherstellung und Selbsttest der restic-Datensicherung (23.11.2026).

Wiederherstellen (Vermetris gestoppt, Datenordner leer), siehe docs/backup-restore.md:

    docker compose run --rm --no-deps backend python -m scripts.sicherung_restic restore \\
        --repo /sicherung/vermetris --target /app/data

    docker compose run --rm --no-deps backend python -m scripts.sicherung_restic restore \\
        --webdav-url https://cloud.example.de/remote.php/dav/files/NAME/ --webdav-benutzer NAME \\
        --webdav-ordner vermetris-sicherung --target /app/data

    docker compose run --rm --no-deps backend python -m scripts.sicherung_restic restore \\
        --smb-server nas.local --smb-freigabe sicherung --smb-ordner vermetris-sicherung --smb-benutzer NAME \\
        --target /app/data

Das Sicherungspasswort (Notfallblatt) wird abgefragt oder aus RESTIC_PASSWORD gelesen, das WebDAV-Passwort
ebenso (oder WEBDAV_PASSWORT), das SMB-Passwort (oder SMB_PASSWORT). Ohne Passwort ist keine Wiederherstellung möglich.

Sicherung aus der Kommandozeile auslösen (z. B. vor jedem Update; dieselbe Sicherung wie
„Jetzt sichern“ in der Oberfläche, für alle aktiven Ziele):

    docker compose exec backend python -m scripts.sicherung_restic sichern

Selbsttest (für CI und nach Updates; schreibt nur in einen temporären Ordner):

    python -m scripts.sicherung_restic selbsttest
"""
from __future__ import annotations

import argparse
import getpass
import os
import tempfile
from pathlib import Path

from app import zeitbasis
from app.models_extensions import SicherungZiel
from app.services import sicherung as s


def _pw(env: str, frage: str) -> str:
    wert = os.environ.get(env)
    if wert:
        return wert
    return getpass.getpass(frage)


def _ziel(args: argparse.Namespace) -> SicherungZiel:
    if args.repo:
        return SicherungZiel(id=0, name="Kommandozeile", art="repo", pfad=args.repo, angelegt_am=zeitbasis.jetzt())
    if args.webdav_url or args.webdav_ordner:
        if not (args.webdav_url and args.webdav_ordner):
            raise s.SicherungsFehler("Bitte --webdav-url und --webdav-ordner zusammen angeben.")
        return SicherungZiel(id=0, name="Kommandozeile", art="webdav", pfad=args.webdav_ordner, url=args.webdav_url,
                             benutzer=args.webdav_benutzer, anbieter=args.anbieter, http_erlaubt=False, angelegt_am=zeitbasis.jetzt())
    if args.smb_server or args.smb_freigabe or args.smb_ordner:
        if not (args.smb_server and args.smb_freigabe and args.smb_benutzer and args.smb_ordner):
            raise s.SicherungsFehler("Bitte --smb-server, --smb-freigabe, --smb-ordner und --smb-benutzer zusammen angeben "
                                   "(Unterordner wie in Einstellungen → Datensicherung angezeigt, ohne das angehängte /vermetris).")
        return SicherungZiel(id=0, name="Kommandozeile", art="smb", pfad=args.smb_ordner, url=args.smb_server,
                             benutzer=args.smb_benutzer, port=args.smb_port, freigabe=args.smb_freigabe,
                             smb_domaene=args.smb_domaene, http_erlaubt=False, angelegt_am=zeitbasis.jetzt())
    raise s.SicherungsFehler("Bitte --repo oder --webdav-url mit --webdav-ordner oder --smb-server mit --smb-freigabe angeben.")


def selbsttest() -> None:
    with tempfile.TemporaryDirectory(prefix="vermetris-selbsttest-") as t:
        tmp = Path(t)
        pw = s.passwort_erzeugen()
        (tmp / "ziel").mkdir()
        ziel = SicherungZiel(id=0, name="Selbsttest", art="repo", pfad=str(tmp / "ziel" / "vermetris"), angelegt_am=zeitbasis.jetzt())
        s._restic(ziel, pw, ["init"])
        stand = tmp / "stand"
        manifest = s.momentaufnahme(stand)
        s._restic(ziel, pw, ["backup", "--json", "--host", s.RESTIC_HOST, "--tag", s.RESTIC_TAG, str(stand)])
        s._restic(ziel, pw, ["check"])
        ergebnis = s.wiederherstellen(ziel, pw, tmp / "wieder")
        assert ergebnis["alembic_revision"] == manifest["alembic_revision"]
        assert (tmp / "wieder" / "vermetris.db").is_file() and (tmp / "wieder" / "dokumente").is_dir()
        print(f"Selbsttest OK: {len(manifest['eintraege'])} Dateien, Revision {manifest['alembic_revision']}, {s.werkzeuge()}")


def sichern_cli() -> int:
    from app.db import SessionLocal, assert_database_at_head
    assert_database_at_head()
    with SessionLocal() as db:
        ergebnis = s.sichern(db, ausloeser="hand")
    for meldung in ergebnis.meldungen:
        print(f"Fehler: {meldung}")
    if ergebnis.fehler and not ergebnis.meldungen:
        print("Fehler: Kein verbundenes Sicherungsziel, kein Sicherungspasswort oder Momentaufnahme fehlgeschlagen. "
              "Details im Protokoll unter Einstellungen → Datensicherung.")
    print(f"Sicherung abgeschlossen: {ergebnis.ok} Ziel(e) erfolgreich, {ergebnis.fehler} Fehler.")
    return 1 if ergebnis.fehler else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Vermetris: restic-Datensicherung (sichern, wiederherstellen, selbsttest)")
    cmds = parser.add_subparsers(dest="command", required=True)
    r = cmds.add_parser("restore")
    r.add_argument("--repo", help="restic-Repository, z. B. /sicherung/vermetris")
    r.add_argument("--webdav-url")
    r.add_argument("--webdav-benutzer")
    r.add_argument("--webdav-ordner")
    r.add_argument("--anbieter", default="nextcloud", choices=["nextcloud", "owncloud", "other"])
    r.add_argument("--smb-server", help="Hostname oder IP des NAS, z. B. nas.local")
    r.add_argument("--smb-port", type=int, default=s.SMB_PORT_STANDARD)
    r.add_argument("--smb-freigabe", help="Name der Freigabe (Share)")
    r.add_argument("--smb-ordner", help="Unterordner wie in Einstellungen → Datensicherung angezeigt (ohne das angehängte /vermetris)")
    r.add_argument("--smb-benutzer")
    r.add_argument("--smb-domaene")
    r.add_argument("--snapshot", default="latest")
    r.add_argument("--target", default="/app/data")
    r.add_argument("--totp-ablage", type=Path, help="Passende separat gesicherte Geheimnisdatei für Format 1")
    l = cmds.add_parser("liste")
    for p in (l,):
        p.add_argument("--repo")
        p.add_argument("--webdav-url")
        p.add_argument("--webdav-benutzer")
        p.add_argument("--webdav-ordner")
        p.add_argument("--anbieter", default="nextcloud", choices=["nextcloud", "owncloud", "other"])
        p.add_argument("--smb-server")
        p.add_argument("--smb-port", type=int, default=s.SMB_PORT_STANDARD)
        p.add_argument("--smb-freigabe")
        p.add_argument("--smb-ordner", help="Unterordner wie in Einstellungen → Datensicherung angezeigt (ohne das angehängte /vermetris)")
        p.add_argument("--smb-benutzer")
        p.add_argument("--smb-domaene")
    cmds.add_parser("selbsttest")
    cmds.add_parser("sichern", help="Sicherung jetzt ausführen (wie „Jetzt sichern“ in der Oberfläche, alle aktiven Ziele)")
    args = parser.parse_args()
    try:
        if args.command == "selbsttest":
            selbsttest()
            return
        if args.command == "sichern":
            raise SystemExit(sichern_cli())
        ziel = _ziel(args)
        pw = _pw("RESTIC_PASSWORD", "Sicherungspasswort (Notfallblatt): ")
        dav = _pw("WEBDAV_PASSWORT", "WebDAV-Passwort: ") if ziel.art == "webdav" else None
        smb = _pw("SMB_PASSWORT", "SMB-Passwort: ") if ziel.art == "smb" else None
        if args.command == "liste":
            print(s._restic(ziel, pw, ["snapshots", "--host", s.RESTIC_HOST], dav_passwort=dav, smb_passwort=smb))
            return
        m = s.wiederherstellen(ziel, pw, Path(args.target), args.snapshot, dav_passwort=dav, smb_passwort=smb, totp_ablage=args.totp_ablage)
        print(f"Wiederherstellung erfolgreich: Stand vom {m.get('erstellt_am')}, {len(m['eintraege'])} Dateien, "
              f"Revision {m.get('alembic_revision')}. Vermetris erst jetzt wieder starten.")
    except s.SicherungsFehler as exc:
        parser.exit(1, f"Fehler: {exc}\n")


if __name__ == "__main__":
    main()
