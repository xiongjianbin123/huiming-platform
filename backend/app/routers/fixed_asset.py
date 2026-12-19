from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional
from datetime import date

from app.database import get_db
from app.models.fixed_asset import FixedAsset
from app.schemas.fixed_asset import FixedAssetCreate, FixedAssetUpdate, FixedAssetOut
from app.crud.base import CRUDBase

router = APIRouter()
crud = CRUDBase(FixedAsset)
KEYWORD_FIELDS = ["资产编码", "资产名称", "使用部门", "使用人", "存放地点"]


@router.get("/")
def list_fixed_assets(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: Optional[str] = None,
    资产状态: Optional[str] = None,
    资产分类: Optional[str] = None,
    使用部门: Optional[str] = None,
    db: Session = Depends(get_db)
):
    skip = (page - 1) * page_size
    filters = {"资产状态": 资产状态, "资产分类": 资产分类, "使用部门": 使用部门}
    items, total = crud.get_list(db, skip, page_size, keyword, KEYWORD_FIELDS, filters)
    return {"items": [FixedAssetOut.model_validate(i) for i in items], "total": total, "page": page, "page_size": page_size}


@router.post("/", response_model=FixedAssetOut)
def create_fixed_asset(obj_in: FixedAssetCreate, db: Session = Depends(get_db)):
    data = obj_in.model_dump(exclude_none=True)
    if "购置金额" in data and "净值" not in data:
        data["净值"] = data["购置金额"]
    if "累计折旧" not in data:
        data["累计折旧"] = 0
    return crud.create(db, data)


@router.get("/stats")
def get_stats(db: Session = Depends(get_db)):
    from sqlalchemy import func
    total = db.query(func.count(FixedAsset.id)).scalar()
    total_value = db.query(func.sum(FixedAsset.购置金额)).scalar() or 0
    net_value = db.query(func.sum(FixedAsset.净值)).scalar() or 0
    depreciation = db.query(func.sum(FixedAsset.累计折旧)).scalar() or 0
    by_status = db.query(FixedAsset.资产状态, func.count(FixedAsset.id)).group_by(FixedAsset.资产状态).all()
    by_dept = db.query(FixedAsset.使用部门, func.count(FixedAsset.id)).group_by(FixedAsset.使用部门).all()
    return {
        "总数量": total,
        "原值合计": float(total_value),
        "净值合计": float(net_value),
        "累计折旧": float(depreciation),
        "状态分布": {s: c for s, c in by_status if s},
        "部门分布": {d: c for d, c in by_dept if d},
    }


@router.get("/{id}", response_model=FixedAssetOut)
def get_fixed_asset(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return obj


@router.put("/{id}", response_model=FixedAssetOut)
def update_fixed_asset(id: int, obj_in: FixedAssetUpdate, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    data = obj_in.model_dump(exclude_none=True)
    # 自动重算净值
    purchase = data.get("购置金额", obj.购置金额) or 0
    depreciation = data.get("累计折旧", obj.累计折旧) or 0
    data["净值"] = float(purchase) - float(depreciation)
    return crud.update(db, obj, data)


@router.post("/{id}/scrap")
def scrap_asset(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, {"资产状态": "报废", "修改日期": date.today()})


@router.post("/{id}/idle")
def idle_asset(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, {"资产状态": "闲置", "修改日期": date.today()})


@router.post("/{id}/activate")
def activate_asset(id: int, db: Session = Depends(get_db)):
    obj = crud.get(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return crud.update(db, obj, {"资产状态": "在用", "修改日期": date.today()})


@router.delete("/{id}")
def delete_fixed_asset(id: int, db: Session = Depends(get_db)):
    obj = crud.delete(db, id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return {"message": "删除成功"}
