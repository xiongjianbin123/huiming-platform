"""Explicit ERP stock allocation with immutable receipts and serialized SQLite writes."""
from contextlib import contextmanager, ExitStack
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
import json
from uuid import uuid4
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from app.models.inventory import Inventory
from app.models.material_requisition import MaterialRequisition
from app.models.material_issue import MaterialIssueReceipt, MaterialRequisitionEvent
from app.manufacturing.sources import fingerprint
from app.manufacturing import material_issue_quality as quality


def reject(message, status=409):
    raise HTTPException(status, message)


def amount(value, positive=False):
    try:
        result = Decimal(value) if value is not None else None
        if (result is None or not result.is_finite() or result < 0
                or positive and result == 0 or result >= Decimal('100000000000000')):
            raise ValueError()
        with localcontext() as context:
            context.prec = 80
            if result != result.quantize(Decimal('.0001')):
                raise ValueError()
        return result
    except (InvalidOperation, TypeError, ValueError):
        reject('数量需为有效非负数，最多4位小数；本次发料数量必须大于零')


def quantity(row):
    value = amount(row.实领数量 if row.实领数量 is not None else row.领料数量, True)
    if row.领料数量 is not None and value > amount(row.领料数量, True):
        reject('实领数量超过原单领料数量，请先更正并重新审核')
    if not row.物料编码 or not row.物料编码.strip():
        reject('物料编码缺失，请先更正原单')
    return value


def scalar(value):
    if isinstance(value, Decimal):
        return str(value)
    return value.isoformat() if hasattr(value, 'isoformat') else value


def verify_saved_quantities(row, fields):
    for field in ('领料数量', '实领数量'):
        if field in fields:
            actual, expected = getattr(row, field), fields[field]
            if actual != expected:
                reject('数量无法按原值精确保存，本次修改已回滚')


def snapshot(row):
    return {column.name: scalar(getattr(row, column.name)) for column in row.__table__.columns}


def actor(user):
    return {'id': user.id, 'username': user.username, 'name': user.display_name}


@contextmanager
def write_transaction(db):
    if db.new or db.dirty or db.deleted:
        reject('当前会话有未保存的修改，未启动扣库事务')
    if db.in_transaction():
        db.rollback()
    # Any source reservations entered by the operation remain held through ERP commit.
    with ExitStack() as reservations:
        try:
            db.execute(text('BEGIN IMMEDIATE'))
            db.expire_all()
            yield reservations
            db.commit()
        except HTTPException:
            db.rollback()
            raise
        except (IntegrityError, OperationalError):
            db.rollback()
            reject('库存或单据正在变化，本次未确认完成；请核对回执后重新读取')
        except Exception:
            db.rollback()
            raise


def event(db, row, action, user, before=None):
    value = {'requisition_id': row.id, 'action': action, 'actor': actor(user),
             'occurred_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),
             'before': before, 'after': snapshot(row)}
    db.add(MaterialRequisitionEvent(requisition_id=row.id, action=action,
        payload=json.dumps(value, ensure_ascii=False, allow_nan=False), fingerprint=fingerprint(value)))
    db.flush()


def decode(record):
    try:
        value = json.loads(record.payload)
        if not isinstance(value, dict) or fingerprint(value) != record.fingerprint:
            raise ValueError()
        if value.get('requisition_id') != record.requisition_id:
            raise ValueError()
        if not isinstance(value.get('actor'), dict) or not isinstance(value['actor'].get('id'), int) or not isinstance(value.get('occurred_at'), str):
            raise ValueError()
        if isinstance(record, MaterialRequisitionEvent) and value.get('action') != record.action:
            raise ValueError()
        if isinstance(record, MaterialIssueReceipt):
            if value.get('request_key') != record.request_key or not all(key in value for key in ('request_hash', 'actor', 'quantity', 'unit', 'allocations', 'requisition_before', 'requisition_after')):
                raise ValueError()
        return value | {'id': record.id}
    except (ValueError, TypeError):
        reject('原操作历史或回执完整性待核实，未重建或覆盖记录')


