from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.models.forecast import Forecast
from app.models.purchase_request import PurchaseRequest
from app.models.purchase_receipt import PurchaseReceipt
from app.models.production_order import ProductionOrder
from app.models.material_requisition import MaterialRequisition
from app.models.inventory import Inventory
from app.models.finished_goods_receipt import FinishedGoodsReceipt
from app.models.dispatch import Dispatch

router = APIRouter()


@router.get("/stats")
def get_stats(db: Session = Depends(get_db)):
    total_forecasts = db.query(func.count(Forecast.id)).scalar()
    pending_purchase_requests = db.query(func.count(PurchaseRequest.id)).filter(
        PurchaseRequest.单据状态 == "草稿"
    ).scalar()
    active_production_orders = db.query(func.count(ProductionOrder.id)).filter(
        ProductionOrder.生产状态 == "生产中"
    ).scalar()
    total_production_orders = db.query(func.count(ProductionOrder.id)).scalar()
    completed_production_orders = db.query(func.count(ProductionOrder.id)).filter(
        ProductionOrder.生产状态 == "已完成"
    ).scalar()
    low_stock = db.query(func.count(Inventory.id)).filter(
        Inventory.可用库存 <= 0
    ).scalar()
    pending_dispatches = db.query(func.count(Dispatch.id)).filter(
        Dispatch.单据状态 == "草稿"
    ).scalar()
    total_inventory_items = db.query(func.count(Inventory.id)).scalar()
    total_purchase_receipts = db.query(func.count(PurchaseReceipt.id)).scalar()

    completion_rate = (
        round(completed_production_orders / total_production_orders, 4)
        if total_production_orders > 0 else None
    )

    return {
        "total_forecasts": total_forecasts,
        "pending_purchase_requests": pending_purchase_requests,
        "active_production_orders": active_production_orders,
        "low_stock_materials": low_stock,
        "pending_dispatches": pending_dispatches,
        "total_inventory_items": total_inventory_items,
        "total_purchase_receipts": total_purchase_receipts,
        "production_completion_rate": completion_rate,
        "total_production_orders": total_production_orders,
        "completed_production_orders": completed_production_orders,
    }


@router.get("/flow-summary")
def get_flow_summary(db: Session = Depends(get_db)):
    def status_counts(model, status_field):
        rows = db.query(
            getattr(model, status_field),
            func.count(model.id)
        ).group_by(getattr(model, status_field)).all()
        result = {}
        for status, count in rows:
            label = status if status else "未登记状态"
            result[label] = result.get(label, 0) + count
        return result

    return {
        "预测单": status_counts(Forecast, "单据状态"),
        "采购申请单": status_counts(PurchaseRequest, "单据状态"),
        "采购入库单": status_counts(PurchaseReceipt, "单据状态"),
        "生产订单": status_counts(ProductionOrder, "生产状态"),
        "生产领料单": status_counts(MaterialRequisition, "单据状态"),
        "成品入库单": status_counts(FinishedGoodsReceipt, "单据状态"),
        "出库单": status_counts(Dispatch, "单据状态"),
    }
