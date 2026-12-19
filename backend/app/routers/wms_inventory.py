from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload
from typing import Optional

from app.database_wms import get_wms_db as get_db
from app.models.wms import WmsInventory, WmsSerialNumber, WmsProduct, WmsWarehouse
from app.utils_datetime import iso_utc

router = APIRouter()

# 库存触及上下限时的预警条件：低于最低库存（且设了最低库存）或达到/超过最高库存（且设了最高库存）
_LOW_STOCK_COND = and_(WmsProduct.min_stock > 0, WmsInventory.quantity <= WmsProduct.min_stock)
_HIGH_STOCK_COND = and_(WmsProduct.max_stock.isnot(None), WmsInventory.quantity >= WmsProduct.max_stock)


def _alert_of(inv: WmsInventory) -> Optional[str]:
    p = inv.product
    if p.min_stock and p.min_stock > 0 and inv.quantity <= p.min_stock:
        return "low"
    if p.max_stock is not None and inv.quantity >= p.max_stock:
        return "high"
    return None


def _serial_out(s: WmsSerialNumber):
    return {
        "id": s.id, "serialNo": s.serial_no, "status": s.status,
        "warehouse": {"id": s.warehouse.id, "name": s.warehouse.name} if s.warehouse else None,
        "updatedAt": iso_utc(s.updated_at),
    }


def _inv_out(inv: WmsInventory):
    p = inv.product
    w = inv.warehouse
    return {
        "id": inv.id,
        "quantity": inv.quantity,
        "updatedAt": iso_utc(inv.updated_at),
        "alert": _alert_of(inv),
        "product": {
            "id": p.id, "barcode": p.barcode, "sku": p.sku, "name": p.name,
            "unit": p.unit, "min_stock": p.min_stock, "max_stock": p.max_stock, "enable_serial": p.enable_serial,
        },
        "warehouse": {"id": w.id, "name": w.name},
    }


@router.get("/")
def list_inventory(
    search: Optional[str] = None,
    warehouse_id: Optional[int] = None,
    alert_only: bool = False,
    active_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    q = db.query(WmsInventory).join(WmsProduct).options(joinedload(WmsInventory.product), joinedload(WmsInventory.warehouse))
    if active_only:
        q = q.join(WmsWarehouse, WmsWarehouse.id == WmsInventory.warehouse_id).filter(WmsWarehouse.is_active.is_(True))
    if warehouse_id:
        q = q.filter(WmsInventory.warehouse_id == warehouse_id)
    if search:
        q = q.filter(
            WmsProduct.name.contains(search) |
            WmsProduct.barcode.contains(search) |
            WmsProduct.sku.contains(search)
        )
    if alert_only:
        q = q.filter(or_(_LOW_STOCK_COND, _HIGH_STOCK_COND))
    total = q.count()
    items = q.order_by(WmsInventory.id).offset((page - 1) * page_size).limit(page_size).all()
    from app.models.stock_bridge import BridgePosition
    from sqlalchemy import inspect
    linked={}
    if inspect(db.get_bind()).has_table('wms_bridge_position'):
        for p in db.query(BridgePosition).filter(BridgePosition.wms_id.in_([i.id for i in items])):
            entry=linked.setdefault(p.wms_id,{'mapping_id':p.mapping_id,'available':0,'frozen':0})
            entry['available']+=p.available;entry['frozen']+=p.frozen
    return {"items": [_inv_out(i)|{'bridge':linked.get(i.id)} for i in items], "total": total, "page": page, "page_size": page_size}


@router.get("/{product_id}/serials")
def list_product_serials(
    product_id: int,
    search: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    q = db.query(WmsSerialNumber).filter(WmsSerialNumber.product_id == product_id)
    if search:
        q = q.filter(WmsSerialNumber.serial_no.contains(search))
    items = q.order_by(WmsSerialNumber.updated_at.desc()).limit(limit).all()
    return [_serial_out(s) for s in items]
