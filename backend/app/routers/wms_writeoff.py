from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from typing import Optional
from pydantic import BaseModel
from datetime import datetime

from app.database_wms import get_wms_db as get_db
from app.deps_wms_auth import get_current_wms_admin, get_current_wms_user
from app.models.wms import (
    WmsWriteoffOrder, WmsWriteoffItem, WmsWarehouse, WmsProduct,
    WmsInventory, WmsSerialNumber, WmsStockTransaction, WmsUser,
)
from app.utils_datetime import iso_utc
from app.wms_stock_lock import assert_not_locked

router = APIRouter()

ACTIVE_STATUSES = ("draft", "submitted")
WRITEOFF_TYPES = ("scrap", "loss")

# 报废按账面净值分级的审批权限提示（仅作展示，不构成实际的多级审批门槛——
# 系统目前只有管理员一个角色维度，实际闸门仍是"提交→管理员确认"两段式）
_APPROVAL_TIERS = (
    (10000, "仓储管理部经理审批"),
    (100000, "运营总监审批"),
    (500000, "分管副总经理审批"),
    (float("inf"), "总经理审批，报董事会备案"),
)


def _approval_tier_label(value: float) -> str:
    for threshold, label in _APPROVAL_TIERS:
        if value < threshold:
            return label
    return _APPROVAL_TIERS[-1][1]


class CreateOrderBody(BaseModel):
    warehouse_id: int
    writeoff_type: str


class AddItemBody(BaseModel):
    barcode: Optional[str] = None
    serial_no: Optional[str] = None
    product_id: Optional[int] = None
    quantity: int = 1
    reason: str


class RejectBody(BaseModel):
    comment: str


def _gen_order_no(db: Session) -> str:
    today = datetime.now().strftime("%Y%m%d")
    like = f"WO{today}%"
    last = db.query(WmsWriteoffOrder.order_no).filter(
        WmsWriteoffOrder.order_no.like(like)
    ).order_by(WmsWriteoffOrder.order_no.desc()).first()
    seq = int(last[0][-3:]) + 1 if last else 1
    return f"WO{today}{seq:03d}"


def _item_out(item: WmsWriteoffItem):
    return {
        "id": item.id,
        "quantity": item.quantity,
        "serialNo": item.serial_no,
        "unitPriceSnapshot": item.unit_price_snapshot,
        "reason": item.reason,
        "product": {
            "id": item.product.id, "barcode": item.product.barcode,
            "sku": item.product.sku, "name": item.product.name, "unit": item.product.unit,
        },
    }


def _order_out(order: WmsWriteoffOrder, include_items=False):
    total_value = sum((i.unit_price_snapshot or 0) * i.quantity for i in order.items)
    d = {
        "id": order.id,
        "orderNo": order.order_no,
        "warehouse": {"id": order.warehouse.id, "name": order.warehouse.name} if order.warehouse else None,
        "writeoffType": order.writeoff_type,
        "status": order.status,
        "operator": order.operator,
        "createdByUserId": order.created_by_user_id,
        "createdAt": iso_utc(order.created_at),
        "submittedAt": iso_utc(order.submitted_at),
        "confirmedAt": iso_utc(order.confirmed_at),
        "rejectedAt": iso_utc(order.rejected_at),
        "rejectComment": order.reject_comment,
        "remark": order.remark,
        "totalValue": total_value,
        "approvalTier": _approval_tier_label(total_value) if order.writeoff_type == "scrap" else "损耗核销",
    }
    if include_items:
        d["items"] = [_item_out(i) for i in order.items]
        d["itemsCount"] = len(order.items)
    return d


@router.get("/")
def list_orders(
    status: Optional[str] = None,
    writeoff_type: Optional[str] = None,
    warehouse_id: Optional[int] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(WmsWriteoffOrder).options(
        joinedload(WmsWriteoffOrder.warehouse), joinedload(WmsWriteoffOrder.items),
    )
    if status:
        q = q.filter(WmsWriteoffOrder.status == status)
    if writeoff_type:
        q = q.filter(WmsWriteoffOrder.writeoff_type == writeoff_type)
    if warehouse_id:
        q = q.filter(WmsWriteoffOrder.warehouse_id == warehouse_id)
    total = q.count()
    items = q.order_by(WmsWriteoffOrder.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_order_out(o, include_items=True) for o in items], "total": total, "page": page, "page_size": page_size}


