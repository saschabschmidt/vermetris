from sqlalchemy.orm import Session
from app.crud._common import commit_or_rollback
from typing import List, Optional
from app.models import Mieter as MieterModel
from app.schemas import MieterCreate, MieterUpdate


def list_mieter(db: Session, skip: int = 0, limit: int = 100) -> List[MieterModel]:
    return db.query(MieterModel).offset(skip).limit(limit).all()


def get_mieter(db: Session, mieter_id: int) -> Optional[MieterModel]:
    return db.query(MieterModel).filter(MieterModel.id == mieter_id).first()


def create_mieter(db: Session, obj_in: MieterCreate) -> MieterModel:
    data = obj_in.model_dump() if hasattr(obj_in, 'model_dump') else obj_in.dict()
    obj = MieterModel(**data)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def update_mieter(db: Session, db_obj: MieterModel, obj_in: MieterUpdate, commit: bool = True) -> MieterModel:
    data = obj_in.model_dump(exclude_unset=True) if hasattr(obj_in, 'model_dump') else obj_in.dict(exclude_unset=True)
    for k, v in data.items():
        setattr(db_obj, k, v)
    db.add(db_obj)
    if commit:
        db.commit()
        db.refresh(db_obj)
    return db_obj


def remove_mieter(db: Session, db_obj: MieterModel) -> None:
    db.delete(db_obj)
    commit_or_rollback(db)
