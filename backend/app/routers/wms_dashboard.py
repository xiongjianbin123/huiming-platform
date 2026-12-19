from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, and_
from datetime import datetime, timezone
from dateutil.relativedelta import relativedelta
from zoneinfo import ZoneInfo

def _local_now():
    return datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Shanghai"))

from app.database_wms import get_wms_db as get_db
from app.models.wms import (
    WmsWarehouse, WmsProduct, WmsInventory, WmsStockTransaction,
    WmsWriteoffOrder, WmsWriteoffItem,
)

_LOW_STOCK_COND = and_(WmsProduct.min_stock > 0, WmsInventory.quantity <= WmsProduct.min_stock)
_HIGH_STOCK_COND = and_(WmsProduct.max_stock.isnot(None), WmsInventory.quantity >= WmsProduct.max_stock)

router = APIRouter()


@router.get("/overview")
def get_overview(db: Session = Depends(get_db)):
    warehouses = db.query(WmsWarehouse).filter(WmsWarehouse.is_active.is_(True)).order_by(WmsWarehouse.sort_order).all()
    by_wh = {w.id: {"id": w.id, "name": w.name, "value": 0.0, "quantity": 0} for w in warehouses}

    qty_rows = (
        db.query(
            WmsInventory.warehouse_id,
            func.sum(WmsInventory.quantity).label("qty"),
            func.sum(WmsInventory.quantity * func.coalesce(WmsProduct.unit_price, 0)).label("value"),
        )
        .join(WmsProduct, WmsProduct.id == WmsInventory.product_id)
        .group_by(WmsInventory.warehouse_id)
        .all()
    )
    for row in qty_rows:
        if row.warehouse_id in by_wh:
            by_wh[row.warehouse_id]["quantity"] += int(row.qty or 0)
            by_wh[row.warehouse_id]["value"] += float(row.value or 0)

    warehouse_list = sorted(by_wh.values(), key=lambda w: w["value"], reverse=True)
    total_value = sum(w["value"] for w in warehouse_list)
    total_quantity = sum(w["quantity"] for w in warehouse_list)
    product_count = db.query(func.count(WmsProduct.id)).scalar() or 0

    by_cat: dict[tuple[str, str], dict] = {}

    def _bump(key: str, unit: str, value: float, qty: int):
        entry = by_cat.setdefault((key, unit), {"category": key, "unit": unit, "value": 0.0, "quantity": 0})
        entry["value"] += value
        entry["quantity"] += qty

    cat_qty_rows = (
        db.query(
            WmsProduct.category, WmsProduct.unit,
            func.sum(WmsInventory.quantity * func.coalesce(WmsProduct.unit_price, 0)).label("value"),
            func.sum(WmsInventory.quantity).label("qty"),
        )
        .join(WmsInventory, WmsInventory.product_id == WmsProduct.id)
        .filter(WmsInventory.warehouse_id.in_(by_wh))
        .group_by(WmsProduct.category, WmsProduct.unit)
        .all()
    )
    for row in cat_qty_rows:
        _bump(row.category or "未分类", row.unit or "未登记单位", float(row.value or 0), int(row.qty or 0))

    category_list = sorted(by_cat.values(), key=lambda c: c["quantity"], reverse=True)

    low_stock_count = (
        db.query(func.count(WmsInventory.id)).join(WmsProduct).filter(_LOW_STOCK_COND, WmsInventory.warehouse_id.in_(by_wh)).scalar() or 0
    )
    high_stock_count = (
        db.query(func.count(WmsInventory.id)).join(WmsProduct).filter(_HIGH_STOCK_COND, WmsInventory.warehouse_id.in_(by_wh)).scalar() or 0
    )

    checked_at = _local_now()
    month_start = checked_at.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)
    writeoff_rows = (
        db.query(
            WmsWriteoffOrder.writeoff_type,
            func.sum(WmsWriteoffItem.quantity * func.coalesce(WmsWriteoffItem.unit_price_snapshot, 0)).label("value"),
        )
        .join(WmsWriteoffItem, WmsWriteoffItem.order_id == WmsWriteoffOrder.id)
        .filter(WmsWriteoffOrder.status == "confirmed", WmsWriteoffOrder.confirmed_at >= month_start, WmsWriteoffOrder.confirmed_at <= checked_at.astimezone(timezone.utc).replace(tzinfo=None))
        .group_by(WmsWriteoffOrder.writeoff_type)
        .all()
    )
    monthly_scrap_value = 0.0
    monthly_loss_value = 0.0
    for row in writeoff_rows:
        if row.writeoff_type == "scrap":
            monthly_scrap_value = float(row.value or 0)
        elif row.writeoff_type == "loss":
            monthly_loss_value = float(row.value or 0)

    quantity_by_unit = {}
    for category in category_list:
        quantity_by_unit[category['unit']] = quantity_by_unit.get(category['unit'], 0) + category['quantity']
    unpriced = db.query(func.count(WmsInventory.id)).join(WmsProduct).filter(WmsInventory.warehouse_id.in_(by_wh), WmsInventory.quantity != 0, WmsProduct.unit_price.is_(None)).scalar() or 0
    outside = db.query(func.count(WmsInventory.id)).filter(~WmsInventory.warehouse_id.in_(by_wh)).scalar() or 0
    orphan = db.query(func.count(WmsInventory.id)).outerjoin(WmsProduct).filter(WmsInventory.warehouse_id.in_(by_wh), WmsProduct.id.is_(None)).scalar() or 0
    return {
        "checkedAt": checked_at.isoformat(),
        "quantityByUnit": [{"unit": unit, "quantity": quantity} for unit, quantity in sorted(quantity_by_unit.items())],
        "unpricedPositions": unpriced,
        "outsideWarehousePositions": outside,
        "orphanProductPositions": orphan,
        "basis": "库存金额、类别与预警均按启用仓库的库存账读取；序列号为同批实物的身份明细，不另加数量。金额按现有物料单价估算，缺价记录不计入已知金额。",
        "totalValue": total_value,
        "totalQuantity": total_quantity,
        "warehouseCount": len(warehouses),
        "productCount": product_count,
        "categories": category_list,
        "warehouses": warehouse_list,
        "lowStockCount": low_stock_count,
        "highStockCount": high_stock_count,
        "monthlyScrapValue": monthly_scrap_value,
        "monthlyLossValue": monthly_loss_value,
    }


