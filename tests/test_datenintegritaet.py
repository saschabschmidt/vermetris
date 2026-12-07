"""Löschschutz und Datenintegrität (Plan-Schritt 1.4).

Löschen mit abhängigen Datensätzen ergibt HTTP 409, und es wird nichts gelöscht.
"""
from datetime import date

from sqlalchemy import text

from app.db import make_engine
from app.models import Einheit, Immobilie, Mieter, Mietvertrag, Zahlung, Forderung
from app.models_extensions import EigentumsAnteil, Eigentuemer


def _immobilie(db, eigentuemer="—"):
    immo = Immobilie(name="Testobjekt", adresse="Testweg 1")
    db.add(immo)
    db.commit()
    db.refresh(immo)
    return immo


def _vertrag(db):
    immo = _immobilie(db)
    einheit = Einheit(immobilie_id=immo.id, typ="Wohnung", flaeche=50.0)
    mieter = Mieter(vorname="Max", nachname="Mustermann")
    db.add_all([einheit, mieter])
    db.commit()
    vertrag = Mietvertrag(einheit_id=einheit.id, mieter_id=mieter.id, startdatum=date(2025, 1, 1), miete_brutto=600.0)
    db.add(vertrag)
    db.commit()
    return immo, einheit, mieter, vertrag


def test_sqlite_fremdschluessel_sind_aktiv(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'fk.sqlite').as_posix()}")
    try:
        with engine.connect() as conn:
            assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
    finally:
        engine.dispose()


def test_immobilie_mit_einheit_wird_nicht_geloescht(client, db_session):
    immo, einheit, _, _ = _vertrag(db_session)
    r = client.delete(f"/immobilien/{immo.id}")
    assert r.status_code == 409
    assert "abhängige" in r.json()["detail"]
    assert db_session.get(Immobilie, immo.id) is not None
    assert db_session.get(Einheit, einheit.id) is not None


def test_immobilie_ohne_abhaengigkeiten_wird_geloescht(client, db_session):
    immo = _immobilie(db_session)
    assert client.delete(f"/immobilien/{immo.id}").status_code == 204
    assert db_session.get(Immobilie, immo.id) is None


def test_mieter_mit_vertrag_wird_nicht_geloescht(client, db_session):
    _, _, mieter, _ = _vertrag(db_session)
    assert client.delete(f"/miete/mieter/{mieter.id}").status_code == 409
    assert db_session.get(Mieter, mieter.id) is not None


def test_vertrag_mit_zahlung_wird_nicht_geloescht(client, db_session):
    _, _, _, vertrag = _vertrag(db_session)
    zahlung = Zahlung(mietvertrag_id=vertrag.id, datum=date(2026, 2, 3), betrag=600.0)
    db_session.add(zahlung)
    db_session.commit()
    assert client.delete(f"/miete/vertraege/{vertrag.id}").status_code == 409
    assert db_session.get(Mietvertrag, vertrag.id) is not None
    assert db_session.get(Zahlung, zahlung.id) is not None


def test_einheit_mit_forderung_wird_nicht_geloescht(client, db_session):
    # Das moderne Mietkonto schützt referenzierte Einheiten.
    _, einheit, _, vertrag = _vertrag(db_session)
    db_session.add(Forderung(
        einheit_id=einheit.id, mietvertrag_id=vertrag.id, monat=date(2026, 2, 1),
        typ="kaltmiete", betrag=600, faellig_am=date(2026, 2, 3),
        von=date(2026, 2, 1), bis=date(2026, 2, 28),
        tage=28, tage_im_monat=28,
    ))
    db_session.commit()
    assert client.delete(f"/einheiten/{einheit.id}").status_code == 409
    assert db_session.get(Einheit, einheit.id) is not None


def test_eigentuemer_mit_anteil_wird_nicht_geloescht(client, db_session):
    immo = _immobilie(db_session)
    einheit = Einheit(immobilie_id=immo.id, typ="Wohnung")
    owner = Eigentuemer(name="Erika")
    db_session.add_all([einheit, owner])
    db_session.commit()
    teil = EigentumsAnteil(einheit_id=einheit.id, eigentuemer_id=owner.id, zaehler=1, nenner=1, gueltig_ab=date(2020, 1, 1))
    db_session.add(teil)
    db_session.commit()
    assert client.delete(f"/eigentum/eigentuemer/{owner.id}").status_code == 409
    db_session.expire_all()
    assert db_session.get(EigentumsAnteil, teil.id) is not None


def test_listen_vertragen_leere_optionale_felder(client, db_session):
    immo = Immobilie(name="Ohne Eigentümerfeld", adresse="Weg 2")
    db_session.add(immo)
    db_session.commit()
    db_session.add(Einheit(immobilie_id=immo.id, typ="Stellplatz", flaeche=None))
    db_session.commit()

    r = client.get("/immobilien/")
    assert r.status_code == 200
    assert r.json()[0]["bundesland"] is None
    assert "eigentuemer" not in r.json()[0]  # Eigentümer stehen nicht mehr am Objekt

    r = client.get("/einheiten/")
    assert r.status_code == 200
    assert r.json()[0]["flaeche"] is None


def test_anlegen_mit_fehlendem_bezug_ergibt_409(client):
    r = client.post("/einheiten/", json={"immobilie_id": 999, "typ": "Wohnung", "flaeche": 40.0})
    assert r.status_code == 409
