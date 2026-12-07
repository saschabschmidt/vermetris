from datetime import date
from app.models import Immobilie, Einheit, Mieter, Mietvertrag
from app.models_extensions import Mietkondition


def test_create_mietkondition(db_session):
    immo = Immobilie(
        name="Test",
        adresse="Teststraße 1",
    )
    db_session.add(immo)
    db_session.commit()
    db_session.refresh(immo)

    einheit = Einheit(
        immobilie_id=immo.id,
        typ="Wohnung",
        flaeche=50,
        zimmeranzahl=2,
    )
    db_session.add(einheit)
    db_session.commit()
    db_session.refresh(einheit)

    mieter = Mieter(vorname="Max", nachname="Mustermann")
    db_session.add(mieter)
    db_session.commit()
    db_session.refresh(mieter)

    mv = Mietvertrag(
        einheit_id=einheit.id,
        mieter_id=mieter.id,
        startdatum=date(2022, 1, 1),
        miete_brutto=600,
    )
    db_session.add(mv)
    db_session.commit()
    db_session.refresh(mv)

    kond = Mietkondition(
        mietvertrag_id=mv.id,
        gueltig_ab=date(2022, 1, 1),
        kaltmiete=500,
        nk_vorauszahlung=100,
    )
    db_session.add(kond)
    db_session.commit()

    result = db_session.query(Mietkondition).all()
    assert len(result) == 1
    assert result[0].kaltmiete == 500
