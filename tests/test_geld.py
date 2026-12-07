"""Exakte Geldbeträge (Entscheidung 3.6)."""
from datetime import date
from decimal import Decimal

from app.geld import auf_cent
from app.models import Einheit, Immobilie, Mieter, Mietvertrag, Zahlung


def test_auf_cent():
    assert auf_cent(0.1 + 0.2) == Decimal("0.30")
    assert auf_cent(2.675) == Decimal("2.68")  # kaufmännisch, nicht float-Artefakt 2.67
    assert auf_cent("647.6") == Decimal("647.60")
    assert auf_cent(None) is None


def test_datenbank_liefert_decimal_mit_zwei_stellen(db_session):
    immo = Immobilie(name="I", adresse="A")
    db_session.add(immo)
    db_session.commit()
    e = Einheit(immobilie_id=immo.id, typ="Wohnung")
    m = Mieter(vorname="A", nachname="B")
    db_session.add_all([e, m])
    db_session.commit()
    v = Mietvertrag(einheit_id=e.id, mieter_id=m.id, startdatum=date(2026, 1, 1), kaution=1800)
    db_session.add(v)
    db_session.commit()
    db_session.add(Zahlung(mietvertrag_id=v.id, datum=date(2026, 1, 3), betrag=0.1 + 0.2))
    db_session.commit()
    db_session.expire_all()
    assert db_session.query(Zahlung).one().betrag == Decimal("0.30")
    assert db_session.get(Mietvertrag, v.id).kaution == Decimal("1800.00")


def test_api_gibt_betraege_als_zahl_aus(client, db_session):
    # Der Kaufpreis steht nur am Erwerb.
    erwerb = client.post("/erwerbe", json={"datum": "2020-01-01", "kaufpreis": 1234.5})
    assert erwerb.status_code == 201
    assert erwerb.json()["kaufpreis"] == 1234.5
