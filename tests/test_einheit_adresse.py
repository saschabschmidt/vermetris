"""Abweichende Adresse je Einheit; leer gilt die Adresse des Objekts. Nur synthetische TEST-Daten."""
import csv
import io
from types import SimpleNamespace as NS

import pytest

from app.models import Einheit, Immobilie
from app.services import mieterabrechnung

HAUS, NR3 = "TEST-Weg 1–3, 12345 TEST-Ort", "TEST-Weg 3, 12345 TEST-Ort"


def _post(client, pfad, daten):
    r = client.post(pfad, json=daten)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def weg(client):
    """WEG mit zwei Wohnungen aus einem Kauf; nur die zweite hat eine eigene Adresse."""
    o = _post(client, "/immobilien/", {"name": "TEST-WEG", "adresse": HAUS})["id"]
    w1 = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-W1", "flaeche": 60})["id"]
    w2 = _post(client, "/einheiten/", {"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "TEST-W2", "flaeche": 40,
                                       "adresse": f"  {NR3} "})["id"]
    k = _post(client, "/erwerbe", {"datum": "2020-01-01", "bezeichnung": "TEST-Kauf", "kaufpreis": 100000, "einheit_ids": [w1, w2]})["id"]
    return NS(o=o, w1=w1, w2=w2, k=k)


def test_adresse_speichern_und_leeren(client, weg):
    pfad = f"/einheiten/{weg.w2}"
    assert client.get(pfad).json()["adresse"] == NR3
    assert client.get(f"/einheiten/{weg.w1}").json()["adresse"] is None
    assert client.patch(pfad, json={"adresse": "x" * 201}).status_code == 422
    assert client.patch(pfad, json={"zimmeranzahl": 2}).json()["adresse"] == NR3
    assert client.patch(pfad, json={"adresse": "  "}).json()["adresse"] is None  # sonst bliebe die Adresse in Schreiben leer


def test_steuer_je_einheit_erwerb_und_objekt(client, weg):
    def adresse(**auswahl):
        r = client.get("/steuer/aufstellung", params={"jahr": 2025, **auswahl})
        assert r.status_code == 200, r.text
        return r.json()["adresse"]

    assert adresse(einheit_id=weg.w1) == HAUS
    assert adresse(einheit_id=weg.w2) == NR3
    assert adresse(erwerb_id=weg.k) == f"{HAUS}; {NR3}"
    assert adresse(immobilie_id=weg.o) == HAUS


def test_banktabellen_bestand_und_suche(client, weg):
    zeilen = client.get("/banktabellen/vorschau").json()["adressen"]
    assert {z["einheit_id"]: z["adresse"] for z in zeilen} == {weg.w1: HAUS, weg.w2: NR3}

    bericht = csv.DictReader(io.StringIO(client.get("/reports/bestand.csv").content.decode("utf-8-sig")), delimiter=";")
    assert {z["Einheit"]: z["Adresse"] for z in bericht} == {"TEST-W1": HAUS, "TEST-W2": NR3}

    treffer = client.post("/suche", json={"text": "test-weg 3, 12345"}).json()
    assert {"art": "einheit", "id": weg.w2, "titel": "TEST-W2", "hinweis": f"TEST-WEG · {NR3}"} in treffer
    assert {"art": "einheit", "id": weg.w1, "titel": "TEST-W1", "hinweis": "TEST-WEG"} in client.post("/suche", json={"text": "TEST-W1"}).json()


def test_zinsbescheinigung_nennt_die_finanzierte_einheit(client, weg):
    def adresse(einheiten):
        d = _post(client, "/finanzierung/darlehen", {
            "immobilie_id": weg.o, "kreditgeber": "TEST-Geberin", "kreditgeber_art": "privat", "ursprungsbetrag": 10000,
            "restschuld": 10000, "rate": 100, "zinssatz": 3, "einheit_ids": einheiten,
        })["id"]
        r = client.get(f"/finanzierung/darlehen/{d}/zinsbescheinigung", params={"jahr": 2025})
        assert r.status_code == 200, r.text
        return r.json()["objekt"]["adresse"]

    assert adresse([weg.w2]) == NR3
    assert adresse([weg.w1]) == HAUS


def test_schreiben_und_kontoauszug(client, weg):
    m = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "Mieterin"})["id"]
    v = _post(client, "/miete/vertraege", {"einheit_id": weg.w2, "mieter_id": m, "startdatum": "2024-01-01",
                                           "erste_kondition": {"kaltmiete": 500, "nk_vorauszahlung": 100}})["id"]
    assert client.get(f"/miete/vertraege/{v}/kontoauszug").json()["objekt"] == NR3
    entwurf = client.get(f"/betriebskosten/vertraege/{v}/entwurf")
    assert entwurf.status_code == 200, entwurf.text
    assert entwurf.json()["empfaengeranschrift"] == "TEST Mieterin\nTEST-Weg 3\n12345 TEST-Ort"


@pytest.mark.parametrize(("eigene", "erwartet"), [(None, "TEST-Weg 1–3\n12345 TEST-Ort"), (NR3, "TEST-Weg 3\n12345 TEST-Ort")])
def test_anschrift_im_mahnwesen(monkeypatch, eigene, erwartet):
    monkeypatch.setattr(mieterabrechnung, "namen_vertrag", lambda *_: "TEST Mieterin")
    einheit = Einheit(typ="Wohnung", adresse=eigene, immobilie=Immobilie(name="TEST", adresse=HAUS))
    vorgang = NS(mietvertrag=NS(einheit=einheit))
    assert mieterabrechnung.anschrift(vorgang, None) == f"TEST Mieterin\n{erwartet}"
