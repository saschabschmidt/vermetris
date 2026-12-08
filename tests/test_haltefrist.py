"""Haltefrist für private Veräußerungsgeschäfte (§ 23 Abs. 1 Satz 1 Nr. 1 EStG) je Erwerb."""
from datetime import date

from app.models import Erwerb
from app.services.haltefrist import frist_ende, haltefrist_fuer_erwerb

HEUTE = date(2026, 6, 15)


def _erwerb(**kwargs) -> Erwerb:
    kwargs.setdefault("datum", date(2020, 5, 10))
    kwargs.setdefault("kaufpreis", 0)
    return Erwerb(**kwargs)


def test_kauf_mit_vertragsdatum():
    e = _erwerb(art="kauf", datum=date(2020, 5, 10), vertragsdatum=date(2020, 3, 15))
    r = haltefrist_fuer_erwerb(e, HEUTE)
    assert r.anschaffung_am == date(2020, 3, 15)
    assert r.quelle == "vertragsdatum"
    assert r.frist_endet_am == date(2030, 3, 15)
    assert r.ausserhalb_ab == date(2030, 3, 16)
    assert r.status == "laeuft"
    assert r.restmonate == 45  # 2026-06-15 bis 2030-03-15: 45 volle Monate
    assert any("keine Steuerberatung" in h for h in r.hinweise)


def test_kauf_ohne_vertragsdatum_vorlaeufig_nach_erwerbsdatum():
    e = _erwerb(art="kauf", datum=date(2020, 5, 10), vertragsdatum=None)
    r = haltefrist_fuer_erwerb(e, HEUTE)
    assert r.anschaffung_am == date(2020, 5, 10)
    assert r.quelle == "erwerbsdatum"
    assert r.frist_endet_am == date(2030, 5, 10)
    assert r.status == "laeuft"
    assert any("Beurkundungsdatum fehlt, vorläufig nach Erwerbsdatum berechnet" in h for h in r.hinweise)


def test_erbschaft_mit_vorgaenger_anschaffung():
    e = _erwerb(art="erbschaft", vorgaenger_anschaffung_am=date(2010, 1, 2))
    r = haltefrist_fuer_erwerb(e, HEUTE)
    assert r.anschaffung_am == date(2010, 1, 2)
    assert r.quelle == "vorgaenger"
    assert r.frist_endet_am == date(2020, 1, 2)
    assert r.status == "abgelaufen"
    assert r.restmonate == 0


def test_schenkung_ohne_vorgaenger_anschaffung():
    e = _erwerb(art="schenkung", vorgaenger_anschaffung_am=None)
    r = haltefrist_fuer_erwerb(e, HEUTE)
    assert r.anschaffung_am is None
    assert r.quelle == "keine"
    assert r.frist_endet_am is None and r.ausserhalb_ab is None
    assert r.status == "unbekannt"
    assert r.restmonate is None
    assert any("Anschaffungsdatum des Rechtsvorgängers fehlt" in h for h in r.hinweise)


def test_neubau_mit_vertragsdatum():
    e = _erwerb(art="neubau", datum=date(2024, 8, 1), vertragsdatum=date(2023, 11, 30))
    r = haltefrist_fuer_erwerb(e, HEUTE)
    assert r.anschaffung_am == date(2023, 11, 30)
    assert r.quelle == "vertragsdatum"
    assert r.frist_endet_am == date(2033, 11, 30)
    assert r.status == "laeuft"


def test_neubau_ohne_datum():
    e = _erwerb(art="neubau", vertragsdatum=None)
    r = haltefrist_fuer_erwerb(e, HEUTE)
    assert r.status == "unbekannt"
    assert r.quelle == "keine"
    assert any("Bei Neubau zählt die Anschaffung des Grundstücks; Datum fehlt" in h for h in r.hinweise)


def test_unbekannte_art_wie_datum_fehlt():
    e = _erwerb(art="sonstiges")
    r = haltefrist_fuer_erwerb(e, HEUTE)
    assert r.status == "unbekannt"
    assert r.quelle == "keine"
    assert any("Anschaffungsdatum fehlt" in h for h in r.hinweise)


def test_frist_ende_regulaer_und_schaltjahr():
    assert frist_ende(date(2016, 3, 15)) == date(2026, 3, 15)
    assert frist_ende(date(2016, 2, 29)) == date(2026, 2, 28)  # 29.02. gibt es 2026 nicht
    assert frist_ende(date(2020, 2, 29)) == date(2030, 2, 28)
    assert frist_ende(date(2016, 12, 31)) == date(2026, 12, 31)


def test_fristende_am_stichtag_selbst_noch_laeuft_folgetag_abgelaufen():
    e = _erwerb(art="kauf", datum=date(2016, 3, 15), vertragsdatum=date(2016, 3, 15))
    r = haltefrist_fuer_erwerb(e, date(2026, 3, 15))
    assert r.frist_endet_am == date(2026, 3, 15)
    assert r.status == "laeuft"
    assert r.restmonate == 0
    r2 = haltefrist_fuer_erwerb(e, date(2026, 3, 16))
    assert r2.ausserhalb_ab == date(2026, 3, 16)
    assert r2.status == "abgelaufen"
    assert r2.restmonate == 0


def test_restmonate_volle_monate():
    e = _erwerb(art="kauf", datum=date(2016, 3, 15), vertragsdatum=date(2016, 3, 15))
    assert haltefrist_fuer_erwerb(e, date(2025, 3, 15)).restmonate == 12
    assert haltefrist_fuer_erwerb(e, date(2025, 3, 16)).restmonate == 11
    assert haltefrist_fuer_erwerb(e, date(2025, 1, 15)).restmonate == 14


def test_api_erwerb_haltefrist(client):
    r = client.post("/immobilien/", json={"name": "TEST-Haus", "adresse": "TEST-Str. 1"})
    assert r.status_code == 201, r.text
    objekt = r.json()["id"]
    r = client.post("/einheiten/", json={"immobilie_id": objekt, "typ": "Wohnung", "bezeichnung": "TEST-WE 1"})
    assert r.status_code == 201, r.text
    einheit = r.json()["id"]
    r = client.post("/erwerbe", json={"datum": "2016-03-20", "vertragsdatum": "2016-03-15", "kaufpreis": 100000,
                                      "einheit_ids": [einheit]})
    assert r.status_code == 201, r.text
    hf = r.json()["haltefrist"]
    assert hf["anschaffung_am"] == "2016-03-15"
    assert hf["quelle"] == "vertragsdatum"
    assert hf["frist_endet_am"] == "2026-03-15"
    assert hf["ausserhalb_ab"] == "2026-03-16"
    assert hf["status"] in ("laeuft", "abgelaufen")  # abhängig vom echten heutigen Datum
    assert hf["restmonate"] is not None
    assert any("keine Steuerberatung" in h for h in hf["hinweise"])

    r = client.get(f"/erwerbe/{r.json()['id']}")
    assert r.status_code == 200
    assert r.json()["haltefrist"]["frist_endet_am"] == "2026-03-15"

    r = client.post("/erwerbe", json={"datum": "2024-01-10", "art": "erbschaft", "kaufpreis": 0})
    assert r.status_code == 201, r.text
    hf = client.get(f"/erwerbe/{r.json()['id']}").json()["haltefrist"]
    assert hf["status"] == "unbekannt"
    assert hf["quelle"] == "keine"
    assert any("Rechtsvorgängers fehlt" in h for h in hf["hinweise"])
