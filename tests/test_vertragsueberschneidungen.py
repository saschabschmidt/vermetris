"""Verträge belegen ihre Haupt- und weiteren Einheiten taggenau."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

from app.api.miete import create_mietvertrag
from app.models import Einheit, Immobilie, Mieter, Mietvertrag
from app.schemas import MietvertragCreate


VERTRAEGE = "/miete/vertraege"
PRUEFLISTE = f"{VERTRAEGE}/ueberschneidungen"


@pytest.fixture()
def stamm(db_session):
    objekt = Immobilie(name="TEST-Vertragsprüfung", adresse="TEST-Adresse")
    mieter = Mieter(vorname="TEST-Vorname", nachname="TEST-Nachname")
    einheiten = [Einheit(immobilie=objekt, typ="Wohnung", bezeichnung=f"TEST-Einheit-{i}") for i in range(1, 4)]
    db_session.add_all([mieter, *einheiten])
    db_session.commit()
    return {"einheit_id": einheiten[0].id, "mieter_id": mieter.id}, einheiten[1].id, einheiten[2].id


@pytest.fixture()
def bestandskonflikt(db_session, stamm):
    basis, andere_id, dritte_id = stamm
    alt = Mietvertrag(**basis, startdatum=date(2026, 1, 1), enddatum=date(2026, 7, 15))
    neu = Mietvertrag(**(basis | {"einheit_id": andere_id}), startdatum=date(2026, 7, 1),
                      weitere_einheiten=[db_session.get(Einheit, basis["einheit_id"]), db_session.get(Einheit, dritte_id)])
    db_session.add_all([alt, neu])
    db_session.commit()
    return alt.id, neu.id


def _anlegen(client, daten):
    antwort = client.post(VERTRAEGE, json=daten)
    assert antwort.status_code == 201, antwort.text
    return antwort.json()["id"]


@pytest.mark.parametrize(("beginn", "status"), [("2026-07-01", 201), ("2026-06-30", 422)])
def test_anschluss_und_ein_tag_ueberlappung(client, stamm, beginn, status):
    basis, _, _ = stamm
    alt = _anlegen(client, {**basis, "startdatum": "2026-01-01", "enddatum": "2026-06-30"})
    antwort = client.post(VERTRAEGE, json={**basis, "startdatum": beginn, "enddatum": "2026-12-31"})
    assert antwort.status_code == status, antwort.text
    if status == 422:
        assert antwort.json()["detail"] == f"Die Einheit „TEST-Einheit-1“ ist am 30.06.2026 bereits durch Mietvertrag #{alt} belegt."
        assert [v["id"] for v in client.get(VERTRAEGE).json()] == [alt]
    assert client.get(PRUEFLISTE).json() == []


@pytest.mark.parametrize("zuordnung", ["haupt-weitere", "weitere-haupt", "weitere-weitere"])
def test_weitere_einheiten_belegen_wie_haupteinheiten(client, stamm, zuordnung):
    basis, andere_id, dritte_id = stamm
    erste_id = basis["einheit_id"]
    frueher, spaeter = zuordnung.split("-")
    a = {**basis, "startdatum": "2026-01-01", "enddatum": "2026-06-30"}
    b = {**basis, "startdatum": "2026-03-01", "enddatum": "2026-08-31"}
    if frueher == "weitere":
        a.update(einheit_id=andere_id, weitere_einheit_ids=[erste_id])
    if spaeter == "weitere":
        b.update(einheit_id=dritte_id, weitere_einheit_ids=[erste_id])
    alt = _anlegen(client, a)
    antwort = client.post(VERTRAEGE, json=b)
    assert antwort.status_code == 422, antwort.text
    assert antwort.json()["detail"] == (
        "Die Einheit „TEST-Einheit-1“ ist vom 01.03.2026 bis 30.06.2026 bereits "
        f"durch Mietvertrag #{alt} belegt."
    )


def test_unbefristeter_vertrag_blockiert_spaeteren(client, stamm):
    basis, _, _ = stamm
    alt = _anlegen(client, {**basis, "startdatum": "2026-01-01"})
    antwort = client.post(VERTRAEGE, json={**basis, "startdatum": "2029-01-01"})
    assert antwort.status_code == 422, antwort.text
    assert antwort.json()["detail"] == (
        f"Die Einheit „TEST-Einheit-1“ ist ab 01.01.2029 (unbefristet) bereits durch Mietvertrag #{alt} belegt."
    )


def test_pruefliste_zeigt_bestandskonflikte_einmal_pro_einheit_und_vertragspaar(client, db_session, stamm, bestandskonflikt):
    basis, andere_id, _ = stamm
    alt, neu = bestandskonflikt
    vertrag = db_session.get(Mietvertrag, alt)
    # Auch ein doppelt gespeicherter Bezug zur Haupteinheit zählt nur einmal.
    vertrag.weitere_einheiten = [db_session.get(Einheit, basis["einheit_id"]), db_session.get(Einheit, andere_id)]
    db_session.commit()
    antwort = client.get(PRUEFLISTE)
    assert antwort.status_code == 200, antwort.text
    assert antwort.json() == [
        {"einheit_id": ident, "einheit_bezeichnung": bezeichnung, "vertrag_ids": [alt, neu],
         "von": "2026-07-01", "bis": "2026-07-15"}
        for ident, bezeichnung in [(basis["einheit_id"], "TEST-Einheit-1"), (andere_id, "TEST-Einheit-2")]
    ]


def test_kuendigung_und_unveraenderte_belegung_bei_bestandskonflikt(client, stamm, bestandskonflikt):
    basis, andere_id, dritte_id = stamm
    _, neu = bestandskonflikt
    antwort = client.patch(f"{VERTRAEGE}/{neu}", json={"kuendigung_zum": "2026-12-31", "kuendigung_durch": "mieter"})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["enddatum"] is None
    # Die Vertragsmaske sendet Laufzeitfelder auch bei Änderungen anderer Felder mit.
    antwort = client.patch(f"{VERTRAEGE}/{neu}", json={
        "einheit_id": andere_id, "startdatum": "2026-07-01", "enddatum": None, "kaution": 132,
        "weitere_einheit_ids": [dritte_id, andere_id, basis["einheit_id"], dritte_id],
    })
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["kaution"] == 132
    assert len(client.get(PRUEFLISTE).json()) == 1


def test_ende_vorziehen_loest_bestandskonflikt(client, bestandskonflikt):
    alt, _ = bestandskonflikt
    assert len(client.get(PRUEFLISTE).json()) == 1
    antwort = client.patch(f"{VERTRAEGE}/{alt}", json={"enddatum": "2026-06-30"})
    assert antwort.status_code == 200, antwort.text
    assert antwort.json()["enddatum"] == "2026-06-30"
    assert client.get(PRUEFLISTE).json() == []


@pytest.mark.parametrize("methode", ["PATCH", "PUT"])
def test_aenderung_der_laufzeit_oder_einheiten_kann_keinen_konflikt_erzeugen(client, stamm, methode):
    basis, andere_id, _ = stamm
    alt = _anlegen(client, {**basis, "startdatum": "2026-01-01", "enddatum": "2026-06-30"})
    neu = _anlegen(client, {**basis, "startdatum": "2026-07-01"})
    anderer = _anlegen(client, {**basis, "einheit_id": andere_id, "startdatum": "2026-01-01"})
    for ident, aenderung, konflikt in [
        (alt, {"enddatum": None}, neu),
        (neu, {"startdatum": "2026-06-30"}, alt),
        (anderer, {"einheit_id": basis["einheit_id"]}, alt),
        (anderer, {"weitere_einheit_ids": [basis["einheit_id"]]}, alt),
    ]:
        antwort = client.request(methode, f"{VERTRAEGE}/{ident}", json=aenderung)
        assert antwort.status_code == 422, antwort.text
        assert f"Mietvertrag #{konflikt} belegt" in antwort.json()["detail"]
    assert client.get(PRUEFLISTE).json() == []


def test_gleichzeitige_anlagen_speichern_nur_einen_vertrag(db_session, stamm):
    basis, _, _ = stamm
    payload = MietvertragCreate(**basis, startdatum=date(2026, 1, 1))
    sessions = sessionmaker(bind=db_session.get_bind(), autoflush=False)
    start = Barrier(2, timeout=5)

    def anlegen():
        with sessions() as db:
            start.wait()
            try:
                create_mietvertrag(payload, db)
            except HTTPException as fehler:
                return fehler.status_code
            return 201

    with ThreadPoolExecutor(max_workers=2) as pool:
        ergebnisse = [pool.submit(anlegen) for _ in range(2)]
        assert sorted(f.result() for f in ergebnisse) == [201, 422]
    assert db_session.query(Mietvertrag).count() == 1
