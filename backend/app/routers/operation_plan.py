from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.operation_plan import OperationPlan
from app.schemas.operation_plan import OperationPlanCreate, OperationPlanUpdate, OperationPlanOut
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(OperationPlan)
KEYWORD_FIELDS = ["工序计划号", "生产订单号", "工序名称", "工位名称"]


@router.get("/")
def list_operation_plans(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    工序状态: Optional[str] = None,
    生产订单号: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"工序状态": 工序状态, "生产订单号": 生产订单号}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [OperationPlanOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=OperationPlanOut)
def create_operation_plan(obj_in: OperationPlanCreate, db: Session = Depends(get_db)):
    return crud.create(db, obj_in.model_dump(exclude_none=True))


@router.get("/{id}", response_model=OperationPlanOut)
def get_operation_plan(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=OperationPlanOut)
def update_operation_plan(id: int, obj_in: OperationPlanUpdate, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, obj_in.model_dump(exclude_none=True))


@router.delete("/{id}")
def delete_operation_plan(id: int, db: Session = Depends(get_db)):
    obj = crud.delete(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return {"message": "删除成功"}


@router.post("/{id}/audit")
def audit_operation_plan(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    if obj.工序状态 != "待执行":
        raise HTTPException(400, "当前状态不允许此操作")
    return crud.update(db, obj, {"工序状态": "执行中"})
