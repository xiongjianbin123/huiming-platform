from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from typing import Optional
from pydantic import BaseModel
from datetime import datetime

from app.database_wms import get_wms_db as get_db
from app.deps_wms_auth import get_current_wms_admin, get_current_wms_user
from app.models.wms import (
    WmsTransferOrder, WmsTransferItem, WmsWarehouse, WmsProduct,
    WmsInventory, WmsSerialNumber, WmsStockTransaction, WmsUser,
)
from app.utils_datetime import iso_utc
from app.wms_stock_lock import assert_not_locked

router = APIRouter()

ACTIVE_STATUSES = ("draft", "submitted")


class CreateOrderBody(BaseModel):
    from_warehouse_id: int
    to_warehouse_id: int


class AddItemBody(BaseModel):
    barcode: Optional[str] = None
    serial_no: Optional[str] = None
    product_id: Optional[int] = None
    quantity: int = 1


def _gen_order_no(db: Session) -> str:
    today = datetime.now().strftime("%Y%m%d")
    like = f"TF{today}%"
    last = db.query(WmsTransferOrder.order_no).filter(
        WmsTransferOrder.order_no.like(like)
    ).order_by(WmsTransferOrder.order_no.desc()).first()
    seq = int(last[0][-3:]) + 1 if last else 1
    return f"TF{today}{seq:03d}"


def _item_out(item: WmsTransferItem):
    return {
        "id": item.id,
        "quantity": item.quantity,
        "serialNo": item.serial_no,
        "product": {
            "id": item.product.id, "barcode": item.product.barcode,
            "sku": item.product.sku, "name": item.product.name, "unit": item.product.unit,
        },
    }


def _order_out(order: WmsTransferOrder, include_items=False):
    d = {
        "id": order.id,
        "orderNo": order.order_no,
        "fromWarehouse": {"id": order.from_warehouse.id, "name": order.from_warehouse.name} if order.from_warehouse else None,
        "toWarehouse": {"id": order.to_warehouse.id, "name": order.to_warehouse.name} if order.to_warehouse else None,
        "status": order.status,
        "operator": order.operator,
        "createdByUserId": order.created_by_user_id,
        "createdAt": iso_utc(order.created_at),
        "submittedAt": iso_utc(order.submitted_at),
        "confirmedAt": iso_utc(order.confirmed_at),
        "remark": order.remark,
    }
    if include_items:
        d["items"] = [_item_out(i) for i in order.items]
    return d