def get_receipt(db, req_id):
    record = db.query(MaterialIssueReceipt).filter_by(requisition_id=req_id).first()
    return decode(record) if record else None


def history(db, req_id):
    rows = db.query(MaterialRequisitionEvent).filter_by(requisition_id=req_id).order_by(MaterialRequisitionEvent.id).all()
    values = [decode(row) for row in rows]
    return {'total': len(values), 'items': values[-30:], 'has_earlier': len(values) > 30}


def get_row(db, req_id):
    row = db.query(MaterialRequisition).execution_options(populate_existing=True).filter_by(id=req_id).first()
    if row is None:
        reject('领料单不存在', 404)
    return row


def warehouse_key(stock):
    if isinstance(stock.仓库编码, str) and stock.仓库编码.strip():
        return ('code', stock.仓库编码)
    return ('name', stock.仓库名称) if isinstance(stock.仓库名称, str) and stock.仓库名称.strip() else ('name', '')


def issue_capacity(stock):
    on_hand, available, frozen = amount(stock.现有数量), amount(stock.可用库存), amount(stock.冻结数量)
    if frozen > on_hand:
        reject('冻结数量超过现有数量，库存口径需核对')
    return min(available, on_hand - frozen)


def preview(db, req_id, quality_db=None):
    row = get_row(db, req_id)
    events = history(db, req_id)
    receipt = get_receipt(db, req_id)
    stocks = db.query(Inventory).filter(Inventory.物料编码 == row.物料编码).order_by(Inventory.id).all() if row.物料编码 else []
    isolation = quality.read(stocks, quality_db)
    isolation_positions = {p['inventory_id']: p for p in isolation['positions']}
    reasons = []
    try:
        qty = quantity(row)
    except HTTPException as error:
        qty = None
        reasons.append(error.detail)
    if row.单据状态 != '已审核':
        reasons.append('发料前需审核原单；草稿、已领料及已作废单据不能扣库')
    if receipt:
        reasons.append('本单已有发料回执，不会再次扣库')
    specified = (row.仓库 or '').strip()
    matching = [s for s in stocks if specified in (s.仓库编码, s.仓库名称)] if specified else stocks
    if specified and len({warehouse_key(s) for s in matching}) > 1:
        reasons.append('原单仓库名称或编码匹配多个仓库，请先明确原单仓库')
    positions = []
    identities = [(warehouse_key(s), s.库位 or '') for s in stocks]
    for stock in stocks:
        errors = []
        capacity = None
        if specified and stock not in matching:
            errors.append('不在原单指定仓库')
        if not warehouse_key(stock)[1] or not stock.单位 or not stock.单位.strip():
            errors.append('仓库身份或数量单位缺失')
        if identities.count((warehouse_key(stock), stock.库位 or '')) > 1:
            errors.append('同仓库/库位存在重复记录，需先核实')
        try:
            capacity = issue_capacity(stock)
        except HTTPException as error:
            errors.append('现有、可用或冻结数量不可核对：' + error.detail)
        isolation_position = isolation_positions[stock.id]
        errors.extend(isolation_position['reasons'])
        positions.append({'source': snapshot(stock), 'issue_capacity':str(capacity) if capacity is not None else None, 'warehouse_key': fingerprint(warehouse_key(stock)), 'errors': errors, 'quality': isolation_position})
    if not isolation['readable']:
        reasons.append('制造隔离登记未能核对，不继续发料')
    elif positions and not any(not p['errors'] for p in positions):
        reasons.append('没有可用于本单的位置，请核对仓库、库存与隔离依据')
    last_event = events['items'][-1]['id'] if events['items'] else None
    source = {'requisition': snapshot(row), 'stocks': [snapshot(s) for s in stocks], 'event_version': last_event, 'quality_fingerprint': isolation['fingerprint']}
    return {'requisition': source['requisition'], 'quantity': str(qty) if qty is not None else None, 'request_key': str(uuid4()),
            'requisition_fingerprint': fingerprint({'requisition': source['requisition'], 'event_version': last_event}),
            'expected_fingerprint': fingerprint(source), 'positions': positions, 'reasons': reasons,
            'eligible': not reasons and any(not p['errors'] for p in positions), 'receipt': receipt,
            'history': events, 'quality': isolation, 'basis': '只扣减所选ERP账面库存；已联查平台隔离登记，WMS未同步，不代表实物出库或正式BOM/质量放行。原单未记录数量单位，需人工核对所选库存单位。'}


