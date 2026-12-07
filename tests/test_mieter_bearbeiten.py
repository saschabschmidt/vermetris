"""Mieterdaten bearbeiten: PATCH /miete/mieter/{id} validiert wie das Anlegen (getrimmt, nicht leer,
sonst 422) und vermerkt Namensänderungen als Sicherheitsereignis im Audit-Protokoll."""
from app.models import Mieter
from app.models_extensions import AuditEreignis


def _mieter(db_session, vorname="TEST-Erika", nachname="TEST-Mustermann") -> Mieter:
    m = Mieter(vorname=vorname, nachname=nachname, kontakt_daten="TEST-Alt@example.org")
    db_session.add(m)
    db_session.commit()
    return m


def test_namensaenderung_mit_audit_ereignis(client, db_session):
    m = _mieter(db_session)
    r = client.patch(f"/miete/mieter/{m.id}", json={"nachname": "TEST-Neuverheiratet"})
    assert r.status_code == 200, r.text
    assert r.json()["vorname"] == "TEST-Erika"
    assert r.json()["nachname"] == "TEST-Neuverheiratet"
    assert r.json()["kontakt_daten"] == "TEST-Alt@example.org"
    g = client.get("/miete/mieter", params={"limit": 1000}).json()
    assert next(x for x in g if x["id"] == m.id)["nachname"] == "TEST-Neuverheiratet"

    ereignisse = db_session.query(AuditEreignis).filter_by(aktion="mieter_name_geaendert").all()
    assert len(ereignisse) == 1
    e = ereignisse[0]
    assert e.quelle == "mieter"
    assert e.quelle_id == m.id
    assert e.akteur_benutzer_id is not None
    assert "TEST-Erika TEST-Mustermann" in e.begruendung
    assert "TEST-Erika TEST-Neuverheiratet" in e.begruendung


def test_leerer_name_wird_mit_422_abgewiesen(client, db_session):
    m = _mieter(db_session)
    for payload in ({"vorname": "   "}, {"nachname": ""}, {"vorname": "", "nachname": "  "}):
        r = client.patch(f"/miete/mieter/{m.id}", json=payload)
        assert r.status_code == 422, (payload, r.text)
    assert db_session.get(Mieter, m.id).vorname == "TEST-Erika"
    assert db_session.get(Mieter, m.id).nachname == "TEST-Mustermann"
    assert db_session.query(AuditEreignis).filter_by(aktion="mieter_name_geaendert").count() == 0


def test_namen_werden_getrimmt(client, db_session):
    m = _mieter(db_session)
    r = client.patch(f"/miete/mieter/{m.id}", json={"vorname": "  TEST-Erika  ", "nachname": " TEST-Mustermann-Zweit "})
    assert r.status_code == 200, r.text
    assert r.json()["vorname"] == "TEST-Erika"
    assert r.json()["nachname"] == "TEST-Mustermann-Zweit"


def test_kontakt_aendern_ohne_namensaenderung_kein_audit(client, db_session):
    m = _mieter(db_session)
    r = client.patch(f"/miete/mieter/{m.id}", json={"kontakt_daten": "TEST-Neu@example.org"})
    assert r.status_code == 200, r.text
    assert r.json()["kontakt_daten"] == "TEST-Neu@example.org"
    assert db_session.query(AuditEreignis).filter_by(aktion="mieter_name_geaendert").count() == 0


def test_unbekannter_mieter_404(client, db_session):
    r = client.patch("/miete/mieter/999999", json={"nachname": "TEST-X"})
    assert r.status_code == 404
