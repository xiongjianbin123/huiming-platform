from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.models.forecast import Forecast
from app.schemas.forecast import ForecastCreate, ForecastUpdate, ForecastOut
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(Forecast)
KEYWORD_FIELDS = ["单据编号", "客户名称", "物料编码", "物料名称"]


@router.get("/")
def list_forecasts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    单据状态: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"单据状态": 单据状态}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [ForecastOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=ForecastOut)
def create_forecast(obj_in: ForecastCreate, db: Session = Depends(get_db)):
    return crud.create(db, obj_in.model_dump(exclude_none=True))


@router.get("/{id}", response_model=ForecastOut)
def get_forecast(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=ForecastOut)
def update_forecast(id: int, obj_in: ForecastUpdate, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, obj_in.model_dump(exclude_none=True))


@router.delete("/{id}")
def delete_forecast(id: int, db: Session = Depends(get_db)):
    obj = crud.delete(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return {"message": "删除成功"}


@router.post("/{id}/audit")
def audit_forecast(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    if obj.单据状态 != "草稿":
        raise HTTPException(400, "只有草稿状态可以审核")
    return crud.update(db, obj, {"单据状态": "已审核"})
