"""Analysen: Soll/erfüllt (Leistungsmonat), Zufluss (Eingangsmonat), offene Forderungen nach Alter."""
from datetime import date

import pytest

from app.models import Einheit, Immobilie, Mieter
from app.services import analytics


@pytest.fixture()
def vertrag(client, db_session):
    immo = Immobilie(name="Analysehaus", adresse="Weg 5")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE A")
    m = Mieter(vorname="Ada", nachname="Analyse")
    db_session.add_all([e, m])
    db_session.commit()
    v = client.post("/miete/vertraege", json={"einheit_id": e.id, "mieter_id": m.id, "startdatum": "2026-01-01", "faelligkeitstag": 1,
                                             "erste_kondition": {"kaltmiete": 700, "nk_vorauszahlung": 100}}).json()
    assert client.post("/miete/sollstellungen", params={"bis_monat": "2026-04-01"}).status_code in (200, 204)
    return {"id": v["id"], "immobilie_id": immo.id}


def test_monate_und_alter(client, vertrag):
    vid = vertrag["id"]
    # Januar pünktlich; die Zahlung am 10.03. geht auf den laufenden Monat März (03.12.2026, § 366 Abs. 1 BGB), Februar bleibt offen
    for datum, betrag in (("2026-01-01", 800), ("2026-03-10", 800)):
        r = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": datum, "betrag": betrag, "art": "miete", "status": "bezahlt",
                                                  "kommentar": None, "zuordnungen": [], "nach_vorschlag_zuordnen": True})
        assert r.status_code in (200, 201), r.text
    client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": "2026-01-02", "betrag": 1600, "art": "kaution", "status": "bezahlt",
                                          "kommentar": None, "zuordnungen": [], "nach_vorschlag_zuordnen": False})
    r = client.get("/analytics/miete-monate", params={"bis": "2026-04-01", "monate": 4}).json()
    p = {x["monat"]: x for x in r["punkte"]}
    assert [x["monat"] for x in r["punkte"]] == ["2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01"]
    assert (p["2026-01-01"]["soll"], p["2026-01-01"]["erfuellt"], p["2026-01-01"]["zufluss"]) == (800.0, 800.0, 800.0)  # ohne Kaution
    assert (p["2026-02-01"]["erfuellt"], p["2026-02-01"]["zufluss"], p["2026-02-01"]["offen"]) == (0.0, 0.0, 800.0)
    februar = client.get("/analytics/miete-monate", params={"bis": "2026-02-28", "monate": 1}).json()["punkte"][0]
    assert februar == p["2026-02-01"]
    assert (p["2026-03-01"]["erfuellt"], p["2026-03-01"]["zufluss"], p["2026-03-01"]["offen"]) == (800.0, 800.0, 0.0)
    a = client.get("/analytics/forderungen-alter", params={"stichtag": "2026-04-15"}).json()
    k = {x["klasse"]: x for x in a["klassen"]}
    assert k["0–30 Tage"]["betrag"] == 800.0 and k["61–90 Tage"]["betrag"] == 800.0 and a["summe"] == 1600.0  # April (14 T.), Februar (73 T.)
    assert a["vertraege"][0]["mieter"] == "Ada Analyse" and a["vertraege"][0]["offen"] == 1600.0
    # Filter nach Objekt
    leer = client.get("/analytics/miete-monate", params={"bis": "2026-04-01", "monate": 4, "immobilie_id": vertrag["immobilie_id"] + 999}).json()
    assert all(x["soll"] == 0 for x in leer["punkte"]) and any("noch keine Forderungen" in h for h in leer["hinweise"])
    gefiltert = client.get("/analytics/miete-monate", params={"bis": "2026-04-01", "monate": 4, "immobilie_id": vertrag["immobilie_id"]}).json()
    assert gefiltert["punkte"] == r["punkte"]


def test_monate_ueber_jahreswechsel():
    assert analytics._monate(date(2026, 2, 1), 4) == [date(2025, 11, 1), date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]
