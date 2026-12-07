"""Persistierter Erwerbsassistent, offene Punkte und direkt gespeichertes Eigentum."""

import pytest
from sqlalchemy import select

from app.models_auth import BenutzerEigentuemer
from app.models_extensions import Dokument


def _anlegen(client, **felder):
    antwort = client.post("/erwerbe/assistent", json={
        "anfrage_id": "4" * 32,
        "erwerb": {"datum": "2025-03-01", "kaufpreis": 240000, **felder},
        "objekte": [{"name": "TEST-Schritt für Schritt", "adresse": "TEST-Straße", "einheiten": [
            {"typ": "Wohnung", "bezeichnung": "Erste Wohnung"}, {"typ": "Wohnung", "bezeichnung": "Zweite Wohnung"},
        ]}],
    })
    assert antwort.status_code == 201, antwort.text
    return antwort.json()


def _punkte(erwerb):
    return {p["schluessel"]: p for p in erwerb["offene_punkte"]}


@pytest.mark.parametrize("art", ["erbschaft", "schenkung"])
def test_unentgeltlicher_erwerb_hat_keinen_kaufvertragshinweis(client, art):
    erwerb = _anlegen(client, art=art, kaufpreis=0)
    punkte = _punkte(erwerb)
    assert "eigentum" in punkte
    assert {"kaufvertrag", "grunderwerbsteuer", "notar_kaufvertrag", "grundbuch_eigentum"}.isdisjoint(punkte)


def test_offene_kaufpreisaufteilung_folgt_der_steueraufteilung(client):
    erwerb = _anlegen(client)
    url = f"/erwerbe/{erwerb['id']}"
    erste, zweite = erwerb["einheit_ids"]
    antwort = client.patch(f"/einheiten/{erste}", json={"grundsteuer_aktenzeichen": "TEST-1", "flaeche": 50})
    assert antwort.status_code == 200, antwort.text
    assert "kaufpreisaufteilung" in _punkte(client.get(url).json())

    antwort = client.patch(f"/einheiten/{zweite}", json={"grundsteuer_aktenzeichen": "TEST-2", "flaeche": 70})
    assert antwort.status_code == 200, antwort.text
    assert "kaufpreisaufteilung" not in _punkte(client.get(url).json())


