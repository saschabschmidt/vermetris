"""Bankabgleich findet vorhandene Ausgaben und Belege wieder und warnt vor doppelter Erfassung."""
import json
from datetime import date

import pytest

from app.models_extensions import Dokument
from app.services.ausgabe_abgleich import name_passt, nummer_im_text

KOPF = "Buchungstag;Betrag;Name;IBAN;Verwendungszweck\n"
IBAN = "DE89370400440532013000"


@pytest.fixture()
def objekt(client):
    return client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "Weg 1", "bundesland": "NW"}).json()["id"]


@pytest.fixture()
def konto(client):
    return client.post("/bankkonten", json={"name": "TEST-Giro"}).json()["id"]


def _umsaetze(client, konto, *zeilen):
    """Importiert Zeilen und gibt die IDs in derselben Reihenfolge zurück."""
    files = {"datei": ("a.csv", (KOPF + "\n".join(zeilen) + "\n").encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(konto)}, files=files).json()["profil"]
    r = client.post("/bankimporte", data={"bankkonto_id": str(konto), "profil": json.dumps(profil)}, files=files)
    assert r.status_code == 201, r.text
    neu = client.get("/bankumsaetze", params={"bankkonto_id": konto, "importlauf_id": r.json()["id"]}).json()
    return [u["id"] for u in sorted(neu, key=lambda u: u["id"])]


def _ausgabe(client, objekt, betrag=100, datum="2026-03-02", **felder):
    r = client.post("/ausgaben", json={"datum": datum, "immobilie_id": objekt,
                                       "positionen": [{"kategorie": "instandhaltung", "betrag": betrag}], **felder})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _vorschlaege(client, umsatz):
    r = client.get(f"/bankumsaetze/{umsatz}/vorschlaege")
    assert r.status_code == 200, r.text
    return r.json()


def _bester(client, konto, umsatz):
    eintraege = client.get("/bankumsaetze/sammelvorschlaege", params={"bankkonto_id": konto}).json()
    return next(e for e in eintraege if e["umsatz"]["id"] == umsatz)


def _zuordnen(client, umsatz, anteile):
    r = client.post(f"/bankumsaetze/{umsatz}/zuordnungen", json={"anteile": anteile})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.mark.parametrize("a,b,passt", [
    ("TEST-Müller Sanitär GmbH", "TEST MUELLER SANITAER", True),
    ("Testwerk Nord GmbH & Co. KG", "TESTWERK NORD", True),
    ("Testverein e.V.", "Testverein", True),
    ("Testwerk GmbH", "Andere GmbH", False),
    ("Abc GmbH", "Abc-Handel Süd", False),  # ein Kern aus drei Buchstaben ist zu kurz
    (None, "Testwerk", False),
])
def test_name_passt(a, b, passt):
    assert name_passt(a, b) is passt


@pytest.mark.parametrize("nummer,text,passt", [
    ("RE-2026/101", "Rechnung RE 2026 101 vom 02.03.", True),
    ("RE-2026/101", "Rechnung RE-2026/1015", False),
    ("20261", "Zahlung 20261", True),
    ("1-2", "am 1 2", False),
    (None, "Zahlung", False),
])
def test_nummer_im_text(nummer, text, passt):
    assert nummer_im_text(nummer, text) is passt


def test_andere_schreibweise_und_zahlungsdienst(client, konto, objekt):
    u, dienst = _umsaetze(client, konto, "05.03.2026;-100,00;TEST MUELLER SANITAER;;Danke",
                          "06.03.2026;-80,00;Testzahldienst;;Ihr Einkauf bei Testladen Nord")
    a = _ausgabe(client, objekt, lieferant="TEST-Müller Sanitär GmbH")
    b = _ausgabe(client, objekt, betrag=80, lieferant="Testladen Nord GmbH")
    v = _vorschlaege(client, u)[0]
    assert v["ausgabe_id"] == a and v["sicher"] is True
    v = _vorschlaege(client, dienst)[0]
    assert v["ausgabe_id"] == b and "Lieferant im Verwendungszweck genannt" in v["gruende"]


def test_betrag_und_datum_nur_schwacher_vorschlag(client, konto, objekt):
    u = _umsaetze(client, konto, "05.03.2026;-100,00;Testfirma;;Zahlung")[0]
    a = _ausgabe(client, objekt)  # ohne Lieferant
    _ausgabe(client, objekt, datum="2025-12-01")  # gleicher Betrag, aber zu lange her
    _ausgabe(client, objekt, betrag=101)
    vs = _vorschlaege(client, u)
    assert [v["ausgabe_id"] for v in vs] == [a]
    assert vs[0]["staerke"] == "mittel" and vs[0]["sicher"] is False
    assert vs[0]["gruende"] == ["Betrag und Rechnungsdatum passen"]


