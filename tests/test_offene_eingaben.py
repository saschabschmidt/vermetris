"""Offene Eingaben je Einheit nach Arbeitsschritt."""
from datetime import date

import pytest

from app import zeitbasis

PFAD = "/einheiten/offene-eingaben"


@pytest.fixture(autouse=True)
def stichtag(monkeypatch):
    monkeypatch.setattr(zeitbasis, "heute", lambda: date(2026, 12, 21))


def _post(client, pfad, daten):
    r = client.post(pfad, json=daten)
    assert r.status_code in (200, 201), r.text
    return r.json()


def _einheit(client, objekt=None, **felder):
    objekt = objekt or _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 1", "bundesland": "NW"})["id"]
    return objekt, _post(client, "/einheiten/", {"immobilie_id": objekt, "typ": "Wohnung", **felder})["id"]


def _erwerb(client, einheit, datum="2024-03-01", **felder):
    return _post(client, "/erwerbe", {"datum": datum, "kaufpreis": 200000, "einheit_ids": [einheit], **felder})["id"]


def _vertrag(client, einheit, start="2025-01-01", **felder):
    mieter = _post(client, "/miete/mieter", {"vorname": "TEST", "nachname": "TEST-Mieter"})["id"]
    return _post(client, "/miete/vertraege", {"einheit_id": einheit, "mieter_id": mieter, "startdatum": start,
                                              "erste_kondition": {"kaltmiete": 700}, **felder})["id"]


def _schritte(client, einheit):
    r = client.get(PFAD, params={"einheit_id": einheit})
    assert r.status_code == 200, r.text
    eintrag, = r.json()
    assert eintrag["einheit_id"] == einheit
    assert eintrag["anzahl"] == sum(len(s["eingaben"]) for s in eintrag["schritte"])
    return {s["schluessel"]: s for s in eintrag["schritte"]}


def _punkte(schritt):
    return {p["schluessel"]: p for p in schritt["eingaben"]}


def test_leere_einheit_meldet_nur_was_sicher_fehlt(client):
    _, einheit = _einheit(client)
    s = _schritte(client, einheit)
    assert s["mietkonto"]["status"] == "entfaellt" and "Kein laufender Mietvertrag" in s["mietkonto"]["hinweis"]
    assert s["weg"]["status"] == "entfaellt"
    assert s["kanzlei"]["titel"] == "Kanzleipaket 2025"
    assert set(_punkte(s["kanzlei"])) == {"erwerb", "aktenzeichen"}


def test_mietkonto_vollstaendig_und_luecke_in_den_konditionen(client):
    _, einheit = _einheit(client)
    vertrag = _vertrag(client, einheit)
    assert _schritte(client, einheit)["mietkonto"]["status"] == "vollstaendig"

    kondition = client.get(f"/miete/vertraege/{vertrag}/konditionen").json()[0]["id"]
    r = client.patch(f"/miete/konditionen/{kondition}", json={"gueltig_bis": "2026-10-31"})
    assert r.status_code == 200, r.text
    punkt = _punkte(_schritte(client, einheit)["mietkonto"])[f"kondition_{vertrag}"]
    assert punkt["text"] == "Miete für 2 Monate ab 11/2026 ergänzen."
    assert (punkt["ziel"], punkt["ziel_id"]) == ("vertrag", vertrag)


def test_uebernommener_vertrag_braucht_kontobeginn(client):
    _, einheit = _einheit(client)
    _erwerb(client, einheit)
    vertrag = _vertrag(client, einheit, start="2020-01-01")
    assert f"kontobeginn_{vertrag}" in _punkte(_schritte(client, einheit)["mietkonto"])
    r = client.patch(f"/miete/vertraege/{vertrag}", json={"konto_ab": "2024-03-01", "anfangssaldo": 0})
    assert r.status_code == 200, r.text
    assert _schritte(client, einheit)["mietkonto"]["status"] == "vollstaendig"


def test_bundesland_nur_ohne_festen_faelligkeitstag(client):
    objekt = _post(client, "/immobilien/", {"name": "TEST-Haus", "adresse": "TEST-Weg 1"})["id"]
    _, einheit = _einheit(client, objekt)
    vertrag = _vertrag(client, einheit)
    assert set(_punkte(_schritte(client, einheit)["mietkonto"])) == {"bundesland"}
    assert client.patch(f"/miete/vertraege/{vertrag}", json={"faelligkeitstag": 3}).status_code == 200
    assert _schritte(client, einheit)["mietkonto"]["status"] == "vollstaendig"


def test_stellplatz_im_vertrag_der_wohnung_und_ohne_weg(client):
    objekt, wohnung = _einheit(client)
    _, stellplatz = _einheit(client, objekt, typ="Stellplatz", mea_zaehler=1, mea_nenner=40)
    _vertrag(client, wohnung, weitere_einheit_ids=[stellplatz])
    s = _schritte(client, stellplatz)
    assert s["mietkonto"]["status"] == "entfaellt" and "anderen Einheit" in s["mietkonto"]["hinweis"]
    # Bruchteil am Flurstück allein ist keine WEG
    assert s["weg"]["status"] == "entfaellt"


