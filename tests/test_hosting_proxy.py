"""TLS und Header am echten nginx mit einem synthetischen Upstream."""
import http.client
import json
import shutil
import socket
import ssl
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

ROOT = Path(__file__).resolve().parents[1]
NGINX = shutil.which("nginx")
OPENSSL = shutil.which("openssl")
# Startet einen echten nginx mit TLS-Ports: läuft per xdist_group auf einem einzigen Worker.
pytestmark = [
    pytest.mark.skipif(not NGINX or not OPENSSL, reason="nginx mit TLS und openssl erforderlich"),
    pytest.mark.xdist_group(name="hosting-proxy"),
]


class _TestBackend(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/test-umleitung":
            self.send_response(307)
            self.send_header("Location", "http://localhost/test-umleitung/")
            self.end_headers()
            return
        antwort = json.dumps({
            "pfad": self.path,
            "host": self.headers.get("Host"),
            "real_ip": self.headers.get_all("X-Real-IP"),
            "proto": self.headers.get_all("X-Forwarded-Proto"),
            "port": self.headers.get_all("X-Forwarded-Port"),
            "forwarded_host": self.headers.get_all("X-Forwarded-Host"),
            "forwarded_for": self.headers.get("X-Forwarded-For"),
            "forwarded": self.headers.get("Forwarded"),
        }).encode()
        self.send_response(404 if self.path == "/fehlt" else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(antwort)))
        self.end_headers()
        self.wfile.write(antwort)


def _freier_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="module")
def reverse_proxy(tmp_path_factory):
    ordner = tmp_path_factory.mktemp("vermetris-proxy")
    tls = ordner / "tls"
    tls.mkdir()
    web = ordner / "web"
    web.mkdir()
    (web / "index.html").write_text("<h1>TEST-Vermetris</h1>", encoding="utf-8")
    subprocess.run(
        [
            OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-keyout", str(tls / "privkey.pem"), "-out", str(tls / "fullchain.pem"),
            "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
        ],
        check=True, capture_output=True, timeout=20,
    )

    with ThreadingHTTPServer(("127.0.0.1", 0), _TestBackend) as backend:
        thread = Thread(target=backend.serve_forever, daemon=True)
        thread.start()
        http_port, tls_port = _freier_port(), _freier_port()
        while tls_port == http_port:
            tls_port = _freier_port()
        template = (ROOT / "frontend/nginx-oeffentlich.conf.template").read_text(encoding="utf-8")
        # Für die isolierte Prüfung nur Host, lokale Pfade und Ports ersetzen.
        server = (template.replace("${VERMETRIS_TLS_HOSTNAME}", "localhost")
                  .replace("listen 80;", f"listen 127.0.0.1:{http_port};")
                  .replace("listen 443 ssl;", f"listen 127.0.0.1:{tls_port} ssl;")
                  .replace("/etc/nginx/tls", str(tls))
                  .replace("/usr/share/nginx/html", str(web))
                  .replace("backend:8000", f"127.0.0.1:{backend.server_port}"))
        datei = ordner / "nginx.conf"
        datei.write_text(f"pid {ordner}/nginx.pid; error_log stderr; events {{}}\nhttp {{\naccess_log off;\n{server}\n}}")
        befehl = [NGINX, "-p", str(ordner), "-e", "stderr", "-c", str(datei)]
        try:
            pruefung = subprocess.run([*befehl, "-t"], capture_output=True, text=True, timeout=10)
            assert pruefung.returncode == 0, pruefung.stderr
            with (ordner / "nginx.log").open("wb") as log:
                prozess = subprocess.Popen([*befehl, "-g", "daemon off;"], stdout=log, stderr=log)
                try:
                    for _ in range(100):
                        try:
                            with socket.create_connection(("127.0.0.1", tls_port), timeout=0.1):
                                break
                        except OSError:
                            assert prozess.poll() is None, (ordner / "nginx.log").read_text()
                            time.sleep(0.02)
                    else:
                        pytest.fail("nginx hat keinen TLS-Port geöffnet.")
                    yield http_port, tls_port, ssl.create_default_context(cafile=str(tls / "fullchain.pem"))
                finally:
                    prozess.terminate()
                    prozess.wait(timeout=10)
        finally:
            backend.shutdown()
            thread.join(timeout=5)


def _abrufen(verbindung, pfad, kopf=None, *, methode="GET"):
    try:
        verbindung.request(methode, pfad, headers=kopf or {})
        antwort = verbindung.getresponse()
        return antwort.status, {k.lower(): v for k, v in antwort.getheaders()}, antwort.read()
    finally:
        verbindung.close()