def test_bezahlt_markiert_ist_kein_grund_fuer_sicher(client, konto, objekt):
    """Nur der Name passt, der Betrag nicht: „bezahlt“ darf den Vorschlag nicht zu einem sicheren machen."""
    u = _umsaetze(client, konto, "05.03.2026;-100,00;Testwerk;;Abschlag")[0]
    _ausgabe(client, objekt, betrag=500, lieferant="Testwerk", bezahlt_am="2026-03-05")
    v = _vorschlaege(client, u)[0]
    assert v["staerke"] == "mittel" and v["sicher"] is False


def test_an_anderem_tag_bezahlt_nie_sicher(client, konto, objekt):
    u = _umsaetze(client, konto, "05.03.2026;-100,00;Testwerk;;Abschlag März")[0]
    _ausgabe(client, objekt, datum="2026-02-02", lieferant="Testwerk", bezahlt_am="2026-02-05")
    assert not any(v["sicher"] for v in _vorschlaege(client, u))
    maerz = _ausgabe(client, objekt, lieferant="Testwerk")
    vs = _vorschlaege(client, u)
    assert vs[0]["ausgabe_id"] == maerz and vs[0]["sicher"] is True and vs[1]["sicher"] is False


def test_mehrere_gleiche_rechnungen_nicht_sicher_naechste_zuerst(client, konto, objekt):
    u = _umsaetze(client, konto, "05.03.2026;-100,00;Testwerk;;Rechnung")[0]
    alt = _ausgabe(client, objekt, datum="2026-02-02", lieferant="Testwerk")
    neu = _ausgabe(client, objekt, lieferant="Testwerk")
    vs = _vorschlaege(client, u)
    assert [v["ausgabe_id"] for v in vs] == [neu, alt] and not any(v["sicher"] for v in vs)


def test_rechnungsnummer_macht_gleiche_rechnungen_eindeutig(client, konto, objekt):
    u = _umsaetze(client, konto, "05.03.2026;-100,00;Testwerk;;Rechnung T-2026-17")[0]
    alt = _ausgabe(client, objekt, datum="2026-02-02", lieferant="Testwerk", rechnungsnummer="T-2026-17")
    _ausgabe(client, objekt, lieferant="Testwerk", rechnungsnummer="T-2026-18")
    vs = _vorschlaege(client, u)
    assert vs[0]["ausgabe_id"] == alt and vs[0]["sicher"] is True and vs[1]["sicher"] is False


def test_rest_einer_teilzahlung(client, konto, objekt):
    erste, zweite, andere = _umsaetze(client, konto, "05.03.2026;-60,00;Testwerk;;Teil 1", "10.03.2026;-40,00;Testwerk;;Teil 2",
                                      "11.03.2026;-30,00;Testwerk;;Anderes")
    a = _ausgabe(client, objekt, lieferant="Testwerk")
    _zuordnen(client, erste, [{"ziel": "ausgabe", "ausgabe_id": a}])
    v = _vorschlaege(client, zweite)[0]
    assert v["ausgabe_id"] == a and v["sicher"] is False and "Rest einer teilweise bezahlten Ausgabe" in v["gruende"]
    assert _vorschlaege(client, andere) == []
    _zuordnen(client, zweite, v["anteile"])
    assert client.get(f"/bankumsaetze/{zweite}").json()["status"] == "zugeordnet"


def test_neue_ausgabe_wie_zuletzt_warnt_vor_doppelter_erfassung(client, konto, objekt):
    feb, maerz = _umsaetze(client, konto, f"05.02.2026;-100,00;Testwerk;{IBAN};Abschlag", f"05.03.2026;-100,00;Testwerk;{IBAN};Abschlag")
    _zuordnen(client, feb, [{"ziel": "ausgabe", "ausgabe_neu": {"immobilie_id": objekt, "kategorie": "instandhaltung"}}])
    vorher = _bester(client, konto, maerz)
    assert vorher["vorschlag"]["sicher"] is True and vorher["vorschlag"]["ausgabe_neu"] and vorher["vorschlag"]["hinweis"] is None

    # Inzwischen wird die Rechnung von Hand erfasst: der alte Vorschlag darf nicht mehr buchen
    a = _ausgabe(client, objekt, lieferant="Testwerk")
    r = client.post("/bankumsaetze/sammelvorschlaege/uebernehmen",
                    json=[{"umsatz_id": maerz, "vorschlag_hash": vorher["vorschlag_hash"]}])
    assert r.json()["ergebnisse"][0]["ergebnis"] == "veraltet"
    assert _bester(client, konto, maerz)["vorschlag"]["ausgabe_id"] == a
    neu = [v for v in _vorschlaege(client, maerz) if v["ausgabe_neu"]]
    assert neu and all(not v["sicher"] and "doppelt" in v["hinweis"] for v in neu)


def test_schwacher_treffer_nimmt_neuer_ausgabe_das_sicher(client, konto, objekt):
    feb, maerz = _umsaetze(client, konto, f"05.02.2026;-100,00;Testwerk;{IBAN};Abschlag", f"05.03.2026;-100,00;Testwerk;{IBAN};Abschlag")
    _zuordnen(client, feb, [{"ziel": "ausgabe", "ausgabe_neu": {"immobilie_id": objekt, "kategorie": "instandhaltung"}}])
    vorher = _bester(client, konto, maerz)
    _ausgabe(client, objekt)  # ohne Lieferant erfasst
    danach = _bester(client, konto, maerz)
    assert danach["vorschlag"]["ausgabe_neu"] and danach["vorschlag"]["sicher"] is False and danach["vorschlag"]["hinweis"]
    assert danach["vorschlag_hash"] != vorher["vorschlag_hash"]


