"""Zeitbasierte Einmalcodes gemäß RFC 6238 und gebundene Einrichtung."""
from __future__ import annotations

import base64
import calendar
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import security
from app.models_auth import AuthFaktor, AuthTotpVorstufe, AuthWiederherstellungscode
from app.services import geheim

EINRICHTUNGSDAUER = timedelta(minutes=10)
ART = "totp"


class FaktorKonflikt(ValueError):
    pass


@dataclass(frozen=True, repr=False)
class Vorstufe:
    token: str
    schluessel: str
    gueltig_bis: datetime
    ersatz: bool


def zeitcode(schluessel: bytes, schritt: int, *, stellen: int = 6) -> str:
    digest = hmac.digest(schluessel, schritt.to_bytes(8, "big"), "sha1")
    start = digest[-1] & 15
    wert = int.from_bytes(digest[start:start + 4], "big") & 0x7fffffff
    return str(wert % 10**stellen).zfill(stellen)


def _schritt(jetzt: datetime) -> int:
    return calendar.timegm(jetzt.utctimetuple()) // 30


def faktor(db: Session, konto_id: int) -> AuthFaktor | None:
    return db.get(AuthFaktor, (konto_id, ART), populate_existing=True)


def _geheimpfad(konto_id: int) -> tuple[str, str]:
    return "auth-totp", str(konto_id)


def _schluessel(f: AuthFaktor) -> bytes:
    return base64.b32decode(schluessel_aus_ablage(geheim.lesen(), f.benutzer_id, f.schluessel_version))


def schluessel_aus_ablage(ablage: dict, konto_id: int, version: str) -> str:
    alt = geheim.wert_aus_ablage(ablage, *_geheimpfad(konto_id))
    if isinstance(alt, dict) and alt.get("version") == version:
        wert = alt.get("schluessel")
    else:
        wert = geheim.wert_aus_ablage(ablage, "auth-totp-versionen", str(konto_id), version)
    if not isinstance(wert, str) or not re.fullmatch("[A-Z2-7]{32}", wert):
        raise geheim.GeheimFehler("Der Schlüssel für die Zwei-Faktor-Anmeldung ist nicht verfügbar.")
    return wert


def einrichtung_beginnen(db: Session, konto_id: int, sitzung_digest: str) -> tuple[str, datetime]:
    f = faktor(db, konto_id)
    if f is not None and f.aktiviert_am is not None:
        raise FaktorKonflikt("Die Zwei-Faktor-Anmeldung ist bereits eingerichtet.")
    schluessel = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
    version = secrets.token_urlsafe(24)
    bis = security.utc_now() + EINRICHTUNGSDAUER
    if f is None:
        f = AuthFaktor(benutzer_id=konto_id, art=ART)
        db.add(f)
    f.schluessel_version = version
    f.einrichtung_bis = bis
    f.einrichtung_sitzung = sitzung_digest
    # Unter der Auth-Schreibsperre. Nach Teilfehler passt die Version
    # nicht zur Datenbank und die Einrichtung muss neu begonnen werden.
    geheim.setzen({"version": version, "schluessel": schluessel}, *_geheimpfad(konto_id))
    return schluessel, bis


def _passender_schritt(f: AuthFaktor, code: str, jetzt: datetime) -> int | None:
    if not re.fullmatch("[0-9]{6}", code):
        return None
    schluessel = _schluessel(f)
    aktuell = _schritt(jetzt)
    # Akzeptiere höchstens einen angrenzenden 30-Sekunden-Schritt.
    # Bei einer Kollision sperrt der neueste passende Schritt ältere mit.
    treffer = [s for s in (aktuell - 1, aktuell, aktuell + 1) if s >= 0
               and hmac.compare_digest(zeitcode(schluessel, s), code)]
    neu = max(treffer, default=-1)
    bisher = f.letzter_schritt if f.letzter_schritt is not None else -1
    return neu if neu > bisher else None


def _digest(konto_id: int, code: str) -> str:
    return security.token_digest("totp-wiederherstellung", f"{konto_id}:{code}")


def einrichtung_bestaetigen(db: Session, konto_id: int, sitzung_digest: str, code: str) -> list[str] | None:
    f = faktor(db, konto_id)
    jetzt = security.utc_now()
    if (f is None or f.aktiviert_am is not None or f.einrichtung_bis <= jetzt
            or f.einrichtung_sitzung != sitzung_digest):
        return None
    schritt = _passender_schritt(f, code, jetzt)
    if schritt is None:
        return None
    return _aktivieren(db, f, jetzt, schritt)


def _aktivieren(db: Session, f: AuthFaktor, jetzt: datetime, schritt: int) -> list[str]:
    f.aktiviert_am = jetzt
    f.letzter_schritt = schritt
    return _neue_codes(db, f.benutzer_id, jetzt)


