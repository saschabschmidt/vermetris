from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def commit_or_rollback(db: Session) -> None:
    """Commit; bei Integritätsverletzung Session zurücksetzen und Fehler weiterreichen.

    Der Fehler wird in app/main.py zu HTTP 409 übersetzt. Das Rollback hält die
    Session benutzbar, damit nichts halb gelöscht zurückbleibt.
    """
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
