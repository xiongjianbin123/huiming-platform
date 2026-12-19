from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import Optional
from pydantic import BaseModel

from app.database_wms import get_wms_db as get_db
from app.models.wms import WmsWarehouse
from app.utils_datetime import iso_utc

router = APIRouter()


class ReorderIn(BaseModel):
    ids: list[int]


class WarehouseIn(BaseModel):
    code: Optional[str] = None
    name: str
    type: Optional[str] = None
    province: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    address: Optional[str] = None
    manager: Optional[str] = None
    phone: Optional[str] = None
    is_active: bool = True
    remark: Optional[str] = None


def _out(w: WmsWarehouse):
    return {
        "id": w.id, "code": w.code, "name": w.name, "type": w.type,
        "province": w.province, "city": w.city, "district": w.district,
        "address": w.address, "manager": w.manager, "phone": w.phone,
        "is_active": w.is_active, "remark": w.remark, "sort_order": w.sort_order,
        "created_at": iso_utc(w.created_at),
    }


@router.get("/")
def list_warehouses(
    search: Optional[str] = None,
    is_active: Optional[bool] = None,
    db: Session = Depends(get_db),
):
    q = db.query(WmsWarehouse)
    if search:
        q = q.filter(
            WmsWarehouse.name.contains(search) |
            WmsWarehouse.code.contains(search) |
            WmsWarehouse.manager.contains(search)
        )
    if is_active is not None:
        q = q.filter(WmsWarehouse.is_active == is_active)
    items = q.order_by(WmsWarehouse.sort_order, WmsWarehouse.id).all()
    return [_out(w) for w in items]


@router.put("/reorder")
def reorder_warehouses(body: ReorderIn, db: Session = Depends(get_db)):
    for idx, wid in enumerate(body.ids):
        db.query(WmsWarehouse).filter(WmsWarehouse.id == wid).update({"sort_order": idx})
    db.commit()
    return {"message": "排序已更新"}


@router.post("/")
def create_warehouse(body: WarehouseIn, db: Session = Depends(get_db)):
    if body.code:
        if db.query(WmsWarehouse).filter(WmsWarehouse.code == body.code).first():
            raise HTTPException(400, "仓库编码已存在")
    max_order = db.query(func.max(WmsWarehouse.sort_order)).scalar() or 0
    w = WmsWarehouse(**body.model_dump(), sort_order=max_order + 1)
    db.add(w)
    db.commit()
    db.refresh(w)
    return _out(w)


@router.get("/{id}")
def get_warehouse(id: int, db: Session = Depends(get_db)):
    w = db.query(WmsWarehouse).filter(WmsWarehouse.id == id).first()
    if not w:
        raise HTTPException(404, "仓库不存在")
    return _out(w)


@router.put("/{id}")
def update_warehouse(id: int, body: WarehouseIn, db: Session = Depends(get_db)):
    w = db.query(WmsWarehouse).filter(WmsWarehouse.id == id).first()
    if not w:
        raise HTTPException(404, "仓库不存在")
    for k, v in body.model_dump().items():
        setattr(w, k, v)
    db.commit()
    db.refresh(w)
    return _out(w)


@router.delete("/{id}")
def delete_warehouse(id: int, db: Session = Depends(get_db)):
    w = db.query(WmsWarehouse).filter(WmsWarehouse.id == id).first()
    if not w:
        raise HTTPException(404, "仓库不存在")
    if w.inventory or w.inbound_items or w.outbound_items:
        raise HTTPException(400, "该仓库存在关联数据，无法删除")
    db.delete(w)
    db.commit()
    return {"message": "删除成功"}
