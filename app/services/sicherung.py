"""Datensicherung über die Oberfläche mit restic (Entscheidungen B-1 bis B-5, 23.11.2026).

Ablauf einer Sicherung:
1. Wartungstor schließen: neue ändernde Anfragen erhalten kurz 503, laufende werden abgewartet.
2. Momentaufnahme in `<Datenordner>/.sicherung/stand`: SQLite per Online-Backup-API, verschlüsselte Schlüssel
   zu aktiven Authenticatoren und Dokumente als harte Links oder Kopie.
3. Tor öffnen – das dauert typischerweise Sekunden.
4. Manifest mit SHA-256 je Datei, Prüfung der SQLite-Kopie.
5. Je aktivem Ziel: `restic backup`, danach `restic forget --prune` nach den Aufbewahrungsregeln.

Ziele: lokaler Ordner (USB, NAS oder Samba, auf dem Rechner eingehängt), WebDAV/Nextcloud und
Netzwerkfreigabe SMB/NAS (beide über rclone; beim SMB-Ziel spricht Vermetris das NAS selbst an, ohne Einhängen auf dem Host).
restic verschlüsselt alles; das Passwort steht im Notfallblatt. Wiederherstellung nur per Kommandozeile
(`python -m scripts.sicherung_restic restore`), Prüfung inkl. Probe-Wiederherstellung über die Oberfläche.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import fcntl
import tempfile
import threading
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from functools import lru_cache
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator, Optional
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app import zeitbasis
from app.config import get_data_dir, get_documents_dir, get_sqlite_path
from app.models_extensions import SicherungEinstellung, SicherungLauf, SicherungZiel
from app.services import geheim, sicherungs_auth

log = logging.getLogger("vermetris.sicherung")

FORMAT = 2
BLOCK = 1024 * 1024
RESTIC_HOST = "vermetris"
RESTIC_TAG = "vermetris"
PASSWORT_ZEICHEN = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # ohne 0/O, 1/I
ZEITLIMIT_SICHERUNG = 6 * 3600
ZEITLIMIT_KURZ = 300
SMB_PORT_STANDARD = 445
SMB_HINWEIS_OEFFENTLICH = "SMB nur im eigenen Netz verwenden. Die Sicherung selbst ist durch restic verschlüsselt."
# Hostnamen ohne Punkt oder mit diesen Endungen gelten als eigenes Netz (kein öffentlicher Domainname).
_SMB_LOKALE_ENDUNGEN = (".local", ".lan", ".home", ".internal", ".corp", ".localdomain")


class SicherungsFehler(RuntimeError):
    pass


# --- Wartungstor ---

class Wartungstor:
    """Hält ändernde Anfragen für die Dauer der Momentaufnahme an (Sekunden), Lesen bleibt möglich."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._aktiv = 0
        self._zu = False

    def betreten(self) -> bool:
        with self._cond:
            if self._zu:
                return False
            self._aktiv += 1
            return True

    def verlassen(self) -> None:
        with self._cond:
            self._aktiv -= 1
            self._cond.notify_all()

    @property
    def zu(self) -> bool:
        return self._zu

    @contextmanager
    def geschlossen(self, warten: float = 30.0) -> Iterator[None]:
        with self._cond:
            self._zu = True
            if not self._cond.wait_for(lambda: self._aktiv == 0, timeout=warten):
                self._zu = False
                self._cond.notify_all()
                raise SicherungsFehler("Es laufen gerade Änderungen, die nicht rechtzeitig fertig wurden. Bitte später erneut sichern.")
        try:
            yield
        finally:
            with self._cond:
                self._zu = False
                self._cond.notify_all()


TOR = Wartungstor()
_LAUF = threading.Lock()  # immer nur ein Sicherungs- oder Prüflauf


def laeuft() -> bool:
    return _LAUF.locked()