def test_frueh_anlegen_und_einzelne_schritte_fortsetzen(client, db_session):
    erwerb = _anlegen(client, datum_vorlaeufig=True, bezeichnung="TEST-Erwerb")
    assert _anlegen(client, datum_vorlaeufig=True, bezeichnung="TEST-Erwerb")["id"] == erwerb["id"]
    ident = erwerb["id"]
    erwerb_url = f"/erwerbe/{ident}"
    objekt, = erwerb["immobilie_ids"]
    erste, zweite = erwerb["einheit_ids"]
    assert _punkte(erwerb)["datum_vorlaeufig"]["schritt"] == 1
    assert _punkte(erwerb)["eigentum"]["text"] == "Eigentum für 2 Einheiten nicht vollständig erfasst."
    assert {"afa", "grunderwerbsteuer", "kaufvertrag"} <= _punkte(erwerb).keys()

    mieter = client.post("/miete/mieter", json={"vorname": "TEST", "nachname": "Mieter"}).json()
    vertrag = client.post("/miete/vertraege", json={
        "einheit_id": erste, "mieter_id": mieter["id"], "startdatum": "2025-03-01", "erste_kondition": {"kaltmiete": 800},
    })
    assert vertrag.status_code == 201, vertrag.text

    einheiten_eingabe = {"basis_einheit_ids": [erste, zweite], "objekte": [
        {"id": objekt, "einheiten": [
            {"id": erste, "kaufpreisanteil": 120000}, {"typ": "Stellplatz", "bezeichnung": "Dritte Einheit"},
        ]},
    ]}
    erweitert = client.patch(erwerb_url, json=einheiten_eingabe)
    assert erweitert.status_code == 200, erweitert.text
    assert set(erweitert.json()["einheit_ids"]) > {erste, zweite}
    ids = erweitert.json()["einheit_ids"]
    assert client.patch(erwerb_url, json=einheiten_eingabe).status_code == 409
    assert client.get(erwerb_url).json()["einheit_ids"] == ids
    eigentum = client.post(f"/eigentum/erwerbe/{ident}/anteile", json={"anteile": [
        {"neuer_name": "TEST-Alleineigentum", "anteil": "1", "einheit_ids": ids},
    ]})
    assert eigentum.status_code == 200, eigentum.text
    assert [a["einheit_id"] for a in eigentum.json()] == ids

    kosten = [{"art": "grunderwerbsteuer", "betrag": 12000, "status": "schaetzung"},
             {"art": "notar_kaufvertrag", "betrag": 2000, "status": "rechnung"},
             {"art": "grundbuch_eigentum", "betrag": 1000, "status": "rechnung"}]
    nk = client.patch(erwerb_url, json={"nebenkosten_positionen": kosten})
    assert nk.status_code == 200, nk.text
    assert _punkte(nk.json())["nebenkosten_geschaetzt"]["text"] == "1 Position nur geschätzt."
    steuer = client.patch(erwerb_url, json={"gebaeudeanteil": 70, "afa_satz": 2})
    assert steuer.status_code == 200 and "afa" not in _punkte(steuer.json())
    assert steuer.json()["datum_vorlaeufig"] and steuer.json()["nebenkosten"] == 15000

    finanzierung = f"/finanzierung/erwerbe/{ident}/assistent"
    finanzierung_eingabe = {"darlehen_neu": [{
        "anfrage_id": "5" * 32, "immobilie_id": objekt, "erwerb_id": ident,
        "kreditgeber": "TEST-Bank", "ursprungsbetrag": 180000,
    }]}
    for _ in range(2):
        antwort = client.post(finanzierung, json=finanzierung_eingabe)
        assert antwort.status_code == 204, antwort.text
    stand = client.get(erwerb_url + "/assistent").json()
    assert [o["id"] for o in stand["objekte"]] == [objekt]
    assert [e["id"] for e in stand["einheiten"]] == ids
    assert [a["einheit_id"] for a in stand["eigentum"]] == ids
    assert len(stand["darlehen"]) == 1 and stand["darlehen"][0]["erwerb_id"] == ident
    assert stand["erwerb"]["nebenkosten_positionen"][0]["betrag"] == 12000
    assert stand["erwerb"]["gebaeudeanteil"] == 70
    assert stand["erwerb"]["datum_vorlaeufig"]

    db_session.add(Dokument(objekt_typ="immobilie", objekt_id=objekt, kategorie="kaufvertrag", dateiname="Kaufvertrag.pdf", pfad="test"))
    db_session.commit()
    endstand = client.patch(erwerb_url, json={"datum_vorlaeufig": False, "nebenkosten_positionen": [
        {**eingabe, "id": gespeichert["id"], "status": "rechnung"}
        for eingabe, gespeichert in zip(kosten, stand["erwerb"]["nebenkosten_positionen"], strict=True)
    ]})
    assert endstand.status_code == 200, endstand.text
    assert endstand.json()["offene_punkte"] == []


