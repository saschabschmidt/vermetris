"""API-Wege der Mahnakte mit synthetischen Testdaten."""
from decimal import Decimal

from test_betriebskosten import _daten, stamm  # noqa: F401


def _vorgang(client, vertrag_id):
    return _daten(client.post(f"/miete/vertraege/{vertrag_id}/mahnvorgaenge", json={
        "bezeichnung": "Testvorgang", "zinsmethode": "30/360",
    }), 201)


def _stufe(client, vorgang_id):
    return _daten(client.post(f"/mahnwesen/vorgaenge/{vorgang_id}/stufen", json={
        "art": "vollstreckungsbescheid", "datum": "2026-06-01",
    }), 201)


def test_crud_markierung_audit_und_entfernen(client, stamm):
    _, vertrag_id = stamm
    vertrag = f"/miete/vertraege/{vertrag_id}"
    # Die älteste Forderung: Die neueste ist am Monatsanfang noch nicht fällig und fehlt im Kontoauszug
    forderung = _daten(client.get(vertrag + "/mietkonto"))["forderungen"][-1]
    vorgang = _vorgang(client, vertrag_id)
    pfad = f"/mahnwesen/vorgaenge/{vorgang['id']}"
    stufe = _stufe(client, vorgang["id"])
    posten_eingabe = {"art": "hauptforderung", "bezeichnung": "Testforderung", "betrag": "100.00",
                      "forderung_ids": [forderung["id"]]}
    posten = _daten(client.post(f"/mahnwesen/stufen/{stufe['id']}/posten", json=posten_eingabe), 201)
    verweis = [{"id": vorgang["id"], "bezeichnung": "Testvorgang"}]
    assert _daten(client.get(vertrag + "/mietkonto"))["forderungen"][-1]["mahnvorgaenge"] == verweis
    assert any(z["mahnvorgaenge"] == verweis for z in _daten(client.get(vertrag + "/kontoauszug"))["zeilen"])
    assert _daten(client.get(pfad))["stufen"][0]["posten"][0]["forderung_ids"] == [forderung["id"]]
    postenpfad = f"/mahnwesen/posten/{posten['id']}"
    assert client.put(postenpfad, json={**posten_eingabe, "berechtigt_betrag": "70.00"}).status_code == 422
    _daten(client.put(postenpfad, json={**posten_eingabe, "berechtigt_betrag": "70.00",
                                      "berechtigt_begruendung": "Testbegründung"}))
    zahlung = _daten(client.post(pfad + "/zahlungen", json={
        "datum": "2026-06-01", "betrag": "5.00", "anrechnung": "posten", "posten_id": posten["id"],
    }), 201)
    a = _daten(client.get(pfad + "/forderungsaufstellung", params={"stichtag": "2026-07-31"}))
    assert Decimal(a["laut_titel"]["stand_gesamt"]) == 95
    assert Decimal(a["berichtigt"]["stand_gesamt"]) == 65
    assert client.delete(postenpfad).status_code == 409
    assert client.get(f"/mahnwesen/zahlungen/{zahlung['id']}").status_code == 200
    assert client.delete(pfad).status_code == 204
    assert _daten(client.get(vertrag + "/mietkonto"))["forderungen"][-1]["mahnvorgaenge"] == []
    protokoll = _daten(client.get("/audit/ereignisse"))
    assert any(e["quelle"] == "mahnposten_forderungen" and e["aktion"] == "angelegt" for e in protokoll)
    assert any(e["quelle"] == "mahnposten_forderungen" and e["aktion"] == "geloescht" for e in protokoll)
    assert any(e["quelle"] == "mahnposten" and e["nachher"] and e["nachher"]["berechtigt_betrag"] == "70.00" for e in protokoll)


def test_fehlender_basiszins_wird_als_fachfehler_gemeldet(client, stamm):
    _, vertrag_id = stamm
    vorgang = _vorgang(client, vertrag_id)
    stufe = _stufe(client, vorgang["id"])
    _daten(client.post(f"/mahnwesen/stufen/{stufe['id']}/posten", json={
        "art": "hauptforderung", "bezeichnung": "Testforderung", "betrag": "100.00", "zins_art": "basis_plus",
        "zins_wert": "5.00", "zinsen_ab": "2026-06-01",
    }), 201)
    _daten(client.post("/zinsen/basiszins", json={"gueltig_ab": "2026-01-01", "satz": "1.00"}))
    antwort = client.get(f"/mahnwesen/vorgaenge/{vorgang['id']}/forderungsaufstellung", params={"stichtag": "2026-07-31"})
    assert antwort.status_code == 422
    assert "2. Halbjahr 2026" in antwort.json()["detail"]


def test_mietkontozahlung_wird_auch_ueber_mehrere_vorgaenge_nur_einmal_verbraucht(client, stamm):
    _, vertrag_id = stamm
    a, b = [_vorgang(client, vertrag_id) for _ in range(2)]
    quelle = _daten(client.post("/miete/zahlungen", json={
        "mietvertrag_id": vertrag_id, "datum": "2026-06-01", "betrag": "100.00", "status": "bezahlt",
    }), 201)
    eingabe = {"datum": "2026-06-01", "betrag": "60.00", "zahlung_id": quelle["id"]}
    eins = _daten(client.post(f"/mahnwesen/vorgaenge/{a['id']}/zahlungen", json=eingabe), 201)
    antwort = client.post(f"/mahnwesen/vorgaenge/{b['id']}/zahlungen", json=eingabe)
    assert antwort.status_code == 422
    assert "verbraucht" in antwort.json()["detail"]
    _daten(client.post(f"/mahnwesen/vorgaenge/{b['id']}/zahlungen", json={**eingabe, "betrag": "40.00"}), 201)
    assert client.patch(f"/miete/zahlungen/{quelle['id']}", json={"betrag": "99.99"}).status_code == 422
    assert client.put(f"/mahnwesen/zahlungen/{eins['id']}", json={**eingabe, "betrag": "59.00"}).status_code == 200
    assert client.patch(f"/miete/zahlungen/{quelle['id']}", json={"betrag": "99.00"}).status_code == 200