def _lauf_sperren():
    """Sperrt Sicherung und Prüfung über Threads (Planer, Oberfläche) und Prozesse hinweg.

    Die Kommandozeile (`scripts.sicherung_restic sichern`) läuft als eigener Prozess im selben
    Container; ohne Dateisperre könnten zwei Läufe denselben Arbeitsordner (`stand`) beschreiben.
    """
    if not _LAUF.acquire(blocking=False):
        raise SicherungsFehler("Es läuft bereits eine Sicherung oder Prüfung.")
    try:
        ordner = arbeitsordner()
        ordner.mkdir(parents=True, exist_ok=True, mode=0o700)
        datei = open(ordner / "lauf.sperre", "a")
        try:
            fcntl.flock(datei, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            datei.close()
            raise SicherungsFehler("Es läuft bereits eine Sicherung oder Prüfung.") from None
        return datei
    except BaseException:
        _LAUF.release()
        raise


def _lauf_freigeben(datei) -> None:
    try:
        fcntl.flock(datei, fcntl.LOCK_UN)
        datei.close()
    finally:
        _LAUF.release()


# --- Pfade ---

def arbeitsordner() -> Path:
    return get_data_dir() / ".sicherung"


def _umgebung_basis() -> dict[str, str]:
    a = arbeitsordner()
    for o in (a / "cache", a / "home"):
        o.mkdir(parents=True, exist_ok=True, mode=0o700)
    return {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": str(a / "home"),
            "RESTIC_CACHE_DIR": str(a / "cache"), "TZ": os.environ.get("TZ", "Europe/Berlin"),
            "RCLONE_CONFIG": str(a / "home" / "rclone-leer.conf"), "LANG": "C.UTF-8"}


@lru_cache(maxsize=1)
def werkzeuge() -> dict[str, Optional[str]]:
    """Versionen von restic und rclone; einmal je Prozess ermittelt (Installation erfordert ohnehin einen Neustart)."""
    ergebnis: dict[str, Optional[str]] = {}
    for prog, arg in (("restic", "version"), ("rclone", "version")):
        if shutil.which(prog) is None:
            ergebnis[prog] = None
            continue
        try:
            r = subprocess.run([prog, arg], capture_output=True, text=True, timeout=20)
            ergebnis[prog] = (r.stdout.strip().splitlines() or ["?"])[0]
        except (OSError, subprocess.SubprocessError):
            ergebnis[prog] = None
    return ergebnis


# --- Einstellungen und Passwort ---

def einstellung(db: Session) -> SicherungEinstellung:
    e = db.get(SicherungEinstellung, 1)
    if e is None:
        e = SicherungEinstellung(id=1, aktiv=False, rhythmus="taeglich", uhrzeit="03:15", wochentag=6, behalten_taeglich=7,
                                 behalten_woechentlich=4, behalten_monatlich=12, pruefen_tage=30)
        db.add(e)
        db.flush()
    return e


def einstellung_lesen(db: Session) -> SicherungEinstellung:
    """Wie einstellung(), legt aber nichts an (für lesende Anfragen)."""
    return db.get(SicherungEinstellung, 1) or SicherungEinstellung(
        id=1, aktiv=False, rhythmus="taeglich", uhrzeit="03:15", wochentag=6, behalten_taeglich=7, behalten_woechentlich=4,
        behalten_monatlich=12, pruefen_tage=30)


def passwort_erzeugen() -> str:
    roh = "".join(secrets.choice(PASSWORT_ZEICHEN) for _ in range(32))  # 32 × 5 Bit = 160 Bit
    return "-".join(roh[i:i + 4] for i in range(0, 32, 4))


def passwort() -> Optional[str]:
    return geheim.holen("sicherung", "passwort")


def einrichten(db: Session, vorhandenes: Optional[str] = None) -> bool:
    """Erzeugt das Sicherungspasswort oder übernimmt ein vorhandenes (Notfallblatt), falls noch keins gespeichert ist.

    Gibt True zurück, wenn ein Passwort gesetzt wurde. Ein gespeichertes Passwort wird nie überschrieben.
    """
    if passwort():
        return False
    if vorhandenes is not None and vorhandenes.strip():
        if len(vorhandenes.strip()) < 12:
            raise SicherungsFehler("Das Passwort vom Notfallblatt ist länger. Bitte vollständig mit Bindestrichen eingeben.")
        geheim.setzen(vorhandenes.strip(), "sicherung", "passwort")
    else:
        geheim.setzen(passwort_erzeugen(), "sicherung", "passwort")
    einstellung(db).eingerichtet_am = zeitbasis.jetzt()
    return True


# --- Ziele ---

def smb_server_hinweis(server: Optional[str]) -> Optional[str]:
    """Hinweis (keine Sperre), wenn der SMB-Server keine private Adresse bzw. keinen Namen aus dem eigenen Netz ist."""
    server = (server or "").strip()
    try:
        ip = ipaddress.ip_address(server)
        privat = ip.is_private or ip.is_link_local  # RFC 1918, Link-Local, IPv6 ULA (fc00::/7)
    except ValueError:
        privat = "." not in server or server.lower().endswith(_SMB_LOKALE_ENDUNGEN)
    return None if privat else SMB_HINWEIS_OEFFENTLICH


def ziel_hinweis(ziel: SicherungZiel) -> Optional[str]:
    if ziel.art == "smb":
        return smb_server_hinweis(ziel.url)
    return None


def ziel_pruefen(art: str, pfad: str, url: Optional[str], http_erlaubt: bool, *,
                 port: Optional[int] = None, freigabe: Optional[str] = None,
                 domaene: Optional[str] = None, benutzer: Optional[str] = None) -> None:
    if art == "lokal":
        p = Path(pfad)
        if not p.is_absolute():
            raise SicherungsFehler("Bitte einen absoluten Pfad angeben, wie ihn das Backend sieht (bei Docker z. B. /sicherung).")
        p = p.resolve()
        for geschuetzt in (get_data_dir().resolve(), get_documents_dir().resolve()):
            if p == geschuetzt or p.is_relative_to(geschuetzt) or geschuetzt.is_relative_to(p):
                raise SicherungsFehler(f"Das Ziel darf nicht im Daten- oder Dokumentenordner liegen und ihn nicht enthalten ({geschuetzt}).")
        if not p.is_dir():
            raise SicherungsFehler(f"Ordner {p} gibt es nicht. Ist der Datenträger eingehängt (bei Docker: über VERMETRIS_SICHERUNG_ORDNER freigegeben)? "
                                   "Unter Docker sieht Vermetris nur /sicherung (VERMETRIS_SICHERUNG_ORDNER). Für ein NAS die Zielart „Netzwerkfreigabe“ verwenden.")
        if not os.access(p, os.W_OK):
            raise SicherungsFehler(f"Vermetris darf in {p} nicht schreiben (Benutzer {os.getuid()}).")
    elif art == "webdav":
        teile = urlsplit(url or "")
        if teile.scheme not in ("https", "http") or not teile.netloc:
            raise SicherungsFehler("Bitte die WebDAV-Adresse vollständig angeben, z. B. https://cloud.example.de/remote.php/dav/files/NAME/.")
        if teile.scheme == "http" and not http_erlaubt:
            raise SicherungsFehler("Unverschlüsseltes http überträgt Benutzername und Passwort lesbar. Nur im eigenen Netz und nur ausdrücklich erlauben.")
        if teile.username or teile.password:
            raise SicherungsFehler("Benutzername und Passwort bitte nicht in die Adresse schreiben, sondern in die eigenen Felder.")
        if not re.fullmatch(r"[A-Za-z0-9._\-/ ]{1,200}", pfad) or ".." in pfad.split("/"):
            raise SicherungsFehler("Ordner auf dem Server: nur Buchstaben, Ziffern, Leerzeichen, . _ - und /.")
    elif art == "smb":
        server = (url or "").strip()
        if not server or len(server) > 200 or not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]+", server) or ".." in server:
            raise SicherungsFehler("Server: Hostname oder IP-Adresse ohne Schema und Pfad, z. B. nas.local oder 192.168.1.10 (IPv6 in eckigen Klammern).")
        try:
            ipaddress.ip_address(server.strip("[]"))
        except ValueError:
            if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?", server):
                raise SicherungsFehler("Server: ungültiger Hostname.")
        if port is not None and not 1 <= int(port) <= 65535:
            raise SicherungsFehler("Port: 1 bis 65535 (Standard 445).")
        fre = (freigabe or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9._\- ]{1,63}", fre) or ".." in fre:
            raise SicherungsFehler("Freigabe: Name des Shares, nur Buchstaben, Ziffern, Leerzeichen, . _ - (z. B. sicherung).")
        if not (benutzer or "").strip():
            raise SicherungsFehler("Bitte den Benutzer für die Anmeldung an der Freigabe angeben.")
        dom = (domaene or "").strip()
        if dom and (len(dom) > 100 or not re.fullmatch(r"[A-Za-z0-9.\-]+", dom)):
            raise SicherungsFehler("Domäne: nur Buchstaben, Ziffern, . und - (optional).")
        if not re.fullmatch(r"[A-Za-z0-9._\-/ ]{0,200}", pfad) or ".." in pfad.split("/"):
            raise SicherungsFehler("Unterordner in der Freigabe: nur Buchstaben, Ziffern, Leerzeichen, . _ - und /.")
    else:
        raise SicherungsFehler("Unbekannte Zielart.")


