"""Transaktionen für den Bootstrap, die Anmeldung und die Benutzerverwaltung."""
from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import betrieb, security
from app.models_auth import AuthAnmeldegrenze, AuthZustand, Benutzer, BenutzerRolle, KontoRuecksetzung
from app.models_extensions import AuthSitzung
from app.services import totp
from app.services.audit import sicherheit_protokollieren

RESET_DAUER = timedelta(minutes=20)
GRENZE_FENSTER = timedelta(minutes=15)
GRENZE_FREIE_VERSUCHE = 8
GRENZE_MAX_DATENSAETZE = 4096


class BenutzerKonflikt(ValueError):
    pass


def schreibsperre(db: Session) -> None:
    """Serialisiert kurze Auth-Schreibtransaktionen. PBKDF2 läuft außerhalb davon."""
    treffer = db.execute(
        update(AuthZustand).where(AuthZustand.id == 1).values(initialisiert_am=AuthZustand.initialisiert_am)
    ).rowcount
    if treffer != 1:
        raise RuntimeError("Der Authentisierungsstand fehlt. Bitte Datenbank und Migration prüfen.")


def _nach_login(db: Session, login_schluessel: str) -> Benutzer | None:
    return db.scalar(select(Benutzer).where(Benutzer.login_schluessel == login_schluessel))


def anlegen(
    db: Session, login: str, anzeigename: str, *, passwort_hash: str | None = None, rolle: str = "admin",
) -> Benutzer:
    if rolle not in security.ANMELDE_ROLLEN:
        raise ValueError("Unbekannte Benutzerrolle.")
    schluessel = security.login_validieren(login)
    if _nach_login(db, schluessel) is not None:
        raise BenutzerKonflikt("Dieser Benutzername ist bereits vergeben.")
    name = anzeigename.strip()
    if not name or len(name) > 128:
        raise ValueError("Der Anzeigename muss 1–128 Zeichen lang sein.")
    jetzt = security.utc_now()
    konto = Benutzer(
        login=login.strip(), login_schluessel=schluessel, anzeigename=name,
        passwort_hash=passwort_hash, erstellt_am=jetzt, geaendert_am=jetzt,
        passwort_geaendert_am=jetzt if passwort_hash else None,
        muss_passwort_aendern=passwort_hash is None,
    )
    db.add(konto)
    db.flush()
    db.add(BenutzerRolle(benutzer_id=konto.id, rolle=rolle))
    return konto


def bootstrap(db: Session) -> None:
    schreibsperre(db)
    stand = db.get(AuthZustand, 1)
    if stand.initialisiert_am is None:
        if db.scalar(select(Benutzer.id).limit(1)) is not None:
            raise RuntimeError("Benutzerkonten ohne abgeschlossene Initialisierung. Bitte Datenbank prüfen.")
        login = os.environ.get("VERMETRIS_ADMIN_USER", "admin")
        wert = os.environ.get("VERMETRIS_ADMIN_PASSWORD_HASH", "")
        try:
            security.bootstrap_hash_validieren(wert)
        except ValueError:
            raise RuntimeError("VERMETRIS_ADMIN_PASSWORD_HASH fehlt oder ist für den Erststart ungültig.") from None
        try:
            konto = anlegen(db, login, login, passwort_hash=wert)
        except ValueError:
            raise RuntimeError("VERMETRIS_ADMIN_USER ist für den Erststart ungültig.") from None
        sicherheit_protokollieren(db, "konto_initialisiert", ziel=konto.id)
        stand.initialisiert_am = security.utc_now()
    db.commit()


def anmeldeversuch_beginnen(db: Session, login: str, quelle: str) -> bool:
    return _versuch_beginnen(db, (
        security.token_digest("login-name", login),
        security.token_digest("login-quelle", quelle),
    ))


def ruecksetzversuch_beginnen(db: Session, quelle: str) -> bool:
    """Drosselt die Einlösung getrennt von der normalen Anmeldung."""
    return _versuch_beginnen(db, (security.token_digest("reset-quelle", quelle),))


def passwortversuch_beginnen(db: Session, konto_id: int, quelle: str) -> bool:
    """Drosselt den Passwortwechsel je Konto und Quelle (Raten des bisherigen Passworts)."""
    return _versuch_beginnen(db, (
        security.token_digest("passwort-wechsel-konto", str(konto_id)),
        security.token_digest("passwort-wechsel-quelle", quelle),
    ))


