"""Transactional physical delivery: no additional inventory movement or customer access grant."""
import copy
import json
import sqlite3
from contextlib import contextmanager, ExitStack
from fastapi import HTTPException
from sqlalchemy import delete
from app.manufacturing import inventory_correction as c, material_issue as m, material_issue_quality as quality
from app.manufacturing import shipment_ledger as ledger, shipment_sources
from app.manufacturing.sources import fingerprint
from app.models.shipment import ShipmentBox, ShipmentEvent, ShipmentReservation


@contextmanager
def manufacturing(*, reserve=False, erp_path=None):
    with ExitStack() as stack:
        try:
            mf = stack.enter_context(quality.connection(reserve=reserve, erp_path=erp_path))
        except (quality.Unreadable, OSError, sqlite3.Error):
            if reserve: ledger.fail('制造依据暂不能预留核对，未执行装箱或交接', 503)
            mf = None
        yield mf


def actor(wms, user):
    current = c.role(wms, user.id); c.authorize(current, admin=True)
    if current['username'] != user.username: ledger.fail('登录身份已变化，请重新登录', 403)
    return current


def same_identity(current, original):
    return all(current[k] == original[k] for k in ('id', 'username', 'created_at'))


def preview(db, wms, mf, body, user):
    plan = body.model_dump(mode='json'); current = actor(wms, user); book = ledger.book(db)
    if db.query(ShipmentBox).filter_by(box_number=plan['box_number']).first(): ledger.fail('箱号已登记，作废箱号也不能覆盖复用')
    source = shipment_sources.source(db, wms, mf, plan, book, user)
    return {'expected_fingerprint': fingerprint({'fields': plan, 'source': source, 'book': book['fingerprint'], 'actor': current}),
            'plan': plan, 'source': source, 'checked_at': c.stamp(), 'stock_will_change': False}


def replay(db, key, user_role, *, fields=None, box_id=None, expected=None):
    row = db.query(ShipmentBox).filter_by(request_key=key).first()
    event = db.query(ShipmentEvent).filter_by(request_key=key).first()
    from app.models.shipment import ShipmentBatch
    batch=db.query(ShipmentBatch).filter_by(request_key=key).first()
    if sum(bool(v) for v in (row,event,batch))>1: ledger.fail()
    if batch:
        from app.manufacturing import shipment_batches
        return shipment_batches.replay(db,key,user_role,fields=fields)
    found = row or event
    if not found: return None
    ledger.book(db)
    try:
        value = ledger.raw(found)
        if not same_identity(user_role, value['actor_role']): ledger.fail('该请求不属于当前登录身份', 404)
        if fields is not None:
            if bool(row) != (box_id is None) or value['fields'] != fields or expected is not None and value.get('expected_fingerprint') != expected or event and event.box_id != box_id:
                ledger.fail('请求编号已用于其他内容；请先查询原回执')
        return {'id': row.id if row else event.box_id, 'event_id': event.id if event else None, 'replayed': True}
    except (ValueError, KeyError, TypeError): ledger.fail()


def create(db, wms, body, user):
    plan = body.model_dump(mode='json', exclude={'request_key', 'expected_fingerprint'})
    key = str(body.request_key)
    with m.write_transaction(db) as reservations:
        reservations.enter_context(c.role_reservation(wms, db.get_bind().url.database))
        current = actor(wms, user)
        old = replay(db, key, current, fields=plan, expected=body.expected_fingerprint)
        if old: return old
        mf = reservations.enter_context(manufacturing(reserve=True, erp_path=db.get_bind().url.database))
        from app.schemas.shipment import PackingPlan
        checked = preview(db, wms, mf, PackingPlan.model_validate(plan), user)
        if checked['expected_fingerprint'] != body.expected_fingerprint:
            ledger.fail('原出库、装箱占用、放行或账号依据已变化，请保留输入并重新核对')
        row = add_box(db, plan, checked['source'], current, key, body.expected_fingerprint)
        ledger.book(db)
        result = {'id': row.id, 'event_id': None, 'replayed': False}
    return result