def _neue_codes(db: Session, konto_id: int, jetzt: datetime) -> list[str]:
    db.execute(delete(AuthWiederherstellungscode).where(AuthWiederherstellungscode.benutzer_id == konto_id))
    codes = [secrets.token_urlsafe(16) for _ in range(8)]
    db.add_all(AuthWiederherstellungscode(digest=_digest(konto_id, c), benutzer_id=konto_id, erstellt_am=jetzt)
               for c in codes)
    return codes


def wiederherstellungscodes_erneuern(db: Session, konto_id: int, code: str) -> list[str] | None:
    f = faktor(db, konto_id)
    if f is None or f.aktiviert_am is None:
        return None
    jetzt = security.utc_now()
    schritt = _passender_schritt(f, code, jetzt)
    if schritt is None:
        return None
    f.letzter_schritt = schritt
    vorstufe_widerrufen(db, konto_id)
    return _neue_codes(db, konto_id, jetzt)


def vorstufe_widerrufen(db: Session, konto_id: int) -> None:
    db.execute(delete(AuthTotpVorstufe).where(AuthTotpVorstufe.benutzer_id == konto_id))


def vorstufe_beginnen(db: Session, konto_id: int, *, ersatz: bool) -> Vorstufe:
    f = faktor(db, konto_id)
    schluessel = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
    version = secrets.token_urlsafe(24)
    dateipfad = ("auth-totp-versionen", str(konto_id))
    alte_versionen = geheim.holen(*dateipfad)
    versionen = {version: schluessel}
    # Der bisherige aktive Schlüssel muss auch bei einem Datenbankfehler
    # lesbar bleiben. Je Konto bleiben höchstens zwei Versionen in diesem Pfad.
    if f is not None and isinstance(alte_versionen, dict) and f.schluessel_version in alte_versionen:
        versionen[f.schluessel_version] = alte_versionen[f.schluessel_version]
    geheim.setzen(versionen, *dateipfad)
    token = secrets.token_urlsafe(32)
    bis = security.utc_now() + EINRICHTUNGSDAUER
    db.add(AuthTotpVorstufe(benutzer_id=konto_id, token_digest=security.token_digest("totp-vorstufe", token),
                          schluessel_version=version, gueltig_bis=bis, ersatz=ersatz))
    return Vorstufe(token, schluessel, bis, ersatz)


def vorstufe_lesen(db: Session, token: str) -> AuthTotpVorstufe | None:
    return db.scalar(select(AuthTotpVorstufe).where(
        AuthTotpVorstufe.token_digest == security.token_digest("totp-vorstufe", token),
        AuthTotpVorstufe.gueltig_bis > security.utc_now(),
    ).execution_options(populate_existing=True))


def vorstufe_aktivieren(db: Session, vor: AuthTotpVorstufe, code: str) -> list[str] | None:
    f = faktor(db, vor.benutzer_id)
    aktiv = f is not None and f.aktiviert_am is not None
    jetzt = security.utc_now()
    if aktiv != vor.ersatz or vor.gueltig_bis <= jetzt:
        return None
    kandidat = AuthFaktor(benutzer_id=vor.benutzer_id, art=ART, schluessel_version=vor.schluessel_version)
    schritt = _passender_schritt(kandidat, code, jetzt)
    if schritt is None:
        return None
    if f is None:
        f = kandidat
        db.add(f)
    f.schluessel_version = vor.schluessel_version
    f.einrichtung_sitzung = vor.token_digest
    f.einrichtung_bis = vor.gueltig_bis
    return _aktivieren(db, f, jetzt, schritt)


def pruefen(db: Session, konto_id: int, code: str | None, jetzt: datetime) -> str | None:
    """Aufruf unter Auth-Schreibsperre. Akzeptiert einen Faktor genau einmal."""
    f = faktor(db, konto_id)
    if f is None or f.aktiviert_am is None:
        return "ohne_faktor"
    if code is None:
        return None
    if re.fullmatch("[A-Za-z0-9_-]{22}", code):
        ergebnis = db.execute(update(AuthWiederherstellungscode).where(
            AuthWiederherstellungscode.benutzer_id == konto_id,
            AuthWiederherstellungscode.digest == _digest(konto_id, code),
            AuthWiederherstellungscode.verbraucht_am.is_(None),
        ).values(verbraucht_am=jetzt))
        return "wiederherstellung" if ergebnis.rowcount == 1 else None
    try:
        schritt = _passender_schritt(f, code, jetzt)
    except (geheim.GeheimFehler, OSError, ValueError):
        return None
    if schritt is None:
        return None
    f.letzter_schritt = schritt
    return "totp"


def verfuegbare_codes(db: Session, konto_id: int) -> int:
    return db.scalar(select(func.count()).select_from(AuthWiederherstellungscode).where(
        AuthWiederherstellungscode.benutzer_id == konto_id,
        AuthWiederherstellungscode.verbraucht_am.is_(None),
    ))
