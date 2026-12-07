"""Alle Router nutzen dieselbe Session-Dependency (app.db.get_db).

Vorher hatten fünf Router eine eigene get_db; der Test-Override griff nur für
/miete, alle anderen Endpunkte hätten im Test die echte Datenbank genutzt.
"""
from datetime import date

from app.models import Darlehen, Einheit, Immobilie
from app.models_extensions import Eigentuemer


def test_alle_router_nutzen_die_gemeinsame_session(client, db_session):
    immo = Immobilie(
        name="Router-Test",
        adresse="Testweg 1",
    )
    db_session.add(immo)
    db_session.commit()
    db_session.refresh(immo)
    db_session.add_all([
        Einheit(immobilie_id=immo.id, typ="wohnung", flaeche=50.0),
        Darlehen(immobilie_id=immo.id, kreditgeber="Testbank", ursprungsbetrag=80000.0, restschuld=70000.0),
        Eigentuemer(name="Erika"),
    ])
    db_session.commit()

    assert [i["name"] for i in client.get("/immobilien/").json()] == ["Router-Test"]
    assert len(client.get("/einheiten/").json()) == 1
    assert len(client.get("/finanzierung/darlehen").json()) == 1
    assert [e["name"] for e in client.get("/eigentum/eigentuemer").json()] == ["Erika"]

    report = client.get(f"/reports/immobilien/{immo.id}/bank")
    assert report.status_code == 200
    assert report.content[:4] == b"%PDF"