def gleicher_datentraeger(ziel: SicherungZiel) -> bool:
    if ziel.art != "lokal":
        return False
    try:
        return os.stat(ziel.pfad).st_dev == os.stat(get_data_dir()).st_dev
    except OSError:
        return False


def _repository(ziel: SicherungZiel) -> str:
    if ziel.art == "lokal":
        return str(Path(ziel.pfad) / "vermetris")
    if ziel.art == "repo":  # nur Kommandozeile: Pfad des restic-Repositorys direkt
        return ziel.pfad
    if ziel.art == "smb":
        basis = f"rclone:vmziel:{(ziel.freigabe or '').strip('/')}"
        unter = (ziel.pfad or "").strip("/")
        if unter:
            basis += f"/{unter}"
        return f"{basis}/vermetris"
    return f"rclone:vmziel:{ziel.pfad.strip('/') or 'vermetris-sicherung'}"


def ziel_anzeige(ziel: SicherungZiel) -> str:
    if ziel.art == "lokal":
        return str(Path(ziel.pfad) / "vermetris")
    if ziel.art == "repo":
        return ziel.pfad
    if ziel.art == "smb":
        # Alle für die Wiederherstellung nötigen Angaben (ohne Passwort): Server, Port, Freigabe, Unterordner, Benutzer, Domäne.
        unter = (ziel.pfad or "").strip("/")
        dom = f"{ziel.smb_domaene}\\" if ziel.smb_domaene else ""
        return f"smb://{dom}{ziel.benutzer or ''}@{(ziel.url or '').strip()}:{ziel.port or SMB_PORT_STANDARD}/{(ziel.freigabe or '').strip('/')}{'/' + unter if unter else ''}"
    return f"{(ziel.url or '').rstrip('/')}/{ziel.pfad.strip('/')}"


