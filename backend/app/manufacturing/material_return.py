"""Return only against an original issue receipt, into frozen ERP balances.

No original requisition, issue receipt, WMS balance or quality release is rewritten.
"""
from datetime import datetime
from decimal import Decimal, localcontext
import json
import re
from uuid import uuid4
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from app.models.inventory import Inventory
from app.models.material_issue import MaterialIssueReceipt, MaterialReturnReceipt, MaterialRequisitionEvent
from app.manufacturing import material_issue as issue
from app.manufacturing.sources import fingerprint

IDENTITY = ('物料编码', '单位', '仓库编码', '仓库名称', '库位')
BASIS = '按原发料回执退回原ERP仓库/库位：现有与冻结数量增加，可用库存不增加。原领料单和发料回执保留；WMS未同步，不代表质量放行或实际耗用数量。'


def fixed(value):
    return format(issue.amount(value).quantize(Decimal('.0001')), 'f')


def origin(db, req_id):
    receipt = issue.get_receipt(db, req_id)
    if not receipt:
        issue.reject('本单没有可核对的原发料回执，不能推断原库存位置或自动退料')
    try:
        positions = {}
        total = Decimal(0)
        if not isinstance(receipt['unit'],str) or not receipt['unit'].strip() or not isinstance(receipt['requisition_before']['物料编码'],str) or not receipt['requisition_before']['物料编码'].strip():
            raise ValueError()
        with localcontext() as context:
            context.prec = 80
            for allocation in receipt['allocations']:
                before, after = allocation['before'], allocation['after']
                ident = before['id']
                qty = issue.amount(allocation['quantity'], True)
                if type(ident) is not int or ident <= 0 or ident in positions or after['id'] != ident:
                    raise ValueError()
                if any(before.get(k) != after.get(k) for k in IDENTITY) or before.get('单位') != receipt['unit'] or before.get('物料编码') != receipt['requisition_before']['物料编码']:
                    raise ValueError()
                if issue.amount(before['现有数量']) - issue.amount(after['现有数量']) != qty or issue.amount(before['可用库存']) - issue.amount(after['可用库存']) != qty:
                    raise ValueError()
                positions[ident] = {'source':before, 'issued_quantity':qty}
                total += qty
            if not positions or total != issue.amount(receipt['quantity'], True):
                raise ValueError()
        return receipt, positions
    except (ValueError, TypeError, KeyError, HTTPException):
        issue.reject('原发料回执的数量、单位或库存位置不可核对，未补造退料依据')


def decode(record, original, origins):
    try:
        value = json.loads(record.payload)
        if not isinstance(value, dict) or fingerprint(value) != record.fingerprint:
            raise ValueError()
        if value['requisition_id'] != record.requisition_id or value['issue_receipt_id'] != record.issue_receipt_id or record.issue_receipt_id != original['id'] or value['request_key'] != record.request_key or value['document_number'] != record.document_number:
            raise ValueError()
        if type(value['actor']['id']) is not int or not isinstance(value['evidence'], str) or len(value['evidence'].strip()) < 4 or not datetime.fromisoformat(value['occurred_at']).tzinfo:
            raise ValueError()
        if not isinstance(value['request_hash'],str) or not re.fullmatch(r'[0-9a-f]{64}',value['request_hash']) or not isinstance(value['document_number'],str) or not value['document_number'].strip():
            raise ValueError()
        ids = set()
        total = Decimal(0)
        with localcontext() as context:
            context.prec = 80
            for allocation in value['allocations']:
                before, after = allocation['before'], allocation['after']
                ident = before['id']
                qty = issue.amount(allocation['quantity'], True)
                if type(ident) is not int or ident in ids or ident not in origins or after['id'] != ident:
                    raise ValueError()
                if any(before.get(k) != origins[ident]['source'].get(k) or after.get(k) != before.get(k) for k in IDENTITY):
                    raise ValueError()
                if issue.amount(after['现有数量']) - issue.amount(before['现有数量']) != qty or issue.amount(after['冻结数量']) - issue.amount(before['冻结数量']) != qty or issue.amount(after['可用库存']) != issue.amount(before['可用库存']):
                    raise ValueError()
                ids.add(ident)
                total += qty
            if not ids or total != issue.amount(value['quantity'], True) or value['unit'] != original['unit'] or value['disposition'] != 'frozen':
                raise ValueError()
        return value | {'id':record.id}
    except (ValueError, TypeError, KeyError, HTTPException):
        issue.reject('原退料回执完整性待核实，未重建、忽略或覆盖历史')


