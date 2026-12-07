from sqlalchemy.orm import Session
from app.models_extensions import Mietkondition
from app.schemas import MietkonditionCreate


def create_mietkondition(db: Session, data: MietkonditionCreate):
    obj = Mietkondition(**data.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


def get_konditionen_for_vertrag(db: Session, mietvertrag_id: int):
    return (
        db.query(Mietkondition)
        .filter(Mietkondition.mietvertrag_id == mietvertrag_id)
        .order_by(Mietkondition.gueltig_ab)
        .all()
    )
