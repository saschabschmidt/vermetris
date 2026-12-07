"""Passende Bankumsätze schon beim Erfassen einer Ausgabe (02.12.2026): Vorschläge und Speichern mit Zuordnung."""
import json

import pytest

CSV = """Buchungstag;Betrag;Name;Verwendungszweck;Transaktions-ID
06.01.2026;-100,00;Reparatur GmbH;Reparatur R-101;T-1
07.01.2026;-98,00;Reparatur GmbH;Reparatur R-102;T-2
08.01.2026;-92,00;Reparatur GmbH;Reparatur R-103;T-3
06.01.2026;500,00;Mieter Beispiel;Miete;T-4
20.03.2026;-50,00;Anderer Lieferant;Sonstiges;T-5
09.01.2026;-200,00;Reparatur GmbH;Reparatur R-104;T-6
01.11.2025;-80,00;Reparatur GmbH;Alte Rechnung;T-7
"""


@pytest.fixture()
def umsaetze(client):
    k = client.post("/bankkonten", json={"name": "Giro"}).json()["id"]
    files = {"datei": ("a.csv", CSV.encode(), "text/csv")}
    profil = client.post("/bankimporte/vorschau", data={"bankkonto_id": str(k)}, files=files).json()["profil"]
    assert client.post("/bankimporte", data={"bankkonto_id": str(k), "profil": json.dumps(profil)}, files=files).status_code == 201
    return {u["bank_id"]: u["id"] for u in client.get("/bankumsaetze", params={"bankkonto_id": k}).json()}


def _objekt(client, name="Haus"):
    return client.post("/immobilien/", json={"name": name, "adresse": "A", "bundesland": "NW"}).json()["id"]


