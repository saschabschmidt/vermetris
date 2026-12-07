"""Regression: PATCH muss seinen Response-Body zu Ende liefern.

Dieser Test laeuft ohne nginx; der zusaetzliche Compose-Smoke-Test prueft
produktionsnah /api/ -> nginx -> FastAPI inklusive Content-Length/EOF.
"""
from starlette.middleware.base import BaseHTTPMiddleware

from app.main import app


def test_keine_base_http_middleware_in_der_produktionskette():
    """BaseHTTPMiddleware verpackt Antworten in einen eigenen Stream."""
    assert not any(
        issubclass(m.cls, BaseHTTPMiddleware)
        for m in app.user_middleware
    )


def test_patch_antwort_vollstaendig_und_get_danach(client):
    objekt = client.post("/immobilien/", json={"name": "Transporttest", "adresse": "Testweg 1"})
    assert objekt.status_code == 201, objekt.text
    einheit = client.post(
        "/einheiten/",
        json={
            "immobilie_id": objekt.json()["id"],
            "typ": "Wohnung",
            "bezeichnung": "WE vorher",
        },
    )
    assert einheit.status_code == 201, einheit.text
    einheit_id = einheit.json()["id"]

    for nummer in range(3):
        name = f"WE nach PATCH {nummer}"
        patch = client.patch(f"/einheiten/{einheit_id}", json={"bezeichnung": name})
        assert patch.status_code == 200, patch.text
        assert int(patch.headers["content-length"]) == len(patch.content)
        assert patch.json()["bezeichnung"] == name

        # Ein anschliessender GET darf nicht an einem unvollstaendigen
        # PATCH-Body haengen (gleicher Ablauf wie Query-Invalidierung).
        gelesen = client.get("/einheiten/")
        assert gelesen.status_code == 200, gelesen.text
        assert any(e["id"] == einheit_id and e["bezeichnung"] == name for e in gelesen.json())
