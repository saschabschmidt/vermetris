from sqlalchemy import Select
from sqlalchemy.orm import Session
from app.crud._common import commit_or_rollback
from typing import List, Optional
from app.models import Immobilie
from app.schemas import ImmobilieCreate, ImmobilieUpdate

# helper: pydantic v1/v2 kompatibel dumpen

def _dump(model, *, exclude_unset: bool = False) -> dict:
    if hasattr(model, "model_dump"):  # pydantic v2
        return model.model_dump(exclude_unset=exclude_unset)
    return model.dict(exclude_unset=exclude_unset)  # pydantic v1


def _objekte(db: Session, sichtbare_objekte: Select[tuple[int]] | None):
    q = db.query(Immobilie)
    if sichtbare_objekte is not None:
        q = q.filter(Immobilie.id.in_(sichtbare_objekte))
    return q


def get_immobilien(
    db: Session, skip: int = 0, limit: int = 100, *,
    sichtbare_objekte: Select[tuple[int]] | None = None,
) -> List[Immobilie]:
    return _objekte(db, sichtbare_objekte).order_by(Immobilie.id).offset(skip).limit(limit).all()


def get_immobilie(
    db: Session, immobilie_id: int, *, sichtbare_objekte: Select[tuple[int]] | None = None,
) -> Optional[Immobilie]:
    return _objekte(db, sichtbare_objekte).filter(Immobilie.id == immobilie_id).first()


def create_immobilie(db: Session, obj_in: ImmobilieCreate) -> Immobilie:
    data = _dump(obj_in)
    db_obj = Immobilie(**data)
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update_immobilie(db: Session, db_obj: Immobilie, obj_in: ImmobilieUpdate) -> Immobilie:
    for field, value in _dump(obj_in, exclude_unset=True).items():
        setattr(db_obj, field, value)
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def remove_immobilie(db: Session, db_obj: Immobilie) -> None:
    db.delete(db_obj)
    commit_or_rollback(db)




