import pytest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Base, Immobilie
from app.crud.immobilie import (
    get_immobilien,
    get_immobilie,
    create_immobilie,
    update_immobilie,
    remove_immobilie,
)
from app.schemas import ImmobilieCreate, ImmobilieUpdate

# Fixture: In-Memory-Datenbank und Session
@ pytest.fixture(scope="function")
def db_session():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=engine
    )
    # Tabellen anlegen
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()

# Test: Erstellen und Abrufen einer Immobilie
def test_create_and_get_immobilie(db_session):
    payload = ImmobilieCreate(
        name="Testobjekt",
        adresse="Musterstraße 1"
    )
    created = create_immobilie(db_session, payload)
    assert created.id is not None
    assert created.name == "Testobjekt"

    all_objs = get_immobilien(db_session)
    assert len(all_objs) == 1

    fetched = get_immobilie(db_session, created.id)
    assert fetched.id == created.id
    assert fetched.adresse == "Musterstraße 1"

# Test: Update einer Immobilie
def test_update_immobilie(db_session):
    # Ein Objekt anlegen
    payload = ImmobilieCreate(
        name="UpdateTest",
        adresse="Altweg 2"
    )
    obj = create_immobilie(db_session, payload)

    # Update-Daten definieren
    update_data = ImmobilieUpdate(
        name="NeuTest",
        bundesland="BY"
    )
    updated = update_immobilie(db_session, obj, update_data)
    assert updated.name == "NeuTest"
    assert updated.bundesland == "BY"

# Test: Löschen einer Immobilie
def test_remove_immobilie(db_session):
    payload = ImmobilieCreate(
        name="RemoveTest",
        adresse="Testweg 3"
    )
    obj = create_immobilie(db_session, payload)
    # Sicherstellen, dass Objekt existiert
    assert get_immobilie(db_session, obj.id) is not None

    # Löschen
    remove_immobilie(db_session, obj)
    assert get_immobilie(db_session, obj.id) is None