def records(db, req_id, original, origins):
    query = db.query(MaterialReturnReceipt).filter_by(requisition_id=req_id)
    if query.count() > 5000:
        issue.reject('退料履历超过当前完整核算范围，未截断或计算剩余可退量')
    values = [decode(row, original, origins) for row in query.order_by(MaterialReturnReceipt.id).all()]
    actions = db.query(MaterialRequisitionEvent).filter_by(requisition_id=req_id).filter(MaterialRequisitionEvent.action.in_(('issue','return_frozen'))).order_by(MaterialRequisitionEvent.id).all()
    events = [issue.decode(row) for row in actions]
    issued = [e for e in events if e['action']=='issue']
    returned = [e for e in events if e['action']=='return_frozen']
    if len(issued)!=1 or len(returned)!=len(values):
        issue.reject('原发料/退料回执与操作履历不完整，未重算剩余可退量')
    try:
        for receipt,event in [(original,issued[0]),*zip(values,returned)]:
            if event['actor']!=receipt['actor'] or event['after']!=original['requisition_after'] or datetime.fromisoformat(event['occurred_at'])>datetime.fromisoformat(receipt['occurred_at']):
                raise ValueError()
    except (ValueError,TypeError,KeyError):
        issue.reject('原回执和操作履历对应不可核对，未忽略较早记录')
    return values


def preview(db, req_id):
    row = issue.get_row(db, req_id)
    original, origins = origin(db, req_id)
    history = issue.history(db, req_id)
    returns = records(db, req_id, original, origins)
    returned = {ident:Decimal(0) for ident in origins}
    with localcontext() as context:
        context.prec = 80
        for receipt in returns:
            for allocation in receipt['allocations']:
                returned[allocation['before']['id']] += issue.amount(allocation['quantity'], True)
        if any(returned[k] > origins[k]['issued_quantity'] for k in origins):
            issue.reject('累计退料超过原发料数量，原履历需核对')
    stocks = db.query(Inventory).filter(Inventory.物料编码 == original['requisition_before']['物料编码']).order_by(Inventory.id).all()
    stock_map = {s.id:s for s in stocks}
    identities = [(issue.warehouse_key(s), s.库位 or '') for s in stocks]
    positions = []
    for ident, entry in origins.items():
        stock = stock_map.get(ident)
        errors = []
        if stock is None:
            errors.append('原库存位置不存在或料号已变化，不自动重建')
        elif any(getattr(stock,k) != entry['source'].get(k) for k in IDENTITY):
            errors.append('原库存身份、单位或库位已变化')
        else:
            if identities.count((issue.warehouse_key(stock), stock.库位 or '')) != 1:
                errors.append('原仓库/库位存在重复记录')
            try:
                issue.amount(stock.现有数量); issue.amount(stock.可用库存); issue.amount(stock.冻结数量)
                if issue.amount(stock.冻结数量) > issue.amount(stock.现有数量):
                    errors.append('原冻结数量超过现有量，需先核实库存口径')
            except HTTPException:
                errors.append('原现有、可用或冻结数量不可核对')
        remaining = entry['issued_quantity'] - returned[ident]
        positions.append({'inventory_id':ident, 'origin':entry['source'], 'current':issue.snapshot(stock) if stock else None, 'issued_quantity':fixed(entry['issued_quantity']), 'returned_quantity':fixed(returned[ident]), 'returnable_quantity':fixed(remaining), 'errors':errors})
    reasons = []
    if row.单据状态 != '已领料' or issue.snapshot(row) != original['requisition_after']:
        reasons.append('原已领料单已变化，需核查；未自动回滚或重开原单')
    source = {'requisition':issue.snapshot(row), 'issue_receipt':original, 'returns':returns, 'stocks':[issue.snapshot(s) for s in stocks], 'event_version':history['items'][-1]['id'] if history['items'] else None}
    total_returned = sum(returned.values(), Decimal(0))
    total_issued = issue.amount(original['quantity'], True)
    return {'checked_at':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(), 'requisition':source['requisition'], 'issue_receipt':original, 'positions':positions, 'gross_issued':fixed(total_issued), 'returned':fixed(total_returned), 'net_issued':fixed(total_issued-total_returned), 'request_key':str(uuid4()), 'expected_fingerprint':fingerprint(source), 'eligible':not reasons and any(not p['errors'] and Decimal(p['returnable_quantity']) > 0 for p in positions), 'reasons':reasons, 'return_history':{'total':len(returns), 'items':list(reversed(returns[-20:])), 'has_earlier':len(returns)>20}, 'basis':BASIS}


