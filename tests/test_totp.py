"""TOTP-Einrichtung, Anmeldung und Einmalverbrauch mit synthetischen Daten."""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app import security
from app.main import app
from app.models_auth import AuthFaktor, AuthTotpVorstufe, AuthWiederherstellungscode, Benutzer
from app.models_extensions import AuditEreignis, AuthSitzung
from app.services import benutzer, geheim, totp

PASSWORT = "TEST-Passwort-lang-genug-Admin"
START = datetime(2026, 11, 27, 12, 0, 0)


@pytest.fixture
def uhr(monkeypatch, tmp_path):
    jetzt = [START]
    monkeypatch.setattr(security, "utc_now", lambda: jetzt[0])
    monkeypatch.setenv("VERMETRIS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VERMETRIS_GEHEIM_SCHLUESSEL", "TEST-Schluessel-nur-fuer-die-TOTP-Pruefung")
    return jetzt


def _code(schluessel, jetzt, versatz=0):
    return totp.zeitcode(base64.b32decode(schluessel), totp._schritt(jetzt) + versatz)


def _anmelden(client, code=None, passwort=PASSWORT):
    return client.post("/auth/login", json={"benutzername": "TEST-Admin", "passwort": passwort, "zweiter_faktor": code})


def _bestaetigen(client, einrichtung, code):
    return client.post("/auth/totp/anmeldung-bestaetigen", json={"token": einrichtung["token"], "code": code})


def _einrichten(client, jetzt):
    start = client.post("/auth/totp/einrichtung", json={"passwort": PASSWORT})
    assert start.status_code == 201, start.text
    assert start.headers["cache-control"] == "no-store"
    schluessel = start.json()["schluessel"]
    aktiviert = client.post("/auth/totp/bestaetigung", json={"code": _code(schluessel, jetzt)})
    assert aktiviert.status_code == 200, aktiviert.text
    assert aktiviert.headers["cache-control"] == "no-store"
    client.headers["X-Vermetris-CSRF"] = aktiviert.json()["csrf_token"]
    return schluessel, aktiviert.json()["wiederherstellungscodes"]


