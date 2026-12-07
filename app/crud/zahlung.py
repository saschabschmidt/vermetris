from datetime import date
from sqlalchemy.orm import Session
from app.crud._common import commit_or_rollback
from typing import List, Optional
from sqlalchemy import func

from app.models import Zahlung as ZahlungModel, Mietvertrag as MietvertragModel, Mieter as MieterModel, Einheit as EinheitModel
from app.schemas import ZahlungCreate, ZahlungUpdate


def list_zahlungen(db: Session, mietvertrag_id: Optional[int] = None) -> List[ZahlungModel]:
    q = db.query(ZahlungModel)
    if mietvertrag_id is not None:
        q = q.filter(ZahlungModel.mietvertrag_id == mietvertrag_id)
    return q.all()


def create_zahlung(db: Session, obj_in: ZahlungCreate) -> ZahlungModel:
    data = obj_in.model_dump() if hasattr(obj_in, 'model_dump') else obj_in.dict()
    obj = ZahlungModel(**data)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def update_zahlung(db: Session, db_obj: ZahlungModel, obj_in: ZahlungUpdate) -> ZahlungModel:
    data = obj_in.model_dump(exclude_unset=True) if hasattr(obj_in, 'model_dump') else obj_in.dict(exclude_unset=True)
    for k, v in data.items():
        setattr(db_obj, k, v)
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def remove_zahlung(db: Session, db_obj: ZahlungModel) -> None:
    db.delete(db_obj)
    commit_or_rollback(db)
