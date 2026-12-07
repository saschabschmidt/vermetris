"""GET ist idempotent und hat keine persistenten Seiteneffekte."""
from datetime import date

from app.models import Forderung, Mietvertrag


def _setup(client):
    o = client.post("/immobilien/", json={"name": "Haus", "adresse": "A"}).json()["id"]
    e = client.post("/einheiten/", json={"immobilie_id": o, "typ": "Wohnung", "bezeichnung": "WE1"}).json()["id"]
    m = client.post("/miete/mieter", json={"vorname": "A", "nachname": "B"}).json()["id"]
    v = client.post("/miete/vertraege", json={
        "einheit_id": e, "mieter_id": m, "startdatum": "2025-01-01",
        "erste_kondition": {"kaltmiete": 1000}
    }).json()["id"]
    return v


def test_get_veraendert_kein_soll_und_post_ist_idempotent(client, db_session):
    v = _setup(client)
    erster = db_session.query(Forderung).filter_by(mietvertrag_id=v).count()
    assert erster > 0
    for _ in range(2):
        assert client.get(f"/miete/vertraege/{v}/mietkonto").status_code == 200
        assert client.get("/miete/uebersicht", params={"jahr": 2025, "monat": 1}).status_code == 200
        assert db_session.query(Forderung).filter_by(mietvertrag_id=v).count() == erster
    for _ in range(2):
        r = client.post(f"/miete/vertraege/{v}/sollstellung", params={"bis_monat": "2025-12-01"})
        assert r.status_code == 200, r.text
    assert db_session.query(Forderung).filter_by(mietvertrag_id=v).count() == erster


def test_get_zeigt_abgleichhinweis_aber_schreibt_nichts(client, db_session):
    v = _setup(client)
    vertrag = db_session.get(Mietvertrag, v)
    for f in list(vertrag.forderungen):
        if f.monat == date(2025, 1, 1):
            # Testdaten absichtlich inkonsistent machen: Forderung entfernen.
            assert not f.zuordnungen
            vertrag.forderungen.remove(f)
            db_session.delete(f)
    db_session.commit()
    vorher = db_session.query(Forderung).filter_by(mietvertrag_id=v).count()
    konto = client.get(f"/miete/vertraege/{v}/mietkonto")
    assert konto.status_code == 200
    assert db_session.query(Forderung).filter_by(mietvertrag_id=v).count() == vorher
    u = client.get("/miete/uebersicht", params={"jahr": 2025, "monat": 1})
    assert u.status_code == 200 and any("nicht synchronisiert" in h for h in u.json()["zeilen"][0]["hinweise"])
    assert db_session.query(Forderung).filter_by(mietvertrag_id=v).count() == vorher
    assert client.post(f"/miete/vertraege/{v}/sollstellung").status_code == 200
    assert db_session.query(Forderung).filter_by(mietvertrag_id=v).count() > vorher
