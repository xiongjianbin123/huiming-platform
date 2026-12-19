from sqlalchemy.orm import Session
from sqlalchemy import or_, and_
from typing import Any


class CRUDBase:
    def __init__(self, model):
        self.model = model

    def get_list(self, db: Session, skip: int = 0, limit: int = 20,
                 keyword: str = None, keyword_fields: list = None,
                 filters: dict = None):
        query = db.query(self.model)

        # Keyword search across specified fields
        if keyword and keyword_fields:
            conditions = [
                getattr(self.model, f).contains(keyword)
                for f in keyword_fields
                if hasattr(self.model, f)
            ]
            if conditions:
                query = query.filter(or_(*conditions))

        # Exact filters
        if filters:
            for key, value in filters.items():
                if value is not None and hasattr(self.model, key):
                    query = query.filter(getattr(self.model, key) == value)

        total = query.count()
        items = query.order_by(self.model.id.desc()).offset(skip).limit(limit).all()
        return items, total

    def get(self, db: Session, id: int):
        return db.query(self.model).filter(self.model.id == id).first()

    def create(self, db: Session, obj_in: dict):
        db_obj = self.model(**obj_in)
        db.add(db_obj)
        db.commit()
        db.refresh(db_obj)
        return db_obj

    def update(self, db: Session, db_obj: Any, obj_in: dict):
        for field, value in obj_in.items():
            if hasattr(db_obj, field):
                setattr(db_obj, field, value)
        db.commit()
        db.refresh(db_obj)
        return db_obj

    def delete(self, db: Session, id: int):
        obj = self.get(db, id)
        if obj:
            db.delete(obj)
            db.commit()
        return obj