def faktorversuch_beginnen(db: Session, konto_id: int, quelle: str) -> bool:
    return _versuch_beginnen(db, (
        security.token_digest("totp-einrichtung-konto", str(konto_id)),
        security.token_digest("totp-einrichtung-quelle", quelle),
    ))


def _versuch_beginnen(db: Session, schluessel: tuple[str, ...]) -> bool:
    schreibsperre(db)
    jetzt = security.utc_now()
    db.execute(delete(AuthAnmeldegrenze).where(AuthAnmeldegrenze.gueltig_bis <= jetzt))
    grenzen = [db.get(AuthAnmeldegrenze, key) for key in schluessel]
    if any(zeile and zeile.gesperrt_bis and zeile.gesperrt_bis > jetzt for zeile in grenzen):
        db.commit()
        return False
    neu = sum(zeile is None for zeile in grenzen)
    if neu and db.scalar(select(func.count()).select_from(AuthAnmeldegrenze)) + neu > GRENZE_MAX_DATENSAETZE:
        db.commit()
        return False
    for key, zeile in zip(schluessel, grenzen, strict=True):
        if zeile is None:
            db.add(AuthAnmeldegrenze(schluessel=key, versuche=1, gueltig_bis=jetzt + GRENZE_FENSTER))
            continue
        zeile.versuche += 1
        zeile.gueltig_bis = jetzt + GRENZE_FENSTER
        if zeile.versuche >= GRENZE_FREIE_VERSUCHE:
            sekunden = min(300, 2 ** min(zeile.versuche - GRENZE_FREIE_VERSUCHE + 1, 9))
            zeile.gesperrt_bis = jetzt + timedelta(seconds=sekunden)
    db.commit()
    return True


class EinrichtungsfreigabeFehlt:
    """Öffentlicher Modus ohne Faktor und ohne frisch eingelösten Einmalcode (M-10a)."""


EINRICHTUNG_FEHLT = EinrichtungsfreigabeFehlt()


def einrichtung_freigegeben(db: Session, konto_id: int, jetzt: datetime) -> bool:
    """M-10a: Die Ersteinrichtung des zweiten Faktors setzt einen vom Admin ausgegebenen Einmalcode voraus.

    Freigegeben ist sie kurz nach dessen Einlösung. Das Passwort allein genügt im öffentlichen Modus nicht.
    """
    return db.scalar(select(KontoRuecksetzung.token_digest).where(
        KontoRuecksetzung.benutzer_id == konto_id,
        KontoRuecksetzung.verbraucht_am.is_not(None),
        KontoRuecksetzung.verbraucht_am > jetzt - RESET_DAUER,
    ).limit(1)) is not None


def _rolle_admin(db: Session, konto: Benutzer) -> bool:
    return db.get(BenutzerRolle, (konto.id, "admin")) is not None


