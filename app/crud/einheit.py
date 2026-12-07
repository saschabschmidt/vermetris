from typing import List, Optional
from sqlalchemy import Select
from sqlalchemy.orm import Session, selectinload
from app.crud._common import commit_or_rollback

from app.models import Einheit as EinheitModel
from app.schemas import EinheitCreate, EinheitUpdate


def _einheiten(db: Session, sichtbare_objekte: Select[tuple[int]] | None):
    # Bank- und Bewertungsangaben gebündelt laden statt je Einheit einzeln (Fachentscheidung).
    q = db.query(EinheitModel).options(selectinload(EinheitModel.bankangaben))
    if sichtbare_objekte is not None:
        q = q.filter(EinheitModel.immobilie_id.in_(sichtbare_objekte))
    return q


def list_einheiten(
    db: Session, immobilie_id: Optional[int] = None, *,
    sichtbare_objekte: Select[tuple[int]] | None = None,
) -> List[EinheitModel]:
    q = _einheiten(db, sichtbare_objekte)
    if immobilie_id is not None:
        q = q.filter(EinheitModel.immobilie_id == immobilie_id)
    return q.all()


def get_einheit(
    db: Session, einheit_id: int, *, sichtbare_objekte: Select[tuple[int]] | None = None,
) -> Optional[EinheitModel]:
    return _einheiten(db, sichtbare_objekte).filter(EinheitModel.id == einheit_id).first()


def create_einheit(db: Session, obj_in: EinheitCreate) -> EinheitModel:
    data = obj_in.model_dump() if hasattr(obj_in, 'model_dump') else obj_in.dict()
    obj = EinheitModel(**data)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def update_einheit(db: Session, db_obj: EinheitModel, obj_in: EinheitUpdate) -> EinheitModel:
    data = obj_in.model_dump(exclude_unset=True) if hasattr(obj_in, 'model_dump') else obj_in.dict(exclude_unset=True)
    for k, v in data.items():
        setattr(db_obj, k, v)
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)
    return db_obj


def remove_einheit(db: Session, db_obj: EinheitModel) -> None:
    db.delete(db_obj)
    commit_or_rollback(db)