def _obscure(wert: str) -> str:
    try:
        r = subprocess.run(["rclone", "obscure", "-"], input=wert, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SicherungsFehler("rclone ist nicht installiert; WebDAV- und SMB-Ziele brauchen rclone (im Docker-Image enthalten).") from exc
    if r.returncode != 0 or not r.stdout.strip():
        raise SicherungsFehler("rclone konnte das Passwort nicht aufbereiten.")
    return r.stdout.strip()


def _umgebung(ziel: SicherungZiel, pw: str, dav_passwort: Optional[str] = None,
              smb_passwort: Optional[str] = None) -> tuple[dict[str, str], list[str]]:
    """Umgebung für den restic-Unterprozess. Zugangsdaten stehen nur hier (nie in Argumenten), das SMB-Passwort nur obscured."""
    env = _umgebung_basis()
    env["RESTIC_PASSWORD"] = pw
    env["RESTIC_REPOSITORY"] = _repository(ziel)
    geheime = [pw]
    if ziel.art == "webdav":
        dav_pw = dav_passwort if dav_passwort is not None else (geheim.holen("sicherung", "ziele", str(ziel.id), "webdav_passwort") or "")
        env.update({"RCLONE_LOW_LEVEL_RETRIES": "3", "RCLONE_CONTIMEOUT": "30s", "RCLONE_CONFIG_VMZIEL_TYPE": "webdav", "RCLONE_CONFIG_VMZIEL_URL": ziel.url or "",
                    "RCLONE_CONFIG_VMZIEL_VENDOR": ziel.anbieter or "other", "RCLONE_CONFIG_VMZIEL_USER": ziel.benutzer or ""})
        if dav_pw:
            env["RCLONE_CONFIG_VMZIEL_PASS"] = _obscure(dav_pw)
            geheime += [dav_pw, env["RCLONE_CONFIG_VMZIEL_PASS"]]
    elif ziel.art == "smb":
        smb_pw = smb_passwort if smb_passwort is not None else (geheim.holen("sicherung", "ziele", str(ziel.id), "smb_passwort") or "")
        env.update({"RCLONE_LOW_LEVEL_RETRIES": "3", "RCLONE_CONTIMEOUT": "30s", "RCLONE_CONFIG_VMZIEL_TYPE": "smb",
                    "RCLONE_CONFIG_VMZIEL_HOST": (ziel.url or "").strip(), "RCLONE_CONFIG_VMZIEL_PORT": str(ziel.port or SMB_PORT_STANDARD),
                    "RCLONE_CONFIG_VMZIEL_USER": ziel.benutzer or ""})
        if ziel.smb_domaene:
            env["RCLONE_CONFIG_VMZIEL_DOMAIN"] = ziel.smb_domaene
        if smb_pw:
            env["RCLONE_CONFIG_VMZIEL_PASS"] = _obscure(smb_pw)
            geheime += [smb_pw, env["RCLONE_CONFIG_VMZIEL_PASS"]]
    return env, geheime


def _bereinigen(text: str, geheime: list[str]) -> str:
    for g in geheime:
        if g:
            text = text.replace(g, "***")
    zeilen = [z for z in text.strip().splitlines() if z.strip()]
    return "\n".join(zeilen[-12:])[:2000]


class ResticFehler(SicherungsFehler):
    def __init__(self, code: int = 1, text: str = "") -> None:
        super().__init__(text)
        self.code = code
        self.text = text


def _smb_fehler(text: str, server: str = "") -> str:
    """rclone-/SMB-Fehlermeldungen in verständliche Hinweise übersetzen (nie mit Passwort im Text)."""
    t = text.lower()
    if any(k in t for k in ("status_logon_failure", "logon failure", "access_denied", "access denied", "status_access_denied", "bad username", "authentication")):
        return "Anmeldung an der Netzwerkfreigabe fehlgeschlagen. Bitte Benutzer, Passwort und Domäne prüfen."
    if "status_bad_network_name" in t or "bad network name" in t:
        return "Freigabe nicht gefunden. Bitte den Namen der Freigabe prüfen."
    if "no such host" in t or "server misbehaving" in t:
        name = (server or "").strip()
        titel = f"Der Servername „{name}“" if name else "Der Servername"
        return (f"{titel} lässt sich im Container nicht auflösen. Namen wie nas.local oder NetBIOS-Namen funktionieren "
                "unter Docker meist nicht – bitte die IP-Adresse des NAS eintragen.")
    if any(k in t for k in ("negotiate", "protocol", "nt_status_not_supported")):
        return "Das NAS bietet kein SMB2/SMB3 an. Bitte SMB2 oder SMB3 in den Freigabe-Einstellungen aktivieren."
    if any(k in t for k in ("connection refused", "no route to host", "i/o timeout", "timeout", "dial tcp", "unreachable")):
        return "SMB-Server nicht erreichbar. Bitte Server und Port prüfen (Standard 445)."
    return text


def _restic(ziel: SicherungZiel, pw: str, args: list[str], zeitlimit: int = ZEITLIMIT_KURZ, cwd: Optional[Path] = None,
            dav_passwort: Optional[str] = None, smb_passwort: Optional[str] = None) -> str:
    if shutil.which("restic") is None:
        raise SicherungsFehler("restic ist nicht installiert (im Docker-Image enthalten; sonst z. B. „brew install restic“).")
    env, geheime = _umgebung(ziel, pw, dav_passwort, smb_passwort)
    try:
        r = subprocess.run(["restic", *args], env=env, capture_output=True, text=True, timeout=zeitlimit, cwd=cwd)
    except subprocess.TimeoutExpired as exc:
        raise SicherungsFehler(f"restic {args[0]}: Zeitlimit überschritten.") from exc
    if r.returncode != 0:
        meldung = f"restic {args[0]}: " + _bereinigen(r.stderr or r.stdout, geheime)
        if ziel.art == "smb":
            meldung = _smb_fehler(meldung, ziel.url or "")
        raise ResticFehler(code=r.returncode, text=meldung)
    return r.stdout


def verbinden(db: Session, ziel: SicherungZiel) -> str:
    """Repository am Ziel anlegen oder – falls vorhanden – prüfen, ob das Passwort passt."""
    pw = passwort()
    if not pw:
        raise SicherungsFehler("Zuerst die Datensicherung einrichten (Passwort erzeugen).")
    ziel_pruefen(ziel.art, ziel.pfad, ziel.url, ziel.http_erlaubt, port=ziel.port, freigabe=ziel.freigabe,
                 domaene=ziel.smb_domaene, benutzer=ziel.benutzer)
    try:
        _restic(ziel, pw, ["cat", "config"], zeitlimit=120)
        meldung = "Vorhandene Sicherung am Ziel gefunden, Passwort passt."
    except ResticFehler as exc:
        text = exc.text.lower()
        if "wrong password" in text or "no key found" in text or exc.code == 12:
            raise SicherungsFehler("Am Ziel liegt bereits eine Sicherung mit einem anderen Passwort. "
                                   "Bitte einen anderen Ordner wählen oder die alte Sicherung entfernen.") from exc
        if exc.code == 10 or "does not exist" in text or "is there a repository" in text or "unable to open config" in text \
                or "no such file" in text or "not found" in text:
            _restic(ziel, pw, ["init"], zeitlimit=300)
            meldung = "Sicherung am Ziel angelegt."
        else:
            raise
    ziel.verbunden_am = zeitbasis.jetzt()
    return meldung


# --- Momentaufnahme und Manifest ---

def _hash(pfad: Path) -> tuple[str, int]:
    d = hashlib.sha256()
    n = 0
    with pfad.open("rb") as f:
        for teil in iter(lambda: f.read(BLOCK), b""):
            d.update(teil)
            n += len(teil)
    return d.hexdigest(), n


def db_pruefen(pfad: Path) -> str:
    if not pfad.is_file():
        raise SicherungsFehler(f"Datenbank fehlt: {pfad.name}")
    try:
        with closing(sqlite3.connect(f"file:{pfad}?mode=ro", uri=True)) as db:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise SicherungsFehler("SQLite-Integritätsprüfung fehlgeschlagen.")
            zeile = db.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.DatabaseError as exc:
        raise SicherungsFehler("Datenbank nicht lesbar oder nicht migriert.") from exc
    if zeile is None:
        raise SicherungsFehler("Alembic-Revision fehlt.")
    return zeile[0]


def momentaufnahme(ziel: Path) -> dict[str, Any]:
    """Konsistenter Stand von Datenbank, Dokumenten und aktiven Authenticatoren."""
    db_pfad = get_sqlite_path()
    if db_pfad is None:
        raise SicherungsFehler("Die Datensicherung über die Oberfläche unterstützt derzeit nur SQLite.")
    dokumente = get_documents_dir()
    if not dokumente.is_dir():
        raise SicherungsFehler(f"Dokumentenablage {dokumente} nicht verfügbar (NAS eingehängt?). Sicherung abgebrochen.")
    if ziel.exists():
        shutil.rmtree(ziel)
    ziel.mkdir(parents=True, mode=0o700)
    (ziel / "documents").mkdir(mode=0o700)
    with TOR.geschlossen():
        datenbank = ziel / "database.sqlite3"
        with closing(sqlite3.connect(db_pfad.as_uri() + "?mode=ro", uri=True)) as quelle, \
                closing(sqlite3.connect(datenbank)) as kopie:
            quelle.backup(kopie)
        try:
            totp_daten = sicherungs_auth.totp_auszug(datenbank.resolve(), geheim.datei())
            sicherungs_auth.totp_datei_schreiben(ziel, totp_daten)
        except sicherungs_auth.SicherungsAuthFehler as exc:
            raise SicherungsFehler(str(exc)) from None
        for p in sorted(dokumente.rglob("*")):
            rel = p.relative_to(dokumente)
            if p.is_symlink():
                raise SicherungsFehler(f"Symlink in der Dokumentablage wird nicht gesichert: {rel}")
            neu = ziel / "documents" / rel
            if p.is_dir():
                neu.mkdir(parents=True, exist_ok=True)
            elif p.is_file():
                neu.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(p, neu)
                except OSError:
                    shutil.copy2(p, neu)
            else:
                raise SicherungsFehler(f"Unzulässiger Dateityp in der Dokumentablage: {rel}")
    revision = db_pruefen(ziel / "database.sqlite3")
    eintraege: dict[str, dict[str, Any]] = {}
    for p in sorted(ziel.rglob("*")):
        if p.is_file():
            h, n = _hash(p)
            eintraege[p.relative_to(ziel).as_posix()] = {"sha256": h, "size": n}
    manifest = {"format": FORMAT, "erstellt_am": zeitbasis.jetzt().isoformat(timespec="seconds"), "alembic_revision": revision,
                "eintraege": eintraege}
    (ziel / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=1), encoding="utf-8")
    return manifest


