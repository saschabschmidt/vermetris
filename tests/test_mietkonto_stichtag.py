"""Mietkonto geführt ab (Stichtag), Anfangssaldo und Nachtragen der Historie."""
from datetime import date

import pytest

from app.models import Einheit, Forderung, Immobilie, Mieter, Zahlung


@pytest.fixture()
def stamm(db_session):
    immo = Immobilie(name="Lindenhof 12", adresse="Lindenhof 12", bundesland="NW")
    db_session.add(immo)
    db_session.commit()
    einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="WE 1")
    mieter = Mieter(vorname="M.", nachname="TEST-Becker")
    db_session.add_all([einheit, mieter])
    db_session.commit()
    return {"einheit_id": einheit.id, "mieter_id": mieter.id}


def _vertrag(client, stamm, **extra):
    r = client.post("/miete/vertraege", json={**stamm, "startdatum": "2019-01-01", "erste_kondition": {"kaltmiete": 500}, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _konto(client, vid):
    r = client.get(f"/miete/vertraege/{vid}/mietkonto")
    assert r.status_code == 200, r.text
    return r.json()


def _uebersicht(client, jahr, monat):
    assert client.post("/miete/sollstellungen", params={"bis_monat": f"{jahr}-{monat:02d}-01"}).status_code == 200
    r = client.get("/miete/uebersicht", params={"jahr": jahr, "monat": monat})
    assert r.status_code == 200, r.text
    return r.json()


def test_ohne_stichtag_volle_historie(client, stamm):
    v = _vertrag(client, stamm)
    assert v["konto_ab"] is None and v["anfangssaldo"] is None
    k = _konto(client, v["id"])
    assert min(f["monat"] for f in k["forderungen"]) == "2019-01-01"
    assert not any(f["typ"] == "anfangssaldo" for f in k["forderungen"])


def test_stichtag_mit_rueckstand(client, stamm):
    v = _vertrag(client, stamm, konto_ab="2026-01-15", anfangssaldo=1200, anfangssaldo_kommentar="laut Altakte")
    assert v["konto_ab"] == "2026-01-01"  # auf den Monatsersten normalisiert
    assert v["anfangssaldo"] == 1200.0
    k = _konto(client, v["id"])
    assert k["konto_ab"] == "2026-01-01" and k["anfangssaldo"] == 1200.0
    miete = [f for f in k["forderungen"] if f["typ"] == "kaltmiete"]
    assert min(f["monat"] for f in miete) == "2026-01-01"
    saldo = [f for f in k["forderungen"] if f["typ"] == "anfangssaldo"]
    assert len(saldo) == 1
    assert (saldo[0]["monat"], saldo[0]["faellig_am"], saldo[0]["betrag"]) == ("2025-12-01", "2025-12-31", 1200.0)
    assert not k["hinweise"]


def test_uebersicht_vor_und_nach_stichtag(client, stamm):
    v = _vertrag(client, stamm, konto_ab="2026-01-01", anfangssaldo=1200)
    dez = _uebersicht(client, 2025, 12)
    assert all(z["mietvertrag_id"] != v["id"] for z in dez["zeilen"])
    feb = next(z for z in _uebersicht(client, 2026, 2)["zeilen"] if z["mietvertrag_id"] == v["id"])
    assert feb["rueckstand"] == 1700.0  # Anfangssaldo + Januar
    assert feb["rueckstand_seit"] == "2025-12-01"


def test_anfangsguthaben_tilgt_ohne_einnahme(client, stamm):
    v = _vertrag(client, stamm, konto_ab="2026-01-01", anfangssaldo=-300)
    k = _konto(client, v["id"])
    assert not any(f["typ"] == "anfangssaldo" for f in k["forderungen"])
    gut = [z for z in k["zahlungen"] if z["art"] == "anfangsguthaben"]
    assert len(gut) == 1 and gut[0]["betrag"] == 300.0 and gut[0]["datum"] == "2025-12-31"
    assert k["summen"]["guthaben"] == 300.0
    # per Vorschlag auf die älteste Forderung (Januar 2026) zuordnen
    vorschlag = client.get(f"/miete/zahlungen/{gut[0]['id']}/vorschlag").json()
    assert vorschlag[0]["monat"] == "2026-01-01"
    ok = client.post(f"/miete/zahlungen/{gut[0]['id']}/zuordnungen", params={"methode": "vorschlag"},
                     json=[{"forderung_id": x["forderung_id"], "betrag": x["betrag"]} for x in vorschlag])
    assert ok.status_code == 201, ok.text
    # kein Geldfluss im Buchungsjournal
    journal = client.get("/buchungen", params={"von": "2025-01-01", "bis": "2026-12-31"}).json()
    assert not any(b["quelle"] == "zahlung" and b["quelle_id"] == gut[0]["id"] for b in journal)


def test_historie_nachtragen(client, db_session, stamm):
    v = _vertrag(client, stamm, konto_ab="2026-01-01", anfangssaldo=1200)
    r = client.patch(f"/miete/vertraege/{v['id']}", json={"konto_ab": None, "anfangssaldo": None})
    assert r.status_code == 200, r.text
    assert r.json()["konto_ab"] is None and r.json()["anfangssaldo"] is None
    k = _konto(client, v["id"])
    assert min(f["monat"] for f in k["forderungen"]) == "2019-01-01"
    assert db_session.query(Forderung).filter(Forderung.typ == "anfangssaldo").count() == 0


def test_stichtag_vorverlegen_verschiebt_saldo(client, stamm):
    v = _vertrag(client, stamm, konto_ab="2026-01-01", anfangssaldo=1200)
    r = client.patch(f"/miete/vertraege/{v['id']}", json={"konto_ab": "2025-01-01", "anfangssaldo": 0})
    assert r.status_code == 200, r.text
    k = _konto(client, v["id"])
    miete = [f for f in k["forderungen"] if f["typ"] == "kaltmiete"]
    assert min(f["monat"] for f in miete) == "2025-01-01"
    assert not any(f["typ"] == "anfangssaldo" for f in k["forderungen"])


def test_zugeordneter_saldo_wird_nicht_still_geaendert(client, stamm):
    v = _vertrag(client, stamm, konto_ab="2026-01-01", anfangssaldo=1200)
    saldo = next(f for f in _konto(client, v["id"])["forderungen"] if f["typ"] == "anfangssaldo")
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": v["id"], "datum": "2026-02-01", "betrag": 1200, "art": "miete",
                                              "zuordnungen": [{"forderung_id": saldo["id"], "betrag": 1200}]})
    assert r.status_code == 201, r.text
    r = client.patch(f"/miete/vertraege/{v['id']}", json={"anfangssaldo": 1000})
    assert r.status_code == 409
    assert client.get(f"/miete/vertraege/{v['id']}").json()["anfangssaldo"] == 1200.0