def test_http_leitet_auf_feste_https_origin_ohne_hsts_um(reverse_proxy):
    http_port, _, _ = reverse_proxy
    status, kopf, _ = _abrufen(http.client.HTTPConnection("127.0.0.1", http_port, timeout=4),
                               "/objekte?test=1", {"Host": "fremd.example.invalid"})
    assert status == 308
    assert kopf["location"] == "https://localhost/objekte?test=1"
    assert "strict-transport-security" not in kopf


def test_http_leitet_api_und_health_nicht_weiter(reverse_proxy):
    http_port, _, _ = reverse_proxy
    for methode, pfad in (("GET", "/api"), ("GET", "/api/"), ("POST", "/api/auth/login"), ("GET", "/health")):
        status, kopf, _ = _abrufen(http.client.HTTPConnection("127.0.0.1", http_port, timeout=4), pfad,
                                   {"Host": "localhost"}, methode=methode)
        assert status == 404, (methode, pfad)
        assert "location" not in kopf


@pytest.mark.parametrize(("pfad", "host", "soll"), [
    ("/objekte", "localhost", 200),
    ("/api/fehlt", "localhost", 404),
    ("/api/docs", "localhost", 404),
    ("/api/docs/oauth2-redirect", "localhost", 404),
    ("/api/openapi.json", "localhost", 404),
    ("/api/redoc", "localhost", 404),
    ("/health", "localhost", 404),
    ("/objekte", "fremd.example.invalid", 421),
])
def test_https_header_auch_bei_fehlerantworten(reverse_proxy, pfad, host, soll):
    _, tls_port, context = reverse_proxy
    status, kopf, inhalt = _abrufen(http.client.HTTPSConnection("localhost", tls_port, timeout=4, context=context),
                                     pfad, {"Host": host})
    assert status == soll
    assert kopf["strict-transport-security"] == "max-age=31536000"
    assert kopf["x-content-type-options"] == "nosniff"
    assert kopf["referrer-policy"] == "no-referrer"
    assert kopf["x-frame-options"] == "DENY"
    csp = kopf["content-security-policy"]
    assert {"default-src 'none'", "script-src 'self'", "style-src 'self'", "frame-ancestors 'none'"} <= {
        direktive.strip() for direktive in csp.split(";")
    }
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    if soll == 200:
        assert b"TEST-Vermetris" in inhalt


def test_proxy_header_werden_aus_der_tatsaechlichen_verbindung_gesetzt(reverse_proxy):
    _, tls_port, context = reverse_proxy
    status, _, inhalt = _abrufen(
        http.client.HTTPSConnection("localhost", tls_port, timeout=4, context=context),
        "/api/test?wert=1", {
            "Host": "localhost", "X-Real-IP": "192.0.2.11", "X-Forwarded-Proto": "http",
            "X-Forwarded-Port": "80", "X-Forwarded-Host": "fremd.example.invalid",
            "X-Forwarded-For": "192.0.2.11", "Forwarded": "for=192.0.2.11",
        },
    )
    assert status == 200
    assert json.loads(inhalt) == {
        "pfad": "/test?wert=1", "host": "localhost", "real_ip": ["127.0.0.1"],
        "proto": ["https"], "port": ["443"], "forwarded_host": ["localhost"],
        "forwarded_for": None, "forwarded": None,
    }


def test_api_umleitung_bleibt_auf_https_und_unter_api(reverse_proxy):
    _, tls_port, context = reverse_proxy
    status, kopf, _ = _abrufen(http.client.HTTPSConnection("localhost", tls_port, timeout=4, context=context),
                               "/api/test-umleitung", {"Host": "localhost"})
    assert status == 307
    assert kopf["location"] == "https://localhost/api/test-umleitung/"


@pytest.mark.parametrize(("version", "name"), [
    (ssl.TLSVersion.TLSv1_2, "TLSv1.2"),
    (ssl.TLSVersion.TLSv1_3, "TLSv1.3"),
])
def test_tls_versionen(reverse_proxy, version, name):
    if version == ssl.TLSVersion.TLSv1_3 and not ssl.HAS_TLSv1_3:
        pytest.skip("Diese Python-SSL-Installation unterstützt TLS 1.3 nicht.")
    _, tls_port, context = reverse_proxy
    minimum, maximum = context.minimum_version, context.maximum_version
    try:
        context.minimum_version = context.maximum_version = version
        with socket.create_connection(("127.0.0.1", tls_port), timeout=4) as verbindung:
            with context.wrap_socket(verbindung, server_hostname="localhost") as verschluesselt:
                assert verschluesselt.version() == name
    finally:
        context.maximum_version = maximum
        context.minimum_version = minimum