def view(db, wms, mf, ident, user, book=None):
    book = book or ledger.book(db); box = book['boxes'].get(ident)
    if box is None: ledger.fail('包装箱不存在', 404)
    current = actor(wms, user); reasons = []; fresh = None
    if box['phase'] != 'void':
        try:
            fresh = shipment_sources.source(db, wms, mf, box['fields'], book, user, exclude=ident)
            if fresh != box['source']: reasons.append('原订单、出库、放行、资料或补发依据已变化')
        except HTTPException as error:
            reasons.append(str(error.detail))
    if not same_identity(current, box['actor_role']) and user.id == box['actor_role']['id']:
        reasons.append('原装箱账号身份已变化')
    gate_roles = [box['actor_role']] + ([box['seal']['actor_role']] if box['seal'] else [])
    if box['phase'] in ('packed', 'sealed') and any(c.role(wms, r['id']) != r for r in gate_roles):
        reasons.append('原装箱或封箱账号身份、权限已变化')
    source_current = not reasons and box['phase'] != 'void'
    allowed = []
    owner = same_identity(current, box['actor_role'])
    if box['phase'] == 'packed': allowed = ['void','check_contents'] + (['seal'] if not owner and source_current and ledger.contents_ready(box) else [])
    elif box['phase'] == 'sealed': allowed = (['ship'] if owner and source_current and ledger.contents_ready(box) else ['unseal'] if not owner else [])
    elif box['phase'] in ('shipped', 'delivered'):
        allowed = ['report_exception']
        if not owner and box['phase'] == 'shipped': allowed.append('receive')
        independent = [i for i in box['incidents'].values() if not owner and i['report']['actor_role']['id'] != current['id']]
        if any(i['state'] == 'pending' for i in independent): allowed += ['approve_replacement', 'reject_replacement']
        if any(i['state'] == 'approved' for i in independent):
            allowed.append('revoke_replacement')
    items = []
    for item in box['fields']['items']:
        serial = item['serial']; received = box['receipts'].get(serial)
        successor = book['replacements'].get((ident, serial))
        items.append(item | {'state': ledger.item_state(box, serial), 'received_at': received['occurred_at'] if received else None,
                             'received_by': received['fields']['received_by'] if received else None,
                             'replacement': successor, 'trace_href': '/manufacturing?section=trace&serial=' + serial})
    return ledger.summary(box) | {'fields': box['fields'], 'items': items, 'source_current': source_current,
            'source_problems': reasons, 'source': box['source'], 'creator': box['actor_role'],
            'shipment': box['shipment'], 'contents_check':box.get('contents_check'),'contents_required':box.get('contents_required',False),'contents_difference':ledger.contents_difference(box),'repacking':book.get('repacking',{}).get(ident,{'from':[],'into':[]}),'incidents': list(box['incidents'].values()), 'allowed_actions': allowed,
            'events': box['events'][-25:], 'event_total': len(box['events']), 'checked_at': c.stamp(),
            'expected_fingerprint': fingerprint({'book': book['fingerprint'], 'box_id': ident, 'source': fresh,
                                                'reasons': reasons, 'actor': current, 'roles': [c.role(wms, r['id']) for r in gate_roles]}),
            'basis': '装箱和交付记录不再扣库。已交接与已签收是原事实履历，后续来源变化不会抹除；继续交接仍须核对当前依据。'}


def action(db, wms, ident, body, user):
    fields = body.model_dump(mode='json'); key = str(body.request_key)
    with m.write_transaction(db) as reservations:
        reservations.enter_context(c.role_reservation(wms, db.get_bind().url.database)); current = actor(wms, user)
        old = replay(db, key, current, fields=fields, box_id=ident)
        if old: return old
        gate = body.action in ('seal', 'ship')
        mf = reservations.enter_context(manufacturing(reserve=gate, erp_path=db.get_bind().url.database if gate else None))
        book = ledger.book(db); detail = view(db, wms, mf, ident, user, book)
        box = book['boxes'][ident]
        if body.expected_fingerprint != detail['expected_fingerprint']:
            ledger.fail('原箱、单件、补发授权或来源已变化，请保留输入并重新核对')
        if body.action not in detail['allowed_actions']: ledger.fail('当前状态或独立核对身份不允许此操作', 403)
        if gate and not detail['source_current']: ledger.fail('当前原依据不满足封箱或交接要求')
        if body.action == 'revoke_replacement':
            incident = box['incidents'].get(body.incident_id)
            if incident and book['replacements'].get((ident, incident['serial'])):
                ledger.fail('请先作废尚未交接的补发包装箱；已交接补发不能撤回原授权')
        event = add_event(db, box, fields, current, key)
        ledger.book(db)
        result = {'id': ident, 'event_id': event.id, 'replayed': False}
    return result


