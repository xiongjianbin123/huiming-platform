from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.operation_report import OperationReport
from app.schemas.operation_report import OperationReportCreate, OperationReportUpdate, OperationReportOut
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(OperationReport)
KEYWORD_FIELDS = ["汇报单号", "工序计划号", "生产订单号", "工序名称", "汇报人员"]


@router.get("/")
def list_operation_reports(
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
    return {"items": [OperationReportOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=OperationReportOut)
def create_operation_report(obj_in: OperationReportCreate, db: Session = Depends(get_db)):
    return crud.create(db, obj_in.model_dump(exclude_none=True))


@router.get("/{id}", response_model=OperationReportOut)
def get_operation_report(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=OperationReportOut)
def update_operation_report(id: int, obj_in: OperationReportUpdate, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, obj_in.model_dump(exclude_none=True))


@router.delete("/{id}")
def delete_operation_report(id: int, db: Session = Depends(get_db)):
    obj = crud.delete(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return {"message": "删除成功"}