def receive(db, req_id, request, user):
    allocations = sorted([{'inventory_id':a.inventory_id, 'quantity':fixed(issue.amount(a.quantity,True))} for a in request.allocations], key=lambda a:a['inventory_id'])
    number, evidence = request.document_number.strip(), request.evidence.strip()
    if not number or len(evidence) < 4 or len({a['inventory_id'] for a in allocations}) != len(allocations):
        issue.reject('请填写独立退料单号、收料依据，并且每个原库存位置只分配一次',422)
    request_hash = fingerprint({'requisition_id':req_id, 'expected_fingerprint':request.expected_fingerprint, 'document_number':number, 'evidence':evidence, 'allocations':allocations, 'frozen_confirmed':request.frozen_confirmed})
    with issue.write_transaction(db):
        original, origins = origin(db,req_id)
        old = db.query(MaterialReturnReceipt).filter_by(request_key=str(request.request_key)).first()
        if old:
            if old.requisition_id != req_id:
                issue.reject('请求编号属于其他原单，未再次退料')
            value = decode(old,original,origins)
            if value['request_hash'] != request_hash or value['actor']['id'] != user.id:
                issue.reject('同一请求编号内容或账号不同，未再次退料')
            return {'receipt':value,'replayed':True}
        if db.query(MaterialReturnReceipt).filter_by(document_number=number).first():
            issue.reject('退料单号已有回执，请先查询并核对原记录，未重复入账')
        current = preview(db,req_id)
        if not current['eligible']:
            issue.reject('；'.join(current['reasons']) or '没有剩余可退的原库存位置')
        if current['expected_fingerprint'] != request.expected_fingerprint:
            issue.reject('原单、库存或退料履历已变化，请重新读取')
        if not request.frozen_confirmed:
            issue.reject('请确认实物收料依据与冻结入账；本次不会增加可用库存',422)
        positions = {p['inventory_id']:p for p in current['positions']}
        changes = []
        with localcontext() as context:
            context.prec = 80
            total = Decimal(0)
            for allocation in allocations:
                p = positions.get(allocation['inventory_id'])
                qty = issue.amount(allocation['quantity'],True)
                if not p or p['errors'] or qty > Decimal(p['returnable_quantity']):
                    issue.reject('原位置或剩余可退量不可用于本次退料')
                stock = db.get(Inventory,allocation['inventory_id'])
                before = issue.snapshot(stock)
                expected = (issue.amount(stock.现有数量)+qty, issue.amount(stock.冻结数量)+qty, issue.amount(stock.可用库存))
                for value in expected:issue.amount(value)
                stock.现有数量,stock.冻结数量 = expected[:2]
                stock.修改日期 = datetime.now(ZoneInfo('Asia/Shanghai')).date();stock.修改人=user.username
                db.flush();db.refresh(stock)
                if (stock.现有数量,stock.冻结数量,stock.可用库存) != expected:
                    issue.reject('退料数量无法精确保存，全部入账已回滚')
                changes.append({'quantity':allocation['quantity'],'before':before,'after':issue.snapshot(stock)})
                total += qty
        row = issue.get_row(db,req_id)
        issue.event(db,row,'return_frozen',user,issue.snapshot(row))
        value = {'requisition_id':req_id,'issue_receipt_id':original['id'],'document_number':number,'request_key':str(request.request_key),'request_hash':request_hash,'expected_fingerprint':request.expected_fingerprint,'actor':issue.actor(user),'occurred_at':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(),'quantity':fixed(total),'unit':original['unit'],'evidence':evidence,'allocations':changes,'disposition':'frozen','basis':BASIS}
        receipt = MaterialReturnReceipt(requisition_id=req_id,issue_receipt_id=original['id'],request_key=str(request.request_key),document_number=number,payload=json.dumps(value,ensure_ascii=False,allow_nan=False),fingerprint=fingerprint(value))
        db.add(receipt);db.flush()
        result = {'receipt':value|{'id':receipt.id},'replayed':False}
    return result
