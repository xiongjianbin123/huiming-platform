from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, and_
from typing import Optional
from datetime import datetime

from app.database_wms import get_wms_db as get_db
from app.models.wms import WmsInventory, WmsProduct, WmsStockTransaction
from app.utils_datetime import iso_utc

router = APIRouter()

# 呆滞分级阈值（天）：3个月以上(不含)~6个月=关注级；6个月以上~12个月=预警级；12个月以上=高风险级
_ATTENTION_DAYS = 90
_WARNING_DAYS = 180
_HIGH_RISK_DAYS = 365

_TX_TYPES = ("in", "out", "adjust", "transfer_in", "transfer_out")


def _level_of(idle_days: int) -> Optional[str]:
    if idle_days > _HIGH_RISK_DAYS:
        return "high_risk"
    if idle_days > _WARNING_DAYS:
        return "warning"
    if idle_days > _ATTENTION_DAYS:
        return "attention"
    return None


@router.get("/")
def list_obsolete(
    level: Optional[str] = None,
    warehouse_id: Optional[int] = None,
    category: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
):
    tx_sub = (
        db.query(
            WmsStockTransaction.product_id,
            WmsStockTransaction.warehouse_id,
            func.max(WmsStockTransaction.created_at).label("last_tx_at"),
        )
        .filter(WmsStockTransaction.type.in_(_TX_TYPES))
        .group_by(WmsStockTransaction.product_id, WmsStockTransaction.warehouse_id)
        .subquery()
    )

    q = (
        db.query(WmsInventory, tx_sub.c.last_tx_at)
        .options(joinedload(WmsInventory.product), joinedload(WmsInventory.warehouse))
        .join(WmsProduct, WmsProduct.id == WmsInventory.product_id)
        .outerjoin(
            tx_sub,
            and_(tx_sub.c.product_id == WmsInventory.product_id, tx_sub.c.warehouse_id == WmsInventory.warehouse_id),
        )
        .filter(WmsInventory.quantity > 0)
    )
    if warehouse_id:
        q = q.filter(WmsInventory.warehouse_id == warehouse_id)
    if category:
        q = q.filter(WmsProduct.category == category)

    now = datetime.utcnow()
    rows = []
    for inv, last_tx_at in q.all():
        last_movement_at = last_tx_at or inv.updated_at
        idle_days = (now - last_movement_at).days if last_movement_at else 0
        lvl = _level_of(idle_days)
        if not lvl:
            continue
        if level and lvl != level:
            continue
        p = inv.product
        w = inv.warehouse
        unit_price = p.unit_price or 0
        rows.append({
            "inventoryId": inv.id,
            "product": {"id": p.id, "sku": p.sku, "name": p.name, "unit": p.unit, "category": p.category},
            "warehouse": {"id": w.id, "name": w.name},
            "quantity": inv.quantity,
            "unitPrice": p.unit_price,
            "value": inv.quantity * unit_price,
            "lastMovementAt": iso_utc(last_movement_at),
            "idleDays": idle_days,
            "level": lvl,
        })

    rows.sort(key=lambda r: r["idleDays"], reverse=True)
    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start:start + page_size]
    return {"items": page_rows, "total": total, "page": page, "page_size": page_size}
