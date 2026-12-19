from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from typing import Optional
from pydantic import BaseModel
from datetime import datetime, timezone

from app.database_wms import get_wms_db as get_db
from app.models.wms import (
    WmsInboundOrder, WmsInboundItem, WmsProduct, WmsWarehouse,
    WmsInventory, WmsSerialNumber, WmsStockTransaction,
)
from app.utils_datetime import iso_utc
from app.wms_stock_lock import assert_not_locked

router = APIRouter()


def _parse_utc_iso(s: str) -> datetime:
    """解析前端传来的 ISO 时间字符串为裸 UTC datetime，与 datetime.utcnow() 生成的列保持同一时区基准"""
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


class CreateOrderBody(BaseModel):
    supplier: Optional[str] = None
    operator: Optional[str] = None
    remark: Optional[str] = None


class AddItemBody(BaseModel):
    barcode: Optional[str] = None
    serial_no: Optional[str] = None
    product_id: Optional[int] = None
    warehouse_id: int
    quantity: int = 1
    inbound_at: Optional[str] = None


class UpdateSupplierBody(BaseModel):
    supplier: Optional[str] = None


class UpdateRemarkBody(BaseModel):
    remark: Optional[str] = None


def _gen_order_no(db: Session, prefix: str) -> str:
    today = datetime.now().strftime("%Y%m%d")
    like = f"{prefix}{today}%"
    last = db.query(WmsInboundOrder.order_no).filter(
        WmsInboundOrder.order_no.like(like)
    ).order_by(WmsInboundOrder.order_no.desc()).first()
    if last:
        seq = int(last[0][-3:]) + 1
    else:
        seq = 1
    return f"{prefix}{today}{seq:03d}"


def _item_out(item: WmsInboundItem):
    return {
        "id": item.id,
        "quantity": item.quantity,
        "serialNo": item.serial_no,
        "inboundAt": iso_utc(item.inbound_at),
        "product": {
            "id": item.product.id, "barcode": item.product.barcode,
            "sku": item.product.sku, "name": item.product.name,
            "unit": item.product.unit,
        },
        "warehouse": {"id": item.warehouse.id, "name": item.warehouse.name},
    }


def _order_out(order: WmsInboundOrder, include_items=False):
    d = {
        "id": order.id, "orderNo": order.order_no, "supplier": order.supplier,
        "operator": order.operator, "status": order.status, "remark": order.remark,
        "createdAt": iso_utc(order.created_at),
        "statusChangedAt": iso_utc(order.status_changed_at),
    }
    if include_items:
        d["items"] = [_item_out(i) for i in order.items]
    return d


