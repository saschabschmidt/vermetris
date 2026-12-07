#!/usr/bin/env python3
"""Minimaler reproduzierbarer HTTP-Transport-Test ueber das Compose-nginx.

Nur gegen die isolierte CI-Compose-Instanz ausfuehren, nie gegen Produktivdaten.
Der Test nutzt ausschliesslich den in der CI vorhandenen Wegwerf-Login.
Jeder Response wird bis zum Ende gelesen; unvollstaendige PATCH-Antworten
brechen nach 10 Sekunden mit Timeout ab, statt auf ewig zu warten.
"""
from __future__ import annotations

import http.client
import json
import os
from urllib.parse import urlsplit

BASE = os.environ.get("VERMETRIS_TEST_URL", "http://127.0.0.1:8080")
TEST_PASSWORD = os.environ.get("VERMETRIS_TEST_PASSWORD")
TIMEOUT = 10


def main() -> None:
    if not TEST_PASSWORD:
        raise SystemExit("VERMETRIS_TEST_PASSWORD fehlt (ausschliesslich Wegwerf-CI-Testdaten).")
    url = urlsplit(BASE)
    if url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("Nur lokale CI-Compose-Instanzen (http://127.0.0.1) sind erlaubt.")

    conn = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=TIMEOUT)
    cookie = ""
    csrf = ""

    def api(method: str, path: str, payload: dict | None = None, *, close: bool = False) -> dict | list:
        nonlocal cookie
        headers = {"Accept": "application/json"}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        if csrf:
            headers["X-Vermetris-CSRF"] = csrf
        if method not in ("GET", "HEAD"):
            headers["Origin"] = BASE
        if close:
            headers["Connection"] = "close"

        conn.request(method, "/api" + path, body=data, headers=headers)
        response = conn.getresponse()
        status = response.status
        # Bei fehlendem EOF / Chunk-Ende laeuft das Lese-Timeout ab.
        raw = response.read()
        framed_length = response.getheader("Content-Length")
        if framed_length is not None and len(raw) != int(framed_length):
            raise AssertionError(
                f"{method} {path}: Body {len(raw)} Bytes, Content-Length {framed_length}"
            )
        set_cookie = response.getheader("Set-Cookie")
        if set_cookie:
            cookie = set_cookie.split(";", 1)[0]
        if status < 200 or status >= 300:
            raise AssertionError(f"{method} {path}: HTTP {status}, {raw[:300]!r}")
        if not raw:
            raise AssertionError(f"{method} {path}: leere Antwort (JSON erwartet)")
        return json.loads(raw)

    try:
        login = api("POST", "/auth/login", {"benutzername": "admin", "passwort": TEST_PASSWORD})
        csrf = login["csrf_token"]
        assert cookie and csrf, "CI-Testlogin lieferte kein Session-Cookie/CSRF"
        obj = api("POST", "/immobilien/", {"name": "nginx-transporttest", "adresse": "Testweg 1"})
        einheit = api("POST", "/einheiten/", {
            "immobilie_id": obj["id"], "typ": "Wohnung", "bezeichnung": "vorher"
        })
        for nummer in range(4):
            name = f"nachher-{nummer}"
            patch = api("PATCH", f"/einheiten/{einheit['id']}", {"bezeichnung": name}, close=nummer == 3)
            assert patch["id"] == einheit["id"] and patch["bezeichnung"] == name, patch
            daten = api("GET", "/einheiten/")
            assert any(e["id"] == einheit["id"] and e["bezeichnung"] == name for e in daten)
        print("OK: 4x PATCH-Response vollstaendig gelesen, jeweils danach GET ueber nginx.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
