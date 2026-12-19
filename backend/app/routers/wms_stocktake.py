from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from typing import Optional
from pydantic import BaseModel
from datetime import datetime

from app.database_wms import get_wms_db as get_db
from app.deps_wms_auth import get_current_wms_admin, get_current_wms_user
from app.models.wms import (
    WmsStocktakeSession, WmsStocktakeQuantityLine, WmsStocktakeSerialLine,
    WmsWarehouse, WmsProduct, WmsInventory, WmsSerialNumber, WmsStockTransaction, WmsUser,
)
from app.utils_datetime import iso_utc

router = APIRouter()

ACTIVE_STATUSES = ("draft", "submitted")

# 差异分级阈值：超过任一条即视为"大差异"，需要管理员/财务复核后才能确认调整
REVIEW_QTY_THRESHOLD = 5
REVIEW_VALUE_THRESHOLD = 1000.0

STOCKTAKE_TYPES = ("daily", "monthly", "quarterly", "annual")


class CreateSessionBody(BaseModel):
    warehouse_id: int
    stocktake_type: str = "monthly"
    category: Optional[str] = None
    product_ids: Optional[list[int]] = None


class UpdateQuantityLineBody(BaseModel):
    counted_quantity: Optional[int] = None
    reason: Optional[str] = None


class UpdateSerialLineReasonBody(BaseModel):
    reason: Optional[str] = None


class ScanBody(BaseModel):
    serial_no: str


def _needs_review(diff: Optional[int], unit_price: Optional[float]) -> bool:
    if not diff:
        return False
    if abs(diff) >= REVIEW_QTY_THRESHOLD:
        return True
    if unit_price and abs(diff) * unit_price >= REVIEW_VALUE_THRESHOLD:
        return True
    return False


def _gen_session_no(db: Session) -> str:
    today = datetime.now().strftime("%Y%m%d")
    like = f"STK{today}%"
    last = db.query(WmsStocktakeSession.session_no).filter(
        WmsStocktakeSession.session_no.like(like)
    ).order_by(WmsStocktakeSession.session_no.desc()).first()
    seq = int(last[0][-3:]) + 1 if last else 1
    return f"STK{today}{seq:03d}"


def _quantity_line_out(line: WmsStocktakeQuantityLine):
    counted = line.counted_quantity
    diff = (counted - line.system_quantity) if counted is not None else None
    return {
        "id": line.id,
        "product": {
            "id": line.product.id, "sku": line.product.sku, "name": line.product.name,
            "unit": line.product.unit, "barcode": line.product.barcode,
        },
        "systemQuantity": line.system_quantity,
        "countedQuantity": counted,
        "diff": diff,
        "countedAt": iso_utc(line.counted_at),
        "reason": line.reason,
        "needsReview": _needs_review(diff, line.product.unit_price),
        "reviewed": line.reviewed,
    }


def _serial_line_out(line: WmsStocktakeSerialLine):
    return {
        "id": line.id,
        "product": {"id": line.product.id, "sku": line.product.sku, "name": line.product.name},
        "serialNo": line.serial_no,
        "scanned": line.scanned,
        "scannedAt": iso_utc(line.scanned_at),
        "reason": line.reason,
        "needsReview": not line.scanned,
        "reviewed": line.reviewed,
    }


def _session_out(session: WmsStocktakeSession, include_lines=False):
    d = {
        "id": session.id,
        "sessionNo": session.session_no,
        "warehouse": {"id": session.warehouse.id, "name": session.warehouse.name} if session.warehouse else None,
        "status": session.status,
        "stocktakeType": session.stocktake_type,
        "operator": session.operator,
        "createdAt": iso_utc(session.created_at),
        "submittedAt": iso_utc(session.submitted_at),
        "confirmedAt": iso_utc(session.confirmed_at),
        "createdByUserId": session.created_by_user_id,
        "remark": session.remark,
    }
    if include_lines:
        d["quantityLines"] = [_quantity_line_out(l) for l in session.quantity_lines]
        d["serialLines"] = [_serial_line_out(l) for l in session.serial_lines]
    return d