def add_box(db,plan,source,current,key,expected,extra=None):
    value={'request_key':key,'expected_fingerprint':expected,'fields':plan,'source':source,'actor_role':current,'occurred_at':c.stamp(),**(extra or {})}
    row=ShipmentBox(request_key=key,box_number=plan['box_number'],order_id=plan['order_id'],dispatch_id=plan['dispatch_id'],package_id=plan['package_id'],creator_id=current['id'],payload=json.dumps(value,ensure_ascii=False),fingerprint=fingerprint(value))
    db.add(row);db.flush()
    for item in plan['items']:db.add(ShipmentReservation(serial=item['serial'],box_id=row.id))
    db.flush();return row


def add_event(db,box,fields,current,key,extra=None):
    value={'request_key':key,'box_id':box['id'],'previous_event_id':box['events'][-1]['id'] if box['events'] else None,'box_fingerprint':box['fingerprint'],'fields':fields,'actor_role':current,'occurred_at':c.stamp(),**(extra or {})}
    event=ShipmentEvent(request_key=key,box_id=box['id'],action=fields['action'],actor_id=current['id'],payload=json.dumps(value,ensure_ascii=False),fingerprint=fingerprint(value))
    db.add(event);db.flush()
    try:ledger.apply_event(copy.deepcopy(box),event)
    except (ValueError,KeyError,TypeError):ledger.fail('请核对当前箱状态、实物单件、独立身份与原异常；未保存本次动作')
    if fields['action']=='void':db.execute(delete(ShipmentReservation).where(ShipmentReservation.box_id==box['id']))
    db.flush();return event


def listing(db, wms, mf, user, *, order_id=None, dispatch_id=None, serial='', q='', state='', page=1):
    book = ledger.book(db); items = []
    for box in reversed(list(book['boxes'].values())):
        f = box['fields']
        if order_id and f['order_id'] != order_id or dispatch_id and f['dispatch_id'] != dispatch_id: continue
        if serial and serial not in {i['serial'] for i in f['items']}: continue
        text = ' '.join([f['box_number'], box['source']['recipient'], box['source']['order']['order_no'],
                         box['source']['dispatch']['出库单号'], *(i['serial'] for i in f['items'])])
        if q.casefold() not in text.casefold() or state and box['phase'] != state: continue
        items.append(ledger.summary(box))
    start = (page-1)*25
    # Detailed source checks are requested for one selected box; never label a whole directory shippable.
    return {'items': items[start:start+25], 'total': len(items), 'page': page, 'page_size': 25,
            'checked_at': c.stamp(), 'basis': '目录展示已登记的实物履历；封箱或交接前仍需进入原箱核对当前来源。'}


def order_tracking(db, order_id):
    book = ledger.book(db); units = {}
    for b in book['boxes'].values():
        if b['fields']['order_id'] != order_id: continue
        for item in b['fields']['items']:
            if b['phase'] == 'void': continue
            units[item['serial']] = {'box_id': b['id'], 'box_number': b['fields']['box_number'],
                                     'state': ledger.item_state(b, item['serial']), 'mode': b['fields']['mode'],
                                     'dispatch_id': b['fields']['dispatch_id'], 'origin_box_id': item['origin_box_id'],
                                     'origin_serial': item['origin_serial'], 'replacement': book['replacements'].get((b['id'], item['serial']))}
    return units


def public_tracking(db, package_id, serials):
    book = ledger.book(db); result = []
    for box in book['boxes'].values():
        if box['fields']['package_id'] != package_id or box['phase'] == 'void': continue
        for item in box['fields']['items']:
            serial = item['serial']
            if serial not in serials: continue
            received = box['receipts'].get(serial); shipment = box['shipment']
            successor = book['replacements'].get((box['id'], serial))
            result.append({'serial': serial, 'box_number': box['fields']['box_number'], 'state': ledger.item_state(box, serial),
                           'carrier': shipment['fields']['carrier'] if shipment else None,
                           'tracking_number': shipment['fields']['tracking_number'] if shipment else None,
                           'shipped_at': shipment['occurred_at'] if shipment else None,
                           'received_at': received['occurred_at'] if received else None,
                           'replacement_arranged': bool(successor),
                           'replacement_shipped': bool(successor and book['boxes'][successor['box_id']]['shipment'])})
    return {'items': result, 'checked_at': c.stamp(),
            'basis': '仅显示本份明确授权资料包中的序列号；补发新单件须在另行授权的对应资料中查阅。'}
