from datetime import date

import pytest

from app import zeitbasis
from test_grundsteuer import PFAD, bescheiddaten
from test_kostenserien import importieren, post, stamm, zahlung  # noqa: F401


@pytest.fixture(autouse=True)
def stichtag(monkeypatch):
    class Stichtag(date):
        @classmethod
        def today(cls):
            return date(2026, 12, 31)

    monkeypatch.setattr(zeitbasis, "heute", Stichtag.today)


def _aenderung(b, raten, **kw):
    kopf = {k: b[k] for k in ("immobilie_id", "einheit_id", "bankkonto_id", "jahresbetrag", "leistung_von",
                              "leistung_bis", "lieferant", "referenz", "dokument_id")}
    return {**kopf, "raten": raten, **kw}


def _raten(b):
    return [{"termin": r["termin"], "betrag": str(r["betrag"]), "ausgabe_id": r["ausgabe_id"]} for r in b["raten"]]


def _put(client, id_, daten, status=200):
    r = client.put(f"{PFAD}/{id_}", json=daten)
    assert r.status_code == status, r.text
    return r.json()


def test_falsche_termine_und_betraege_korrigieren(client, stamm):
    b = post(client, PFAD, bescheiddaten(stamm, [("2025-02-15", "490.00"), ("2026-12-20", "510.00")]))
    raten = _raten(b)
    raten[0]["termin"] = "2026-02-15"
    neu = _put(client, b["id"], _aenderung(b, raten, lieferant="TEST-Steueramt", referenz="TEST-2026-K"))
    assert [r["termin"] for r in neu["raten"]] == ["2026-02-15", "2026-12-20"]
    assert neu["raten"][0]["ausgabe_id"] == b["raten"][0]["ausgabe_id"]
    a = client.get(f"/ausgaben/{neu['raten'][0]['ausgabe_id']}").json()
    assert (a["datum"], a["lieferant"], a["rechnungsnummer"]) == ("2026-02-15", "TEST-Steueramt", "TEST-2026-K")

    # Raten neu aufteilen: eine entfällt, zwei kommen hinzu.
    raten = [{**_raten(neu)[0], "betrag": "250.00"},
             {"termin": "2026-05-15", "betrag": "250.00"}, {"termin": "2026-08-15", "betrag": "500.00"}]
    neu = _put(client, b["id"], _aenderung(neu, raten))
    assert [(r["termin"], r["betrag"]) for r in neu["raten"]] == [
        ("2026-02-15", 250), ("2026-05-15", 250), ("2026-08-15", 500),
    ]
    ausgaben = client.get("/ausgaben").json()
    assert sorted(a["datum"] for a in ausgaben) == ["2026-02-15", "2026-05-15", "2026-08-15"]
    assert {a["grundsteuerbescheid_id"] for a in ausgaben} == {b["id"]}

    _put(client, b["id"], _aenderung(neu, raten, jahresbetrag="999.00"), 422)
    _put(client, b["id"], _aenderung(neu, _raten(neu), einheit_id=None), 422)
    fremd = post(client, PFAD, bescheiddaten(stamm, [("2026-03-01", "1000.00")], referenz="TEST-Anderer"))
    _put(client, b["id"], _aenderung(neu, [{**_raten(neu)[0], "ausgabe_id": fremd["raten"][0]["ausgabe_id"]},
                                           *_raten(neu)[1:]]), 422)


def test_bezahlte_rate_behaelt_betrag_aber_termin_ist_korrigierbar(client, stamm):
    konto = stamm[3]
    importieren(client, konto, ("15.02.2026", "-490,00", "TEST-Stadtkasse"))
    b = post(client, PFAD, bescheiddaten(stamm, [("2026-02-14", "490.00"), ("2026-12-20", "510.00")]))
    treffer = b["raten"][0]["bankvorschlaege"][0]
    post(client, f"/kostenserien/einzel/{b['id']}", {"zahlungen": [zahlung("2026-02-14", treffer)]}, 200)

    raten = _raten(b)
    _put(client, b["id"], _aenderung(b, [{**raten[0], "betrag": "500.00"}, {**raten[1], "betrag": "500.00"}]), 409)
    _put(client, b["id"], _aenderung(b, raten[1:], jahresbetrag="510.00"), 409)
    neu = _put(client, b["id"], _aenderung(b, [{**raten[0], "termin": "2026-02-15"}, raten[1]]))
    assert [(r["termin"], r["status"]) for r in neu["raten"]][0] == ("2026-02-15", "bezahlt")
    assert client.delete(f"{PFAD}/{b['id']}").status_code == 409


def test_loeschen_entfernt_neue_raten_und_erhaelt_uebernommene_altbelege(client, stamm):
    daten = bescheiddaten(stamm)
    alt = post(client, "/ausgaben", {
        "immobilie_id": daten["immobilie_id"], "einheit_id": daten["einheit_id"], "datum": "2026-02-12",
        "bezahlt_am": "2026-02-13", "lieferant": "TEST-Stadtkasse", "rechnungsnummer": daten["referenz"],
        "positionen": [{"kategorie": "grundsteuer", "betrag": "490.00"}],
    })
    b = post(client, PFAD, {**daten, "auswahl": [{"termin": "2026-02-15", "ausgabe_id": alt["id"]}]})
    assert client.delete(f"{PFAD}/{b['id']}").status_code == 204
    assert client.get(f"{PFAD}/{b['id']}").status_code == 404
    assert client.get(PFAD).json() == []
    ausgaben = client.get("/ausgaben").json()
    assert [(a["id"], a["grundsteuerbescheid_id"], a["bezahlt_am"]) for a in ausgaben] == [
        (alt["id"], None, "2026-02-13"),
    ]
    # Danach lässt sich der Bescheid mit richtigen Daten neu erfassen und der Altbeleg wieder übernehmen.
    neu = post(client, PFAD, {**bescheiddaten(stamm), "auswahl": [{"termin": "2026-02-15", "ausgabe_id": alt["id"]}]})
    assert neu["raten"][0]["ausgabe_id"] == alt["id"]
    assert client.delete(f"{PFAD}/999999").status_code == 404
