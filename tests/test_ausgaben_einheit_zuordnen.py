"""Vorhandene Ausgaben ohne Einheit gesammelt einer Einheit zuordnen."""


def _neu(client, pfad, **daten):
    r = client.post(pfad, json=daten)
    assert r.status_code == 201, r.text
    return r.json()


def test_ausgaben_gesammelt_zuordnen(client):
    haus = _neu(client, "/immobilien/", name="TEST-Haus", adresse="A")["id"]
    anderes = _neu(client, "/immobilien/", name="TEST-Anderes", adresse="B")["id"]
    we1, we2 = (_neu(client, "/einheiten/", immobilie_id=haus, typ="Wohnung", bezeichnung=f"WE {i}")["id"] for i in (1, 2))

    def ausgabe(objekt=haus, **daten):
        return _neu(client, "/ausgaben", datum="2025-03-01", bezahlt_am="2025-03-01", immobilie_id=objekt,
                    positionen=[{"kategorie": "instandhaltung", "betrag": 100}], **daten)["id"]

    a, b, fremd, vergeben = ausgabe(), ausgabe(), ausgabe(anderes), ausgabe(einheit_id=we2)
    vorher = client.get("/steuer/aufstellung", params={"jahr": 2025, "immobilie_id": haus}).json()["werbungskosten_summe"]

    def zuordnen(ids, einheit=we1):
        return client.post("/ausgaben/einheit", json={"ausgabe_ids": ids, "einheit_id": einheit})

    # Fehler ändern nichts
    assert zuordnen([a, fremd]).status_code == 422
    assert zuordnen([a, vergeben]).status_code == 409
    assert zuordnen([a, 9999]).status_code == 404
    assert client.get(f"/ausgaben/{a}").json()["einheit_id"] is None

    assert zuordnen([a, b]).json() == {"geaendert": 2, "uebersprungen": 0}
    assert zuordnen([a, b]).json() == {"geaendert": 0, "uebersprungen": 0}
    assert {client.get(f"/ausgaben/{i}").json()["einheit_id"] for i in (a, b)} == {we1}
    assert client.get("/steuer/aufstellung", params={"jahr": 2025, "immobilie_id": haus}).json()["werbungskosten_summe"] == vorher


def test_belastung_am_darlehen_wird_uebersprungen(client):
    haus = _neu(client, "/immobilien/", name="TEST-Haus", adresse="A")["id"]
    we = _neu(client, "/einheiten/", immobilie_id=haus, typ="Wohnung", bezeichnung="WE 1")["id"]
    d = _neu(client, "/finanzierung/darlehen", immobilie_id=haus, kreditgeber="TEST-Bank", ursprungsbetrag=10000, zinssatz=3.0,
             laufzeit_beginn="2024-01-01", art="annuitaet", rate=100)["id"]
    belastung = _neu(client, f"/finanzierung/darlehen/{d}/belastungen", datum="2025-06-01", betrag=10, art="gebuehr")
    r = client.post("/ausgaben/einheit", json={"ausgabe_ids": [belastung["ausgabe_id"]], "einheit_id": we})
    assert r.json() == {"geaendert": 0, "uebersprungen": 1}
