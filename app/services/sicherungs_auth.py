"""TOTP-Schlüssel zur SQLite-Momentaufnahme und Auth-Schutz beim Offline-Restore."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import shutil
import sqlite3

from app import security
from app.services import geheim, totp

TOTP_DATEI = Path("geheim/geheimnisse.bin")


class SicherungsAuthFehler(RuntimeError):
    pass


def _tabellen(db: sqlite3.Connection) -> set[str]:
    return {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def totp_auszug(datenbank: Path, ablage: Path | None, *, nur_auszug: bool = False) -> dict:
    """Ordnet jedem aktiven Faktor der gesicherten DB genau seinen Schlüssel zu."""
    with closing(sqlite3.connect(datenbank.as_uri() + "?mode=ro", uri=True)) as db:
        faktoren = [] if "auth_faktoren" not in _tabellen(db) else db.execute(
            "SELECT benutzer_id, schluessel_version FROM auth_faktoren WHERE art = 'totp' AND aktiviert_am IS NOT NULL"
        ).fetchall()
    if not faktoren:
        if nur_auszug and ablage is not None and ablage.exists():
            raise SicherungsAuthFehler("Die Sicherung enthält eine TOTP-Ablage ohne aktive Faktoren.")
        return {}
    if ablage is None or not ablage.is_file():
        raise SicherungsAuthFehler("Zu den aktiven Authenticatoren fehlt die verschlüsselte TOTP-Ablage.")
    try:
        daten = geheim.aus_datei_lesen(ablage)
        auszug = {"auth-totp-versionen": {
            str(konto): {version: totp.schluessel_aus_ablage(daten, konto, version)} for konto, version in faktoren
        }}
    except (geheim.GeheimFehler, OSError, ValueError):
        raise SicherungsAuthFehler(
            "Die TOTP-Ablage passt nicht zum Datenbankstand oder lässt sich mit dem Instanzschlüssel nicht lesen."
        ) from None
    if nur_auszug and daten != auszug:
        raise SicherungsAuthFehler("Die gesicherte TOTP-Ablage enthält Daten außerhalb der aktiven Faktoren.")
    return auszug


def totp_datei_schreiben(ordner: Path, daten: dict) -> None:
    if not daten:
        return
    datei = ordner / TOTP_DATEI
    datei.parent.mkdir(mode=0o700)
    with os.fdopen(os.open(datei, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as ausgabe:
        ausgabe.write(geheim.verschluesseln(daten))


def auth_nach_restore(datenbank: Path) -> None:
    """Einmalnachweise aus einem älteren Stand dürfen nicht wieder gültig werden."""
    aenderungen = {
        "auth_sitzungen": "UPDATE auth_sitzungen SET widerrufen_am = CURRENT_TIMESTAMP WHERE widerrufen_am IS NULL",
        "konto_ruecksetzungen": "UPDATE konto_ruecksetzungen SET widerrufen_am = CURRENT_TIMESTAMP WHERE widerrufen_am IS NULL",
        "auth_wiederherstellungscodes": "UPDATE auth_wiederherstellungscodes SET verbraucht_am = CURRENT_TIMESTAMP WHERE verbraucht_am IS NULL",
        "auth_totp_vorstufen": "DELETE FROM auth_totp_vorstufen",
    }
    with closing(sqlite3.connect(datenbank)) as db, db:
        tabellen = _tabellen(db)
        for tabelle, sql in aenderungen.items():
            if tabelle in tabellen:
                db.execute(sql)
        if "auth_faktoren" in tabellen:
            db.execute("DELETE FROM auth_faktoren WHERE art = 'totp' AND aktiviert_am IS NULL")
            db.execute(
                "UPDATE auth_faktoren SET letzter_schritt = MAX(COALESCE(letzter_schritt, -1), ?) WHERE art = 'totp'",
                (totp._schritt(security.utc_now()) + 1,),
            )


@contextmanager
def restore_ziel(datenordner: Path):
    """Serialisiert Offline-Restores und schützt vorhandene Daten einschließlich SQLite-Nebendateien."""
    datenordner.mkdir(parents=True, exist_ok=True)
    sperre = datenordner / ".wiederherstellung.lock"
    try:
        sperre.mkdir(mode=0o700)
    except FileExistsError:
        raise SicherungsAuthFehler("Der Zielordner ist für eine Wiederherstellung gesperrt.") from None
    try:
        for name in ("vermetris.db", "vermetris.db-wal", "vermetris.db-shm", "vermetris.db-journal", "dokumente", "geheim"):
            pfad = datenordner / name
            leerer_ordner = name in {"dokumente", "geheim"} and pfad.is_dir() and not any(pfad.iterdir())
            if pfad.is_symlink() or (pfad.exists() and not leerer_ordner):
                raise SicherungsAuthFehler("Der Zielordner enthält Datenbank, Dokumente oder Geheimnisse. Keine Überschreibung erlaubt.")
        yield
    finally:
        sperre.rmdir()


def stand_einsetzen(stand: Path, datenordner: Path) -> None:
    datenbank = stand / "database.sqlite3"
    auth_nach_restore(datenbank)
    datenbank.chmod(0o600)
    installiert = []
    try:
        for quelle, name in ((stand / "documents", "dokumente"), (stand / TOTP_DATEI.parent, "geheim")):
            if quelle.exists():
                ziel = datenordner / name
                os.rename(quelle, ziel)
                installiert.append(ziel)
        # Die Datenbank wird erst nach den Dateien sichtbar. link überschreibt kein bestehendes Ziel.
        os.link(datenbank, datenordner / "vermetris.db")
    except OSError as exc:
        for ziel in reversed(installiert):
            shutil.rmtree(ziel)
        raise SicherungsAuthFehler("Der geprüfte Sicherungsstand konnte nicht eingesetzt werden.") from exc