@pytest.mark.parametrize("extra", [
    {"anfangssaldo": 100},  # Saldo ohne Stichtag
    {"konto_ab": "2019-01-01", "anfangssaldo": 100},  # Stichtag im ersten Vertragsmonat
    {"enddatum": "2024-12-31", "konto_ab": "2025-06-01"},  # Stichtag nach Vertragsende
])
def test_ungueltige_stichtage(client, db_session, stamm, extra):
    r = client.post("/miete/vertraege", json={**stamm, "startdatum": "2019-01-01", "erste_kondition": {"kaltmiete": 500}, **extra})
    assert r.status_code == 422, r.text


def test_anfangsguthaben_nur_ueber_vertrag(client, db_session, stamm):
    v = _vertrag(client, stamm, konto_ab="2026-01-01", anfangssaldo=-300)
    r = client.post("/miete/zahlungen", json={"mietvertrag_id": v["id"], "datum": "2026-02-01", "betrag": 10, "art": "anfangsguthaben"})
    assert r.status_code == 422
    gut = db_session.query(Zahlung).filter(Zahlung.art == "anfangsguthaben").one()
    assert client.post(f"/miete/zahlungen/{gut.id}/stornieren", json={"grund": "versehentlich"}).status_code == 409
    assert client.delete(f"/miete/zahlungen/{gut.id}").status_code == 409
    assert client.patch(f"/miete/zahlungen/{gut.id}", json={"betrag": 1}).status_code == 409
