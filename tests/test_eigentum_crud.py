from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Base, Immobilie
from app.crud.eigentum import (
    get_eigentuemer, get_eigentuemer_by_id,
    create_eigentuemer, update_eigentuemer, remove_eigentuemer,
)
from app.schemas import EigentuemerCreate, EigentuemerUpdate


def make_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal()


def test_eigentuemer_crud():
    session = make_session()
    try:
        # create
        owner = create_eigentuemer(session, EigentuemerCreate(name="Max", typ="natuerliche_person"))
        assert owner.id is not None
        # read
        all_owners = get_eigentuemer(session)
        assert len(all_owners) == 1
        fetched = get_eigentuemer_by_id(session, owner.id)
        assert fetched is not None and fetched.name == "Max"
        # update
        updated = update_eigentuemer(session, fetched, EigentuemerUpdate(kontakt="max@example.com"))
        assert updated.kontakt == "max@example.com"
        # delete
        remove_eigentuemer(session, updated)
        assert get_eigentuemer_by_id(session, owner.id) is None
    finally:
        session.close()