def stand_finden(wurzel: Path) -> Path:
    """Sucht in einer Wiederherstellung den Ordner mit manifest.json und database.sqlite3."""
    for m in sorted(wurzel.rglob("manifest.json"), key=lambda x: len(x.parts)):
        if not m.is_symlink() and (m.parent / "database.sqlite3").is_file():
            return m.parent
    raise SicherungsFehler("In der Sicherung wurde kein Vermetris-Stand (manifest.json) gefunden.")


def stand_pruefen(ordner: Path, *, totp_ablage: Path | None = None) -> dict[str, Any]:
    """Prüft einen wiederhergestellten Stand: alle Dateien laut Manifest, Prüfsummen, SQLite, Revision."""
    try:
        manifest = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SicherungsFehler("Manifest fehlt oder ist nicht lesbar.") from exc
    if (not isinstance(manifest, dict) or manifest.get("format") not in (1, FORMAT)
            or not isinstance(manifest.get("eintraege"), dict)):
        raise SicherungsFehler("Unbekanntes Sicherungsformat.")
    dateien = list(ordner.rglob("*"))
    if any(p.is_symlink() or not (p.is_dir() or p.is_file()) for p in dateien):
        raise SicherungsFehler("Der Sicherungsstand enthält unzulässige Dateitypen.")
    vorhanden = {p.relative_to(ordner).as_posix() for p in dateien if p.is_file()} - {"manifest.json"}
    erwartet = set(manifest["eintraege"])
    if vorhanden != erwartet:
        fehlt, zuviel = sorted(erwartet - vorhanden), sorted(vorhanden - erwartet)
        raise SicherungsFehler(f"Dateien weichen vom Manifest ab (fehlend: {fehlt[:3]}, zusätzlich: {zuviel[:3]}).")
    totp_pfad = sicherungs_auth.TOTP_DATEI.as_posix()
    erlaubt = {"database.sqlite3", totp_pfad} if manifest["format"] == FORMAT else {"database.sqlite3"}
    if any(name not in erlaubt and not name.startswith("documents/") for name in erwartet):
        raise SicherungsFehler("Der Sicherungsstand enthält Dateien außerhalb des Sicherungsumfangs.")
    erlaubte_ordner = {"documents", "geheim"} if totp_pfad in erwartet else {"documents"}
    if any(p.is_dir() and p.relative_to(ordner).parts[0] not in erlaubte_ordner for p in dateien):
        raise SicherungsFehler("Der Sicherungsstand enthält Verzeichnisse außerhalb des Sicherungsumfangs.")
    for name, info in manifest["eintraege"].items():
        h, n = _hash(ordner / name)
        if not isinstance(info, dict) or h != info.get("sha256") or n != info.get("size"):
            raise SicherungsFehler(f"Prüfsumme falsch: {name}")
    datenbank = ordner / "database.sqlite3"
    if db_pruefen(datenbank) != manifest.get("alembic_revision"):
        raise SicherungsFehler("Alembic-Revision stimmt nicht mit dem Manifest überein.")
    try:
        if manifest["format"] == 1:
            sicherungs_auth.totp_auszug(datenbank.resolve(), totp_ablage)
        else:
            if totp_ablage is not None:
                raise SicherungsFehler("Eine separate TOTP-Ablage ist nur für Sicherungsformat 1 vorgesehen.")
            sicherungs_auth.totp_auszug(datenbank.resolve(), ordner / sicherungs_auth.TOTP_DATEI, nur_auszug=True)
    except sicherungs_auth.SicherungsAuthFehler as exc:
        raise SicherungsFehler(str(exc)) from None
    return manifest