@router.get("/{id}")
def get_order(id: int, db: Session = Depends(get_db)):
    order = db.query(WmsWriteoffOrder).options(
        joinedload(WmsWriteoffOrder.warehouse),
        joinedload(WmsWriteoffOrder.items).joinedload(WmsWriteoffItem.product),
    ).filter(WmsWriteoffOrder.id == id).first()
    if not order:
        raise HTTPException(404, "核销单不存在")
    return _order_out(order, include_items=True)


@router.post("/")
def create_order(
    body: CreateOrderBody,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    if body.writeoff_type not in WRITEOFF_TYPES:
        raise HTTPException(400, f"核销类型不合法，须为：{'/'.join(WRITEOFF_TYPES)}")
    warehouse = db.query(WmsWarehouse).filter(WmsWarehouse.id == body.warehouse_id).first()
    if not warehouse:
        raise HTTPException(404, "仓库不存在")

    order = WmsWriteoffOrder(
        order_no=_gen_order_no(db),
        warehouse_id=body.warehouse_id,
        writeoff_type=body.writeoff_type,
        operator=user.display_name,
        created_by_user_id=user.id,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return _order_out(order, include_items=True)


@router.post("/{id}/items")
def add_item(
    id: int,
    body: AddItemBody,
    _user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    order = db.query(WmsWriteoffOrder).filter(WmsWriteoffOrder.id == id).first()
    if not order:
        raise HTTPException(404, "核销单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的核销单")
    if not body.reason or not body.reason.strip():
        raise HTTPException(400, "请填写报废/损耗原因")

    product = None
    serial_no = None

    if body.barcode:
        product = db.query(WmsProduct).filter(WmsProduct.barcode == body.barcode).first()
        if not product:
            raise HTTPException(404, f"未找到条形码对应商品: {body.barcode}")
    elif body.serial_no:
        serial_no = body.serial_no
        serial = db.query(WmsSerialNumber).filter(WmsSerialNumber.serial_no == serial_no).first()
        if not serial:
            raise HTTPException(404, f"序列号未登记: {serial_no}")
        if serial.status != "in_stock" or serial.warehouse_id != order.warehouse_id:
            raise HTTPException(400, "该序列号不在本仓库的在库状态中")
        product = serial.product
    elif body.product_id:
        product = db.query(WmsProduct).filter(WmsProduct.id == body.product_id).first()
        if not product:
            raise HTTPException(404, "物料不存在")
        if product.enable_serial:
            raise HTTPException(400, "该物料按序列号追踪，请通过扫码/登记序列号核销")
    else:
        raise HTTPException(400, "必须提供 barcode、serial_no 或 product_id")

    assert_not_locked(db, order.warehouse_id, product.id)

    quantity = 1 if serial_no else body.quantity
    item = WmsWriteoffItem(
        order_id=id, product_id=product.id, quantity=quantity, serial_no=serial_no,
        unit_price_snapshot=product.unit_price, reason=body.reason.strip(),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    _ = item.product
    return _item_out(item)


@router.delete("/{id}/items/{item_id}")
def remove_item(id: int, item_id: int, db: Session = Depends(get_db)):
    order = db.query(WmsWriteoffOrder).filter(WmsWriteoffOrder.id == id).first()
    if not order or order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的核销单")
    item = db.query(WmsWriteoffItem).filter(
        WmsWriteoffItem.id == item_id, WmsWriteoffItem.order_id == id
    ).first()
    if not item:
        raise HTTPException(404, "明细不存在")
    db.delete(item)
    db.commit()
    return {"message": "已删除"}


@router.post("/{id}/submit")
def submit_order(
    id: int,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    order = db.query(WmsWriteoffOrder).options(joinedload(WmsWriteoffOrder.items)).filter(WmsWriteoffOrder.id == id).first()
    if not order:
        raise HTTPException(404, "核销单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能提交草稿状态的核销单")
    if not order.items:
        raise HTTPException(400, "核销单为空")
    missing_reason = [i for i in order.items if not (i.reason and i.reason.strip())]
    if missing_reason:
        raise HTTPException(400, "存在明细未填写原因，请先登记原因再提交")

    order.status = "submitted"
    order.submitted_at = datetime.utcnow()
    order.submitted_by_user_id = user.id
    db.commit()
    return {"message": "已提交，等待管理员确认", "status": order.status}


@router.post("/{id}/confirm")
def confirm_order(
    id: int,
    admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    order = db.query(WmsWriteoffOrder).options(
        joinedload(WmsWriteoffOrder.items).joinedload(WmsWriteoffItem.product),
    ).filter(WmsWriteoffOrder.id == id).first()
    if not order:
        raise HTTPException(404, "核销单不存在")
    if order.status != "submitted":
        raise HTTPException(400, "只能确认已提交状态的核销单")

    new_status = "scrapped" if order.writeoff_type == "scrap" else "lost"

    for item in order.items:
        assert_not_locked(db, order.warehouse_id, item.product_id)
        if item.serial_no:
            serial = db.query(WmsSerialNumber).filter(WmsSerialNumber.serial_no == item.serial_no).first()
            if not serial or serial.status != "in_stock" or serial.warehouse_id != order.warehouse_id:
                raise HTTPException(400, f"序列号 {item.serial_no} 已不在本仓库的在库状态中，无法核销")

        inv = db.query(WmsInventory).filter(
            WmsInventory.product_id == item.product_id,
            WmsInventory.warehouse_id == order.warehouse_id,
        ).first()
        if not inv or inv.quantity < item.quantity:
            raise HTTPException(400, f"「{item.product.name}」库存不足，无法核销")
        inv.quantity -= item.quantity
        db.flush()
        db.add(WmsStockTransaction(
            product_id=item.product_id, warehouse_id=order.warehouse_id,
            type=order.writeoff_type, quantity=item.quantity, balance=inv.quantity,
            reference_id=order.id, operator=admin.display_name,
        ))

        if item.serial_no:
            serial = db.query(WmsSerialNumber).filter(WmsSerialNumber.serial_no == item.serial_no).first()
            if serial:
                serial.status = new_status
                serial.warehouse_id = None

    order.status = "confirmed"
    order.confirmed_at = datetime.utcnow()
    order.confirmed_by_user_id = admin.id
    db.commit()
    return {"message": "核销已确认", "status": order.status}


@router.post("/{id}/reject")
def reject_order(
    id: int,
    body: RejectBody,
    admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    if not body.comment or not body.comment.strip():
        raise HTTPException(400, "请填写驳回理由")
    order = db.query(WmsWriteoffOrder).filter(WmsWriteoffOrder.id == id).first()
    if not order:
        raise HTTPException(404, "核销单不存在")
    if order.status != "submitted":
        raise HTTPException(400, "只能驳回已提交状态的核销单")

    order.status = "rejected"
    order.rejected_at = datetime.utcnow()
    order.rejected_by_user_id = admin.id
    order.reject_comment = body.comment.strip()
    db.commit()
    return {"message": "已驳回"}


@router.post("/{id}/cancel")
def cancel_order(
    id: int,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    order = db.query(WmsWriteoffOrder).filter(WmsWriteoffOrder.id == id).first()
    if not order:
        raise HTTPException(404, "核销单不存在")
    if order.status not in ACTIVE_STATUSES:
        raise HTTPException(400, "只能作废草稿或待确认状态的核销单")
    if not user.is_admin and order.created_by_user_id != user.id:
        raise HTTPException(403, "只有创建人或管理员可以作废")

    order.status = "cancelled"
    db.commit()
    return {"message": "已作废"}