@router.get("/")
def list_orders(
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(WmsInboundOrder)
    if status:
        q = q.filter(WmsInboundOrder.status == status)
    if search:
        q = q.filter(
            WmsInboundOrder.order_no.contains(search) |
            WmsInboundOrder.supplier.contains(search)
        )
    total = q.count()
    items = q.order_by(WmsInboundOrder.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    result = []
    for o in items:
        d = _order_out(o)
        d["itemsCount"] = len(o.items)
        result.append(d)
    return {"items": result, "total": total, "page": page, "page_size": page_size}


@router.get("/suppliers")
def list_suppliers(db: Session = Depends(get_db)):
    rows = db.query(WmsInboundOrder.supplier).filter(
        WmsInboundOrder.supplier.isnot(None),
        WmsInboundOrder.supplier != "",
    ).distinct().all()
    return [r[0] for r in rows]


@router.post("/")
def create_order(body: CreateOrderBody, db: Session = Depends(get_db)):
    order_no = _gen_order_no(db, "IN")
    order = WmsInboundOrder(
        order_no=order_no,
        supplier=body.supplier,
        operator=body.operator,
        remark=body.remark,
        status_changed_at=datetime.utcnow(),
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return _order_out(order, include_items=True)


@router.get("/{id}")
def get_order(id: int, db: Session = Depends(get_db)):
    order = db.query(WmsInboundOrder).options(
        joinedload(WmsInboundOrder.items).joinedload(WmsInboundItem.product),
        joinedload(WmsInboundOrder.items).joinedload(WmsInboundItem.warehouse),
    ).filter(WmsInboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "入库单不存在")
    return _order_out(order, include_items=True)


@router.put("/{id}/supplier")
def update_supplier(id: int, body: UpdateSupplierBody, db: Session = Depends(get_db)):
    order = db.query(WmsInboundOrder).filter(WmsInboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "入库单不存在")
    order.supplier = body.supplier
    db.commit()
    return {"message": "ok"}


@router.put("/{id}/remark")
def update_remark(id: int, body: UpdateRemarkBody, db: Session = Depends(get_db)):
    order = db.query(WmsInboundOrder).filter(WmsInboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "入库单不存在")
    order.remark = body.remark
    db.commit()
    return {"message": "ok"}


@router.post("/{id}/items")
def add_item(id: int, body: AddItemBody, db: Session = Depends(get_db)):
    order = db.query(WmsInboundOrder).filter(WmsInboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "入库单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的入库单")

    warehouse = db.query(WmsWarehouse).filter(WmsWarehouse.id == body.warehouse_id).first()
    if not warehouse:
        raise HTTPException(404, "仓库不存在")

    product = None
    serial_no = None

    if body.barcode:
        product = db.query(WmsProduct).filter(WmsProduct.barcode == body.barcode).first()
        if not product:
            raise HTTPException(404, f"未找到条形码对应商品: {body.barcode}")

    elif body.serial_no:
        serial_no = body.serial_no
        if body.product_id:
            product = db.query(WmsProduct).filter(WmsProduct.id == body.product_id).first()
        else:
            existing_serial = db.query(WmsSerialNumber).filter(
                WmsSerialNumber.serial_no == serial_no
            ).first()
            if existing_serial:
                product = existing_serial.product
            else:
                raise HTTPException(404, f"序列号未登记: {serial_no}")

    elif body.product_id:
        product = db.query(WmsProduct).filter(WmsProduct.id == body.product_id).first()
        if not product:
            raise HTTPException(404, "物料不存在")
        if product.enable_serial:
            raise HTTPException(400, "该物料按序列号追踪，请通过扫码/登记序列号入库")

    else:
        raise HTTPException(400, "必须提供 barcode、serial_no 或 product_id")

    assert_not_locked(db, body.warehouse_id, product.id)

    inbound_at = None
    if body.inbound_at:
        try:
            inbound_at = _parse_utc_iso(body.inbound_at)
        except ValueError:
            raise HTTPException(400, "入库时间格式不正确")

    quantity = 1 if serial_no else body.quantity
    item = WmsInboundItem(
        order_id=id,
        product_id=product.id,
        warehouse_id=body.warehouse_id,
        quantity=quantity,
        serial_no=serial_no,
        inbound_at=inbound_at,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    _ = item.product
    _ = item.warehouse
    return _item_out(item)


@router.delete("/{id}/items/{item_id}")
def remove_item(id: int, item_id: int, db: Session = Depends(get_db)):
    order = db.query(WmsInboundOrder).filter(WmsInboundOrder.id == id).first()
    if not order or order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的入库单")
    item = db.query(WmsInboundItem).filter(
        WmsInboundItem.id == item_id, WmsInboundItem.order_id == id
    ).first()
    if not item:
        raise HTTPException(404, "明细不存在")
    db.delete(item)
    db.commit()
    return {"message": "已删除"}


@router.post("/{id}/confirm")
def confirm_order(id: int, db: Session = Depends(get_db)):
    order = db.query(WmsInboundOrder).options(
        joinedload(WmsInboundOrder.items)
    ).filter(WmsInboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "入库单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能确认草稿状态的入库单")
    if not order.items:
        raise HTTPException(400, "入库单为空")

    for item in order.items:
        assert_not_locked(db, item.warehouse_id, item.product_id)

    for item in order.items:
        # Upsert inventory
        inv = db.query(WmsInventory).filter(
            WmsInventory.product_id == item.product_id,
            WmsInventory.warehouse_id == item.warehouse_id,
        ).first()
        if inv:
            inv.quantity += item.quantity
        else:
            inv = WmsInventory(
                product_id=item.product_id,
                warehouse_id=item.warehouse_id,
                quantity=item.quantity,
            )
            db.add(inv)
        db.flush()

        # Stock transaction
        tx = WmsStockTransaction(
            product_id=item.product_id,
            warehouse_id=item.warehouse_id,
            type="in",
            quantity=item.quantity,
            balance=inv.quantity,
            reference_id=order.id,
            operator=order.operator,
        )
        db.add(tx)

        # Serial number tracking
        if item.serial_no:
            existing = db.query(WmsSerialNumber).filter(
                WmsSerialNumber.serial_no == item.serial_no
            ).first()
            if existing:
                existing.status = "in_stock"
                existing.warehouse_id = item.warehouse_id
                existing.product_id = item.product_id
            else:
                db.add(WmsSerialNumber(
                    serial_no=item.serial_no,
                    product_id=item.product_id,
                    status="in_stock",
                    warehouse_id=item.warehouse_id,
                ))

    order.status = "confirmed"
    order.status_changed_at = datetime.utcnow()
    db.commit()
    return {"message": "入库成功", "order_no": order.order_no}


@router.delete("/{id}")
def delete_order(id: int, db: Session = Depends(get_db)):
    order = db.query(WmsInboundOrder).filter(WmsInboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "入库单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能删除草稿状态的入库单")
    db.delete(order)
    db.commit()
    return {"message": "删除成功"}
