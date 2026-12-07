"""Verschlüsselte Ablage für Zugangsdaten (Entscheidung B-3, 23.11.2026).

Passwort der Datensicherung, Zugangsdaten der Sicherungsziele und später der GENESIS-Token liegen
verschlüsselt in `<Datenordner>/geheim/geheimnisse.bin`. Die restic-Sicherung enthält ausschließlich
die zu aktiven Faktoren gehörenden Authenticator-Schlüssel aus dieser Ablage.
Der Schlüssel zur Ablage kommt aus `VERMETRIS_GEHEIM_SCHLUESSEL` (.env, mindestens 32 Zeichen).
Ohne Schlüssel lassen sich keine Zugangsdaten speichern (fail closed).

Verfahren: Fernet aus der Bibliothek `cryptography` (AES-128-CBC mit HMAC-SHA256, Apache-2.0/BSD).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_data_dir

SCHLUESSEL_ENV = "VERMETRIS_GEHEIM_SCHLUESSEL"
SCHLUESSEL_MIN = 32
_LOCK = threading.Lock()


class GeheimFehler(RuntimeError):
    pass


def ordner() -> Path:
    return get_data_dir() / "geheim"


def datei() -> Path:
    return ordner() / "geheimnisse.bin"


def eingerichtet() -> bool:
    return len(os.environ.get(SCHLUESSEL_ENV, "")) >= SCHLUESSEL_MIN


def _fernet() -> Fernet:
    roh = os.environ.get(SCHLUESSEL_ENV, "")
    if len(roh) < SCHLUESSEL_MIN:
        raise GeheimFehler(f"{SCHLUESSEL_ENV} ist nicht gesetzt oder kürzer als {SCHLUESSEL_MIN} Zeichen. "
                           "Ohne diesen Schlüssel speichert Vermetris keine Zugangsdaten.")
    schluessel = hashlib.sha256(b"vermetris-geheim-v1:" + roh.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(schluessel))


def aus_datei_lesen(pfad: Path) -> dict[str, Any]:
    """Eine konkrete verschlüsselte Datei lesen, etwa aus einer Restore-Probe."""
    token = pfad.read_bytes()
    try:
        daten = _fernet().decrypt(token)
    except InvalidToken as exc:
        raise GeheimFehler("Die gespeicherten Zugangsdaten lassen sich mit dem Schlüssel aus der .env nicht entschlüsseln. "
                           f"Wurde {SCHLUESSEL_ENV} geändert? Dann den alten Schlüssel wieder eintragen "
                           "oder die Zugangsdaten neu erfassen.") from exc
    wert = json.loads(daten.decode("utf-8"))
    if not isinstance(wert, dict):
        raise GeheimFehler("Geheimnisablage hat ein unbekanntes Format.")
    return wert


def lesen() -> dict[str, Any]:
    with _LOCK:
        return _lesen_ohne_lock()


def _lesen_ohne_lock() -> dict[str, Any]:
    try:
        return aus_datei_lesen(datei())
    except FileNotFoundError:
        return {}


def verschluesseln(daten: dict[str, Any]) -> bytes:
    return _fernet().encrypt(json.dumps(daten, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def _schreiben_ohne_lock(daten: dict[str, Any]) -> None:
    token = verschluesseln(daten)
    o = ordner()
    o.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(o, 0o700)
    tmp = o / ".geheimnisse.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(token)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, datei())


def holen(*schluessel: str) -> Any:
    return wert_aus_ablage(lesen(), *schluessel)


def wert_aus_ablage(ablage: dict[str, Any], *schluessel: str) -> Any:
    wert: Any = ablage
    for s in schluessel:
        if not isinstance(wert, dict) or s not in wert:
            return None
        wert = wert[s]
    return wert


def setzen(wert: Any, *schluessel: str) -> None:
    """Setzt einen Wert (None entfernt ihn), z. B. setzen("geheim", "sicherung", "passwort")."""
    if not schluessel:
        raise ValueError("Schlüsselpfad fehlt")
    with _LOCK:
        daten = _lesen_ohne_lock()
        knoten = daten
        for s in schluessel[:-1]:
            knoten = knoten.setdefault(s, {})
        if wert is None:
            knoten.pop(schluessel[-1], None)
        else:
            knoten[schluessel[-1]] = wert
        _schreiben_ohne_lock(daten)
