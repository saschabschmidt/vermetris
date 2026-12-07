from sqlalchemy.orm import Session
from app.crud._common import commit_or_rollback
from typing import List, Optional
from app.models import Mietvertrag as MietvertragModel


def list_mietvertraege(db: Session, skip: int = 0, limit: int = 100) -> List[MietvertragModel]:
    return db.query(MietvertragModel).offset(skip).limit(limit).all()


def get_mietvertrag(db: Session, id_: int) -> Optional[MietvertragModel]:
    return db.query(MietvertragModel).filter(MietvertragModel.id == id_).first()


def remove_mietvertrag(db: Session, db_obj: MietvertragModel) -> None:
    db.delete(db_obj)
    commit_or_rollback(db)
