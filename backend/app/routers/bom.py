from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional, List

from app.database import get_db
from app.models.bom import BOM
from app.schemas.bom import BOMCreate, BOMUpdate, BOMOut
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(BOM)
KEYWORD_FIELDS = ["物料编码", "物料名称", "生产产品编码", "生产产品名称"]


@router.get("/")
def list_bom(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    生产产品编码: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"生产产品编码": 生产产品编码}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [BOMOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.get("/by-product/{product_code}", response_model=List[BOMOut])
def get_bom_by_product(product_code: str, db: Session = Depends(get_db)):
    items = db.query(BOM).filter(BOM.生产产品编码 == product_code).all()
    return items


@router.post("/", response_model=BOMOut)
def create_bom(obj_in: BOMCreate, db: Session = Depends(get_db)):
    return crud.create(db, obj_in.model_dump(exclude_none=True))


@router.get("/{id}", response_model=BOMOut)
def get_bom(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=BOMOut)
def update_bom(id: int, obj_in: BOMUpdate, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, obj_in.model_dump(exclude_none=True))


@router.delete("/{id}")
def delete_bom(id: int, db: Session = Depends(get_db)):
    obj = crud.delete(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return {"message": "删除成功"}