@router.get("/")
def list_sessions(
    status: Optional[str] = None,
    warehouse_id: Optional[int] = None,
    stocktake_type: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(WmsStocktakeSession).options(joinedload(WmsStocktakeSession.warehouse))
    if status:
        q = q.filter(WmsStocktakeSession.status == status)
    if warehouse_id:
        q = q.filter(WmsStocktakeSession.warehouse_id == warehouse_id)
    if stocktake_type:
        q = q.filter(WmsStocktakeSession.stocktake_type == stocktake_type)
    total = q.count()
    items = q.order_by(WmsStocktakeSession.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_session_out(s) for s in items], "total": total, "page": page, "page_size": page_size}


@router.get("/{id}")
def get_session(id: int, db: Session = Depends(get_db)):
    session_obj = db.query(WmsStocktakeSession).options(
        joinedload(WmsStocktakeSession.warehouse),
        joinedload(WmsStocktakeSession.quantity_lines).joinedload(WmsStocktakeQuantityLine.product),
        joinedload(WmsStocktakeSession.serial_lines).joinedload(WmsStocktakeSerialLine.product),
    ).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    return _session_out(session_obj, include_lines=True)


@router.post("/")
def create_session(
    body: CreateSessionBody,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    warehouse = db.query(WmsWarehouse).filter(WmsWarehouse.id == body.warehouse_id).first()
    if not warehouse:
        raise HTTPException(404, "仓库不存在")
    if body.stocktake_type not in STOCKTAKE_TYPES:
        raise HTTPException(400, f"盘点类型不合法，须为：{'/'.join(STOCKTAKE_TYPES)}")

    active = db.query(WmsStocktakeSession).filter(
        WmsStocktakeSession.warehouse_id == body.warehouse_id,
        WmsStocktakeSession.status.in_(ACTIVE_STATUSES),
    ).first()
    if active:
        raise HTTPException(400, f"该仓库已有进行中的盘点单（{active.session_no}），请先提交或作废")

    session_obj = WmsStocktakeSession(
        session_no=_gen_session_no(db),
        warehouse_id=body.warehouse_id,
        stocktake_type=body.stocktake_type,
        operator=user.display_name,
        created_by_user_id=user.id,
    )
    db.add(session_obj)
    db.flush()

    inv_q = db.query(WmsInventory).join(WmsProduct).filter(
        WmsInventory.warehouse_id == body.warehouse_id,
        WmsProduct.enable_serial.is_(False),
    )
    serial_q = db.query(WmsSerialNumber).join(WmsProduct).filter(
        WmsSerialNumber.warehouse_id == body.warehouse_id,
        WmsSerialNumber.status == "in_stock",
    )
    if body.product_ids:
        inv_q = inv_q.filter(WmsInventory.product_id.in_(body.product_ids))
        serial_q = serial_q.filter(WmsSerialNumber.product_id.in_(body.product_ids))
    elif body.category:
        inv_q = inv_q.filter(WmsProduct.category == body.category)
        serial_q = serial_q.filter(WmsProduct.category == body.category)

    inv_rows = inv_q.all()
    for inv in inv_rows:
        db.add(WmsStocktakeQuantityLine(
            session_id=session_obj.id,
            product_id=inv.product_id,
            system_quantity=inv.quantity,
        ))

    serial_rows = serial_q.all()
    for s in serial_rows:
        db.add(WmsStocktakeSerialLine(
            session_id=session_obj.id,
            product_id=s.product_id,
            serial_id=s.id,
            serial_no=s.serial_no,
        ))

    db.commit()
    return get_session(session_obj.id, db)


@router.put("/{id}/quantity-lines/{line_id}")
def update_quantity_line(
    id: int,
    line_id: int,
    body: UpdateQuantityLineBody,
    _user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    session_obj = db.query(WmsStocktakeSession).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    if session_obj.status != "draft":
        raise HTTPException(400, "只能修改盘点中状态的盘点单")

    line = db.query(WmsStocktakeQuantityLine).filter(
        WmsStocktakeQuantityLine.id == line_id, WmsStocktakeQuantityLine.session_id == id,
    ).first()
    if not line:
        raise HTTPException(404, "明细不存在")

    line.counted_quantity = body.counted_quantity
    line.counted_at = datetime.utcnow() if body.counted_quantity is not None else None
    if body.reason is not None:
        line.reason = body.reason
    db.commit()
    return _quantity_line_out(line)


@router.put("/{id}/serial-lines/{line_id}/reason")
def update_serial_line_reason(
    id: int,
    line_id: int,
    body: UpdateSerialLineReasonBody,
    _user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    session_obj = db.query(WmsStocktakeSession).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    if session_obj.status not in ACTIVE_STATUSES:
        raise HTTPException(400, "只能在盘点中或待确认状态下登记原因")

    line = db.query(WmsStocktakeSerialLine).filter(
        WmsStocktakeSerialLine.id == line_id, WmsStocktakeSerialLine.session_id == id,
    ).first()
    if not line:
        raise HTTPException(404, "明细不存在")

    line.reason = body.reason
    db.commit()
    return _serial_line_out(line)


@router.post("/{id}/quantity-lines/{line_id}/review")
def review_quantity_line(
    id: int,
    line_id: int,
    admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    session_obj = db.query(WmsStocktakeSession).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    if session_obj.status != "submitted":
        raise HTTPException(400, "只能复核待确认状态的盘点单")

    line = db.query(WmsStocktakeQuantityLine).filter(
        WmsStocktakeQuantityLine.id == line_id, WmsStocktakeQuantityLine.session_id == id,
    ).first()
    if not line:
        raise HTTPException(404, "明细不存在")

    line.reviewed = True
    db.commit()
    return _quantity_line_out(line)


@router.post("/{id}/serial-lines/{line_id}/review")
def review_serial_line(
    id: int,
    line_id: int,
    admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    session_obj = db.query(WmsStocktakeSession).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    if session_obj.status != "submitted":
        raise HTTPException(400, "只能复核待确认状态的盘点单")

    line = db.query(WmsStocktakeSerialLine).filter(
        WmsStocktakeSerialLine.id == line_id, WmsStocktakeSerialLine.session_id == id,
    ).first()
    if not line:
        raise HTTPException(404, "明细不存在")

    line.reviewed = True
    db.commit()
    return _serial_line_out(line)


@router.post("/{id}/scan")
def scan_code(
    id: int,
    body: ScanBody,
    _user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    session_obj = db.query(WmsStocktakeSession).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    if session_obj.status != "draft":
        raise HTTPException(400, "只能在盘点中状态扫描")

    code = body.serial_no

    line = db.query(WmsStocktakeSerialLine).filter(
        WmsStocktakeSerialLine.session_id == id,
        WmsStocktakeSerialLine.serial_no == code,
    ).first()
    if line:
        line.scanned = True
        line.scanned_at = datetime.utcnow()
        db.commit()
        return {"type": "serial", **_serial_line_out(line)}

    serial = db.query(WmsSerialNumber).filter(WmsSerialNumber.serial_no == code).first()
    if serial:
        if serial.status == "out_stock":
            raise HTTPException(400, "该设备已出库，不在库存中")
        if serial.status == "lost":
            raise HTTPException(400, "该设备已被标记为盘亏，不在本次盘点范围内")
        if serial.warehouse_id != session_obj.warehouse_id:
            other = db.query(WmsWarehouse).filter(WmsWarehouse.id == serial.warehouse_id).first()
            other_name = other.name if other else "未知仓库"
            raise HTTPException(400, f"该序列号属于其他仓库（{other_name}），不在本次盘点范围内")
        raise HTTPException(400, "该序列号在盘点单创建后才入库，不在本次盘点快照范围内")

    # 不是序列号，尝试按条形码匹配本次盘点范围内的数量类物料，扫一次实盘数量+1
    qline = db.query(WmsStocktakeQuantityLine).join(WmsProduct).filter(
        WmsStocktakeQuantityLine.session_id == id,
        WmsProduct.barcode == code,
    ).first()
    if qline:
        qline.counted_quantity = (qline.counted_quantity or 0) + 1
        qline.counted_at = datetime.utcnow()
        db.commit()
        return {"type": "quantity", **_quantity_line_out(qline)}

    raise HTTPException(404, "未识别该条码/序列号，或不在本次盘点范围内")


@router.post("/{id}/submit")
def submit_session(
    id: int,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    session_obj = db.query(WmsStocktakeSession).options(
        joinedload(WmsStocktakeSession.quantity_lines).joinedload(WmsStocktakeQuantityLine.product),
        joinedload(WmsStocktakeSession.serial_lines),
    ).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    if session_obj.status != "draft":
        raise HTTPException(400, "只能提交盘点中状态的盘点单")

    missing_reason = []
    for line in session_obj.quantity_lines:
        if line.counted_quantity is None:
            continue
        diff = line.counted_quantity - line.system_quantity
        if diff != 0 and not (line.reason and line.reason.strip()):
            missing_reason.append(line.product.name)
    for line in session_obj.serial_lines:
        if not line.scanned and not (line.reason and line.reason.strip()):
            missing_reason.append(line.product.name)
    if missing_reason:
        names = "、".join(missing_reason[:5]) + ("等" if len(missing_reason) > 5 else "")
        raise HTTPException(400, f"存在差异但未填写原因：{names}，请先登记原因再提交")

    session_obj.status = "submitted"
    session_obj.submitted_at = datetime.utcnow()
    session_obj.submitted_by_user_id = user.id
    db.commit()
    return {"message": "已提交，等待管理员确认", "status": session_obj.status}


def _apply_stocktake(session_obj: WmsStocktakeSession, db: Session, admin: WmsUser):
    from app.manufacturing.stock_bridge import guard
    for line in [*session_obj.quantity_lines,*session_obj.serial_lines]:
        guard(db,session_obj.warehouse_id,line.product_id)
    for line in session_obj.quantity_lines:
        if line.counted_quantity is None:
            continue
        diff = line.counted_quantity - line.system_quantity
        if diff == 0:
            continue
        inv = db.query(WmsInventory).filter(
            WmsInventory.product_id == line.product_id,
            WmsInventory.warehouse_id == session_obj.warehouse_id,
        ).first()
        if not inv:
            continue
        inv.quantity += diff
        db.flush()
        db.add(WmsStockTransaction(
            product_id=line.product_id,
            warehouse_id=session_obj.warehouse_id,
            type="adjust",
            quantity=diff,
            balance=inv.quantity,
            reference_id=session_obj.id,
            operator=admin.display_name,
        ))

    for line in session_obj.serial_lines:
        if line.scanned:
            continue
        serial = line.serial
        if not serial or serial.status != "in_stock" or serial.warehouse_id != session_obj.warehouse_id:
            continue
        serial.status = "lost"
        serial.warehouse_id = None
        inv = db.query(WmsInventory).filter(
            WmsInventory.product_id == line.product_id,
            WmsInventory.warehouse_id == session_obj.warehouse_id,
        ).first()
        if inv:
            inv.quantity -= 1
            db.flush()
            db.add(WmsStockTransaction(
                product_id=line.product_id,
                warehouse_id=session_obj.warehouse_id,
                type="adjust",
                quantity=-1,
                balance=inv.quantity,
                reference_id=session_obj.id,
                operator=admin.display_name,
            ))

    session_obj.status = "confirmed"
    session_obj.confirmed_at = datetime.utcnow()
    session_obj.confirmed_by_user_id = admin.id
    db.commit()


@router.post("/{id}/confirm")
def confirm_session(
    id: int,
    admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    session_obj = db.query(WmsStocktakeSession).options(
        joinedload(WmsStocktakeSession.quantity_lines).joinedload(WmsStocktakeQuantityLine.product),
        joinedload(WmsStocktakeSession.serial_lines).joinedload(WmsStocktakeSerialLine.serial),
    ).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    if session_obj.status != "submitted":
        raise HTTPException(400, "只能确认已提交状态的盘点单")

    unreviewed = []
    for line in session_obj.quantity_lines:
        diff = (line.counted_quantity - line.system_quantity) if line.counted_quantity is not None else None
        if _needs_review(diff, line.product.unit_price) and not line.reviewed:
            unreviewed.append(line.product.name)
    for line in session_obj.serial_lines:
        if not line.scanned and not line.reviewed:
            unreviewed.append(line.product.name)
    if unreviewed:
        names = "、".join(unreviewed[:5]) + ("等" if len(unreviewed) > 5 else "")
        raise HTTPException(400, f"存在大差异尚未复核：{names}，请先逐条复核后再确认调整")

    _apply_stocktake(session_obj, db, admin)
    return {"message": "已确认调整", "status": session_obj.status}


@router.post("/{id}/cancel")
def cancel_session(
    id: int,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    session_obj = db.query(WmsStocktakeSession).filter(WmsStocktakeSession.id == id).first()
    if not session_obj:
        raise HTTPException(404, "盘点单不存在")
    if session_obj.status not in ACTIVE_STATUSES:
        raise HTTPException(400, "只能作废盘点中或待确认状态的盘点单")
    if not user.is_admin and session_obj.created_by_user_id != user.id:
        raise HTTPException(403, "只有创建人或管理员可以作废")

    session_obj.status = "cancelled"
    db.commit()
    return {"message": "已作废"}