def login(
    db: Session, login_schluessel: str, passwort: str, vorheriges_token: str | None, user_agent: str,
    zweiter_faktor: str | None = None,
) -> tuple[str, security.Sitzungsfristen, str, bool] | totp.Vorstufe | EinrichtungsfreigabeFehlt | None:
    konto = _nach_login(db, login_schluessel)
    hash_vorher = konto.passwort_hash if konto and konto.aktiv and not konto.muss_passwort_aendern else None
    konto_id = konto.id if konto else None
    db.commit()

    gueltig = security.password_pruefen(passwort, hash_vorher)
    neuer_hash = security.password_hash(passwort) if gueltig and security.rehash_noetig(hash_vorher) else None
    schreibsperre(db)
    konto = _nach_login(db, login_schluessel)
    jetzt = security.utc_now()
    rollen = security.aktive_rollen(db, konto.id) if konto else frozenset()
    faktorart = None
    if (gueltig and konto and konto.id == konto_id and konto.aktiv
            and not konto.muss_passwort_aendern and konto.passwort_hash == hash_vorher and rollen):
        faktorart = totp.pruefen(db, konto.id, zweiter_faktor, jetzt)

    if faktorart is None:
        if konto and konto.aktiv:
            grenze = db.get(AuthAnmeldegrenze, security.token_digest("login-name", login_schluessel))
            konto.fehlversuche = grenze.versuche if grenze else 0
            gesperrt_bis = grenze.gesperrt_bis if grenze else None
            if gesperrt_bis and gesperrt_bis > jetzt and konto.gesperrt_bis != gesperrt_bis:
                sicherheit_protokollieren(db, "konto_gesperrt", ziel=konto.id)
            konto.gesperrt_bis = gesperrt_bis
        sicherheit_protokollieren(db, "anmeldung_fehlgeschlagen", ziel=konto.id if konto else None)
        db.commit()
        return None

    ersatz = faktorart == "wiederherstellung"
    if faktorart == "ohne_faktor" and not betrieb.lan_modus() and not einrichtung_freigegeben(db, konto.id, jetzt):
        sicherheit_protokollieren(db, "einrichtung_ohne_freigabe", ziel=konto.id, akteur=konto.id)
        db.commit()
        return EINRICHTUNG_FEHLT
    if neuer_hash:
        konto.passwort_hash = neuer_hash
    entsperren(db, konto)
    if ersatz or (faktorart == "ohne_faktor" and not betrieb.lan_modus()):
        widerrufen(db, benutzer_id=konto.id)
        if vorheriges_token:
            widerrufen(db, token=vorheriges_token)
        vor = totp.vorstufe_beginnen(db, konto.id, ersatz=ersatz)
        sicherheit_protokollieren(db, "totp_vorstufe_ersatz" if ersatz else "totp_vorstufe_einrichtung",
                                 ziel=konto.id, akteur=konto.id)
        db.commit()
        return vor
    totp.vorstufe_widerrufen(db, konto.id)
    konto.letzter_login = jetzt
    if vorheriges_token and widerrufen(db, token=vorheriges_token):
        sicherheit_protokollieren(db, "sitzung_erneuert", ziel=konto.id, akteur=konto.id)
    token, fristen = security.sitzung_anlegen(db, konto.id, user_agent, mit_faktor=faktorart == "totp")
    sicherheit_protokollieren(db, "anmeldung_erfolgreich", ziel=konto.id, akteur=konto.id)
    loginname = konto.login
    db.commit()
    return token, fristen, loginname, "admin" in rollen


def entsperren(db: Session, konto: Benutzer) -> None:
    konto.fehlversuche = 0
    konto.gesperrt_bis = None
    db.execute(delete(AuthAnmeldegrenze).where(
        AuthAnmeldegrenze.schluessel == security.token_digest("login-name", konto.login_schluessel)
    ))


def widerrufen(db: Session, *, benutzer_id: int | None = None,
               referenz: str | None = None, token: str | None = None) -> int:
    stmt = update(AuthSitzung).where(AuthSitzung.widerrufen_am.is_(None))
    if benutzer_id is not None:
        stmt = stmt.where(AuthSitzung.benutzer_id == benutzer_id)
        if referenz is None and token is None:
            totp.vorstufe_widerrufen(db, benutzer_id)
    if referenz is not None:
        stmt = stmt.where(AuthSitzung.referenz == referenz)
    if token is not None:
        stmt = stmt.where(AuthSitzung.token_digest == security.token_digest("session", token))
    if benutzer_id is None and token is None:
        raise ValueError("Sitzungswiderruf ohne Konto oder Token.")
    return db.execute(stmt.values(widerrufen_am=security.utc_now())).rowcount


def _ruecksetzungen_widerrufen(db: Session, benutzer_id: int) -> None:
    db.execute(update(KontoRuecksetzung).where(
        KontoRuecksetzung.benutzer_id == benutzer_id,
        KontoRuecksetzung.verbraucht_am.is_(None),
        KontoRuecksetzung.widerrufen_am.is_(None),
    ).values(widerrufen_am=security.utc_now()))


def ruecksetzung_erteilen(db: Session, konto: Benutzer, akteur: int) -> tuple[str, datetime]:
    if not konto.aktiv:
        raise BenutzerKonflikt("Das Konto ist deaktiviert.")
    token = secrets.token_urlsafe(32)
    jetzt = security.utc_now()
    ablauf = jetzt + RESET_DAUER
    widerrufen(db, benutzer_id=konto.id)
    _ruecksetzungen_widerrufen(db, konto.id)
    konto.muss_passwort_aendern = True
    konto.geaendert_am = jetzt
    db.add(KontoRuecksetzung(
        token_digest=security.token_digest("passwort-reset", token),
        benutzer_id=konto.id, erteilt_von=akteur, erstellt_am=jetzt, gueltig_bis=ablauf,
    ))
    sicherheit_protokollieren(db, "ruecksetzung_erteilt", ziel=konto.id, akteur=akteur)
    return token, ablauf