def mutate(db, req_id, action, user, fields=None, expected_fingerprint=None):
    with write_transaction(db):
        row = get_row(db, req_id)
        records = history(db, req_id)
        current_fingerprint = fingerprint({'requisition': snapshot(row), 'event_version': records['items'][-1]['id'] if records['items'] else None})
        if not expected_fingerprint or current_fingerprint != expected_fingerprint:
            reject('原单或操作历史已变化，请重新读取并核对')
        if db.query(MaterialIssueReceipt).filter_by(requisition_id=req_id).first() or row.单据状态 == '已领料':
            reject('已领料原单不可编辑、撤回或作废；退料需另行登记和核对，当前未自动回滚库存')
        before = snapshot(row)
        if action == 'edit':
            if row.单据状态 != '草稿':
                reject('只有草稿可编辑；已审核原单请先撤回审核')
            if '单据状态' in fields and fields['单据状态'] != '草稿':
                reject('单据状态只能通过审核、发料和作废操作变化', 422)
            if '领料单号' in fields and fields['领料单号'] != row.领料单号:
                number = fields['领料单号']
                if not number or not number.strip():
                    reject('领料单号不可改为空', 422)
                if db.query(MaterialRequisition).filter(MaterialRequisition.领料单号 == number, MaterialRequisition.id != req_id).first():
                    reject('领料单号已存在，未覆盖其他原单')
            for key, value in fields.items():
                setattr(row, key, value)
        elif action == 'audit':
            if row.单据状态 != '草稿':
                reject('只有草稿可以审核')
            quantity(row)
            row.单据状态 = '已审核'
        elif action == 'un_audit':
            if row.单据状态 != '已审核':
                reject('只有已审核且未领料的原单可以撤回审核')
            row.单据状态 = '草稿'
        elif action == 'void':
            if row.单据状态 != '草稿':
                reject('作废前需撤回审核；已经作废的记录保持原历史')
            row.单据状态 = '已作废'
        else:
            raise ValueError('action')
        db.flush()
        if action == 'edit':
            db.refresh(row)
            verify_saved_quantities(row, fields)
        event(db, row, action, user, before)
        result = snapshot(row)
    return result


def create(db, fields, user):
    if fields.get('单据状态', '草稿') not in (None, '草稿'):
        reject('新单只能建立为草稿', 422)
    fields['单据状态'] = '草稿'
    if not fields.get('创建人'):
        fields['创建人'] = user.username
    if fields.get('创建日期') is None:
        fields['创建日期'] = datetime.now(ZoneInfo('Asia/Shanghai')).date()
    with write_transaction(db):
        if not fields.get('领料单号') or not fields['领料单号'].strip():
            reject('新领料单需填写单号，未自动生成业务编号', 422)
        if db.query(MaterialRequisition).filter_by(领料单号=fields['领料单号']).first():
            reject('领料单号已存在，请先查询原单，未重复建立')
        row = MaterialRequisition(**fields)
        db.add(row)
        db.flush()
        db.refresh(row)
        verify_saved_quantities(row, fields)
        event(db, row, 'create', user)
        result = snapshot(row)
    return result


