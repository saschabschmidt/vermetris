"""Vertragsparteien: mieter_id-Property sowie parteien_am/namen_am (Abnahmefall 2)."""
from datetime import date, timedelta

from app.models import Einheit, Immobilie, Mieter, Mietvertrag, MietvertragPartei
from app.services import vertragsparteien


def _einheit(db_session) -> Einheit:
    immo = Immobilie(name="TEST-Haus WG", adresse="TEST-Straße 1")
    db_session.add(immo)
    db_session.commit()
    einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", bezeichnung="TEST-WE 1")
    db_session.add(einheit)
    db_session.commit()
    return einheit


def _mieter(db_session, nachname: str) -> Mieter:
    m = Mieter(vorname="TEST-Vorname", nachname=nachname)
    db_session.add(m)
    db_session.commit()
    return m


def _vertrag(db_session, parteien, startdatum=date(2026, 1, 1), enddatum=None) -> Mietvertrag:
    einheit = _einheit(db_session)
    vertrag = Mietvertrag(einheit_id=einheit.id, startdatum=startdatum, enddatum=enddatum)
    for reihenfolge, (mieter_id, eintritt, austritt) in enumerate(parteien, start=1):
        vertrag.parteien.append(MietvertragPartei(
            mieter_id=mieter_id, reihenfolge=reihenfolge, eintritt=eintritt, austritt=austritt,
        ))
    db_session.add(vertrag)
    db_session.commit()
    return vertrag


def test_setter_legt_partei_mit_reihenfolge_1_an(db_session):
    einheit = _einheit(db_session)
    anna = _mieter(db_session, "TEST-Muster")
    vertrag = Mietvertrag(einheit_id=einheit.id, mieter_id=anna.id, startdatum=date(2026, 1, 1))
    db_session.add(vertrag)
    db_session.commit()
    assert vertrag.mieter_id == anna.id
    assert [(p.mieter_id, p.reihenfolge, p.eintritt, p.austritt) for p in vertrag.parteien] == [(anna.id, 1, None, None)]
    assert vertrag.mieter.nachname == "TEST-Muster"


def test_setter_ersetzt_bestehende_partei_1(db_session):
    einheit = _einheit(db_session)
    anna = _mieter(db_session, "TEST-Muster")
    ben = _mieter(db_session, "TEST-Beispiel")
    vertrag = Mietvertrag(einheit_id=einheit.id, mieter_id=anna.id, startdatum=date(2026, 1, 1))
    db_session.add(vertrag)
    db_session.commit()
    vertrag.mieter_id = ben.id
    db_session.commit()
    assert vertrag.mieter_id == ben.id
    assert [(p.mieter_id, p.reihenfolge) for p in vertrag.parteien] == [(ben.id, 1)]


def test_getter_nimmt_erste_heute_beteiligte_partei(db_session):
    alt = _mieter(db_session, "TEST-Alt")
    neu = _mieter(db_session, "TEST-Neu")
    heute = date.today()
    vertrag = _vertrag(db_session, [
        (alt.id, None, heute - timedelta(days=1)),
        (neu.id, heute, None),
    ])
    assert vertrag.mieter_id == neu.id
    assert vertrag.mieter.nachname == "TEST-Neu"


def test_getter_fallback_erste_in_reihenfolge_wenn_niemand_heute_beteiligt(db_session):
    a = _mieter(db_session, "TEST-A")
    b = _mieter(db_session, "TEST-B")
    heute = date.today()
    vertrag = _vertrag(db_session, [
        (a.id, None, heute - timedelta(days=2)),
        (b.id, None, heute - timedelta(days=1)),
    ])
    assert vertrag.mieter_id == a.id


def test_parteien_am_und_namen_am_wg_wechsel_fall_2(db_session):
    a = _mieter(db_session, "TEST-A")
    b = _mieter(db_session, "TEST-B")
    c = _mieter(db_session, "TEST-C")
    d = _mieter(db_session, "TEST-D")
    vertrag = _vertrag(db_session, [
        (a.id, None, None),
        (b.id, None, None),
        (c.id, None, date(2026, 6, 30)),
        (d.id, date(2026, 7, 1), None),
    ], enddatum=date(2026, 12, 31))
    assert [p.mieter.nachname for p in vertragsparteien.parteien_am(vertrag, date(2026, 3, 31))] == ["TEST-A", "TEST-B", "TEST-C"]
    # namen_am liefert Vollnamen (Fachentscheidung 02.12.2026)
    assert vertragsparteien.namen_am(vertrag, date(2026, 3, 31)) == "TEST-Vorname TEST-A / TEST-Vorname TEST-B / TEST-Vorname TEST-C"
    assert [p.mieter.nachname for p in vertragsparteien.parteien_am(vertrag, date(2026, 6, 30))] == ["TEST-A", "TEST-B", "TEST-C"]
    assert [p.mieter.nachname for p in vertragsparteien.parteien_am(vertrag, date(2026, 7, 1))] == ["TEST-A", "TEST-B", "TEST-D"]
    assert vertragsparteien.namen_am(vertrag, date(2026, 7, 31)) == "TEST-Vorname TEST-A / TEST-Vorname TEST-B / TEST-Vorname TEST-D"


def test_vertrags_api_antwort_enthaelt_parteien(client, db_session):
    einheit = _einheit(db_session)
    anna = _mieter(db_session, "TEST-Muster")
    r = client.post("/miete/vertraege", json={"einheit_id": einheit.id, "mieter_id": anna.id, "startdatum": "2026-01-01"})
    assert r.status_code == 201, r.text
    daten = r.json()
    assert daten["mieter_id"] == anna.id
    assert [(p["mieter_id"], p["name"], p["reihenfolge"], p["eintritt"], p["austritt"],
             p["eintritt_dokument_id"], p["eintritt_notiz"], p["austritt_dokument_id"], p["austritt_notiz"])
            for p in daten["parteien"]] == [
        (anna.id, "TEST-Vorname TEST-Muster", 1, None, None, None, None, None, None),
    ]
    g = client.get(f"/miete/vertraege/{daten['id']}").json()
    assert g["mieter_id"] == anna.id
    assert [p["mieter_id"] for p in g["parteien"]] == [anna.id]
