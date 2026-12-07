from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Base, Immobilie
from app.models_extensions import (
    Eigentuemer,
    EigentumsAnteil,
    Bewertung,
    Buchung,
    Dokument,
)


def make_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal()


def test_owner_and_participation():
    session = make_session()
    try:
        immo = Immobilie(
            name="Testhaus",
            adresse="Musterweg 1",
        )
        session.add(immo)

        owner = Eigentuemer(name="Max Mustermann", typ="natuerliche_person")
        session.add(owner)
        session.flush()

        from app.models import Einheit

        session.flush()
        einheit = Einheit(immobilie_id=immo.id, typ="Wohnung")
        session.add(einheit)
        session.flush()
        part = EigentumsAnteil(
            einheit_id=einheit.id,
            eigentuemer_id=owner.id,
            zaehler=1,
            nenner=1,
            gueltig_ab=date(2024, 1, 1),
            gueltig_bis=None,
        )
        session.add(part)
        session.commit()

        # Reload and assert
        db_owner = session.query(Eigentuemer).first()
        assert db_owner is not None
        assert len(db_owner.anteile) == 1
        assert (db_owner.anteile[0].zaehler, db_owner.anteile[0].nenner) == (1, 1)
    finally:
        session.close()


def test_bewertung_and_buchung():
    session = make_session()
    try:
        immo = Immobilie(
            name="Wertobjekt",
            adresse="Wertstraße 2",
        )
        session.add(immo)
        session.flush()

        # Bewertung anlegen (Wertentwicklung)
        bew = Bewertung(
            immobilie_id=immo.id,
            datum=date(2025, 1, 1),
            methode="gutachten",
            betrag=235000.0,
            quelle="Sachverständigenbüro",
            notizen="Erstbewertung",
        )
        session.add(bew)

        # Beispiel-Beleg + Buchung (Ausgabe)
        doc = Dokument(
            objekt_typ="immobilie",
            objekt_id=immo.id,
            kategorie="rechnung",
            dateiname="rechnung_maler.pdf",
            pfad="/files/rechnung_maler.pdf",
        )
        session.add(doc)
        session.flush()

        buch = Buchung(
            immobilie_id=immo.id,
            einheit_id=None,
            datum=date(2025, 2, 1),
            betrag=-1500.0,
            typ="ausgabe",
            kategorie="renovierung",
            beschreibung="Malerarbeiten",
            dokument_id=doc.id,
        )
        session.add(buch)
        session.commit()

        # Assertions
        assert session.query(Bewertung).count() == 1
        assert session.query(Buchung).count() == 1
        db_buch = session.query(Buchung).first()
        assert db_buch.dokument is not None
    finally:
        session.close()