def issue(db, req_id, request, user):
    allocations = sorted([{'inventory_id': a.inventory_id, 'quantity': format(amount(a.quantity, True).quantize(Decimal('.0001')), 'f')} for a in request.allocations], key=lambda a: a['inventory_id'])
    if len({a['inventory_id'] for a in allocations}) != len(allocations):
        reject('库存位置不能重复选择', 422)
    request_hash = fingerprint({'requisition_id': req_id, 'expected_fingerprint': request.expected_fingerprint,
                                'allocations': allocations, 'unit_confirmed': request.unit_confirmed})
    with write_transaction(db) as reservations:
        old = db.query(MaterialIssueReceipt).filter_by(request_key=str(request.request_key)).first()
        if old:
            value = decode(old)
            if old.requisition_id != req_id or value['request_hash'] != request_hash or value['actor']['id'] != user.id:
                reject('同一请求编号的内容或操作账号不同，未再次扣库')
            return {'receipt': value, 'replayed': True, 'history': history(db, req_id)}
        quality_db = reservations.enter_context(quality.reservation(db.get_bind().url.database))
        current = preview(db, req_id, quality_db)
        if not current['eligible']:
            reject('；'.join(current['reasons']) or '没有可核实的库存位置')
        if request.expected_fingerprint != current['expected_fingerprint']:
            reject('原单、库存、审核历史或隔离登记已变化，请重新读取并核对分配')
        if not request.unit_confirmed:
            reject('请核对本单数量单位与所选仓库/库位', 422)
        selected = {p['source']['id']: p for p in current['positions']}
        if any(a['inventory_id'] not in selected or selected[a['inventory_id']]['errors'] for a in allocations):
            reject('所选库存位置不可用于当前原单')
        warehouses = {selected[a['inventory_id']]['warehouse_key'] for a in allocations}
        units = {selected[a['inventory_id']]['source']['单位'] for a in allocations}
        if len(warehouses) != 1 or len(units) != 1:
            reject('一张领料单只可从同一仓库、同一数量单位分配')
        with localcontext() as context:
            context.prec = 80
            if sum((Decimal(a['quantity']) for a in allocations), Decimal(0)) != Decimal(current['quantity']):
                reject('分配合计必须等于本单实际发料数量')
            changes = []
            for allocation in allocations:
                stock = db.get(Inventory, allocation['inventory_id'])
                before = snapshot(stock)
                qty = Decimal(allocation['quantity'])
                on_hand, available = amount(stock.现有数量), amount(stock.可用库存)
                if qty > issue_capacity(stock):
                    reject('所选位置扣除冻结后可发数量不足，请重新分配')
                expected = (on_hand - qty, available - qty)
                stock.现有数量, stock.可用库存 = expected
                stock.修改日期 = datetime.now(ZoneInfo('Asia/Shanghai')).date()
                stock.修改人 = user.username
                db.flush()
                db.refresh(stock)
                if (stock.现有数量, stock.可用库存) != expected:
                    reject('库存无法按精确数量保存，本次扣库已回滚')
                changes.append({'quantity': allocation['quantity'], 'before': before, 'after': snapshot(stock)})
        row = get_row(db, req_id)
        before = snapshot(row)
        row.实领数量 = Decimal(current['quantity'])
        row.单据状态 = '已领料'
        db.flush()
        db.refresh(row)
        if row.实领数量 != Decimal(current['quantity']):
            reject('实领数量无法精确保存，本次扣库已回滚')
        event(db, row, 'issue', user, before)
        value = {'requisition_id': req_id, 'request_key': str(request.request_key), 'request_hash': request_hash,
                 'occurred_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(), 'actor': actor(user),
                 'requisition_before': before, 'requisition_after': snapshot(row),
                 'quantity': current['quantity'], 'unit': next(iter(units)), 'allocations': changes,
                 'expected_fingerprint': current['expected_fingerprint'], 'quality': current['quality'], 'basis': current['basis']}
        receipt = MaterialIssueReceipt(requisition_id=req_id, request_key=str(request.request_key),
                      payload=json.dumps(value, ensure_ascii=False, allow_nan=False), fingerprint=fingerprint(value))
        db.add(receipt)
        db.flush()
        result = {'receipt': value | {'id': receipt.id}, 'replayed': False, 'history': history(db, req_id)}
    return result