# --- Läufe ---

def _lauf_beginnen(db: Session, art: str, ausloeser: str, ziel: Optional[SicherungZiel]) -> SicherungLauf:
    lauf = SicherungLauf(art=art, ausloeser=ausloeser, ziel_id=ziel.id if ziel else None, ziel_name=ziel.name if ziel else None,
                         gestartet_am=zeitbasis.jetzt(), status="laeuft")
    db.add(lauf)
    db.commit()
    return lauf


def _lauf_beenden(db: Session, lauf: SicherungLauf, status: str, meldung: str, **werte: Any) -> None:
    lauf.status, lauf.meldung, lauf.beendet_am = status, meldung[:4000], zeitbasis.jetzt()
    for k, v in werte.items():
        setattr(lauf, k, v)
    db.commit()


def aktive_ziele(db: Session) -> list[SicherungZiel]:
    return db.query(SicherungZiel).filter(SicherungZiel.aktiv.is_(True)).order_by(SicherungZiel.id).all()


@dataclass
class Ergebnis:
    ok: int = 0
    fehler: int = 0
    meldungen: list[str] = field(default_factory=list)


def sichern(db: Session, ausloeser: str = "hand") -> Ergebnis:
    """Eine Momentaufnahme, dann je aktivem und verbundenem Ziel sichern und aufräumen."""
    sperre = _lauf_sperren()
    ergebnis = Ergebnis()
    stand = arbeitsordner() / "stand"
    try:
        pw = passwort()
        e = einstellung(db)
        ziele = [z for z in aktive_ziele(db) if z.verbunden_am is not None]
        if not pw or not ziele:
            lauf = _lauf_beginnen(db, "sicherung", ausloeser, None)
            _lauf_beenden(db, lauf, "fehler", "Kein verbundenes Sicherungsziel oder kein Sicherungspasswort eingerichtet.")
            ergebnis.fehler += 1
            return ergebnis
        try:
            manifest = momentaufnahme(stand)
        except Exception as exc:  # noqa: BLE001 – Fehler gehört ins Protokoll
            lauf = _lauf_beginnen(db, "sicherung", ausloeser, None)
            _lauf_beenden(db, lauf, "fehler", f"Momentaufnahme fehlgeschlagen: {exc}")
            ergebnis.fehler += 1
            return ergebnis
        for ziel in ziele:
            lauf = _lauf_beginnen(db, "sicherung", ausloeser, ziel)
            try:
                ausgabe = _restic(ziel, pw, ["backup", "--json", "--host", RESTIC_HOST, "--tag", RESTIC_TAG, str(stand)],
                                  zeitlimit=ZEITLIMIT_SICHERUNG)
                summe: dict[str, Any] = {}
                for zeile in ausgabe.splitlines():
                    try:
                        d = json.loads(zeile)
                    except ValueError:
                        continue
                    if isinstance(d, dict) and d.get("message_type") == "summary":
                        summe = d
                _restic(ziel, pw, ["forget", "--host", RESTIC_HOST, "--tag", RESTIC_TAG, "--keep-daily", str(e.behalten_taeglich),
                                   "--keep-weekly", str(e.behalten_woechentlich), "--keep-monthly", str(e.behalten_monatlich),
                                   "--prune"], zeitlimit=ZEITLIMIT_SICHERUNG)
                _lauf_beenden(db, lauf, "ok", f"{len(manifest['eintraege'])} Dateien gesichert, alte Stände nach Regel aufgeräumt.",
                              snapshot=(summe.get("snapshot_id") or "")[:16] or None, dateien=summe.get("total_files_processed"),
                              bytes=summe.get("total_bytes_processed"))
                ergebnis.ok += 1
            except Exception as exc:  # noqa: BLE001
                _lauf_beenden(db, lauf, "fehler", str(exc))
                ergebnis.fehler += 1
                ergebnis.meldungen.append(f"{ziel.name}: {exc}")
        return ergebnis
    finally:
        shutil.rmtree(stand, ignore_errors=True)
        _lauf_freigeben(sperre)