def test_zwei_eigentuemer_direkt_speichern_und_idempotent_ersetzen(client, db_session):
    erwerb = _anlegen(client)
    ident = erwerb["id"]
    erste, zweite = erwerb["einheit_ids"]
    url = f"/eigentum/erwerbe/{ident}/anteile"
    stand_url = f"/erwerbe/{ident}/assistent"
    person = client.post("/eigentum/eigentuemer", json={"name": "TEST-Bestehend"}).json()["id"]
    neu = "TEST-Miteigentümer ohne Konto"
    eingabe = {"anteile": [
        {"eigentuemer_id": person, "anteil": "1/2", "einheit_ids": [erste, zweite]},
        {"neuer_name": neu, "anteil": "1/2", "einheit_ids": [erste, zweite]},
    ]}
    antwort = client.post(url, json=eingabe)
    assert antwort.status_code == 200, antwort.text
    gespeichert = antwort.json()
    assert len(gespeichert) == 4
    assert client.post(url, json=eingabe).json() == gespeichert
    assert client.get(stand_url).json()["eigentum"] == gespeichert
    mit = [p for p in client.get("/eigentum/eigentuemer").json() if p["name"] == neu]
    miteigentuemer, = mit
    assert db_session.scalar(select(BenutzerEigentuemer).where(
        BenutzerEigentuemer.eigentuemer_id == miteigentuemer["id"]
    )) is None
    assert all(a["erwerb_id"] == ident and a["gueltig_ab"] == "2025-03-01" for a in gespeichert)

    ungueltig = client.post(url, json={"anteile": [
        {"eigentuemer_id": person, "anteil": "1", "einheit_ids": [erste, zweite]},
        {"neuer_name": "TEST-Zu-viel", "anteil": "1/2", "einheit_ids": [zweite]},
    ]})
    assert ungueltig.status_code == 422
    assert "Mehr als das Ganze" in ungueltig.json()["detail"]
    assert client.get(stand_url).json()["eigentum"] == gespeichert
    assert all(p["name"] != "TEST-Zu-viel" for p in client.get("/eigentum/eigentuemer").json())

    korrektur = {"einheit_ids": [erste], "anteile": [
        {"eigentuemer_id": person, "anteil": "1", "einheit_ids": [erste]},
    ]}
    berichtigt = client.post(url, json=korrektur)
    assert berichtigt.status_code == 200, berichtigt.text
    anteil, = [a for a in berichtigt.json() if a["einheit_id"] == erste]
    assert (anteil["eigentuemer_id"], anteil["anteil"]) == (person, "1/1")
    assert [a for a in berichtigt.json() if a["einheit_id"] == zweite] == [a for a in gespeichert if a["einheit_id"] == zweite]
    assert client.post(url, json=korrektur).json() == berichtigt.json()

    darlehen = client.post(f"/finanzierung/erwerbe/{ident}/assistent", json={"darlehen_neu": [{
        "anfrage_id": "5" * 32, "immobilie_id": erwerb["immobilie_ids"][0],
        "kreditgeber": "TEST-Bank", "ursprungsbetrag": 180000,
    }]})
    assert darlehen.status_code == 409
    assert "belegten Vorschlag" in darlehen.json()["detail"]


def test_assistent_schuetzt_spaetere_eigentumshistorie(client):
    erwerb = _anlegen(client)
    ident = erwerb["id"]
    erste, zweite = erwerb["einheit_ids"]
    url = f"/eigentum/erwerbe/{ident}/anteile"
    stand_url = f"/erwerbe/{ident}/assistent"
    person = client.post("/eigentum/eigentuemer", json={"name": "TEST-Verkäuferin"}).json()["id"]
    nachfolger = client.post("/eigentum/eigentuemer", json={"name": "TEST-Nachfolger"}).json()["id"]
    antwort = client.post(url, json={"anteile": [{"eigentuemer_id": person, "anteil": "1", "einheit_ids": [erste]}]})
    assert antwort.status_code == 200, antwort.text
    alt, = antwort.json()
    assert client.patch(f"/eigentum/anteile/{alt['id']}", json={"gueltig_bis": "2026-03-31"}).status_code == 200
    assert client.post("/eigentum/anteile", json={
        "eigentuemer_id": nachfolger, "einheit_ids": [erste], "anteil": "1", "gueltig_ab": "2026-04-01",
    }).status_code == 201
    stand = client.get(stand_url).json()
    assert stand["eigentum_gesperrte_einheit_ids"] == [erste]
    konflikt = client.post(url, json={"anteile": []})
    assert konflikt.status_code == 409
    assert "Objektseite" in konflikt.json()["detail"]
    assert client.get(stand_url).json() == stand

    ergaenzt = client.post(url, json={"einheit_ids": [zweite], "anteile": [
        {"eigentuemer_id": nachfolger, "anteil": "1", "einheit_ids": [zweite]},
    ]})
    assert ergaenzt.status_code == 200, ergaenzt.text
    assert len(ergaenzt.json()) == 2
    stand = client.get(stand_url).json()
    assert stand["eigentum_gesperrte_einheit_ids"] == [erste]
    assert stand["eigentum"][0]["gueltig_bis"] == "2026-03-31"
