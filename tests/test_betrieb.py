"""Startbedingungen für den öffentlichen Betrieb und Herkunftsprüfung beim Auth-Quellenlimit."""
import base64

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.api.auth import _client_ip
from app.main import app


def _testschluessel(start: int) -> str:
    return base64.urlsafe_b64encode(bytes(range(start, start + 32))).decode("ascii").rstrip("=")


@pytest.fixture
def oeffentliche_konfiguration(monkeypatch):
    werte = {
        "VERMETRIS_OEFFENTLICH": "true",
        "VERMETRIS_AUTH_MODE": "required",
        "VERMETRIS_COOKIE_SECURE": "true",
        "VERMETRIS_OEFFENTLICHE_ORIGIN": "https://vermetris.example.invalid:8443",
        "VERMETRIS_TRUSTED_PROXIES": "192.0.2.3, 2001:db8:1::/64",
        "VERMETRIS_SESSION_SECRET": _testschluessel(1),
        "VERMETRIS_GEHEIM_SCHLUESSEL": _testschluessel(33),
    }
    for name, wert in werte.items():
        monkeypatch.setenv(name, wert)
    return werte


@pytest.mark.parametrize(("name", "wert"), [
    ("VERMETRIS_OEFFENTLICH", "TEST-Unbekannt"),
    ("VERMETRIS_AUTH_MODE", "disabled"),
    ("VERMETRIS_COOKIE_SECURE", "false"),
    ("VERMETRIS_OEFFENTLICHE_ORIGIN", "http://vermetris.example.invalid"),
    ("VERMETRIS_OEFFENTLICHE_ORIGIN", "https://vermetris.example.invalid/vermietung"),
    ("VERMETRIS_OEFFENTLICHE_ORIGIN", "https://[2001:db8::3]fremd"),
    ("VERMETRIS_OEFFENTLICHE_ORIGIN", "https://-vermetris.example.invalid"),
    ("VERMETRIS_TRUSTED_PROXIES", ""),
    ("VERMETRIS_TRUSTED_PROXIES", "0.0.0.0/0"),
    ("VERMETRIS_TRUSTED_PROXIES", "::/0"),
    ("VERMETRIS_TRUSTED_PROXIES", "192.0.2.3, TEST-Ungültig"),
    ("VERMETRIS_SESSION_SECRET", "TEST-Sitzungsschluessel-zu-kurz-fuer-Base64url"),
    ("VERMETRIS_GEHEIM_SCHLUESSEL", ""),
    ("VERMETRIS_GEHEIM_SCHLUESSEL", "TEST-Geheimnisablage-mit-Ungueltigem-Zeichen!"),
])
def test_start_verweigert_fehlerhafte_oeffentliche_konfiguration(oeffentliche_konfiguration, monkeypatch, name, wert):
    # Der alte nginx-Schalter genügt als öffentliche Vertrauenskonfiguration nicht.
    monkeypatch.setenv("VERMETRIS_TRUST_NGINX_REAL_IP", "true")
    monkeypatch.setenv(name, wert)
    with pytest.raises(RuntimeError, match=name) as fehler, TestClient(app):
        pass
    if wert.startswith("TEST-"):
        assert wert not in str(fehler.value)


def test_oeffentlicher_start_braucht_getrennte_schluessel(oeffentliche_konfiguration, monkeypatch):
    monkeypatch.setenv("VERMETRIS_GEHEIM_SCHLUESSEL", oeffentliche_konfiguration["VERMETRIS_SESSION_SECRET"])
    with pytest.raises(RuntimeError, match="verschieden") as fehler, TestClient(app):
        pass
    assert oeffentliche_konfiguration["VERMETRIS_SESSION_SECRET"] not in str(fehler.value)
    monkeypatch.setenv("VERMETRIS_GEHEIM_SCHLUESSEL", oeffentliche_konfiguration["VERMETRIS_GEHEIM_SCHLUESSEL"])
    with TestClient(app, client=("127.0.0.1", 12345)) as intern:
        assert intern.get("/health").json() == {"status": "ok"}
        assert intern.get("/auth/status").status_code == 403


def test_oeffentlicher_betrieb_braucht_lifespan(oeffentliche_konfiguration):
    client = TestClient(app)
    try:
        antwort = client.get("/health")
        assert antwort.status_code == 503
        assert antwort.headers["cache-control"] == "no-store"
        assert "Startprüfung" in antwort.json()["detail"]
    finally:
        client.close()


def test_oeffentlicher_transport_ist_an_proxy_https_host_und_origin_gebunden(oeffentliche_konfiguration):
    origin = oeffentliche_konfiguration["VERMETRIS_OEFFENTLICHE_ORIGIN"]
    with TestClient(app, base_url=origin, client=("192.0.2.3", 12345)) as proxy, \
            TestClient(app, base_url=origin, client=("192.0.2.4", 12345)) as direkt:
        gueltig = {"X-Forwarded-Proto": "https"}
        assert proxy.get("/auth/status", headers=gueltig).status_code == 401
        antworten = [
            direkt.get("/health", headers=gueltig),
            direkt.get("/auth/status", headers=gueltig),
            proxy.get("/auth/status"),
            proxy.get("/auth/status", headers={"X-Forwarded-Proto": "http"}),
            proxy.get("/auth/status", headers={**gueltig, "Host": "test-fremd.invalid"}),
            proxy.get("/auth/status", headers=[("X-Forwarded-Proto", "https")] * 2),
            proxy.post("/auth/login", headers={**gueltig, "Origin": origin.replace("https:", "http:")}),
        ]
        assert all(a.status_code == 403 and a.headers["cache-control"] == "no-store" for a in antworten)


def test_explizite_proxys_begrenzen_auth_quelle_auch_im_lan(monkeypatch):
    monkeypatch.setenv("VERMETRIS_TRUST_NGINX_REAL_IP", "true")
    monkeypatch.setenv("VERMETRIS_TRUSTED_PROXIES", "192.0.2.3, 2001:db8:1::/64")

    def quelle(peer, *werte):
        request = Request({"type": "http", "client": (peer, 12345),
                           "headers": [(b"x-real-ip", wert.encode()) for wert in werte]
                           + [(b"x-forwarded-for", b"198.51.100.44")]})
        return _client_ip(request)

    assert quelle("192.0.2.3", "198.51.100.40") == "198.51.100.40"
    assert quelle("2001:db8:1::42", "2001:db8:2::17") == "2001:db8:2::17"
    assert quelle("192.0.2.4", "198.51.100.40") == "192.0.2.4"
    assert quelle("2001:db8:3::42", "198.51.100.40") == "2001:db8:3::42"
    assert quelle("192.0.2.3") == "192.0.2.3"
    assert quelle("192.0.2.3", "TEST-Ungültig") == "192.0.2.3"
    assert quelle("192.0.2.3", "198.51.100.40, 198.51.100.41") == "192.0.2.3"
    assert quelle("192.0.2.3", "198.51.100.40", "198.51.100.41") == "192.0.2.3"
    monkeypatch.delenv("VERMETRIS_TRUST_NGINX_REAL_IP")
    assert quelle("192.0.2.3", "198.51.100.40") == "198.51.100.40"


def test_lan_startet_mit_expliziten_proxys(monkeypatch):
    monkeypatch.setenv("VERMETRIS_TRUSTED_PROXIES", "192.0.2.3")
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
