from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.purchase_request import PurchaseRequest
from app.schemas.purchase_request import PurchaseRequestCreate, PurchaseRequestUpdate, PurchaseRequestOut
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(PurchaseRequest)
KEYWORD_FIELDS = ["采购申请单号", "采购员", "物料编码", "物料名称"]


@router.get("/")
def list_purchase_requests(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    单据状态: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"单据状态": 单据状态}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [PurchaseRequestOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=PurchaseRequestOut)
def create_purchase_request(obj_in: PurchaseRequestCreate, db: Session = Depends(get_db)):
    return crud.create(db, obj_in.model_dump(exclude_none=True))


@router.get("/{id}", response_model=PurchaseRequestOut)
def get_purchase_request(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=PurchaseRequestOut)
def update_purchase_request(id: int, obj_in: PurchaseRequestUpdate, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, obj_in.model_dump(exclude_none=True))


@router.delete("/{id}")
def delete_purchase_request(id: int, db: Session = Depends(get_db)):
    obj = crud.delete(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return {"message": "删除成功"}


@router.post("/{id}/audit")
def audit_purchase_request(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    if obj.单据状态 != "草稿":
        raise HTTPException(400, "只有草稿状态可以审核")
    return crud.update(db, obj, {"单据状态": "已审核"})
