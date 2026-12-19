from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.finished_material import FinishedMaterial
from app.schemas.finished_material import FinishedMaterialCreate, FinishedMaterialUpdate, FinishedMaterialOut
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(FinishedMaterial)
KEYWORD_FIELDS = ["编码", "名称", "描述"]


@router.get("/")
def list_finished_materials(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    keyword: Optional[str] = None,
    类别名称: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"类别名称": 类别名称}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [FinishedMaterialOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=FinishedMaterialOut)
def create_finished_material(obj_in: FinishedMaterialCreate, db: Session = Depends(get_db)):
    return crud.create(db, obj_in.model_dump(exclude_none=True))


@router.get("/{id}", response_model=FinishedMaterialOut)
def get_finished_material(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=FinishedMaterialOut)
def update_finished_material(id: int, obj_in: FinishedMaterialUpdate, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, obj_in.model_dump(exclude_none=True))


@router.delete("/{id}")
def delete_finished_material(id: int, db: Session = Depends(get_db)):
    obj = crud.delete(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return {"message": "删除成功"}
