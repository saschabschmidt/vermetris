"""Eng begrenzter Automatisierungszugang (VERMETRIS_INDEX_TOKEN): nur Indexwerte eintragen."""

TOKEN = "TEST-n8n-Index-Token-ohne-echten-Zugriff"

def test_index_token_nur_fuer_indexwerte(monkeypatch, auth_unangemeldet):
    monkeypatch.setenv("VERMETRIS_INDEX_TOKEN", TOKEN)
    c = auth_unangemeldet
    auth = {"Authorization": f"Bearer {TOKEN}"}
    r = c.put("/index/vpi/2025-09-01", json={"wert": 122.6}, headers=auth)
    assert r.status_code == 200 and r.json()["quelle"] == "api"
    assert c.post("/index/vpi", json=[{"monat": "2025-08-01", "wert": 122.3}], headers=auth).status_code == 200
    # kein Lesen, keine anderen Endpunkte, keine falschen Token
    assert c.get("/index/vpi", headers=auth).status_code == 401
    assert c.get("/immobilien/", headers=auth).status_code == 401
    assert c.post("/immobilien/", json={"name": "x", "adresse": "y"}, headers=auth).status_code in (401, 403)
    assert c.delete("/index/vpi/1", headers=auth).status_code in (401, 403)
    assert c.put("/index/vpi/2025-09-01", json={"wert": 1}, headers={"Authorization": "Bearer falsch-aber-lang-genug-0123456789"}).status_code in (401, 403)
    assert c.put("/index/vpi/2025-09-01", json={"wert": 1}).status_code in (401, 403)


def test_kurzer_token_ist_wirkungslos(monkeypatch, auth_unangemeldet):
    monkeypatch.setenv("VERMETRIS_INDEX_TOKEN", "zu-kurz")
    c = auth_unangemeldet
    assert c.put("/index/vpi/2025-09-01", json={"wert": 122.6}, headers={"Authorization": "Bearer zu-kurz"}).status_code in (401, 403)