def _abrechnung(client, einheit, **mehr):
    return _post(client, "/weg-abrechnungen", {
        "einheit_id": einheit, "von": "2025-01-01", "bis": "2025-12-31", "vorschuesse_soll": "3000.00",
        "positionen": [{"kategorie": "verwaltung", "bezeichnung": "TEST-Verwaltung", "gesamt": "300.00", "anteil": "300.00"}], **mehr})


def test_weg_punkte_verschwinden_mit_den_eingaben(client):
    _, einheit = _einheit(client, mea_zaehler=85, mea_nenner=1000)
    punkte = _punkte(_schritte(client, einheit)["weg"])
    assert set(punkte) == {"flaeche", "wirtschaftsplan", "jahresabrechnung"}
    assert "01.01.2025 bis 31.12.2025" in punkte["jahresabrechnung"]["text"]

    assert client.patch(f"/einheiten/{einheit}", json={"flaeche": 60}).status_code == 200
    _abrechnung(client, einheit, vorschuesse_soll=None)
    assert set(_punkte(_schritte(client, einheit)["weg"])) == {"wirtschaftsplan", "vorschuesse"}
    _post(client, "/wirtschaftsplaene", {"einheit_id": einheit, "gueltig_ab": "2026-01-01", "hausgeld_monat": "250.00", "ruecklage_jahr": "600.00",
                                         "lieferant": "TEST-WEG",
                                         "positionen": [{"kategorie": "verwaltung", "bezeichnung": "TEST-Verwaltung", "jahresbetrag": "300.00"}]})
    assert set(_punkte(_schritte(client, einheit)["weg"])) == {"vorschuesse"}


@pytest.mark.parametrize("heute, faellig", [(date(2026, 12, 31), False), (date(2027, 1, 1), True)])
def test_naechste_abrechnung_folgt_auf_die_letzte(client, monkeypatch, heute, faellig):
    _, einheit = _einheit(client, mea_zaehler=85, mea_nenner=1000)
    _abrechnung(client, einheit)
    monkeypatch.setattr(zeitbasis, "heute", lambda: heute)
    punkte = _punkte(_schritte(client, einheit)["weg"])
    assert ("jahresabrechnung" in punkte) is faellig
    if faellig:
        assert "01.01.2026 bis 31.12.2026" in punkte["jahresabrechnung"]["text"]


def test_keine_jahresabrechnung_vor_dem_erwerb(client):
    _, einheit = _einheit(client, mea_zaehler=85, mea_nenner=1000)
    _erwerb(client, einheit, datum="2026-02-01")
    s = _schritte(client, einheit)
    assert "jahresabrechnung" not in _punkte(s["weg"])
    assert s["kanzlei"]["titel"] == "Kanzleipaket 2026"


def test_kanzleipaket_uebernimmt_punkte_des_erwerbs_und_offene_zinsen(client):
    objekt, einheit = _einheit(client, grundsteuer_aktenzeichen="TEST-1")
    erwerb = _erwerb(client, einheit)
    d = _post(client, "/finanzierung/darlehen", {
        "immobilie_id": objekt, "kreditgeber": "TEST-Bank", "ursprungsbetrag": 100000, "art": "annuitaet", "zinssatz": 3,
        "laufzeit_beginn": "2024-03-01", "rate": 500, "einheit_ids": [einheit]})["id"]
    ohne_angaben = _post(client, "/finanzierung/darlehen", {
        "immobilie_id": objekt, "kreditgeber": "TEST-Kasse", "ursprungsbetrag": 5000, "einheit_ids": [einheit]})["id"]
    punkte = _punkte(_schritte(client, einheit)["kanzlei"])
    im_erwerb = client.get(f"/erwerbe/{erwerb}").json()["offene_punkte"]
    assert {f"erwerb_{p['schluessel']}" for p in im_erwerb} | {f"darlehen_{d}", f"darlehen_{ohne_angaben}"} == set(punkte)
    assert punkte["erwerb_afa"]["ziel_id"] == erwerb and punkte["erwerb_afa"]["schritt"] == 5
    assert "Zinsen 2025" in punkte[f"darlehen_{d}"]["text"]
    assert "ergänzen" in punkte[f"darlehen_{ohne_angaben}"]["text"]


def test_angemietete_einheit(client):
    _, einheit = _einheit(client)
    _post(client, "/anmietungen", {"hauptvermieter": "TEST-Vermieter", "beginn": "2025-01-01",
                                   "einheiten": [{"einheit_id": einheit}]})
    s = _schritte(client, einheit)
    assert s["weg"]["status"] == s["kanzlei"]["status"] == "entfaellt"


def test_liste_aller_einheiten_und_unbekannte_einheit(client):
    objekt, erste = _einheit(client)
    _, zweite = _einheit(client, objekt)
    assert [x["einheit_id"] for x in client.get(PFAD).json()] == [erste, zweite]
    assert client.get(PFAD, params={"einheit_id": 999}).status_code == 404
