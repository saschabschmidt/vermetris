"""Flurstück am Objekt und Grundsteuer-Aktenzeichen je Einheit."""


def test_flurstueck_und_aktenzeichen(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A", "flurstueck": "Gemarkung X, Flur 3, Flurstück 12/4"}).json()
    assert o["flurstueck"] == "Gemarkung X, Flur 3, Flurstück 12/4"
    assert client.patch(f"/immobilien/{o['id']}", json={"flurstueck": "Flurstück 12/5"}).json()["flurstueck"] == "Flurstück 12/5"
    e = client.post("/einheiten/", json={"immobilie_id": o["id"], "typ": "Wohnung", "grundsteuer_aktenzeichen": "123/456/7890"}).json()
    assert e["grundsteuer_aktenzeichen"] == "123/456/7890"
    assert client.patch(f"/einheiten/{e['id']}", json={"grundsteuer_aktenzeichen": None}).json()["grundsteuer_aktenzeichen"] is None


def test_steuer_hinweis_bei_mehreren_aktenzeichen(client):
    o = client.post("/immobilien/", json={"name": "AZ-Haus", "adresse": "Weg 3"}).json()
    client.post("/einheiten/", json={"immobilie_id": o["id"], "typ": "Wohnung", "bezeichnung": "WE 1", "grundsteuer_aktenzeichen": "123/456/0001"})
    client.post("/einheiten/", json={"immobilie_id": o["id"], "typ": "Stellplatz", "bezeichnung": "SP 1", "grundsteuer_aktenzeichen": "123/456/0002"})
    client.post("/einheiten/", json={"immobilie_id": o["id"], "typ": "Garage", "bezeichnung": "G 1"})
    a = client.get(f"/steuer/aufstellung?immobilie_id={o['id']}&jahr=2026").json()
    assert [z["aktenzeichen"] for z in a["aktenzeichen"]] == ["123/456/0001", "123/456/0002", ""]  # "" = ohne Aktenzeichen
    assert any("verschiedene Aktenzeichen" in h and "eigene Anlage V" in h for h in a["hinweise"])
    assert any("G 1" in h and "kein Aktenzeichen" in h for h in a["hinweise"])


def test_steuer_ohne_aktenzeichen_kein_hinweis(client):
    o = client.post("/immobilien/", json={"name": "Ohne-AZ", "adresse": "Weg 4"}).json()
    client.post("/einheiten/", json={"immobilie_id": o["id"], "typ": "Wohnung", "bezeichnung": "WE 1"})
    a = client.get(f"/steuer/aufstellung?immobilie_id={o['id']}&jahr=2026").json()
    assert a["aktenzeichen"] == []
    assert not any("Aktenzeichen" in h for h in a["hinweise"])


def test_nummer_im_haus(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()
    e = client.post("/einheiten/", json={"immobilie_id": o["id"], "typ": "Wohnung", "bezeichnung": "ETW3",
                                         "nummer_im_haus": "Whg. 7"}).json()
    assert (e["bezeichnung"], e["nummer_im_haus"]) == ("ETW3", "Whg. 7")
    assert client.patch(f"/einheiten/{e['id']}", json={"nummer_im_haus": None}).json()["nummer_im_haus"] is None
    assert client.patch(f"/einheiten/{e['id']}", json={"nummer_im_haus": "x" * 41}).status_code == 422


def test_halbe_zimmer(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()
    e = client.post("/einheiten/", json={"immobilie_id": o["id"], "typ": "Wohnung", "zimmeranzahl": 2.5}).json()
    assert e["zimmeranzahl"] == 2.5
    assert client.patch(f"/einheiten/{e['id']}", json={"zimmeranzahl": 3}).json()["zimmeranzahl"] == 3
    assert client.patch(f"/einheiten/{e['id']}", json={"zimmeranzahl": 0}).status_code == 422
    assert client.patch(f"/einheiten/{e['id']}", json={"zimmeranzahl": 2.3}).status_code == 422