@router.get("/monthly")
def get_monthly(months: int = Query(6, ge=1, le=24), db: Session = Depends(get_db)):
    now = _local_now()
    start = now.replace(day=1,hour=0,minute=0,second=0,microsecond=0) - relativedelta(months=months - 1)
    utc_start = start.astimezone(timezone.utc).replace(tzinfo=None)
    utc_end = now.astimezone(timezone.utc).replace(tzinfo=None)
    month_keys = []
    cursor = start
    for _ in range(months):
        month_keys.append(cursor.strftime("%Y-%m"))
        cursor = cursor + relativedelta(months=1)

    warehouses = db.query(WmsWarehouse).filter(WmsWarehouse.is_active.is_(True)).order_by(WmsWarehouse.sort_order).all()
    wh_meta = [{"id": w.id, "name": w.name} for w in warehouses]

    rows = (
        db.query(
            func.strftime("%Y-%m", WmsStockTransaction.created_at, "+8 hours").label("month"),
            WmsStockTransaction.warehouse_id,
            WmsStockTransaction.type,
            func.sum(func.abs(WmsStockTransaction.quantity)).label("qty"),
        )
        .filter(WmsStockTransaction.created_at >= utc_start, WmsStockTransaction.created_at <= utc_end, WmsStockTransaction.warehouse_id.in_([w.id for w in warehouses]), WmsStockTransaction.type.in_(["in", "out"]))
        .group_by("month", WmsStockTransaction.warehouse_id, WmsStockTransaction.type)
        .all()
    )

    def empty_series():
        return {m: 0 for m in month_keys}

    inbound_by_wh = {w.id: empty_series() for w in warehouses}
    outbound_by_wh = {w.id: empty_series() for w in warehouses}
    inbound_total = empty_series()
    outbound_total = empty_series()

    for row in rows:
        if row.month not in month_keys:
            continue
        qty = int(row.qty or 0)
        if row.type == "in":
            inbound_total[row.month] += qty
            if row.warehouse_id in inbound_by_wh:
                inbound_by_wh[row.warehouse_id][row.month] += qty
        elif row.type == "out":
            outbound_total[row.month] += qty
            if row.warehouse_id in outbound_by_wh:
                outbound_by_wh[row.warehouse_id][row.month] += qty

    return {
        "months": month_keys,
        "timezone": "Asia/Shanghai",
        "checkedAt": now.isoformat(),
        "basis": "按北京时间自然月汇总启用仓库的入/出库流水，截止读取时刻；原数量跨单位合计仅供流水参考。",
        "warehouses": wh_meta,
        "inboundTotal": [inbound_total[m] for m in month_keys],
        "outboundTotal": [outbound_total[m] for m in month_keys],
        "inboundByWarehouse": [
            {"warehouseId": wid, "data": [series[m] for m in month_keys]}
            for wid, series in inbound_by_wh.items()
        ],
        "outboundByWarehouse": [
            {"warehouseId": wid, "data": [series[m] for m in month_keys]}
            for wid, series in outbound_by_wh.items()
        ],
    }
