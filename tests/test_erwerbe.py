"""Erwerbe (3.7) und mehrere Einheiten je Vertrag (3.4)."""
from datetime import date

import pytest


def _objekt(client, name):
    r = client.post("/immobilien/", json={"name": name, "adresse": f"{name}-Str. 1"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _einheit(client, objekt_id, bezeichnung, typ="Wohnung", **extra):
    r = client.post("/einheiten/", json={"immobilie_id": objekt_id, "typ": typ, "bezeichnung": bezeichnung, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _kpi(client, objekt_id):
    return next(o for o in client.get("/finanzierung/kpis/portfolio").json()["pro_objekt"] if o["immobilie_id"] == objekt_id)


def test_objekt_ohne_kaufdaten_anlegen(client):
    _objekt(client, "Großes Haus")


def test_mehrere_erwerbe_in_einem_objekt(client):
    haus = _objekt(client, "Großes Haus")
    we1, we2 = _einheit(client, haus, "WE 1"), _einheit(client, haus, "WE 2")
    assert client.post("/erwerbe", json={"datum": "2015-03-01", "kaufpreis": 180000, "einheit_ids": [we1]}).status_code == 201
    r = client.post("/erwerbe", json={"datum": "2021-07-15", "kaufpreis": 240000, "nebenkosten": 21000, "einheit_ids": [we2]})
    assert r.status_code == 201
    assert r.json()["immobilie_ids"] == [haus] and r.json()["hinweise"] == []
    k = _kpi(client, haus)
    assert (k["kaufpreis_summe"], k["erstes_kaufdatum"], k["wert_basis"]) == (420000.0, "2015-03-01", 420000.0)


def test_erwerb_ueber_mehrere_objekte_braucht_aufteilung(client):
    a, b = _objekt(client, "A"), _objekt(client, "B")
    wa, wb = _einheit(client, a, "WE 1"), _einheit(client, b, "TG 4", typ="Stellplatz")
    erwerb = client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": 300000, "einheit_ids": [wa, wb]}).json()
    assert erwerb["immobilie_ids"] == sorted([a, b])
    assert "Kaufpreisanteile" in erwerb["hinweise"][0]
    assert _kpi(client, a)["kaufpreis_summe"] is None
    assert _kpi(client, a)["hinweise"]

    client.patch(f"/einheiten/{wa}", json={"kaufpreisanteil": 285000})
    client.patch(f"/einheiten/{wb}", json={"kaufpreisanteil": 15000})
    assert client.get(f"/erwerbe/{erwerb['id']}").json()["hinweise"] == []
    assert _kpi(client, a)["kaufpreis_summe"] == 285000.0
    assert _kpi(client, b)["kaufpreis_summe"] == 15000.0

    client.patch(f"/einheiten/{wb}", json={"kaufpreisanteil": 10000})
    assert "ergeben" in client.get(f"/erwerbe/{erwerb['id']}").json()["hinweise"][0]


def test_erwerb_zuordnung_aendern_und_loeschen(client):
    haus = _objekt(client, "H")
    we = _einheit(client, haus, "WE 1")
    e = client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": 1000, "einheit_ids": [we]}).json()
    assert client.delete(f"/erwerbe/{e['id']}").status_code == 409
    assert client.patch(f"/erwerbe/{e['id']}", json={"einheit_ids": []}).json()["einheit_ids"] == []
    assert client.delete(f"/erwerbe/{e['id']}").status_code == 204
    assert client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": -1}).status_code == 422
    assert client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": 1, "einheit_ids": [999]}).status_code == 422


def test_vertrag_mit_mehreren_einheiten(client):
    haus = _objekt(client, "H")
    we, tg = _einheit(client, haus, "WE 1"), _einheit(client, haus, "TG 4", typ="Stellplatz")
    m = client.post("/miete/mieter", json={"vorname": "A", "nachname": "B"}).json()["id"]
    r = client.post("/miete/vertraege", json={"einheit_id": we, "mieter_id": m, "startdatum": "2026-01-01", "weitere_einheit_ids": [tg, we],
                                              "erste_kondition": {"kaltmiete": 500, "stellplatzmiete": 40}})
    assert r.status_code == 201, r.text
    v = r.json()
    assert (v["weitere_einheit_ids"], v["einheit_ids"]) == ([tg], [we, tg])
    zeile = client.get("/miete/uebersicht", params={"jahr": 2026, "monat": 2}).json()["zeilen"][0]
    assert zeile["einheit"] == "WE 1 (Wohnung) + TG 4 (Stellplatz)"

    assert client.patch(f"/miete/vertraege/{v['id']}", json={"weitere_einheit_ids": []}).json()["einheit_ids"] == [we]
    assert client.patch(f"/miete/vertraege/{v['id']}", json={"weitere_einheit_ids": [999]}).status_code == 422
    assert client.patch(f"/miete/vertraege/{v['id']}", json={"enddatum": "2025-01-01"}).status_code == 422