def neues_passwort_setzen(db: Session, konto: Benutzer, neuer_hash: str, aktion: str, akteur: int | None) -> None:
    jetzt = security.utc_now()
    konto.passwort_hash = neuer_hash
    konto.passwort_geaendert_am = jetzt
    konto.geaendert_am = jetzt
    konto.muss_passwort_aendern = False
    entsperren(db, konto)
    # Neues Passwort: frühere Fehlversuche beim Passwortwechsel dieses Kontos zählen nicht mehr.
    # Die Drossel je Quelle bleibt bestehen, wie bei der Anmeldung.
    db.execute(delete(AuthAnmeldegrenze).where(
        AuthAnmeldegrenze.schluessel == security.token_digest("passwort-wechsel-konto", str(konto.id))
    ))
    widerrufen(db, benutzer_id=konto.id)
    _ruecksetzungen_widerrufen(db, konto.id)
    sicherheit_protokollieren(db, aktion, ziel=konto.id, akteur=akteur)


def ruecksetzung_einloesen(db: Session, token: str, passwort: str) -> bool:
    security.neues_passwort_validieren(passwort)
    digest = security.token_digest("passwort-reset", token)
    eintrag = db.get(KontoRuecksetzung, digest)
    jetzt = security.utc_now()
    if eintrag is None or eintrag.verbraucht_am or eintrag.widerrufen_am or eintrag.gueltig_bis <= jetzt:
        return False
    db.commit()
    neuer_hash = security.password_hash(passwort)
    schreibsperre(db)
    eintrag = db.get(KontoRuecksetzung, digest, populate_existing=True)
    jetzt = security.utc_now()
    if eintrag is None or eintrag.verbraucht_am or eintrag.widerrufen_am or eintrag.gueltig_bis <= jetzt:
        return False
    konto = db.get(Benutzer, eintrag.benutzer_id)
    if konto is None or not konto.aktiv:
        return False
    eintrag.verbraucht_am = jetzt
    db.flush()
    neues_passwort_setzen(db, konto, neuer_hash, "ruecksetzung_eingeloest", konto.id)
    db.commit()
    return True


def _letzten_admin_schuetzen(db: Session, konto: Benutzer) -> None:
    if not konto.aktiv or not _rolle_admin(db, konto):
        return
    andere = db.scalar(select(Benutzer.id).join(BenutzerRolle).where(
        Benutzer.id != konto.id, Benutzer.aktiv.is_(True), BenutzerRolle.rolle == "admin",
        Benutzer.muss_passwort_aendern.is_(False),
    ).limit(1))
    if andere is None:
        raise BenutzerKonflikt("Das letzte eingerichtete Admin-Konto ist geschützt.")


def rolle_setzen(db: Session, konto: Benutzer, rolle: str, akteur: int) -> None:
    if rolle not in security.ANMELDE_ROLLEN:
        raise ValueError("Unbekannte Benutzerrolle.")
    if security.aktive_rollen(db, konto.id) == {rolle}:
        return
    if rolle != "admin":
        _letzten_admin_schuetzen(db, konto)
    db.execute(delete(BenutzerRolle).where(BenutzerRolle.benutzer_id == konto.id))
    db.add(BenutzerRolle(benutzer_id=konto.id, rolle=rolle))
    konto.geaendert_am = security.utc_now()
    widerrufen(db, benutzer_id=konto.id)
    _ruecksetzungen_widerrufen(db, konto.id)
    sicherheit_protokollieren(db, f"rolle_{rolle}_zugeordnet", ziel=konto.id, akteur=akteur)


def deaktivieren(db: Session, konto: Benutzer, akteur: int) -> None:
    if not konto.aktiv:
        return
    _letzten_admin_schuetzen(db, konto)
    konto.aktiv = False
    konto.geaendert_am = security.utc_now()
    widerrufen(db, benutzer_id=konto.id)
    _ruecksetzungen_widerrufen(db, konto.id)
    sicherheit_protokollieren(db, "konto_deaktiviert", ziel=konto.id, akteur=akteur)


def admin_notfall(db: Session, loginname: str, neuer_hash: str) -> None:
    schreibsperre(db)
    konto = _nach_login(db, security.login_validieren(loginname))
    if konto is None or not konto.aktiv or not _rolle_admin(db, konto):
        raise ValueError("Für diesen Benutzernamen wurde kein aktives Admin-Konto gefunden.")
    neues_passwort_setzen(db, konto, neuer_hash, "admin_notfall", None)
    db.commit()