@router.get("/")
def list_orders(
    status: Optional[str] = None,
    warehouse_id: Optional[int] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(WmsTransferOrder).options(
        joinedload(WmsTransferOrder.from_warehouse), joinedload(WmsTransferOrder.to_warehouse),
    )
    if status:
        q = q.filter(WmsTransferOrder.status == status)
    if warehouse_id:
        q = q.filter(
            (WmsTransferOrder.from_warehouse_id == warehouse_id) | (WmsTransferOrder.to_warehouse_id == warehouse_id)
        )
    total = q.count()
    items = q.order_by(WmsTransferOrder.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    result = []
    for o in items:
        d = _order_out(o)
        d["itemsCount"] = len(o.items)
        result.append(d)
    return {"items": result, "total": total, "page": page, "page_size": page_size}


@router.get("/{id}")
def get_order(id: int, db: Session = Depends(get_db)):
    order = db.query(WmsTransferOrder).options(
        joinedload(WmsTransferOrder.from_warehouse), joinedload(WmsTransferOrder.to_warehouse),
        joinedload(WmsTransferOrder.items).joinedload(WmsTransferItem.product),
    ).filter(WmsTransferOrder.id == id).first()
    if not order:
        raise HTTPException(404, "调拨单不存在")
    return _order_out(order, include_items=True)


@router.post("/")
def create_order(
    body: CreateOrderBody,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    if body.from_warehouse_id == body.to_warehouse_id:
        raise HTTPException(400, "调出、调入仓库不能相同")
    from_wh = db.query(WmsWarehouse).filter(WmsWarehouse.id == body.from_warehouse_id).first()
    to_wh = db.query(WmsWarehouse).filter(WmsWarehouse.id == body.to_warehouse_id).first()
    if not from_wh or not to_wh:
        raise HTTPException(404, "仓库不存在")

    order = WmsTransferOrder(
        order_no=_gen_order_no(db),
        from_warehouse_id=body.from_warehouse_id,
        to_warehouse_id=body.to_warehouse_id,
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
    order = db.query(WmsTransferOrder).filter(WmsTransferOrder.id == id).first()
    if not order:
        raise HTTPException(404, "调拨单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的调拨单")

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
        if serial.status != "in_stock" or serial.warehouse_id != order.from_warehouse_id:
            raise HTTPException(400, "该序列号不在调出仓库的在库状态中")
        product = serial.product
    elif body.product_id:
        product = db.query(WmsProduct).filter(WmsProduct.id == body.product_id).first()
        if not product:
            raise HTTPException(404, "物料不存在")
        if product.enable_serial:
            raise HTTPException(400, "该物料按序列号追踪，请通过扫码/登记序列号调拨")
    else:
        raise HTTPException(400, "必须提供 barcode、serial_no 或 product_id")

    assert_not_locked(db, order.from_warehouse_id, product.id)
    assert_not_locked(db, order.to_warehouse_id, product.id)

    quantity = 1 if serial_no else body.quantity
    item = WmsTransferItem(
        order_id=id, product_id=product.id, quantity=quantity, serial_no=serial_no,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    _ = item.product
    return _item_out(item)


@router.delete("/{id}/items/{item_id}")
def remove_item(id: int, item_id: int, db: Session = Depends(get_db)):
    order = db.query(WmsTransferOrder).filter(WmsTransferOrder.id == id).first()
    if not order or order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的调拨单")
    item = db.query(WmsTransferItem).filter(
        WmsTransferItem.id == item_id, WmsTransferItem.order_id == id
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
    order = db.query(WmsTransferOrder).options(joinedload(WmsTransferOrder.items)).filter(WmsTransferOrder.id == id).first()
    if not order:
        raise HTTPException(404, "调拨单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能提交草稿状态的调拨单")
    if not order.items:
        raise HTTPException(400, "调拨单为空")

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
    order = db.query(WmsTransferOrder).options(
        joinedload(WmsTransferOrder.items).joinedload(WmsTransferItem.product),
    ).filter(WmsTransferOrder.id == id).first()
    if not order:
        raise HTTPException(404, "调拨单不存在")
    if order.status != "submitted":
        raise HTTPException(400, "只能确认已提交状态的调拨单")

    # 校验和真正扣减放在同一个循环里逐项处理（而不是先全部校验再全部扣减）：
    # 同一物料在一张调拨单里出现多行时，SQLAlchemy 的 identity map 会让后面几行的查询
    # 读到前面几行已经扣减过的最新值，从而正确累计校验，避免总量超卖却被分开校验漏过。
    for item in order.items:
        assert_not_locked(db, order.from_warehouse_id, item.product_id)
        assert_not_locked(db, order.to_warehouse_id, item.product_id)
        if item.serial_no:
            serial = db.query(WmsSerialNumber).filter(WmsSerialNumber.serial_no == item.serial_no).first()
            if not serial or serial.status != "in_stock" or serial.warehouse_id != order.from_warehouse_id:
                raise HTTPException(400, f"序列号 {item.serial_no} 已不在调出仓库的在库状态中，无法调拨")

        from_inv = db.query(WmsInventory).filter(
            WmsInventory.product_id == item.product_id,
            WmsInventory.warehouse_id == order.from_warehouse_id,
        ).first()
        if not from_inv or from_inv.quantity < item.quantity:
            raise HTTPException(400, f"「{item.product.name}」调出仓库库存不足，无法调拨")
        from_inv.quantity -= item.quantity
        db.flush()
        db.add(WmsStockTransaction(
            product_id=item.product_id, warehouse_id=order.from_warehouse_id,
            type="transfer_out", quantity=item.quantity, balance=from_inv.quantity,
            reference_id=order.id, operator=admin.display_name,
        ))

        to_inv = db.query(WmsInventory).filter(
            WmsInventory.product_id == item.product_id,
            WmsInventory.warehouse_id == order.to_warehouse_id,
        ).first()
        if to_inv:
            to_inv.quantity += item.quantity
        else:
            to_inv = WmsInventory(product_id=item.product_id, warehouse_id=order.to_warehouse_id, quantity=item.quantity)
            db.add(to_inv)
        db.flush()
        db.add(WmsStockTransaction(
            product_id=item.product_id, warehouse_id=order.to_warehouse_id,
            type="transfer_in", quantity=item.quantity, balance=to_inv.quantity,
            reference_id=order.id, operator=admin.display_name,
        ))

        if item.serial_no:
            serial = db.query(WmsSerialNumber).filter(WmsSerialNumber.serial_no == item.serial_no).first()
            if serial:
                serial.warehouse_id = order.to_warehouse_id

    order.status = "confirmed"
    order.confirmed_at = datetime.utcnow()
    order.confirmed_by_user_id = admin.id
    db.commit()
    return {"message": "调拨已确认", "status": order.status}


@router.post("/{id}/cancel")
def cancel_order(
    id: int,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    order = db.query(WmsTransferOrder).filter(WmsTransferOrder.id == id).first()
    if not order:
        raise HTTPException(404, "调拨单不存在")
    if order.status not in ACTIVE_STATUSES:
        raise HTTPException(400, "只能作废草稿或待确认状态的调拨单")
    if not user.is_admin and order.created_by_user_id != user.id:
        raise HTTPException(403, "只有创建人或管理员可以作废")

    order.status = "cancelled"
    db.commit()
    return {"message": "已作废"}
