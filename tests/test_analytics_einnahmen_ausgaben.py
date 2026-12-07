"""Erfasste Zahlungsflüsse, inklusive Monatsgrenzen und Objektfilter."""
from decimal import Decimal
from datetime import date

import pytest

from app.models import Einheit, Immobilie, Mieter
from app.services import analytics


def objekt(client, db, name):
    immo = Immobilie(name=name, adresse="Weg 5")
    db.add(immo)
    db.flush()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung")
    m = Mieter(vorname="Ada", nachname=name)
    db.add_all([e, m])
    db.commit()
    r = client.post("/miete/vertraege", json={"einheit_id": e.id, "mieter_id": m.id, "startdatum": "2018-01-01",
                                             "erste_kondition": {"kaltmiete": 500}})
    assert r.status_code == 201, r.text
    return immo.id, r.json()["id"]


def zahlung(client, vid, datum, betrag, art="miete"):
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": vid, "datum": datum, "betrag": betrag,
                                              "art": art, "status": "bezahlt"})
    assert r.status_code == 201, r.text


def ausgabe(client, iid, datum, bezahlt_am, *positionen):
    r = client.post("/ausgaben", json={"immobilie_id": iid, "datum": datum, "bezahlt_am": bezahlt_am,
                                      "positionen": [{"kategorie": k, "betrag": b} for k, b in positionen]})
    assert r.status_code == 201, r.text


def analyse(client, von="2019-01-01", bis="2019-02-01", **params):
    r = client.get("/analytics/einnahmen-ausgaben", params={"von": von, "bis": bis, **params})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def daten(client, db_session):
    a, av = objekt(client, db_session, "Haus A")
    b, bv = objekt(client, db_session, "Haus B")
    zahlung(client, av, "2018-12-31", 900)
    zahlung(client, av, "2019-01-01", 100.01)
    zahlung(client, av, "2019-01-31", 200.02)
    zahlung(client, av, "2019-02-01", 300)
    zahlung(client, av, "2019-02-28", 400)
    zahlung(client, av, "2019-03-01", 900)
    zahlung(client, av, "2019-01-15", 1000, "kaution")
    zahlung(client, av, "2019-01-20", 50, "sonstiges")
    zahlung(client, bv, "2019-01-01", 700)
    ausgabe(client, a, "2018-12-15", "2019-01-01", ("versicherung", 12.34), ("schuldzinsen", 20))
    ausgabe(client, a, "2019-01-01", "2019-01-31", ("versicherung", -2.34))
    ausgabe(client, a, "2019-01-15", None, ("instandhaltung", 99))
    ausgabe(client, a, "2018-12-31", None, ("instandhaltung", 500))
    ausgabe(client, a, "2019-01-31", "2019-02-28", ("weg_ruecklage", 10))
    ausgabe(client, a, "2019-02-28", "2019-03-01", ("versicherung", 900))
    ausgabe(client, b, "2019-01-01", "2019-01-01", ("verwaltung", 70))
    return a, b


def test_monatsgrenzen_kaution_sonstige_offene_ausgaben(client, db_session, daten):
    a, _ = daten
    erg = analyse(client, immobilie_id=a)
    jan, feb = erg["punkte"]
    assert [jan["periode"], feb["periode"]] == ["2019-01", "2019-02"]
    assert (jan["miete"], jan["sonstige_einnahmen"], jan["ausgaben_gesamt"], jan["saldo"]) == (300.03, 50, 30, 320.03)
    assert (feb["miete"], feb["ausgaben_gesamt"], feb["saldo"]) == (700, 10, 690)
    assert jan["ausgaben_je_kategorie"]["versicherung"] == 10
    assert jan["ausgaben_je_kategorie"]["schuldzinsen"] == 20
    assert jan["ausgaben_je_kategorie"]["instandhaltung"] == 0
    assert feb["ausgaben_je_kategorie"]["weg_ruecklage"] == 10
    assert any("Kaution" in h for h in erg["hinweise"])
    assert any("99,00 €" in h and "nicht eingerechnet" in h for h in erg["hinweise"])
    assert any("kein steuerliches Ergebnis" in h for h in erg["hinweise"])
    direkt = analytics.einnahmen_ausgaben(db_session, date(2019, 1, 1), date(2019, 2, 1), a)
    assert direkt["punkte"][0]["saldo"] == Decimal("320.03")
    assert isinstance(direkt["punkte"][0]["saldo"], Decimal)


def test_objektfilter(client, daten):
    a, b = daten
    alle = analyse(client)["punkte"][0]
    eins = analyse(client, immobilie_id=a)["punkte"][0]
    zwei = analyse(client, immobilie_id=b)["punkte"][0]
    assert zwei["miete"] == 700 and zwei["ausgaben_gesamt"] == 70
    assert alle["miete"] == 1000.03 and alle["ausgaben_gesamt"] == 100
    assert alle["ausgaben_gesamt"] == eins["ausgaben_gesamt"] + zwei["ausgaben_gesamt"]
    assert zwei["ausgaben_je_kategorie"]["schuldzinsen"] == 0


