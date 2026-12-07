"""Anmeldung, Rechteänderungen und der Upgrade-Pfad des Einzel-Admins."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import security
from app.main import app
from app.models_auth import Benutzer, KontoRuecksetzung
from app.models_extensions import AuditEreignis, AuthSitzung
from app.services import benutzer

PASSWORT = "TEST-Passwort-lang-genug-Admin"
NEU = "TEST-Passwort-fuer-zweites-Konto"
ANDERES = "TEST-Passwort-fuer-Neuvergabe"


def _login(client, login="TEST-Admin", passwort=PASSWORT):
    return client.post("/auth/login", json={"benutzername": login, "passwort": passwort})


def _csrf(response):
    return {"X-Vermetris-CSRF": response.json()["csrf_token"]}


def test_api_geschlossen_sitzung_csrf_logout(auth_unangemeldet, db_session):
    client = auth_unangemeldet
    assert client.get("/health").status_code == 200
    assert client.get("/immobilien/").status_code == 401
    assert client.get("/docs").status_code == 401
    assert _login(client, passwort="falsch").status_code == 401
    login = _login(client, "  TEST-ADMIN ")
    assert login.status_code == 200
    assert "httponly" in login.headers["set-cookie"].lower()
    assert "samesite=strict" in login.headers["set-cookie"].lower()
    assert PASSWORT not in login.text
    assert client.get("/immobilien/").status_code == 200
    assert client.get("/auth/status").json() == login.json()
    obj = {"name": "TEST-Haus", "adresse": "TEST-Straße"}
    assert client.post("/immobilien/", json=obj).status_code == 403
    assert client.post("/immobilien/", json=obj, headers={
        "Origin": "https://example.invalid", **_csrf(login),
    }).status_code == 403
    assert client.post("/immobilien/", json=obj, headers=_csrf(login)).status_code == 201
    assert client.post("/auth/logout", headers=_csrf(login)).status_code == 204
    assert db_session.scalar(select(AuthSitzung)).widerrufen_am is not None
    assert client.get("/immobilien/").status_code == 401


def test_auth_fail_closed_bei_fehlerhafter_config(monkeypatch):
    monkeypatch.setenv("VERMETRIS_AUTH_MODE", "disabled")
    with pytest.raises(RuntimeError, match="VERMETRIS_AUTH_MODE"), TestClient(app):
        pass
    monkeypatch.setenv("VERMETRIS_AUTH_MODE", "required")
    monkeypatch.delenv("VERMETRIS_SESSION_SECRET")
    with pytest.raises(RuntimeError, match="VERMETRIS_SESSION_SECRET"), TestClient(app):
        pass


@pytest.mark.parametrize("wert", ["", "4", "481", "30.5", "beliebig"])
def test_sitzungsleerlauf_lehnt_ungueltige_umgebung_beim_start_ab(monkeypatch, wert):
    monkeypatch.setenv("VERMETRIS_SITZUNG_LEERLAUF_MINUTEN", wert)
    with pytest.raises(RuntimeError, match="VERMETRIS_SITZUNG_LEERLAUF_MINUTEN.*5 und 480"):
        with TestClient(app):
            pass


@pytest.mark.parametrize(("wert", "minuten"), [(None, 30), ("5", 5), ("480", 480)])
def test_sitzungsfristen_folgen_umgebung_und_authentifizierten_anfragen(
    auth_unangemeldet, db_session, monkeypatch, wert, minuten,
):
    if wert is None:
        monkeypatch.delenv("VERMETRIS_SITZUNG_LEERLAUF_MINUTEN", raising=False)
    else:
        monkeypatch.setenv("VERMETRIS_SITZUNG_LEERLAUF_MINUTEN", wert)
    jetzt = datetime(2026, 12, 4, 8)
    monkeypatch.setattr(security, "utc_now", lambda: jetzt)
    client = auth_unangemeldet
    leerlauf_header = "X-Sitzung-Leerlauf-Bis"
    absolut_header = "X-Sitzung-Gueltig-Bis"

    login = _login(client)
    assert login.status_code == 200
    bisher = jetzt + timedelta(minutes=minuten)
    absolut = jetzt + timedelta(hours=12)
    assert datetime.fromisoformat(login.headers[leerlauf_header]) == bisher.replace(tzinfo=timezone.utc)
    assert datetime.fromisoformat(login.headers[absolut_header]) == absolut.replace(tzinfo=timezone.utc)

    jetzt += timedelta(minutes=3)
    assert leerlauf_header not in client.get("/health").headers
    assert leerlauf_header not in client.post("/immobilien/", json={}).headers  # ungültiges CSRF
    assert db_session.scalar(select(AuthSitzung.leerlauf_bis)) == bisher
    db_session.commit()

    status = client.get("/auth/status")
    assert status.status_code == 200
    verlaengert = jetzt + timedelta(minutes=minuten)
    assert datetime.fromisoformat(status.headers[leerlauf_header]) == verlaengert.replace(tzinfo=timezone.utc)
    assert status.headers[absolut_header] == login.headers[absolut_header]
    jetzt += timedelta(minutes=1)
    bestand = client.get("/immobilien/")
    assert bestand.status_code == 200
    assert datetime.fromisoformat(bestand.headers[leerlauf_header]) == (verlaengert + timedelta(minutes=1)).replace(tzinfo=timezone.utc)
    assert bestand.headers[absolut_header] == login.headers[absolut_header]

    jetzt += timedelta(minutes=minuten)
    abgelaufen = client.get("/auth/status")
    assert abgelaufen.status_code == 401
    assert leerlauf_header not in abgelaufen.headers


def test_passwort_hash_verwendet_zufaelligen_salt_und_liest_altformat():
    a = security.password_hash(PASSWORT)
    b = security.password_hash(PASSWORT)
    assert a != b
    assert a.startswith("pbkdf2_sha256:v1:")
    assert security.password_pruefen(PASSWORT, a.replace(":v1:", ":"))
    assert not security.password_pruefen("TEST-Falsch", a)


def test_einmaliger_bootstrap_behaelt_alt_hash_und_ignoriert_env_danach(auth_unangemeldet, monkeypatch, db_session):
    konto = db_session.scalar(select(Benutzer))
    alt = konto.passwort_hash.replace(":v1:", ":")
    konto.passwort_hash = alt
    db_session.commit()
    monkeypatch.setenv("VERMETRIS_ADMIN_USER", "TEST-Nicht-Bootstrap")
    monkeypatch.setenv("VERMETRIS_ADMIN_PASSWORD_HASH", "TEST-Ungueltig")
    benutzer.bootstrap(db_session)
    assert _login(auth_unangemeldet).status_code == 200
    assert _login(auth_unangemeldet, "TEST-Nicht-Bootstrap").status_code == 401
    assert db_session.scalar(select(Benutzer)).passwort_hash == alt


def test_unbekannte_und_bekannte_logins_gleich_und_quellenlimit(auth_unangemeldet, monkeypatch):
    client = auth_unangemeldet
    jetzt = security.utc_now()
    monkeypatch.setattr(security, "utc_now", lambda: jetzt)
    monkeypatch.setenv("VERMETRIS_TRUST_NGINX_REAL_IP", "true")
    client.headers["X-Real-IP"] = "192.0.2.11"
    bekannt = _login(client, passwort="TEST-Falsch")
    unbekannt = _login(client, "TEST-Unbekannt", "TEST-Falsch")
    assert bekannt.status_code == unbekannt.status_code == 401
    assert bekannt.json() == unbekannt.json()
    for _ in range(6):
        assert _login(client, "TEST-Unbekannt", "TEST-Falsch").status_code == 401
    assert _login(client).status_code == 429
    client.headers["X-Real-IP"] = "192.0.2.12"
    assert _login(client).status_code == 200


def test_login_grenze_gilt_ueber_quellen_hinweg_und_ist_entsperrbar(client, db_session, monkeypatch):
    jetzt = security.utc_now()
    monkeypatch.setattr(security, "utc_now", lambda: jetzt)
    monkeypatch.setenv("VERMETRIS_TRUST_NGINX_REAL_IP", "true")
    for i in range(8):
        client.headers["X-Real-IP"] = f"192.0.2.{i + 1}"
        assert _login(client, passwort="TEST-Falsch").status_code == 401
    client.headers["X-Real-IP"] = "192.0.2.20"
    assert _login(client).status_code == 429
    db_session.expire_all()
    konto = db_session.scalar(select(Benutzer))
    assert konto.fehlversuche == 8
    assert konto.gesperrt_bis is not None
    assert client.post(f"/benutzer/{konto.id}/entsperren").status_code == 204
    assert _login(client).status_code == 200


def test_proxy_header_ohne_vertrauenskonfiguration_ignoriert(monkeypatch):
    from starlette.requests import Request
    from app.api.auth import _client_ip

    scope = {"type": "http", "method": "POST", "path": "/auth/login",
             "scheme": "http", "server": ("localhost", 8000),
             "client": ("127.0.0.1", 12345),
             "headers": [(b"x-real-ip", b"192.0.2.11")]}
    monkeypatch.delenv("VERMETRIS_TRUST_NGINX_REAL_IP", raising=False)
    assert _client_ip(Request(scope)) == "127.0.0.1"
    monkeypatch.setenv("VERMETRIS_TRUST_NGINX_REAL_IP", "true")
    assert _client_ip(Request(scope)) == "192.0.2.11"
    scope["headers"] = [(b"x-real-ip", b"not-an-ip")]
    assert _client_ip(Request(scope)) == "127.0.0.1"


def test_session_fixation_verhindert_und_leerlauf_absolut_geprueft(auth_unangemeldet, monkeypatch):
    client = auth_unangemeldet
    jetzt = security.utc_now()
    monkeypatch.setattr(security, "utc_now", lambda: jetzt)
    first = _login(client)
    assert first.status_code == 200
    erster_cookie = client.cookies.get(security.COOKIE_NAME)
    second = _login(client)
    assert second.status_code == 200
    zweiter_cookie = client.cookies.get(security.COOKIE_NAME)
    assert zweiter_cookie != erster_cookie
    client.cookies.clear()
    assert client.get("/immobilien/", headers={"Cookie": f"{security.COOKIE_NAME}={erster_cookie}"}).status_code == 401
    client.cookies.set(security.COOKIE_NAME, zweiter_cookie)
    liste = client.get("/auth/sitzungen").json()
    assert len(liste) == 1 and liste[0]["aktuell"] is True
    assert zweiter_cookie not in str(liste)
    jetzt += timedelta(minutes=20)
    assert client.get("/immobilien/").status_code == 200
    jetzt += timedelta(minutes=29)
    assert client.get("/immobilien/").status_code == 200
    jetzt += timedelta(minutes=30)
    assert client.get("/immobilien/").status_code == 401
    assert _login(client).status_code == 200
    for _ in range(24):
        jetzt += timedelta(minutes=29)
        assert client.get("/immobilien/").status_code == 200
    jetzt += timedelta(minutes=24)
    assert client.get("/immobilien/").status_code == 401


def test_passwortwechsel_setzt_kontozaehler_zurueck(auth_unangemeldet, db_session):
    from app.models_auth import AuthAnmeldegrenze

    c = auth_unangemeldet
    login = _login(c)
    r = c.post("/auth/passwort", headers=_csrf(login), json={"bisheriges_passwort": "TEST-falsch", "neues_passwort": NEU})
    assert r.status_code == 403
    konto_id = db_session.scalar(select(Benutzer.id).where(Benutzer.login == "TEST-Admin"))
    konto_key = security.token_digest("passwort-wechsel-konto", str(konto_id))
    quelle_key = security.token_digest("passwort-wechsel-quelle", "testclient")
    db_session.expire_all()
    assert db_session.get(AuthAnmeldegrenze, konto_key).versuche == 1
    r = c.post("/auth/passwort", headers=_csrf(login), json={"bisheriges_passwort": PASSWORT, "neues_passwort": NEU})
    assert r.status_code == 204
    db_session.expire_all()
    assert db_session.get(AuthAnmeldegrenze, konto_key) is None
    assert db_session.get(AuthAnmeldegrenze, quelle_key).versuche == 2


def test_passwortwechsel_widerruft_sitzungen_und_spiegelt_eingabe_nicht(auth_unangemeldet, db_session):
    c = auth_unangemeldet
    login = _login(c)
    r = c.post("/auth/passwort", headers=_csrf(login), json={"bisheriges_passwort": PASSWORT, "neues_passwort": "abc"})
    assert r.status_code == 422
    assert PASSWORT not in r.text
    r = c.post("/auth/passwort", headers=_csrf(login), json={"bisheriges_passwort": PASSWORT, "neues_passwort": 123})
    assert r.status_code == 422 and PASSWORT not in r.text
    r = c.post("/auth/passwort", headers=_csrf(login), json={"bisheriges_passwort": PASSWORT, "neues_passwort": NEU})
    assert r.status_code == 204
    assert c.get("/immobilien/").status_code == 401
    assert _login(c).status_code == 401
    assert _login(c, passwort=NEU).status_code == 200
    assert all(NEU not in e.vorher_json for e in db_session.scalars(select(AuditEreignis)))


def test_admin_nutzer_und_einmaliges_reset_token(auth_unangemeldet, db_session):
    c = auth_unangemeldet
    admin = _login(c)
    admin_id = db_session.scalar(select(Benutzer.id))
    assert c.post(f"/benutzer/{admin_id}/deaktivieren", headers=_csrf(admin)).status_code == 409
    neu = c.post("/benutzer", headers=_csrf(admin), json={"login": "TEST-Zweitkonto", "anzeigename": "TEST-Zweitkonto"})
    assert neu.status_code == 201
    ziel = neu.json()["benutzer_id"]
    token = neu.json()["token"]
    assert c.post("/benutzer", headers=_csrf(admin), json={
        "login": "test-zweitkonto", "anzeigename": "TEST-Duplikat",
    }).status_code == 409
    assert token not in c.get("/benutzer").text
    assert token != db_session.scalar(select(KontoRuecksetzung.token_digest))
    c.cookies.clear()
    assert _login(c, "TEST-Zweitkonto", NEU).status_code == 401
    payload = {"token": token, "neues_passwort": NEU}
    assert c.post("/auth/ruecksetzung", json=payload).status_code == 204
    assert c.post("/auth/ruecksetzung", json=payload).status_code == 400
    zweit = _login(c, "TEST-Zweitkonto", NEU)
    assert zweit.status_code == 200
    zweiter_cookie = c.cookies.get(security.COOKIE_NAME)
    c.cookies.clear()
    admin = _login(c)
    assert c.post(f"/benutzer/{ziel}/sitzungen/beenden", headers=_csrf(admin)).status_code == 204
    c.cookies.clear()
    assert c.get("/immobilien/", headers={"Cookie": f"{security.COOKIE_NAME}={zweiter_cookie}"}).status_code == 401
    admin = _login(c)
    assert c.post(f"/benutzer/{ziel}/deaktivieren", headers=_csrf(admin)).status_code == 204
    assert _login(c, "TEST-Zweitkonto", NEU).status_code == 401
    db_session.expire_all()
    assert db_session.get(Benutzer, ziel).aktiv is False


def test_cli_notfall_erneuert_passwort_und_widerruft_sitzung(client, db_session):
    benutzer.admin_notfall(db_session, "TEST-Admin", security.password_hash(ANDERES))
    assert client.get("/immobilien/").status_code == 401
    assert _login(client, passwort=ANDERES).status_code == 200


def test_ruecksetzlimit_gilt_je_quelle_und_getrennt_von_anmeldung(auth_unangemeldet, monkeypatch):
    c = auth_unangemeldet
    jetzt = security.utc_now()
    monkeypatch.setattr(security, "utc_now", lambda: jetzt)
    monkeypatch.setenv("VERMETRIS_TRUST_NGINX_REAL_IP", "true")
    quelle_a = {"X-Real-IP": "192.0.2.10"}
    quelle_b = {"X-Real-IP": "192.0.2.11"}
    payload = {"token": "TEST-Ungueltiger-Ruecksetzwert", "neues_passwort": NEU}
    for _ in range(8):
        assert c.post("/auth/ruecksetzung", headers=quelle_a, json=payload).status_code == 400
    assert c.post("/auth/ruecksetzung", headers=quelle_a, json=payload).status_code == 429
    assert c.post("/auth/ruecksetzung", headers=quelle_b, json=payload).status_code == 400
    c.headers.update(quelle_a)
    assert _login(c).status_code == 200
    jetzt += timedelta(seconds=2)
    assert c.post("/auth/ruecksetzung", headers=quelle_a, json=payload).status_code == 400
    jetzt += timedelta(seconds=2)
    assert c.post("/auth/ruecksetzung", headers=quelle_a, json=payload).status_code == 429
    jetzt += timedelta(seconds=2)
    assert c.post("/auth/ruecksetzung", headers=quelle_a, json=payload).status_code == 400


def test_kommandozeile_einmalcode(auth_unangemeldet, db_session, monkeypatch, capsys):
    """scripts/benutzer.py einmalcode: gibt einen einlösbaren Code aus, unbekannte Konten brechen ab."""
    import sys

    from sqlalchemy.orm import sessionmaker

    from scripts import benutzer as cli

    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(bind=db_session.get_bind()))
    monkeypatch.setattr(cli, "assert_database_at_head", lambda: None)
    monkeypatch.setattr(sys, "argv", ["benutzer.py", "einmalcode", "TEST-Admin"])
    cli.main()
    token = capsys.readouterr().out.splitlines()[1].strip()
    db_session.expire_all()
    eintrag = db_session.get(KontoRuecksetzung, security.token_digest("passwort-reset", token))
    konto = db_session.scalar(select(Benutzer).where(Benutzer.login == "TEST-Admin"))
    assert eintrag is not None and eintrag.benutzer_id == konto.id and eintrag.verbraucht_am is None
    assert konto.muss_passwort_aendern
    assert any(e.aktion == "ruecksetzung_erteilt" for e in db_session.query(AuditEreignis))

    monkeypatch.setattr(sys, "argv", ["benutzer.py", "einmalcode", "TEST-Unbekannt"])
    with pytest.raises(SystemExit, match="kein Konto gefunden"):
        cli.main()