def pruefen(db: Session, ausloeser: str = "hand") -> Ergebnis:
    """Je verbundenem Ziel: `restic check` und Probe-Wiederherstellung des neuesten Stands, danach verwerfen."""
    sperre = _lauf_sperren()
    ergebnis = Ergebnis()
    try:
        pw = passwort()
        for ziel in [z for z in aktive_ziele(db) if z.verbunden_am is not None]:
            lauf = _lauf_beginnen(db, "pruefung", ausloeser, ziel)
            probe = arbeitsordner() / "probe"
            try:
                if not pw:
                    raise SicherungsFehler("Sicherungspasswort fehlt.")
                _restic(ziel, pw, ["check"], zeitlimit=ZEITLIMIT_SICHERUNG)
                shutil.rmtree(probe, ignore_errors=True)
                probe.mkdir(parents=True, mode=0o700)
                _restic(ziel, pw, ["restore", "latest", "--host", RESTIC_HOST, "--tag", RESTIC_TAG, "--target", str(probe)],
                        zeitlimit=ZEITLIMIT_SICHERUNG)
                manifest = stand_pruefen(stand_finden(probe))
                _lauf_beenden(db, lauf, "ok", f"Prüfung und Probe-Wiederherstellung erfolgreich: {len(manifest['eintraege'])} Dateien, "
                                              f"Stand vom {manifest.get('erstellt_am', '?')}, Revision {manifest.get('alembic_revision')}.")
                ergebnis.ok += 1
            except Exception as exc:  # noqa: BLE001
                _lauf_beenden(db, lauf, "fehler", str(exc))
                ergebnis.fehler += 1
            finally:
                shutil.rmtree(probe, ignore_errors=True)
        return ergebnis
    finally:
        _lauf_freigeben(sperre)


def abgebrochene_markieren(db: Session) -> None:
    """Nach einem Neustart: Läufe mit Status „laeuft“ können nicht mehr laufen."""
    for lauf in db.query(SicherungLauf).filter(SicherungLauf.status == "laeuft").all():
        lauf.status, lauf.beendet_am = "abgebrochen", zeitbasis.jetzt()
        lauf.meldung = (lauf.meldung or "") + " Abgebrochen (Neustart von Vermetris)."
    db.commit()
    shutil.rmtree(arbeitsordner() / "stand", ignore_errors=True)
    shutil.rmtree(arbeitsordner() / "probe", ignore_errors=True)


