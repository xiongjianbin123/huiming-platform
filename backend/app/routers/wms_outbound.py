from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload
from typing import Optional
from pydantic import BaseModel
from datetime import datetime, timezone

from app.database_wms import get_wms_db as get_db
from app.deps_wms_auth import get_current_wms_admin, get_current_wms_user
from app.models.wms import (
    WmsOutboundOrder, WmsOutboundItem, WmsProduct, WmsWarehouse,
    WmsInventory, WmsSerialNumber, WmsStockTransaction,
    WmsApprovalChainStep, WmsOutboundApproval, WmsUser,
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
    customer: Optional[str] = None
    operator: Optional[str] = None
    remark: Optional[str] = None
    reason: Optional[str] = None


class AddItemBody(BaseModel):
    barcode: Optional[str] = None
    serial_no: Optional[str] = None
    product_id: Optional[int] = None
    warehouse_id: Optional[int] = None
    quantity: int = 1
    outbound_at: Optional[str] = None


class UpdateCustomerBody(BaseModel):
    customer: Optional[str] = None


class UpdateReasonBody(BaseModel):
    reason: Optional[str] = None


class UpdateRemarkBody(BaseModel):
    remark: Optional[str] = None


class ApprovalActionBody(BaseModel):
    comment: Optional[str] = None


class RejectBody(BaseModel):
    comment: str


class SubmitOrderBody(BaseModel):
    approver_user_ids: Optional[list[int]] = None


class ConfirmOverrideBody(BaseModel):
    reason: str


def _gen_order_no(db: Session) -> str:
    today = datetime.now().strftime("%Y%m%d")
    like = f"OUT{today}%"
    last = db.query(WmsOutboundOrder.order_no).filter(
        WmsOutboundOrder.order_no.like(like)
    ).order_by(WmsOutboundOrder.order_no.desc()).first()
    seq = int(last[0][-3:]) + 1 if last else 1
    return f"OUT{today}{seq:03d}"


def _item_out(item: WmsOutboundItem):
    return {
        "id": item.id,
        "quantity": item.quantity,
        "serialNo": item.serial_no,
        "createdAt": iso_utc(item.created_at),
        "outboundAt": iso_utc(item.outbound_at),
        "product": {
            "id": item.product.id, "barcode": item.product.barcode,
            "sku": item.product.sku, "name": item.product.name,
            "unit": item.product.unit,
        },
        "warehouse": {"id": item.warehouse.id, "name": item.warehouse.name} if item.warehouse else None,
    }


def _approval_out(a: WmsOutboundApproval):
    return {
        "id": a.id,
        "submissionNo": a.submission_no,
        "stepOrder": a.step_order,
        "stepLabel": a.step_label,
        "requiredApproverName": a.required_approver.display_name if a.required_approver else None,
        "status": a.status,
        "actorName": a.actor.display_name if a.actor else None,
        "comment": a.comment,
        "actedAt": iso_utc(a.acted_at),
    }


def _order_out(order: WmsOutboundOrder, include_items=False):
    d = {
        "id": order.id, "orderNo": order.order_no, "customer": order.customer,
        "operator": order.operator, "status": order.status, "remark": order.remark,
        "reason": order.reason,
        "createdAt": iso_utc(order.created_at),
        "statusChangedAt": iso_utc(order.status_changed_at),
        "submittedByUserId": order.submitted_by_user_id,
        "submissionNo": order.submission_no,
    }
    if include_items:
        d["items"] = [_item_out(i) for i in order.items]
        approvals = sorted(order.approvals, key=lambda a: (a.submission_no, a.step_order))
        d["approvals"] = [_approval_out(a) for a in approvals]
        current = None
        if order.status == "pending_approval":
            pending = [a for a in approvals if a.submission_no == order.submission_no and a.status == "pending"]
            if pending:
                current = min(pending, key=lambda a: a.step_order)
        d["currentApproverName"] = current.required_approver.display_name if current and current.required_approver else None
    return d


def _current_step(db: Session, order: WmsOutboundOrder) -> Optional[WmsOutboundApproval]:
    return (
        db.query(WmsOutboundApproval)
        .filter(
            WmsOutboundApproval.order_id == order.id,
            WmsOutboundApproval.submission_no == order.submission_no,
            WmsOutboundApproval.status == "pending",
        )
        .order_by(WmsOutboundApproval.step_order)
        .first()
    )


def _deduct_stock_and_finalize(order: WmsOutboundOrder, db: Session, actor: Optional[WmsUser]):
    for item in order.items:
        assert_not_locked(db, item.warehouse_id, item.product_id)

    for item in order.items:
        inv = db.query(WmsInventory).filter(
            WmsInventory.product_id == item.product_id,
            WmsInventory.warehouse_id == item.warehouse_id,
        ).first()
        if not inv or inv.quantity < item.quantity:
            current = inv.quantity if inv else 0
            raise HTTPException(400, f"库存不足，product_id={item.product_id}, 当前={current}, 需要={item.quantity}")

        inv.quantity -= item.quantity
        db.flush()

        tx = WmsStockTransaction(
            product_id=item.product_id,
            warehouse_id=item.warehouse_id,
            type="out",
            quantity=-item.quantity,
            balance=inv.quantity,
            reference_id=order.id,
            operator=actor.display_name if actor else order.operator,
        )
        db.add(tx)

        if item.serial_no:
            s = db.query(WmsSerialNumber).filter(
                WmsSerialNumber.serial_no == item.serial_no
            ).first()
            if s:
                s.status = "out_stock"
                s.warehouse_id = None

    order.status = "confirmed"
    order.status_changed_at = datetime.utcnow()
    db.commit()


@router.get("/")
def list_orders(
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    q = db.query(WmsOutboundOrder)
    if status:
        q = q.filter(WmsOutboundOrder.status == status)
    if search:
        q = q.filter(
            WmsOutboundOrder.order_no.contains(search) |
            WmsOutboundOrder.customer.contains(search)
        )
    total = q.count()
    items = q.order_by(WmsOutboundOrder.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    result = []
    for o in items:
        d = _order_out(o)
        d["itemsCount"] = len(o.items)
        result.append(d)
    return {"items": result, "total": total, "page": page, "page_size": page_size}


@router.get("/customers")
def list_customers(db: Session = Depends(get_db)):
    rows = db.query(WmsOutboundOrder.customer).filter(
        WmsOutboundOrder.customer.isnot(None),
        WmsOutboundOrder.customer != "",
    ).distinct().all()
    return [r[0] for r in rows]


@router.get("/pending-for-me")
def pending_for_me(
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    orders = db.query(WmsOutboundOrder).options(
        joinedload(WmsOutboundOrder.items).joinedload(WmsOutboundItem.product),
        joinedload(WmsOutboundOrder.items).joinedload(WmsOutboundItem.warehouse),
        joinedload(WmsOutboundOrder.approvals).joinedload(WmsOutboundApproval.required_approver),
        joinedload(WmsOutboundOrder.approvals).joinedload(WmsOutboundApproval.actor),
    ).filter(WmsOutboundOrder.status == "pending_approval").order_by(WmsOutboundOrder.id.desc()).all()

    result = []
    for o in orders:
        step = _current_step(db, o)
        if step and step.required_approver_user_id == user.id:
            result.append(_order_out(o, include_items=True))
    return result


@router.post("/")
def create_order(body: CreateOrderBody, db: Session = Depends(get_db)):
    if not body.reason or not body.reason.strip():
        raise HTTPException(400, "请填写领用事由")
    order = WmsOutboundOrder(
        order_no=_gen_order_no(db),
        customer=body.customer,
        operator=body.operator,
        remark=body.remark,
        reason=body.reason.strip(),
        status_changed_at=datetime.utcnow(),
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return _order_out(order, include_items=True)


@router.get("/{id}")
def get_order(id: int, db: Session = Depends(get_db)):
    order = db.query(WmsOutboundOrder).options(
        joinedload(WmsOutboundOrder.items).joinedload(WmsOutboundItem.product),
        joinedload(WmsOutboundOrder.items).joinedload(WmsOutboundItem.warehouse),
        joinedload(WmsOutboundOrder.approvals).joinedload(WmsOutboundApproval.required_approver),
        joinedload(WmsOutboundOrder.approvals).joinedload(WmsOutboundApproval.actor),
    ).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    return _order_out(order, include_items=True)


@router.put("/{id}/customer")
def update_customer(id: int, body: UpdateCustomerBody, db: Session = Depends(get_db)):
    order = db.query(WmsOutboundOrder).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    order.customer = body.customer
    db.commit()
    return {"message": "ok"}


@router.put("/{id}/reason")
def update_reason(id: int, body: UpdateReasonBody, db: Session = Depends(get_db)):
    order = db.query(WmsOutboundOrder).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的出库单")
    order.reason = body.reason
    db.commit()
    return {"message": "ok"}


@router.put("/{id}/remark")
def update_remark(id: int, body: UpdateRemarkBody, db: Session = Depends(get_db)):
    order = db.query(WmsOutboundOrder).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    order.remark = body.remark
    db.commit()
    return {"message": "ok"}


@router.post("/{id}/items")
def add_item(id: int, body: AddItemBody, db: Session = Depends(get_db)):
    order = db.query(WmsOutboundOrder).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的出库单")

    product = None
    serial_no = None
    warehouse_id = body.warehouse_id

    if body.product_id and not body.barcode:
        product = db.query(WmsProduct).filter(WmsProduct.id == body.product_id).first()
        if not product:
            raise HTTPException(404, "物料不存在")
        if not warehouse_id:
            raise HTTPException(400, "请选择出库仓库")
        if product.enable_serial:
            if not body.serial_no:
                raise HTTPException(400, "该物料按序列号追踪，请提供资产编号/序列号")
            serial_no = body.serial_no
            existing = db.query(WmsSerialNumber).filter(
                WmsSerialNumber.serial_no == serial_no
            ).first()
            if not existing:
                raise HTTPException(404, f"序列号未登记，请先入库: {serial_no}")
            if existing.product_id != product.id:
                raise HTTPException(400, "该序列号与所选物料不匹配")
            if existing.status != "in_stock":
                status_label = {"out_stock": "已出库", "lost": "盘亏"}.get(existing.status, existing.status)
                raise HTTPException(400, f"该设备当前状态为「{status_label}」，无法出库")
            warehouse_id = existing.warehouse_id
        else:
            inv = db.query(WmsInventory).filter(
                WmsInventory.product_id == product.id,
                WmsInventory.warehouse_id == warehouse_id,
            ).first()
            if not inv or inv.quantity < body.quantity:
                raise HTTPException(400, f"库存不足（当前库存: {inv.quantity if inv else 0}）")

    elif body.barcode:
        product = db.query(WmsProduct).filter(WmsProduct.barcode == body.barcode).first()
        if not product:
            raise HTTPException(404, f"未找到条形码对应商品: {body.barcode}")
        if not warehouse_id:
            raise HTTPException(400, "条形码出库必须指定仓库")
        inv = db.query(WmsInventory).filter(
            WmsInventory.product_id == product.id,
            WmsInventory.warehouse_id == warehouse_id,
        ).first()
        if not inv or inv.quantity < body.quantity:
            raise HTTPException(400, f"库存不足（当前库存: {inv.quantity if inv else 0}）")

    elif body.serial_no:
        serial_no = body.serial_no
        existing = db.query(WmsSerialNumber).filter(
            WmsSerialNumber.serial_no == serial_no
        ).first()
        if not existing:
            raise HTTPException(404, f"序列号未登记，请先入库: {serial_no}")
        if existing.status != "in_stock":
            status_label = {"out_stock": "已出库", "lost": "盘亏"}.get(existing.status, existing.status)
            raise HTTPException(400, f"该设备当前状态为「{status_label}」，无法出库")
        product = existing.product
        warehouse_id = existing.warehouse_id
    else:
        raise HTTPException(400, "必须提供 barcode 或 serial_no")

    assert_not_locked(db, warehouse_id, product.id)

    outbound_at = datetime.utcnow()
    if body.outbound_at:
        try:
            outbound_at = _parse_utc_iso(body.outbound_at)
        except ValueError:
            raise HTTPException(400, "出库时间格式不正确")

    quantity = 1 if serial_no else body.quantity
    item = WmsOutboundItem(
        order_id=id,
        product_id=product.id,
        warehouse_id=warehouse_id,
        quantity=quantity,
        serial_no=serial_no,
        created_at=datetime.utcnow(),
        outbound_at=outbound_at,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    _ = item.product
    _ = item.warehouse
    return _item_out(item)


@router.delete("/{id}/items/{item_id}")
def remove_item(id: int, item_id: int, db: Session = Depends(get_db)):
    order = db.query(WmsOutboundOrder).filter(WmsOutboundOrder.id == id).first()
    if not order or order.status != "draft":
        raise HTTPException(400, "只能修改草稿状态的出库单")
    item = db.query(WmsOutboundItem).filter(
        WmsOutboundItem.id == item_id, WmsOutboundItem.order_id == id
    ).first()
    if not item:
        raise HTTPException(404, "明细不存在")
    db.delete(item)
    db.commit()
    return {"message": "已删除"}


@router.post("/{id}/submit")
def submit_order(
    id: int,
    body: SubmitOrderBody = SubmitOrderBody(),
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    order = db.query(WmsOutboundOrder).options(
        joinedload(WmsOutboundOrder.items)
    ).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能提交草稿状态的出库单")
    if not order.items:
        raise HTTPException(400, "出库单为空")
    if not order.reason or not order.reason.strip():
        raise HTTPException(400, "领用事由不能为空，请先填写")

    steps: list[dict]
    if body.approver_user_ids:
        approvers = {
            u.id: u for u in db.query(WmsUser).filter(
                WmsUser.id.in_(body.approver_user_ids), WmsUser.is_active.is_(True)
            ).all()
        }
        if len(approvers) != len(set(body.approver_user_ids)):
            raise HTTPException(400, "存在无效或已禁用的审批人")
        steps = [
            {"step_order": i, "label": approvers[uid].display_name, "approver_user_id": uid}
            for i, uid in enumerate(body.approver_user_ids, start=1)
        ]
    else:
        chain = (
            db.query(WmsApprovalChainStep)
            .filter(WmsApprovalChainStep.is_active.is_(True))
            .order_by(WmsApprovalChainStep.step_order)
            .all()
        )
        if not chain:
            raise HTTPException(400, "审批链未配置，请联系管理员")
        steps = [
            {"step_order": s.step_order, "label": s.label, "approver_user_id": s.approver_user_id}
            for s in chain
        ]

    order.submission_no = (order.submission_no or 0) + 1
    order.submitted_by_user_id = user.id
    order.submitted_at = datetime.utcnow()
    order.status = "pending_approval"
    order.status_changed_at = datetime.utcnow()

    for step in steps:
        db.add(WmsOutboundApproval(
            order_id=order.id,
            submission_no=order.submission_no,
            step_order=step["step_order"],
            step_label=step["label"],
            required_approver_user_id=step["approver_user_id"],
            status="pending",
        ))

    db.commit()
    return {"message": "已提交审批", "status": order.status}


@router.post("/{id}/approve")
def approve_order(
    id: int,
    body: ApprovalActionBody,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    order = db.query(WmsOutboundOrder).options(
        joinedload(WmsOutboundOrder.items)
    ).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    if order.status != "pending_approval":
        raise HTTPException(400, "该单据当前不在待审批状态")

    step = _current_step(db, order)
    if not step:
        raise HTTPException(400, "没有待处理的审批步骤")
    if step.required_approver_user_id != user.id:
        raise HTTPException(403, "还未轮到您审批")
    if order.submitted_by_user_id == user.id:
        raise HTTPException(403, "不能审批自己提交的单据，请联系管理员调整审批人或使用应急放行")

    step.status = "approved"
    step.actor_user_id = user.id
    step.comment = body.comment
    step.acted_at = datetime.utcnow()
    db.flush()

    if _current_step(db, order) is None:
        _deduct_stock_and_finalize(order, db, user)
    else:
        db.commit()

    return {"message": "已通过", "status": order.status}


@router.post("/{id}/reject")
def reject_order(
    id: int,
    body: RejectBody,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    if not body.comment:
        raise HTTPException(400, "驳回必须填写理由")

    order = db.query(WmsOutboundOrder).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    if order.status != "pending_approval":
        raise HTTPException(400, "该单据当前不在待审批状态")

    step = _current_step(db, order)
    if not step:
        raise HTTPException(400, "没有待处理的审批步骤")
    if step.required_approver_user_id != user.id:
        raise HTTPException(403, "还未轮到您审批")
    if order.submitted_by_user_id == user.id:
        raise HTTPException(403, "不能审批自己提交的单据，请联系管理员调整审批人或使用应急放行")

    step.status = "rejected"
    step.actor_user_id = user.id
    step.comment = body.comment
    step.acted_at = datetime.utcnow()
    order.status = "rejected"
    order.status_changed_at = datetime.utcnow()
    db.commit()
    return {"message": "已驳回"}


@router.post("/{id}/reset-to-draft")
def reset_to_draft(
    id: int,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    order = db.query(WmsOutboundOrder).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    if order.status != "rejected":
        raise HTTPException(400, "只有被驳回的单据才能退回草稿")
    if not user.is_admin and order.submitted_by_user_id != user.id:
        raise HTTPException(403, "只有提交人或管理员可以退回草稿")

    order.status = "draft"
    order.status_changed_at = datetime.utcnow()
    db.commit()
    return {"message": "已退回草稿"}


@router.post("/{id}/confirm")
def confirm_order_override(
    id: int,
    body: ConfirmOverrideBody,
    admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    order = db.query(WmsOutboundOrder).options(
        joinedload(WmsOutboundOrder.items)
    ).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    if order.status not in ("draft", "pending_approval"):
        raise HTTPException(400, "只能对草稿或待审批状态的出库单执行应急放行")
    if not order.items:
        raise HTTPException(400, "出库单为空")
    if not body.reason:
        raise HTTPException(400, "应急放行必须填写理由")

    submission_no = order.submission_no or 1
    db.add(WmsOutboundApproval(
        order_id=order.id,
        submission_no=submission_no,
        step_order=0,
        step_label="管理员应急放行",
        required_approver_user_id=admin.id,
        status="approved",
        actor_user_id=admin.id,
        comment=body.reason,
        acted_at=datetime.utcnow(),
    ))
    db.flush()
    _deduct_stock_and_finalize(order, db, admin)
    return {"message": "已应急放行", "order_no": order.order_no}


@router.delete("/{id}")
def delete_order(id: int, db: Session = Depends(get_db)):
    order = db.query(WmsOutboundOrder).filter(WmsOutboundOrder.id == id).first()
    if not order:
        raise HTTPException(404, "出库单不存在")
    if order.status != "draft":
        raise HTTPException(400, "只能删除草稿状态的出库单")
    db.delete(order)
    db.commit()
    return {"message": "删除成功"}
