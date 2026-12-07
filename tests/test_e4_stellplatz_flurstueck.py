"""E4 (30.11.2026): Stellplatz auf eigenem Flurstück, nur eine Einheit mit MEA 1/40 erfasst.

Hält das heutige Verhalten fest (Befund im PR, keine Logikänderung): Sind die übrigen
39/40 des Flurstücks nicht als Einheiten erfasst, normiert die MEA-Gewichtung die eine
erfasste Einheit auf Gewicht 1. Kosten ohne Einheitsbezug gehen dann voll an deren
Eigentümer (nicht zu 1/40), ohne Hinweis; die Erkennung „nach WEG aufgeteilt“ (Hinweis
) greift erst ab zwei Einheiten mit MEA und schlägt hier nicht an. Nur synthetische
Testdaten (TEST-).
"""
from decimal import Decimal
from fractions import Fraction

from app.models import Einheit
from app.services import finanzierung
from app.services.eigentum import mea_gewichte, objekt_anteile_im_jahr


def _stellplatz_flurstueck(client, mit_eigentum=True):
    o = client.post("/immobilien/", json={"name": "TEST-Stellplatzflurstück", "adresse": "TEST-Weg 1"}).json()["id"]
    p1 = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Stellplatz", "bezeichnung": "TEST-P1",
                                          "mea_zaehler": 1, "mea_nenner": 40}).json()["id"]
    client.post("/erwerbe", json={"datum": "2025-01-01", "kaufpreis": 5000, "einheit_ids": [p1]})
    e1 = None
    if mit_eigentum:
        e1 = client.post("/eigentum/eigentuemer", json={"name": "TEST-Eigentümer 1"}).json()["id"]
        r = client.post("/eigentum/anteile", json={"einheit_ids": [p1], "eigentuemer_id": e1, "anteil": "1", "gueltig_ab": "2025-01-01"})
        assert r.status_code == 201, r.text
    return o, p1, e1


def test_mea_1_von_40_allein_wird_zu_gewicht_1(client, db_session):
    o, p1, _e1 = _stellplatz_flurstueck(client)
    einheiten = db_session.query(Einheit).filter(Einheit.immobilie_id == o).all()
    # 1/40 durch Summe der erfassten MEA (1/40) = 1, nicht 1/40 des Flurstücks.
    assert mea_gewichte(einheiten) == {p1: Fraction(1)}
    anteile, hinweis = objekt_anteile_im_jahr(db_session, o, 2025)
    assert anteile == {_e1: Decimal(1)} and hinweis is None


def test_objektkosten_ohne_einheitsbezug_gehen_voll_an_eigentuemer(client):
    o, _p1, _e1 = _stellplatz_flurstueck(client)
    r = client.post("/ausgaben", json={"datum": "2025-01-01", "bezahlt_am": "2025-01-01", "immobilie_id": o,
                                       "leistung_von": "2025-01-01", "leistung_bis": "2025-12-31",
                                       "positionen": [{"kategorie": "grundsteuer", "betrag": 400}]})
    assert r.status_code == 201, r.text
    d = client.get("/eigentum/abrechnung", params={"jahr": 2025}).json()
    je = {x["name"]: x for x in d["eigentuemer"]}
    # Heutiges Verhalten: volle 400 € (nicht 1/40 = 10 €), kein MEA-Hinweis.
    assert je["TEST-Eigentümer 1"]["ausgaben"] == 400.0
    assert d["nicht_verteilt"]["ausgaben"] == 0.0
    assert not any("MEA" in h for h in d["hinweise"])


def test_m2_erkennung_greift_erst_ab_zwei_einheiten_mit_mea(client, db_session):
    # Ohne erfassten Eigentumsanteil legt die API das Darlehen auf Objektebene an.
    o, p1, _e1 = _stellplatz_flurstueck(client, mit_eigentum=False)
    d = client.post("/finanzierung/darlehen", json={"immobilie_id": o, "kreditgeber": "TEST-Bank",
                                                    "ursprungsbetrag": 4000, "restschuld": 4000}).json()
    assert finanzierung.aufgeteilt(db_session, o) is False  # erst ab zwei Einheiten mit MEA
    assert d["hinweise"] == []  # Hinweis schlägt nicht an
    k = {z["einheit_id"]: z for z in client.get("/finanzierung/kpis/einheiten").json()}
    # Heutiges Verhalten: ganze Restschuld der einzigen erfassten Einheit, nicht anteilig.
    assert k[p1]["restschuld"] == 4000 and k[p1]["anteilig"] is False and k[p1]["hinweise"] == []
    assert k[p1]["wert_basis"] == 5000 and k[p1]["ltv"] == 0.8