# --- Zeitplan ---

def _letzter_termin_lokal(e: SicherungEinstellung, lokal: datetime) -> datetime:
    h, m = (int(x) for x in e.uhrzeit.split(":"))
    termin = lokal.replace(hour=h, minute=m, second=0, microsecond=0)
    if e.rhythmus == "woechentlich":
        termin -= timedelta(days=(lokal.weekday() - e.wochentag) % 7)
        if termin > lokal:
            termin -= timedelta(days=7)
    elif termin > lokal:
        termin -= timedelta(days=1)
    return termin


def letzter_termin(e: SicherungEinstellung, jetzt: datetime) -> datetime:
    """Letzter planmäßiger Termin als naiver UTC-Zeitpunkt; Uhrzeit und Wochentag gelten in der Ortszeit des Betriebs."""
    return zeitbasis.nach_utc(_letzter_termin_lokal(e, zeitbasis.ortszeit(jetzt)))


def naechster_termin(e: SicherungEinstellung, jetzt: datetime) -> datetime:
    lokal = _letzter_termin_lokal(e, zeitbasis.ortszeit(jetzt))
    return zeitbasis.nach_utc(lokal + timedelta(days=7 if e.rhythmus == "woechentlich" else 1))


def sicherung_faellig(db: Session, jetzt: datetime) -> bool:
    e = db.get(SicherungEinstellung, 1)
    if e is None or not e.aktiv or not passwort():
        return False
    termin = letzter_termin(e, jetzt)
    if e.geaendert_am is not None and e.geaendert_am >= termin:
        return False  # Termin lag vor dem Einschalten bzw. der letzten Änderung: nicht nachholen
    letzter = (db.query(SicherungLauf).filter(SicherungLauf.art == "sicherung", SicherungLauf.ausloeser == "plan")
               .order_by(SicherungLauf.gestartet_am.desc()).first())
    return letzter is None or letzter.gestartet_am < termin


def pruefung_faellig(db: Session, jetzt: datetime) -> bool:
    e = db.get(SicherungEinstellung, 1)
    if e is None or not e.aktiv or e.pruefen_tage <= 0:
        return False
    letzte = (db.query(SicherungLauf).filter(SicherungLauf.art == "pruefung", SicherungLauf.status == "ok")
              .order_by(SicherungLauf.gestartet_am.desc()).first())
    return letzte is None or letzte.gestartet_am < jetzt - timedelta(days=e.pruefen_tage)


def planer_schritt(db: Session, jetzt: Optional[datetime] = None) -> Optional[str]:
    """Wird vom Planer jede Minute aufgerufen; startet fällige Läufe synchron."""
    jetzt = jetzt or zeitbasis.jetzt()
    if laeuft() or not geheim.eingerichtet():
        return None
    try:
        faellig = sicherung_faellig(db, jetzt)
    except geheim.GeheimFehler:
        return None  # Schlüssel passt nicht: steht als Hinweis in der Oberfläche, nicht jede Minute im Log
    if faellig:
        erg = sichern(db, "plan")
        if erg.ok and pruefung_faellig(db, jetzt):
            pruefen(db, "plan")
        return "sicherung"
    return None


def wiederherstellen(ziel: SicherungZiel, pw: str, datenordner: Path, snapshot: str = "latest",
                     dav_passwort: Optional[str] = None, *, smb_passwort: Optional[str] = None,
                     totp_ablage: Path | None = None) -> dict[str, Any]:
    """Nur bei gestopptem Vermetris und in einen leeren Datenordner: Stand holen, prüfen, einsetzen."""
    datenordner = datenordner.resolve()
    try:
        with sicherungs_auth.restore_ziel(datenordner), tempfile.TemporaryDirectory(
            prefix=".wiederherstellung-", dir=datenordner,
        ) as tmp:
            args = ["restore", snapshot, "--target", tmp]
            if snapshot == "latest":
                args[2:2] = ["--host", RESTIC_HOST, "--tag", RESTIC_TAG]
            _restic(ziel, pw, args, zeitlimit=ZEITLIMIT_SICHERUNG, dav_passwort=dav_passwort, smb_passwort=smb_passwort)
            stand = stand_finden(Path(tmp))
            manifest = stand_pruefen(stand, totp_ablage=totp_ablage)
            if totp_ablage is not None:
                totp_daten = sicherungs_auth.totp_auszug(stand / "database.sqlite3", totp_ablage)
                sicherungs_auth.totp_datei_schreiben(stand, totp_daten)
            (stand / "documents").mkdir(exist_ok=True)
            if (stand / sicherungs_auth.TOTP_DATEI).exists():
                (stand / sicherungs_auth.TOTP_DATEI.parent).chmod(0o700)
                (stand / sicherungs_auth.TOTP_DATEI).chmod(0o600)
            sicherungs_auth.stand_einsetzen(stand, datenordner)
            return manifest
    except (sicherungs_auth.SicherungsAuthFehler, OSError, sqlite3.DatabaseError) as exc:
        raise SicherungsFehler(str(exc)) from None
