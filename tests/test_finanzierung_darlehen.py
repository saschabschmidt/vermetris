import pytest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Base, Immobilie
import app.models_extensions  # noqa: F401 (register tables)

from app.crud.finanzierung import (
    create_darlehen,
    list_darlehen,
    create_zinsperiode,
    list_zinsperioden,
    create_sondertilgung,
    list_sondertilgungen,
    update_zinsperiode,
    delete_sondertilgung,
)
from app.schemas import (
    DarlehenCreate,
    ZinsperiodeCreate,
    ZinsperiodeUpdate,
    SondertilgungCreate,
)

@pytest.fixture(scope="function")
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()

def test_darlehen_zinsperioden_sondertilgung_crud(db_session):
    immo = Immobilie(
        name="Testobjekt",
        adresse="Musterstraße 1",
    )
    db_session.add(immo)
    db_session.commit()
    db_session.refresh(immo)

    d = create_darlehen(
        db_session,
        DarlehenCreate(
            immobilie_id=immo.id,
            kreditgeber="Testbank",
            ursprungsbetrag=80000.0,
            restschuld=75000.0,
            zinssatz=3.2,
            laufzeit_beginn=date(2024, 1, 1),
            laufzeitende=None,
            end_zinsbindung=date(2034, 1, 1),
            tilgungsmodalitaet="Annuität",
        ),
    )
    assert d.id is not None
    assert len(list_darlehen(db_session, immobilie_id=immo.id)) == 1

    zp1 = create_zinsperiode(
        db_session,
        ZinsperiodeCreate(
            darlehen_id=d.id,
            beginn=date(2024, 1, 1),
            ende=date(2026, 12, 31),
            zinssatz=3.2,
        ),
    )
    assert zp1.id is not None
    assert len(list_zinsperioden(db_session, d.id)) == 1

    zp1u = update_zinsperiode(db_session, zp1.id, ZinsperiodeUpdate(zinssatz=3.1))
    assert zp1u is not None
    assert zp1u.zinssatz == 3.1

    st1 = create_sondertilgung(
        db_session,
        SondertilgungCreate(
            darlehen_id=d.id,
            datum=date(2025, 6, 1),
            betrag=5000.0,
            quelle="Eigenkapital",
        ),
    )
    assert st1.id is not None
    assert len(list_sondertilgungen(db_session, d.id)) == 1

    assert delete_sondertilgung(db_session, st1.id) is True
    assert len(list_sondertilgungen(db_session, d.id)) == 0



def test_list_darlehen_nach_fachlichem_beginn(db_session):
    """Reihenfolge nach effektiver_beginn (Laufzeitbeginn, sonst frueheste Valuta); ohne Beginndaten ans Ende."""
    from app.models_extensions import Auszahlung

    immo = Immobilie(name="Testobjekt", adresse="Musterstraße 1")
    db_session.add(immo)
    db_session.commit()

    def anlegen(kreditgeber, **kw):
        return create_darlehen(db_session, DarlehenCreate(immobilie_id=immo.id, kreditgeber=kreditgeber,
                                                          ursprungsbetrag=10000.0, **kw))

    spaet = anlegen("Spät", laufzeit_beginn=date(2025, 6, 1))
    ohne = anlegen("Ohne Beginn")
    frueh = anlegen("Früh", laufzeit_beginn=date(2023, 1, 1))
    tranche = anlegen("Tranche")  # kein Laufzeitbeginn, frueheste Valuta 2024-03-01
    db_session.add(Auszahlung(darlehen_id=tranche.id, datum=date(2024, 5, 1), betrag=4000.0))
    db_session.add(Auszahlung(darlehen_id=tranche.id, datum=date(2024, 3, 1), betrag=6000.0))
    gleich = anlegen("Gleichstand", laufzeit_beginn=date(2023, 1, 1))
    db_session.commit()

    reihenfolge = [d.kreditgeber for d in list_darlehen(db_session, immobilie_id=immo.id)]
    assert reihenfolge == ["Früh", "Gleichstand", "Tranche", "Spät", "Ohne Beginn"]