def _vorschlaege(client, zahlbetrag=100.0, datum="2026-01-05", lieferant=None, rechnungsnummer=None, ausgabe_id=None):
    body = {"datum": datum, "zahlbetrag": zahlbetrag}
    if lieferant is not None:
        body["lieferant"] = lieferant
    if rechnungsnummer is not None:
        body["rechnungsnummer"] = rechnungsnummer
    if ausgabe_id is not None:
        body["ausgabe_id"] = ausgabe_id
    r = client.post("/ausgaben/bankvorschlaege", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_treffer_ueber_betrag_und_lieferant(client, umsaetze):
    treffer = _vorschlaege(client, lieferant="Reparatur GmbH")
    ids = [t["umsatz_id"] for t in treffer]
    assert umsaetze["T-1"] in ids
    t1 = next(t for t in treffer if t["umsatz_id"] == umsaetze["T-1"])
    assert t1["betrag"] == 100.0 and t1["rest"] == 100.0
    assert t1["buchungstag"] == "2026-01-06" and t1["kontoname"] == "Giro"
    assert "Betrag entspricht der Rechnung" in t1["gruende"]
    assert "Gegenseite entspricht dem Lieferanten" in t1["gruende"]


def test_treffer_ueber_rechnungsnummer(client, umsaetze):
    treffer = _vorschlaege(client, rechnungsnummer="R-101")
    t1 = next((t for t in treffer if t["umsatz_id"] == umsaetze["T-1"]), None)
    assert t1 is not None and "Rechnungsnummer im Verwendungszweck" in t1["gruende"]


def test_skonto_differenz_nur_bis_5_prozent(client, umsaetze):
    treffer = _vorschlaege(client, lieferant="Reparatur GmbH")
    by_id = {t["umsatz_id"]: t for t in treffer}
    assert by_id[umsaetze["T-2"]]["skonto_differenz"] == 2.0   # 2 % weniger
    assert by_id[umsaetze["T-3"]]["skonto_differenz"] is None  # 8 % weniger
    assert by_id[umsaetze["T-1"]]["skonto_differenz"] is None  # Rest == Zahlbetrag


def test_keine_treffer_ausserhalb_fenster_bei_eingang_oder_voll_zugeordnet(client, umsaetze):
    o = _objekt(client)
    treffer = _vorschlaege(client, lieferant="Reparatur GmbH")
    ids = [t["umsatz_id"] for t in treffer]
    assert umsaetze["T-4"] not in ids  # Eingang
    assert umsaetze["T-7"] not in ids  # Buchungstag vor dem Fenster (01.11.2025 < 29.12.2025)
    assert umsaetze["T-5"] not in ids  # weder Betrag noch Lieferant/Rechnungsnummer passen
    # voll zugeordneter Umsatz erscheint nicht mehr
    a = client.post("/ausgaben", json={"datum": "2026-01-05", "immobilie_id": o, "bankumsatz_id": umsaetze["T-1"],
                                       "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]}).json()
    assert a["bankzugeordnet"] is True
    ids2 = [t["umsatz_id"] for t in _vorschlaege(client, lieferant="Reparatur GmbH", ausgabe_id=a["id"])]
    assert umsaetze["T-1"] not in ids2
    # auch ohne ausgabe_id hat der Umsatz keinen Rest mehr
    assert umsaetze["T-1"] not in [t["umsatz_id"] for t in _vorschlaege(client, lieferant="Reparatur GmbH")]


def test_speichern_mit_bankumsatz_id_vollstaendig(client, umsaetze):
    o = _objekt(client)
    r = client.post("/ausgaben", json={"datum": "2026-01-05", "lieferant": "Reparatur GmbH", "immobilie_id": o,
                                       "bankumsatz_id": umsaetze["T-1"],
                                       "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]})
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["bezahlt_am"] == "2026-01-06" and a["bankzugeordnet"] is True
    u = client.get(f"/bankumsaetze/{umsaetze['T-1']}").json()
    assert u["status"] == "zugeordnet" and u["rest"] == 0
    assert u["zuordnungen"][0]["ausgabe_id"] == a["id"] and u["zuordnungen"][0]["betrag"] == 100.0


def test_speichern_mit_teilzuordnung_wenn_umsatz_groesser(client, umsaetze):
    o = _objekt(client)
    r = client.post("/ausgaben", json={"datum": "2026-01-05", "lieferant": "Reparatur GmbH", "immobilie_id": o,
                                       "bankumsatz_id": umsaetze["T-6"],
                                       "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]})
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["bezahlt_am"] == "2026-01-09"
    u = client.get(f"/bankumsaetze/{umsaetze['T-6']}").json()
    assert u["status"] == "teilweise" and u["rest"] == 100.0
    assert u["zuordnungen"][0]["betrag"] == 100.0


def test_speichern_mit_eingangsumsatz_schlaegt_fehl_und_legt_nichts_an(client, umsaetze):
    o = _objekt(client)
    r = client.post("/ausgaben", json={"datum": "2026-01-05", "immobilie_id": o, "bankumsatz_id": umsaetze["T-4"],
                                       "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]})
    assert r.status_code == 422
    assert client.get("/ausgaben").json() == []  # Rollback: keine Ausgabe gespeichert


def test_patch_mit_bankumsatz_id(client, umsaetze):
    o = _objekt(client)
    a = client.post("/ausgaben", json={"datum": "2026-01-05", "lieferant": "Reparatur GmbH", "immobilie_id": o,
                                       "positionen": [{"kategorie": "instandhaltung", "betrag": 100}]}).json()
    r = client.patch(f"/ausgaben/{a['id']}", json={"bankumsatz_id": umsaetze["T-2"]})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["bezahlt_am"] == "2026-01-07" and a["bankzugeordnet"] is True
    u = client.get(f"/bankumsaetze/{umsaetze['T-2']}").json()
    assert u["status"] == "zugeordnet"
    # Fehlerfall: unbekannter Umsatz ändert nichts
    r = client.patch(f"/ausgaben/{a['id']}", json={"bankumsatz_id": 99999, "beschreibung": "x"})
    assert r.status_code == 422
    assert client.get(f"/ausgaben/{a['id']}").json()["beschreibung"] is None
