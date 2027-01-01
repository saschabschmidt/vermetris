"""Portfolio-Kennzahlen für die Startseite."""
from datetime import date

from app.models import Darlehen, Einheit, Erwerb, Immobilie


def test_leeres_portfolio(client):
    r = client.get("/finanzierung/kpis/portfolio")
    assert r.status_code == 200
    assert r.json()["portfolio"] == {"summe_ursprungsdarlehen": 0.0, "restschuld": 0.0, "wert_basis_summe": 0.0, "ltv": None, "ltv_basis_summe": None, "ltv_quelle": None, "objekte": 0}
    assert r.json()["pro_objekt"] == []


def test_ltv_je_objekt_und_gesamt(client, db_session):
    a = Immobilie(name="A", adresse="A")
    b = Immobilie(name="B", adresse="B")
    db_session.add_all([a, b])
    db_session.commit()
    # Kaufpreise stehen nur am Erwerb
    for objekt, preis in ((a, 400000.0), (b, 100000.0)):
        erwerb = Erwerb(datum=date(2020, 1, 1), kaufpreis=preis)
        db_session.add(erwerb)
        db_session.flush()
        db_session.add(Einheit(immobilie_id=objekt.id, typ="Wohnung", erwerb_id=erwerb.id))
    db_session.commit()
    db_session.add(Darlehen(immobilie_id=a.id, kreditgeber="Bank", ursprungsbetrag=300000.0, restschuld=200000.0))
    db_session.commit()
    daten = client.get("/finanzierung/kpis/portfolio").json()
    assert daten["portfolio"]["restschuld"] == 200000.0
    assert daten["portfolio"]["ltv"] == 0.4
    je = {o["immobilie_name"]: o for o in daten["pro_objekt"]}
    assert je["A"]["ltv"] == 0.5
    assert je["B"]["ltv"] == 0.0


def test_kaeufe_werden_fuer_alle_objekte_nur_einmal_geladen(client, db_session):
    """Die Startseite wartet auf diese Kennzahlen; früher lud jedes Objekt alle Erwerbe erneut."""
    from sqlalchemy import event

    for i in range(4):
        objekt = Immobilie(name=f"TEST-Menge {i}", adresse="TEST-Weg 1")
        erwerb = Erwerb(datum=date(2020, 1, 1), kaufpreis=100000.0)
        db_session.add_all([objekt, erwerb])
        db_session.flush()
        db_session.add(Einheit(immobilie_id=objekt.id, typ="Wohnung", erwerb_id=erwerb.id))
    db_session.commit()
    abfragen: list[str] = []

    def vor_cursor(_conn, _cursor, statement, *_args, **_kwargs):
        if "FROM erwerbe" in statement:
            abfragen.append(statement)

    bind = db_session.get_bind()
    event.listen(bind, "before_cursor_execute", vor_cursor)
    try:
        daten = client.get("/finanzierung/kpis/portfolio").json()
    finally:
        event.remove(bind, "before_cursor_execute", vor_cursor)
    assert daten["portfolio"]["wert_basis_summe"] == 400000.0
    assert len(abfragen) == 1