def test_jahreswechsel_und_jahresraster(client, daten):
    a, _ = daten
    monate = analyse(client, "2018-12-01", "2019-02-01", immobilie_id=a)["punkte"]
    jahre = analyse(client, "2018-12-01", "2019-02-01", immobilie_id=a, raster="jahr")["punkte"]
    assert [p["periode"] for p in monate] == ["2018-12", "2019-01", "2019-02"]
    assert [p["periode"] for p in jahre] == ["2018", "2019"]
    for feld in ("miete", "sonstige_einnahmen", "ausgaben_gesamt", "saldo"):
        assert jahre[0][feld] == monate[0][feld]
        assert jahre[1][feld] == pytest.approx(sum(p[feld] for p in monate[1:]))
    for k in jahre[1]["ausgaben_je_kategorie"]:
        assert jahre[1]["ausgaben_je_kategorie"][k] == pytest.approx(sum(p["ausgaben_je_kategorie"][k] for p in monate[1:]))
    assert jahre[1]["miete"] == 1000.03  # März bleibt auch beim Jahresraster draußen.


@pytest.mark.parametrize("von,bis", [("2019-02-01", "2019-01-01"), ("2000-01-01", "2020-01-01"),
                                      ("2019-01-02", "2019-02-01")])
def test_ungueltiger_zeitraum(client, von, bis):
    assert client.get("/analytics/einnahmen-ausgaben", params={"von": von, "bis": bis}).status_code == 422


def test_240_monate_und_leere_monate(client):
    erg = analyse(client, "2000-01-01", "2019-12-01")
    assert len(erg["punkte"]) == 240
    assert all(p["miete"] == p["ausgaben_gesamt"] == p["saldo"] == 0 for p in erg["punkte"])
    assert client.get("/analytics/einnahmen-ausgaben", params={"von": "2019-01-01", "bis": "2019-01-01", "raster": "tag"}).status_code == 422


def test_ausgabengruppen_summieren_centgenau(client, daten):
    """Punkt 9: fünf grobe Gruppen; je Periode ergeben sie genau die Ausgaben, auch mit Gutschriften."""
    a, b = daten
    erg = analyse(client, "2018-12-01", "2019-02-01")
    assert [g["schluessel"] for g in erg["gruppen"]] == ["laufend", "hausgeld", "instandhaltung", "finanzierung", "sonstiges"]
    for p in erg["punkte"]:
        assert sum(p["ausgaben_je_gruppe"].values()) == pytest.approx(p["ausgaben_gesamt"])
    jan = erg["punkte"][1]
    assert jan["ausgaben_je_gruppe"]["laufend"] == 10       # Versicherung 12,34 − 2,34
    assert jan["ausgaben_je_gruppe"]["finanzierung"] == 20  # Schuldzinsen
    assert jan["ausgaben_je_gruppe"]["hausgeld"] == 70      # Verwaltung (Haus B)
    feb = erg["punkte"][2]
    assert feb["ausgaben_je_gruppe"]["hausgeld"] == 10      # WEG-Rücklage mit dem Hausgeld


def test_miete_je_vertrag_und_tilgung_nicht_im_saldo(client, db_session, daten):
    from app.models import Darlehen
    from app.models_extensions import DarlehensZahlung, Sondertilgung
    from datetime import datetime

    a, b = daten
    d = Darlehen(immobilie_id=a, kreditgeber="TEST-Bank", ursprungsbetrag=10000, restschuld=10000)
    db_session.add(d)
    db_session.flush()
    db_session.add_all([
        DarlehensZahlung(darlehen_id=d.id, datum=date(2019, 1, 30), betrag=300, zinsen=50, tilgung=250, quelle="manuell", erstellt_am=datetime.now()),
        DarlehensZahlung(darlehen_id=d.id, datum=date(2019, 2, 28), betrag=300, quelle="manuell", erstellt_am=datetime.now()),
        Sondertilgung(darlehen_id=d.id, datum=date(2019, 2, 15), betrag=1000),
    ])
    db_session.commit()
    erg = analyse(client, immobilie_id=a)
    jan, feb = erg["punkte"]
    assert jan["tilgung"] == 250 and feb["tilgung"] == 1000
    assert jan["saldo"] == 320.03  # unverändert: Tilgung nicht im Saldo
    assert any("ohne Zins-/Tilgungsaufteilung" in h and "300,00 €" in h for h in erg["hinweise"])
    assert len(erg["vertraege"]) == 1 and erg["vertraege"][0]["name"].endswith("· Haus A Wohnung")
    vid = str(erg["vertraege"][0]["id"])
    assert jan["miete_je_vertrag"][vid] == pytest.approx(jan["miete"])
    alle = analyse(client)
    assert sum(alle["punkte"][0]["miete_je_vertrag"].values()) == pytest.approx(alle["punkte"][0]["miete"])
    assert analyse(client, immobilie_id=b)["punkte"][0]["tilgung"] == 0
