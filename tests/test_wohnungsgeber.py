"""Wohnungsgeberbestätigung nach § 19 BMG: Vorbelegung aus dem Vertrag und PDF.

Nur synthetische TEST-Daten.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest

from app.models_betriebskosten import BetriebskostenAbrechnung, BetriebskostenFassung
from tests.test_zinsbescheinigung import _pdf_hat, _pdf_text, _seiten

ADRESSE = "TEST-Straße 1, 12345 TESTstadt"


def _einheit(client, objekt_id, typ="Wohnung", **felder):
    r = client.post("/einheiten/", json={"immobilie_id": objekt_id, "typ": typ, **felder})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _mieter(client, nachname):
    return client.post("/miete/mieter", json={"vorname": "TEST-Anna", "nachname": nachname}).json()["id"]


def _vertrag(client, einheit_id, *mieter, **felder):
    r = client.post("/miete/vertraege", json={
        "einheit_id": einheit_id, "startdatum": "2026-02-01", "parteien": [{"mieter_id": m} for m in mieter], **felder})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _eigentum(client, einheit_id, name, kontakt, ab="2020-01-01", anteil="1"):
    person = client.post("/eigentum/eigentuemer", json={"name": name, "typ": "natuerliche_person", "kontakt": kontakt}).json()
    r = client.post("/eigentum/anteile", json={"eigentuemer_id": person["id"], "einheit_ids": [einheit_id], "anteil": anteil, "gueltig_ab": ab})
    assert r.status_code in (200, 201), r.text


def _entwurf(client, vertrag_id):
    r = client.get(f"/miete/vertraege/{vertrag_id}/wohnungsgeberbestaetigung")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def objekt(client):
    return client.post("/immobilien/", json={"name": "TEST-Haus intern", "adresse": ADRESSE}).json()["id"]


@pytest.fixture()
def wohnung(client, objekt):
    return _einheit(client, objekt, bezeichnung="TEST-WE 7", nummer_im_haus="12")


EINGABE = {
    "einzug": "2026-02-03", "personen": ["TEST-Anna TEST-Becker", "TEST-Kind TEST-Becker"], "wohnung": ADRESSE, "lage": "Wohnung 12",
    "wohnungsgeber": "TEST-Eigentümer", "wohnungsgeber_anschrift": "TEST-Weg 2\n12345 TESTstadt",
}


def _pdf(client, vertrag_id, **felder):
    return client.post(f"/miete/vertraege/{vertrag_id}/wohnungsgeberbestaetigung.pdf", json=EINGABE | felder)


def test_vorbelegung_aus_vertrag_einheit_und_eigentum(client, wohnung):
    _eigentum(client, wohnung, "TEST-Eigentümer", "TEST-Weg 2\n12345 TESTstadt\nTel. 0123 456789\ntest@example.org")
    v = _vertrag(client, wohnung, _mieter(client, "TEST-Becker"), _mieter(client, "TEST-Cordes"))
    assert _entwurf(client, v) == {
        "einzuege": [{"datum": "2026-02-01", "personen": ["TEST-Anna TEST-Becker", "TEST-Anna TEST-Cordes"]}],
        "wohnung": ADRESSE, "lage": "Wohnung 12", "wohnungsgeber": "TEST-Eigentümer",
        "wohnungsgeber_anschrift": "TEST-Weg 2\n12345 TESTstadt", "eigentuemer": None, "hinweise": [],
    }


def test_abweichende_adresse_der_einheit(client, objekt):
    adresse = "TEST-Straße 3, 12345 TESTstadt"
    einheit = _einheit(client, objekt, adresse=adresse)
    assert _entwurf(client, _vertrag(client, einheit, _mieter(client, "TEST-Becker")))["wohnung"] == adresse


def test_spaeter_eintretender_mieter_bekommt_eigenen_einzugstag(client, wohnung):
    v = _vertrag(client, wohnung, _mieter(client, "TEST-Becker"))
    r = client.post(f"/miete/vertraege/{v}/parteien", json={
        "mieter_id": _mieter(client, "TEST-Cordes"), "eintritt": "2026-06-15", "eintritt_notiz": "TEST-Eintritt"})
    assert r.status_code == 201, r.text
    assert _entwurf(client, v)["einzuege"] == [
        {"datum": "2026-02-01", "personen": ["TEST-Anna TEST-Becker"]}, {"datum": "2026-06-15", "personen": ["TEST-Anna TEST-Cordes"]}]


def test_mehrere_eigentuemer_und_eigentuemer_am_einzugstag(client, wohnung):
    _eigentum(client, wohnung, "TEST-Eins", "TEST-Weg 2, 12345 TESTstadt", anteil="1/2")
    _eigentum(client, wohnung, "TEST-Zwei", "TEST-Weg 2, 12345 TESTstadt", anteil="1/2")
    e = _entwurf(client, _vertrag(client, wohnung, _mieter(client, "TEST-Becker")))
    assert e["wohnungsgeber"] == "TEST-Eins und TEST-Zwei"
    assert e["wohnungsgeber_anschrift"] == "TEST-Weg 2, 12345 TESTstadt"


@pytest.mark.parametrize(("absender", "anschrift"), [
    ("TEST-Eigentümer\nTEST-Allee 9\n12345 TESTstadt", "TEST-Allee 9\n12345 TESTstadt"),  # wie zuletzt an den Mieter geschrieben
    ("TEST-Voreigentümer\nTEST-Gasse 3\n12345 TESTstadt", "TEST-Weg 2, 12345 TESTstadt"),  # gehört einem früheren Eigentümer
])
def test_absender_der_letzten_abrechnung_nur_vom_selben_eigentuemer(client, db_session, wohnung, absender, anschrift):
    _eigentum(client, wohnung, "TEST-Eigentümer", "TEST-Weg 2, 12345 TESTstadt")
    v = _vertrag(client, wohnung, _mieter(client, "TEST-Becker"))
    von, bis = date(2025, 1, 1), date(2025, 12, 31)
    abrechnung = BetriebskostenAbrechnung(mietvertrag_id=v, einheit_id=wohnung, von=von, bis=bis, umfang="gesamt")
    abrechnung.fassungen.append(BetriebskostenFassung(
        nummer=1, einheiten_ids=[wohnung], nutzung_von=von, nutzung_bis=bis, saldo=Decimal("0"), erstellt_am=datetime(2026, 1, 1),
        berechnung={"eingabe": {"absender": absender}}))
    db_session.add(abrechnung)
    db_session.commit()
    e = _entwurf(client, v)
    assert (e["wohnungsgeber"], e["wohnungsgeber_anschrift"]) == ("TEST-Eigentümer", anschrift)


def test_ohne_eigentuemer_am_einzugstag_kommt_ein_hinweis(client, wohnung):
    _eigentum(client, wohnung, "TEST-Später", "TEST-Weg 2, 12345 TESTstadt", ab="2026-03-01")
    e = _entwurf(client, _vertrag(client, wohnung, _mieter(client, "TEST-Becker")))
    assert e["wohnungsgeber"] == "" and "01.02.2026" in e["hinweise"][0]


def test_angemietete_wohnung_nennt_den_hauptvermieter_als_eigentuemer(client, wohnung):
    r = client.post("/anmietungen/", json={"hauptvermieter": "TEST-Hauptvermieter", "beginn": "2025-01-01", "einheiten": [{"einheit_id": wohnung}]})
    assert r.status_code in (200, 201), r.text
    e = _entwurf(client, _vertrag(client, wohnung, _mieter(client, "TEST-Becker")))
    assert e["eigentuemer"] == "TEST-Hauptvermieter" and e["wohnungsgeber"] == ""
    assert "Hauptmieter" in e["hinweise"][0]


def test_stellplatz_als_haupteinheit_und_vertrag_ohne_wohnung(client, objekt, wohnung):
    platz = _einheit(client, objekt, "Stellplatz", nummer_im_haus="4")
    beide = _vertrag(client, platz, _mieter(client, "TEST-Becker"), weitere_einheit_ids=[wohnung])
    assert _entwurf(client, beide)["lage"] == "Wohnung 12"
    nur_platz = _vertrag(client, _einheit(client, objekt, "Garage"), _mieter(client, "TEST-Cordes"))
    assert client.get(f"/miete/vertraege/{nur_platz}/wohnungsgeberbestaetigung").status_code == 422
    assert _pdf(client, nur_platz).status_code == 422


def test_pdf_enthaelt_die_pflichtangaben_und_wird_nicht_gespeichert(client, wohnung):
    v = _vertrag(client, wohnung, _mieter(client, "TEST-Becker"))
    r = _pdf(client, v)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and "no-store" in r.headers["cache-control"]
    text = _pdf_text(r.content)
    for teil in ("§ 19 des Bundesmeldegesetzes", ADRESSE, "Wohnung 12", "03.02.2026", *EINGABE["personen"], "TEST-Weg 2",
                 "Ort, Datum", "Unterschrift des Wohnungsgebers"):
        assert _pdf_hat(text, teil), teil
    assert _pdf_hat(text, "Wohnungsgeber und Eigentümer") and not _pdf_hat(text, "TEST-WE 7") and not _pdf_hat(text, "TEST-Haus intern")
    assert _seiten(r.content) == 1
    assert client.get("/dokumente", params={"objekt_typ": "mietvertrag", "objekt_id": v}).json() == []


def test_pdf_nennt_abweichenden_eigentuemer(client, wohnung):
    text = _pdf_text(_pdf(client, _vertrag(client, wohnung, _mieter(client, "TEST-Becker")), eigentuemer="TEST-Hauptvermieter").content)
    assert _pdf_hat(text, "TEST-Hauptvermieter") and _pdf_hat(text, "Eigentümer der Wohnung") and not _pdf_hat(text, "Wohnungsgeber und Eigentümer")


def test_pdf_mit_zwanzig_personen_bleibt_lesbar(client, wohnung):
    v = _vertrag(client, wohnung, _mieter(client, "TEST-Becker"))
    r = _pdf(client, v, personen=[f"TEST-Person {n}" for n in range(1, 21)])
    assert r.status_code == 200 and _pdf_hat(_pdf_text(r.content), "TEST-Person 20")


@pytest.mark.parametrize("felder", [{"personen": []}, {"personen": ["  "]}, {"wohnungsgeber": " "}, {"wohnungsgeber_anschrift": ""},
                                    {"wohnung": ""}, {"eigentuemer": " "}])
def test_pdf_verlangt_alle_pflichtangaben(client, wohnung, felder):
    assert _pdf(client, _vertrag(client, wohnung, _mieter(client, "TEST-Becker")), **felder).status_code == 422
