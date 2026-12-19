from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.wms import (
    WmsStocktakeSession, WmsStocktakeQuantityLine, WmsStocktakeSerialLine,
)

_ACTIVE_STATUSES = ("draft", "submitted")


def assert_not_locked(db: Session, warehouse_id: int, product_id: int, bridge_check: bool = True) -> None:
    """盘点期间锁定库存：该仓库+物料若正被一张进行中的盘点单覆盖，禁止入库/出库改变数量"""
    if bridge_check:
        from app.manufacturing.stock_bridge import guard
        guard(db,warehouse_id,product_id)
    session_ids = [
        s.id for s in db.query(WmsStocktakeSession.id).filter(
            WmsStocktakeSession.warehouse_id == warehouse_id,
            WmsStocktakeSession.status.in_(_ACTIVE_STATUSES),
        ).all()
    ]
    if not session_ids:
        return

    hit = (
        db.query(WmsStocktakeQuantityLine.id)
        .filter(WmsStocktakeQuantityLine.session_id.in_(session_ids), WmsStocktakeQuantityLine.product_id == product_id)
        .first()
        or db.query(WmsStocktakeSerialLine.id)
        .filter(WmsStocktakeSerialLine.session_id.in_(session_ids), WmsStocktakeSerialLine.product_id == product_id)
        .first()
    )
    if hit:
        raise HTTPException(400, "该物料在此仓库正在盘点中，暂停出入库，请等盘点确认或作废后再操作")
