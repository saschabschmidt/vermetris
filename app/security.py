"""Passwort-, Sitzungs- und Prüfmechanismen für Vermetris."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from fastapi import Request
from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from app import betrieb
from app.config import sitzung_leerlauf_minuten
from app.models_auth import Benutzer, BenutzerRolle
from app.models_extensions import AuthSitzung

COOKIE_NAME = "vermetris_session"
SESSION_HOURS = 12
ITERATIONS_PRODUKTIV = 600_000
ITERATIONS = ITERATIONS_PRODUKTIV
MIN_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 1024
ANMELDE_ROLLEN = frozenset({"admin", "eigentuemer"})
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def cookie_secure() -> bool:
    return os.environ.get("VERMETRIS_COOKIE_SECURE", "false").lower() == "true"


def secret() -> bytes:
    return os.environ.get("VERMETRIS_SESSION_SECRET", "").encode("utf-8")


def config_validieren() -> None:
    sitzung_leerlauf_minuten()
    if os.environ.get("VERMETRIS_AUTH_MODE", "required").lower() != "required":
        raise RuntimeError("VERMETRIS_AUTH_MODE muss required sein. Der Modus ohne Anmeldung ist entfallen.")
    if len(secret()) < 32:
        raise RuntimeError("VERMETRIS_SESSION_SECRET fehlt oder ist zu kurz (mindestens 32 Zeichen).")


def login_normalisieren(login: str) -> str:
    return unicodedata.normalize("NFKC", login).strip().casefold()


def login_validieren(login: str) -> str:
    schluessel = login_normalisieren(login)
    if not schluessel or len(login) > 128 or len(schluessel) > 256 or any(
        unicodedata.category(zeichen).startswith("C") for zeichen in login
    ):
        raise ValueError("Der Benutzername ist ungültig.")
    return schluessel


@lru_cache(maxsize=1)
def _haeufige_passwoerter() -> frozenset[str]:
    return frozenset(Path(__file__).with_name("haeufige_passwoerter.txt").read_text(encoding="utf-8").splitlines())


def neues_passwort_validieren(passwort: str) -> None:
    if not MIN_PASSWORD_LENGTH <= len(passwort) <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"Das Passwort muss {MIN_PASSWORD_LENGTH}–{MAX_PASSWORD_LENGTH} Zeichen lang sein.")
    if unicodedata.normalize("NFKC", passwort).strip().casefold() in _haeufige_passwoerter():
        raise ValueError("Das Passwort wird zu häufig verwendet.")


def password_hash(password: str, *, salt: bytes | None = None) -> str:
    if not 1 <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"Passwort muss 1–{MAX_PASSWORD_LENGTH} Zeichen lang sein.")
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256:v1:{ITERATIONS}:{salt.hex()}:{digest.hex()}"


def _hash_parameter(wert: str) -> tuple[int, bytes, bytes]:
    felder = wert.split(":")
    if felder[:2] == ["pbkdf2_sha256", "v1"]:
        felder.pop(1)
    algorithmus, runden, salt_hex, digest_hex = felder
    iterationen = int(runden)
    salt, digest = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
    if algorithmus != "pbkdf2_sha256" or not 0 < iterationen < 2**31 or len(salt) < 16 or len(digest) != 32:
        raise ValueError("Ungültiges Passwort-Hashformat.")
    return iterationen, salt, digest


def bootstrap_hash_validieren(wert: str) -> None:
    runden, _, _ = _hash_parameter(wert)
    if runden < ITERATIONS:
        raise ValueError("Ungültiger Bootstrap-Hash.")


def password_pruefen(password: str, gespeicherter_hash: str | None) -> bool:
    # Auch für unbekannte, deaktivierte oder noch nicht eingerichtete Konten hashen.
    try:
        parameter = _hash_parameter(gespeicherter_hash or "")
    except ValueError:
        parameter = None
    runden, salt, digest = parameter or (ITERATIONS, bytes(16), bytes(32))
    berechnet = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, runden)
    return hmac.compare_digest(berechnet, digest) and parameter is not None


def rehash_noetig(wert: str) -> bool:
    runden, _, _ = _hash_parameter(wert)
    return runden < ITERATIONS


def token_digest(zweck: str, wert: str) -> str:
    return hmac.new(secret(), f"{zweck}:{wert}".encode("utf-8"), hashlib.sha256).hexdigest()


def csrf_fuer(token: str) -> str:
    return token_digest("csrf", token)


def _browser(user_agent: str) -> str | None:
    for merkmal, name in (("Edg/", "Edge"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")):
        if merkmal in user_agent[:512]:
            return name
    return None


class Sitzungsfristen(NamedTuple):
    leerlauf_bis: datetime
    gueltig_bis: datetime

    def header(self) -> dict[str, str]:
        return {
            "X-Sitzung-Leerlauf-Bis": self.leerlauf_bis.replace(tzinfo=timezone.utc).isoformat(),
            "X-Sitzung-Gueltig-Bis": self.gueltig_bis.replace(tzinfo=timezone.utc).isoformat(),
        }


def sitzung_anlegen(
    db: Session, benutzer_id: int, user_agent: str, *, mit_faktor: bool = False,
) -> tuple[str, Sitzungsfristen]:
    token = secrets.token_urlsafe(32)
    jetzt = utc_now()
    fristen = Sitzungsfristen(jetzt + timedelta(minutes=sitzung_leerlauf_minuten()), jetzt + timedelta(hours=SESSION_HOURS))
    db.add(AuthSitzung(
        token_digest=token_digest("session", token),
        referenz=secrets.token_urlsafe(24),
        benutzer_id=benutzer_id,
        erstellt_am=jetzt,
        zuletzt_aktiv=jetzt,
        gueltig_bis=fristen.gueltig_bis,
        leerlauf_bis=fristen.leerlauf_bis,
        browser=_browser(user_agent),
        mit_faktor=mit_faktor,
    ))
    return token, fristen


def aktive_rollen(db: Session, benutzer_id: int) -> frozenset[str]:
    return frozenset(db.scalars(select(BenutzerRolle.rolle).where(
        BenutzerRolle.benutzer_id == benutzer_id,
        BenutzerRolle.rolle.in_(ANMELDE_ROLLEN),
    )))


def sitzung_lesen(db: Session, token: str | None) -> tuple[AuthSitzung, Benutzer] | None:
    if not token or len(token) > 256:
        return None
    jetzt = utc_now()
    abfrage = (
        select(AuthSitzung, Benutzer)
        .join(Benutzer, Benutzer.id == AuthSitzung.benutzer_id)
        .where(
            AuthSitzung.token_digest == token_digest("session", token),
            AuthSitzung.widerrufen_am.is_(None),
            AuthSitzung.gueltig_bis > jetzt,
            AuthSitzung.leerlauf_bis > jetzt,
            Benutzer.aktiv.is_(True),
            Benutzer.muss_passwort_aendern.is_(False),
            select(BenutzerRolle.benutzer_id).where(
                BenutzerRolle.benutzer_id == Benutzer.id,
                BenutzerRolle.rolle.in_(ANMELDE_ROLLEN),
            ).exists(),
        )
    )
    if not betrieb.lan_modus():
        abfrage = abfrage.where(AuthSitzung.mit_faktor.is_(True))
    return db.execute(abfrage).one_or_none()


def sitzung_aktualisieren(db: Session, sitzung: AuthSitzung) -> Sitzungsfristen | None:
    jetzt = utc_now()
    leerlauf_bis = jetzt + timedelta(minutes=sitzung_leerlauf_minuten())
    neuer = AuthSitzung.zuletzt_aktiv < jetzt
    fristen = db.execute(update(AuthSitzung).where(
        AuthSitzung.token_digest == sitzung.token_digest,
        AuthSitzung.widerrufen_am.is_(None),
        AuthSitzung.gueltig_bis > jetzt,
        AuthSitzung.leerlauf_bis > jetzt,
    ).values(
        zuletzt_aktiv=case((neuer, jetzt), else_=AuthSitzung.zuletzt_aktiv),
        leerlauf_bis=case((neuer, leerlauf_bis), else_=AuthSitzung.leerlauf_bis),
    ).returning(AuthSitzung.leerlauf_bis, AuthSitzung.gueltig_bis)).one_or_none()
    db.commit()
    return Sitzungsfristen(*fristen) if fristen else None


def request_csrf_gueltig(request: Request, token: str) -> bool:
    csrf = request.headers.get("X-Vermetris-CSRF", "")
    return hmac.compare_digest(csrf.encode("utf-8"), csrf_fuer(token).encode("ascii"))


def origin_gueltig(request: Request) -> bool:
    """Browser-Origin und angefragter Host müssen übereinstimmen."""
    origin = request.headers.get("origin")
    if origin is not None:
        try:
            parsed = urlsplit(origin)
        except ValueError:
            return False
        if (parsed.scheme not in ("http", "https")
                or parsed.netloc.lower() != request.headers.get("host", "").lower()):
            return False
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site and fetch_site not in ("same-origin", "none"):
        return False
    return True


# --- Eng begrenzter Zugang für Automatisierung (23.11.2026) ---
# Nur zum Eintragen des Verbraucherpreisindex (z. B. per n8n), nur wenn VERMETRIS_INDEX_TOKEN gesetzt ist
# (mindestens 32 Zeichen). Der Token öffnet keine anderen Endpunkte und keine Lesezugriffe.
INDEX_TOKEN_MIN = 32


def index_token_zugelassen(request: Request) -> bool:
    pfad = request.url.path
    if not ((request.method == "POST" and pfad == "/index/vpi") or (request.method == "PUT" and pfad.startswith("/index/vpi/")
                                                                    and pfad.count("/") == 3)):
        return False
    erwartet = os.environ.get("VERMETRIS_INDEX_TOKEN", "")
    if len(erwartet) < INDEX_TOKEN_MIN:
        return False
    kopf = request.headers.get("authorization", "")
    if not kopf.startswith("Bearer "):
        return False
    return hmac.compare_digest(kopf[7:].encode("utf-8"), erwartet.encode("utf-8"))
