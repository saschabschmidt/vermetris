from sqlalchemy.orm import Session
from app.crud._common import commit_or_rollback
from typing import List, Optional
from app.models_extensions import Eigentuemer as EigentuemerModel
from app.schemas import EigentuemerCreate, EigentuemerUpdate

# --- Eigentümer ---

def get_eigentuemer(db: Session, skip: int = 0, limit: int = 100) -> List[EigentuemerModel]:
    return db.query(EigentuemerModel).offset(skip).limit(limit).all()


def get_eigentuemer_by_id(db: Session, eigentuemer_id: int) -> Optional[EigentuemerModel]:
    return db.query(EigentuemerModel).filter(EigentuemerModel.id == eigentuemer_id).first()


def create_eigentuemer(db: Session, obj_in: EigentuemerCreate) -> EigentuemerModel:
    data = obj_in.model_dump() if hasattr(obj_in, 'model_dump') else obj_in.dict()
    db_obj = EigentuemerModel(**data)
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def update_eigentuemer(db: Session, db_obj: EigentuemerModel, obj_in: EigentuemerUpdate) -> EigentuemerModel:
    data = obj_in.model_dump(exclude_unset=True) if hasattr(obj_in, 'model_dump') else obj_in.dict(exclude_unset=True)
    for field, value in data.items():
        setattr(db_obj, field, value)
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def remove_eigentuemer(db: Session, db_obj: EigentuemerModel) -> None:
    db.delete(db_obj)
    commit_or_rollback(db)