@pytest.mark.parametrize(("sekunden", "erwartung"), [
    (59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
    (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130"),
])
def test_rfc6238_anhang_b(sekunden, erwartung):
    assert totp.zeitcode(b"12345678901234567890", sekunden // 30, stellen=8) == erwartung


def test_einrichtung_bindet_sitzung_verbraucht_zeitschritt_und_rotiert_cookie(uhr, client, db_session):
    assert client.get("/auth/totp").json() == {
        "aktiv": False, "einrichtung_moeglich": True, "verfuegbare_codes": 0,
    }
    assert client.post("/auth/totp/einrichtung", json={"passwort": "TEST-Falsch"}).status_code == 403
    alt = client.cookies[security.COOKIE_NAME]
    schluessel, codes = _einrichten(client, uhr[0])
    neu = client.cookies[security.COOKIE_NAME]
    assert neu != alt
    assert len(codes) == len(set(codes)) == 8
    assert schluessel.encode() not in geheim.datei().read_bytes()
    assert db_session.scalar(select(AuthFaktor.schluessel_version)) != schluessel
    assert not set(codes) & set(db_session.scalars(select(AuthWiederherstellungscode.digest)))
    assert client.get("/auth/totp").json() == {
        "aktiv": True, "einrichtung_moeglich": False, "verfuegbare_codes": 8,
    }
    assert client.post("/auth/totp/einrichtung", json={"passwort": PASSWORT}).status_code == 409
    client.cookies.clear()
    client.cookies.set(security.COOKIE_NAME, alt)
    assert client.get("/auth/status").status_code == 401
    client.cookies.clear()
    roh = _code(schluessel, uhr[0])
    for code, pw in [(None, PASSWORT), (roh, PASSWORT), (roh, "TEST-Falsch")]:
        antwort = _anmelden(client, code, pw)
        assert antwort.status_code == 401
        assert "set-cookie" not in antwort.headers
    uhr[0] += timedelta(seconds=30)
    roh = _code(schluessel, uhr[0])
    assert _anmelden(client, roh).status_code == 200
    client.cookies.clear()
    assert _anmelden(client, roh).status_code == 401


def test_einrichtung_ist_nur_in_ihrer_sitzung_und_bis_zur_frist_bestaetigbar(uhr, client):
    schluessel = client.post("/auth/totp/einrichtung", json={"passwort": PASSWORT}).json()["schluessel"]
    alt, csrf = client.cookies[security.COOKIE_NAME], client.headers["X-Vermetris-CSRF"]
    # Ein weiterer Login ohne vorhandenes Cookie beendet die erste Sitzung nicht.
    client.cookies.clear()
    client.headers["X-Vermetris-CSRF"] = _anmelden(client).json()["csrf_token"]
    assert client.post("/auth/totp/bestaetigung", json={"code": _code(schluessel, uhr[0])}).status_code == 422
    client.cookies.clear()
    client.cookies.set(security.COOKIE_NAME, alt)
    client.headers["X-Vermetris-CSRF"] = csrf
    uhr[0] += timedelta(minutes=10)
    assert client.post("/auth/totp/bestaetigung", json={"code": _code(schluessel, uhr[0])}).status_code == 422
    assert client.get("/auth/totp").json()["aktiv"] is False


def test_wiederherstellungscode_berechtigt_nur_zum_faktorersatz(uhr, client, db_session, monkeypatch):
    schluessel, codes = _einrichten(client, uhr[0])
    alt = client.cookies[security.COOKIE_NAME]
    uhr[0] += timedelta(seconds=30)
    client.cookies.clear()
    with monkeypatch.context() as ohne_ablage:
        ohne_ablage.delenv("VERMETRIS_GEHEIM_SCHLUESSEL")
        assert _anmelden(client, _code(schluessel, uhr[0])).status_code == 401
        assert _anmelden(client, codes[0], "TEST-Falsch").status_code == 401
        assert _anmelden(client, codes[0]).status_code == 503
    antwort = _anmelden(client, codes[0])
    assert antwort.status_code == 202
    assert "set-cookie" not in antwort.headers and antwort.headers["cache-control"] == "no-store"
    ersatz = antwort.json()
    assert ersatz["ersatz"] is True
    assert ersatz["schluessel"] != schluessel
    assert db_session.scalar(select(AuthTotpVorstufe.token_digest)) != ersatz["token"]
    assert db_session.scalar(select(func.count()).select_from(AuthWiederherstellungscode)
                             .where(AuthWiederherstellungscode.verbraucht_am.is_not(None))) == 1
    client.cookies.clear()
    client.cookies.set(security.COOKIE_NAME, alt)
    assert client.get("/auth/status").status_code == 401
    assert _anmelden(client, codes[0]).status_code == 401
    client.cookies.clear()
    assert client.get("/auth/status").status_code == 401
    neu = _bestaetigen(client, ersatz, _code(ersatz["schluessel"], uhr[0]))
    assert neu.status_code == 200 and neu.headers["cache-control"] == "no-store"
    assert set(neu.json()["wiederherstellungscodes"]).isdisjoint(codes)
    assert client.get("/auth/totp").json()["verfuegbare_codes"] == 8
    assert _bestaetigen(client, ersatz, _code(ersatz["schluessel"], uhr[0])).status_code == 401
    assert db_session.scalar(select(AuditEreignis.id).where(AuditEreignis.aktion == "zweiter_faktor_ersetzt"))
    client.cookies.clear()
    assert _anmelden(client, codes[1]).status_code == 401


ORIGIN = "https://vermetris.example.invalid"
NEU = "TEST-Neues-Passwort-nach-Einmalcode"


SITZUNGSSCHLUESSEL = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")


def _oeffentlich(monkeypatch):
    for name, wert in {
        "VERMETRIS_SESSION_SECRET": SITZUNGSSCHLUESSEL,
        "VERMETRIS_OEFFENTLICH": "true",
        "VERMETRIS_COOKIE_SECURE": "true",
        "VERMETRIS_OEFFENTLICHE_ORIGIN": ORIGIN,
        "VERMETRIS_TRUSTED_PROXIES": "192.0.2.3",
        "VERMETRIS_GEHEIM_SCHLUESSEL": base64.urlsafe_b64encode(bytes(range(32, 64))).decode().rstrip("="),
    }.items():
        monkeypatch.setenv(name, wert)
    return TestClient(app, base_url=ORIGIN, client=("192.0.2.3", 12345),
                      headers={"Origin": ORIGIN, "X-Forwarded-Proto": "https"})


def _einmalcode_einloesen(proxy, db_session):
    """M-10a: Der Admin gibt einen Einmalcode aus, der Kontoinhaber legt damit sein Passwort fest."""
    konto = db_session.scalar(select(Benutzer).where(Benutzer.login_schluessel == "test-admin"))
    token, _ = benutzer.ruecksetzung_erteilen(db_session, konto, konto.id)
    db_session.commit()
    antwort = proxy.post("/auth/ruecksetzung", json={"token": token, "neues_passwort": NEU})
    assert antwort.status_code == 204, antwort.text


def test_oeffentliche_erstanmeldung_braucht_bestaetigten_faktor(uhr, client, db_session, monkeypatch):
    # Beide Modi verwenden denselben Sitzungsschlüssel. Nur der Faktornachweis unterscheidet die Cookies.
    monkeypatch.setenv("VERMETRIS_SESSION_SECRET", SITZUNGSSCHLUESSEL)
    client.cookies.clear()
    assert _anmelden(client).status_code == 200
    lan_cookie = client.cookies[security.COOKIE_NAME]
    with _oeffentlich(monkeypatch) as proxy:
        proxy.cookies.set(security.COOKIE_NAME, lan_cookie)
        assert proxy.get("/auth/status").status_code == 401
        assert proxy.get("/immobilien").status_code == 401
        assert _anmelden(proxy, passwort="TEST-Falsch").status_code == 401
        # M-10a: Das Passwort allein öffnet im öffentlichen Modus keine Faktoreinrichtung.
        ohne_freigabe = _anmelden(proxy)
        assert ohne_freigabe.status_code == 403 and "Einmalcode" in ohne_freigabe.json()["detail"]
        assert "set-cookie" not in ohne_freigabe.headers
        assert db_session.scalar(select(func.count()).select_from(AuthTotpVorstufe)) == 0
        assert db_session.scalar(select(AuditEreignis.id).where(AuditEreignis.aktion == "einrichtung_ohne_freigabe"))
        _einmalcode_einloesen(proxy, db_session)
        login = _anmelden(proxy, passwort=NEU)
        assert login.status_code == 202 and login.headers["cache-control"] == "no-store"
        vor = login.json()
        assert set(vor) == {"token", "schluessel", "gueltig_bis", "ersatz"} and vor["ersatz"] is False
        proxy.cookies.clear()
        proxy.cookies.set(security.COOKIE_NAME, vor["token"])
        assert proxy.get("/auth/status").status_code == 401
        assert proxy.get("/immobilien").status_code == 401
        proxy.cookies.clear()
        uhr[0] += timedelta(minutes=10)
        assert _bestaetigen(proxy, vor, _code(vor["schluessel"], uhr[0])).status_code == 401
        vor = _anmelden(proxy, passwort=NEU).json()
        zeitcodes = {_code(vor["schluessel"], uhr[0], versatz) for versatz in (-1, 0, 1)}
        falsch = next(f"{n:06}" for n in range(4) if f"{n:06}" not in zeitcodes)
        assert _bestaetigen(proxy, vor, falsch).status_code == 422
        antwort = _bestaetigen(proxy, vor, _code(vor["schluessel"], uhr[0]))
        assert antwort.status_code == 200 and antwort.headers["cache-control"] == "no-store"
        assert "Secure" in antwort.headers["set-cookie"] and "HttpOnly" in antwort.headers["set-cookie"]
        assert antwort.json()["status"]["csrf_token"]
        assert proxy.get("/auth/status").json()["authenticated"] is True
        assert proxy.get("/immobilien").status_code == 200
        assert _bestaetigen(proxy, vor, _code(vor["schluessel"], uhr[0])).status_code == 401
        assert db_session.scalar(select(AuthSitzung.mit_faktor).where(AuthSitzung.widerrufen_am.is_(None))) is True
        proxy.cookies.clear()
        uhr[0] += timedelta(seconds=30)
        assert _anmelden(proxy, passwort=NEU).status_code == 401
        assert _anmelden(proxy, _code(vor["schluessel"], uhr[0]), passwort=NEU).status_code == 200


def test_oeffentliche_einrichtungsfreigabe_laeuft_ab(uhr, client, db_session, monkeypatch):
    client.cookies.clear()
    with _oeffentlich(monkeypatch) as proxy:
        _einmalcode_einloesen(proxy, db_session)
        uhr[0] += benutzer.RESET_DAUER + timedelta(seconds=1)
        abgelaufen = _anmelden(proxy, passwort=NEU)
        assert abgelaufen.status_code == 403 and "Einmalcode" in abgelaufen.json()["detail"]
        assert db_session.scalar(select(func.count()).select_from(AuthTotpVorstufe)) == 0


def test_lan_anmeldung_ohne_faktor_bleibt_moeglich(uhr, client):
    client.cookies.clear()
    assert _anmelden(client).status_code == 200


def test_passwortwechsel_mit_faktor_braucht_frischen_zeitcode(uhr, client):
    schluessel, codes = _einrichten(client, uhr[0])
    body = {"bisheriges_passwort": PASSWORT, "neues_passwort": NEU}
    assert client.post("/auth/passwort", json=body).status_code == 403
    # Der Aktivierungscode ist verbraucht; Wiederherstellungscodes taugen hier nicht.
    assert client.post("/auth/passwort", json={**body, "zweiter_faktor": _code(schluessel, uhr[0])}).status_code == 403
    assert client.post("/auth/passwort", json={**body, "zweiter_faktor": codes[0]}).status_code == 422
    uhr[0] += timedelta(seconds=30)
    assert client.post("/auth/passwort", json={**body, "zweiter_faktor": _code(schluessel, uhr[0])}).status_code == 204
    client.cookies.clear()
    uhr[0] += timedelta(seconds=30)
    assert _anmelden(client, _code(schluessel, uhr[0]), passwort=NEU).status_code == 200


def test_passwortwechsel_ist_begrenzt(uhr, client):
    body = {"bisheriges_passwort": "TEST-Falsch-geraten", "neues_passwort": NEU}
    for _ in range(benutzer.GRENZE_FREIE_VERSUCHE):
        assert client.post("/auth/passwort", json=body).status_code == 403
    assert client.post("/auth/passwort", json=body).status_code == 429
    assert client.post("/auth/passwort", json={**body, "bisheriges_passwort": PASSWORT}).status_code == 429


@pytest.mark.parametrize("wiederherstellung", [False, True])
def test_parallele_anmeldung_verbraucht_code_nur_einmal(uhr, client, db_session, wiederherstellung):
    schluessel, codes = _einrichten(client, uhr[0])
    konto_id = db_session.scalar(select(Benutzer.id))
    session_factory = sessionmaker(bind=db_session.get_bind())
    db_session.commit()
    uhr[0] += timedelta(seconds=30)
    code = codes[0] if wiederherstellung else _code(schluessel, uhr[0])
    anzahl_vorher = db_session.scalar(select(func.count()).select_from(AuthSitzung))
    db_session.commit()

    def anmelden():
        with session_factory() as db:
            return benutzer.login(db, "test-admin", PASSWORT, None, "TEST", code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        ergebnisse = [pool.submit(anmelden) for _ in range(2)]
        erfolgreich = [wert for f in ergebnisse if (wert := f.result(timeout=15)) is not None]
        assert len(erfolgreich) == 1
        assert isinstance(erfolgreich[0], totp.Vorstufe) == wiederherstellung
    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(AuthSitzung)) == anzahl_vorher + (not wiederherstellung)
    assert db_session.get(AuthFaktor, (konto_id, "totp")).aktiviert_am == START


def test_passwort_ruecksetzung_erhaelt_den_aktiven_faktor(uhr, client, db_session):
    _, codes = _einrichten(client, uhr[0])
    konto_id = db_session.scalar(select(Benutzer.id))
    rettungspasswort = "TEST-Passwort-zweites-Verwaltungskonto"
    benutzer.anlegen(db_session, "TEST-Zweiter-Admin", "TEST-Zweiter-Admin",
                    passwort_hash=security.password_hash(rettungspasswort))
    db_session.commit()
    client.cookies.clear()
    admin = client.post("/auth/login", json={"benutzername": "TEST-Zweiter-Admin", "passwort": rettungspasswort})
    assert admin.status_code == 200
    client.headers["X-Vermetris-CSRF"] = admin.json()["csrf_token"]
    reset = client.post(f"/benutzer/{konto_id}/ruecksetzung")
    assert reset.status_code == 200, reset.text
    client.cookies.clear()
    neu = "TEST-Neues-Passwort-nach-TOTP-Reset"
    assert client.post("/auth/ruecksetzung", json={"token": reset.json()["token"], "neues_passwort": neu}).status_code == 204
    assert _anmelden(client, passwort=neu).status_code == 401
    assert _anmelden(client, codes[0], passwort=neu).status_code == 202
    assert client.get("/auth/status").status_code == 401


def test_einrichtungsversuche_sind_begrenzt(uhr, client):
    for _ in range(8):
        assert client.post("/auth/totp/einrichtung", json={"passwort": "TEST-Falsch"}).status_code == 403
    assert client.post("/auth/totp/einrichtung", json={"passwort": PASSWORT}).status_code == 429
    assert client.get("/auth/totp").json()["aktiv"] is False


def test_neue_wiederherstellungscodes_verlangen_passwort_und_frischen_zeitcode(uhr, client):
    schluessel, bisher = _einrichten(client, uhr[0])
    pfad = "/auth/totp/wiederherstellungscodes"
    assert client.post(pfad, json={"passwort": PASSWORT, "code": _code(schluessel, uhr[0])}).status_code == 422
    uhr[0] += timedelta(seconds=30)
    code = _code(schluessel, uhr[0])
    assert client.post(pfad, json={"passwort": "TEST-Falsch", "code": code}).status_code == 403
    erneuert = client.post(pfad, json={"passwort": PASSWORT, "code": code})
    assert erneuert.status_code == 200 and erneuert.headers["cache-control"] == "no-store"
    neue = erneuert.json()["wiederherstellungscodes"]
    assert len(set(neue)) == 8 and set(neue).isdisjoint(bisher)
    assert client.post(pfad, json={"passwort": PASSWORT, "code": code}).status_code == 422
    assert client.get("/auth/totp").json()["verfuegbare_codes"] == 8
    client.cookies.clear()
    assert _anmelden(client, bisher[0]).status_code == 401
    assert _anmelden(client, neue[0]).status_code == 202


def test_zeitfenster_ist_auf_einen_schritt_je_richtung_begrenzt(monkeypatch):
    base32 = base64.b32encode(b"12345678901234567890").decode()
    monkeypatch.setattr(geheim, "lesen", lambda: {"auth-totp": {"1": {"version": "TEST-Version", "schluessel": base32}}})
    f = AuthFaktor(benutzer_id=1, art="totp", schluessel_version="TEST-Version")
    for versatz in (-2, -1, 0, 1, 2):
        akzeptiert = totp._passender_schritt(f, _code(base32, START, versatz), START)
        assert akzeptiert == (totp._schritt(START) + versatz if abs(versatz) <= 1 else None)