def test_ausgabengruppe_wird_vorgeschlagen_und_gebucht(client, konto):
    einheiten = []
    for i in (1, 2):
        o = client.post("/immobilien/", json={"name": f"TEST-Haus {i}", "adresse": f"Weg {i}", "bundesland": "NW"}).json()["id"]
        einheiten.append(client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": f"TEST-WE {i}"}).json()["id"])
    r = client.post("/ausgabengruppen", json={
        "bezeichnung": "TEST-Versicherung", "gesamtbetrag": 300, "grundlage": "bescheid", "datum": "2026-03-02", "lieferant": "Testversicherung AG",
        "teile": [{"einheit_id": e, "betrag": b, "kategorie": "versicherung"} for e, b in zip(einheiten, (100, 200), strict=True)]})
    assert r.status_code == 201, r.text
    u = _umsaetze(client, konto, "05.03.2026;-300,00;Testversicherung;;Beitrag")[0]
    v = _vorschlaege(client, u)[0]
    assert v["anteile"][0]["ausgabe_gruppe_id"] == r.json()["id"] and v["sicher"] is True
    assert _zuordnen(client, u, v["anteile"])["rest"] == 0
    assert client.get("/bankumsaetze/sammelvorschlaege", params={"bankkonto_id": konto}).json() == []


# --- Abgelegte Belege ohne Ausgabe ---

def _dokument(db, objekt, dateiname, tag=None, **felder):
    d = Dokument(objekt_typ="immobilie", objekt_id=objekt, kategorie=felder.pop("kategorie", "rechnung"), dateiname=dateiname,
                 pfad=f"TEST/{dateiname}", dokument_datum=tag, **felder)
    db.add(d)
    db.commit()
    return d.id


def test_passende_belege(client, db_session, konto, objekt):
    u, eingang = _umsaetze(client, konto, "05.03.2026;-1234,50;Testwerk Nord GmbH;;Rechnung RE-2026-0815 vom 02.03.2026",
                           "05.03.2026;1234,50;Testwerk Nord GmbH;;RE-2026-0815")
    nummer = _dokument(db_session, objekt, "RE_2026_0815.pdf")
    name = _dokument(db_session, objekt, "Testwerk_Abschlag.pdf", date(2026, 3, 2))
    alles = _dokument(db_session, objekt, "Testwerk RE-2026-0815.pdf", date(2026, 3, 2), beschreibung="1.234,50 €")
    _dokument(db_session, objekt, "Testwerk_ohne_Datum.pdf")
    _dokument(db_session, objekt, "Testwerk_alt.pdf", date(2025, 3, 2))
    _dokument(db_session, objekt, "11.234,50.pdf")  # anderer Betrag
    _dokument(db_session, objekt, "Scan 02.03.2026.pdf", date(2026, 3, 2))  # Datumsangabe ist keine Nummer
    _dokument(db_session, objekt, "Testwerk Vertrag.pdf", date(2026, 3, 2), kategorie="mietvertrag")
    belege = client.get(f"/bankumsaetze/{u}/belege").json()
    assert [b["dokument_id"] for b in belege] == [alles, name, nummer]
    assert len(belege[0]["gruende"]) == 3 and belege[0]["immobilie_id"] == objekt
    assert client.get(f"/bankumsaetze/{eingang}/belege").json() == []

    # Mit dem Beleg gebucht, gilt er als verwendet
    r = _zuordnen(client, u, [{"ziel": "ausgabe", "betrag": 1000, "ausgabe_neu": {
        "immobilie_id": objekt, "kategorie": "instandhaltung", "dokument_id": alles}}])
    assert client.get(f"/ausgaben/{r['zuordnungen'][0]['ausgabe_id']}").json()["dokument_id"] == alles
    assert alles not in [b["dokument_id"] for b in client.get(f"/bankumsaetze/{u}/belege").json()]


def test_beleg_eines_anderen_objekts_wird_abgelehnt(client, db_session, konto, objekt):
    u = _umsaetze(client, konto, "05.03.2026;-100,00;Testwerk;;Rechnung")[0]
    anderes = client.post("/immobilien/", json={"name": "TEST-Haus 2", "adresse": "Weg 2", "bundesland": "NW"}).json()["id"]
    d = _dokument(db_session, anderes, "Testwerk.pdf", date(2026, 3, 2))
    r = client.post(f"/bankumsaetze/{u}/zuordnungen", json={"anteile": [{"ziel": "ausgabe", "ausgabe_neu": {
        "immobilie_id": objekt, "kategorie": "instandhaltung", "dokument_id": d}}]})
    assert r.status_code == 422 and "anderen Objekt" in r.json()["detail"]
    assert client.get("/ausgaben").json() == []
