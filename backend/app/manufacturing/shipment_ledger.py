"""Replay immutable packing/delivery evidence and verify materialized serial reservations."""
import json
from datetime import datetime, timezone
from decimal import Decimal
from fastapi import HTTPException
from app.models.shipment import ShipmentBox, ShipmentEvent, ShipmentReservation
from app.schemas.shipment import PackingPlan, ShipmentAction
from app.schemas.shipment_batch import ShipmentContentsAction
from app.manufacturing.sources import fingerprint
from app.manufacturing.delivery import FrozenSource

COUNT_UNITS = {'个', '件', '台', '套', '只', 'pcs', 'PCS', 'PC', 'pc'}
ZERO = '00000000-0000-0000-0000-000000000001'


def fail(message='装箱或逐件交付原依据不可完整核对，请核查原履历；未重建或覆盖记录', status=409):
    raise HTTPException(status, message)


def integer_quantity(value, unit):
    try:
        quantity = Decimal(str(value))
        if unit not in COUNT_UNITS or not quantity.is_finite() or quantity <= 0 or quantity != quantity.to_integral_value():
            raise ValueError()
        return int(quantity)
    except (ValueError, TypeError, ArithmeticError):
        fail('只支持已明确核对的一件产品对应一个原计数单位；箱/批/重量、缺单位和小数数量需先处理原单位依据')


def timestamp(value):
    t = datetime.fromisoformat(value)
    if t.tzinfo is None or t > datetime.now(timezone.utc):
        raise ValueError('time')
    return t


def role(value):
    if (type(value['id']) is not int or value['id'] <= 0 or not value['username'] or
            value['active'] is not True or value['admin'] is not True or not value['created_at']):
        raise ValueError('actor')


def raw(row):
    value = json.loads(row.payload)
    if fingerprint(value) != row.fingerprint or value['request_key'] != row.request_key:
        raise ValueError('fingerprint')
    role(value['actor_role']); timestamp(value['occurred_at'])
    return value


def decode_box(row):
    v = raw(row); f = v['fields']; s = v['source']
    if PackingPlan.model_validate(f).model_dump(mode='json') != f:
        raise ValueError('plan')
    if (row.box_number != f['box_number'] or row.order_id != f['order_id'] or row.dispatch_id != f['dispatch_id'] or
            row.package_id != f['package_id'] or row.creator_id != v['actor_role']['id'] or not f['unit_confirmed']):
        raise ValueError('indexed fields')
    if (s['order']['id'] != f['order_id'] or s['dispatch']['id'] != f['dispatch_id'] or
            s['stock_receipt']['document_after'] != s['dispatch'] or s['stock_receipt']['kind'] != 'dispatch' or
            s['stock_receipt']['document_id'] != f['dispatch_id'] or s['dispatch']['单据状态'] != '已确认' or
            s['dispatch']['物料编码'] != s['order']['product_code'] or not s['recipient'] or
            s['package']['id'] != f['package_id'] or s['package']['recipient_label'] != s['recipient']):
        raise ValueError('source identity')
    capacity = integer_quantity(s['stock_receipt']['quantity'], s['stock_receipt']['unit'])
    if type(s['capacity']) is not int or not 0 < len(f['items']) <= s['capacity'] <= capacity:
        raise ValueError('capacity')
    if len(s['units']) != len(f['items']) or [u['serial'] for u in s['units']] != [i['serial'] for i in f['items']]:
        raise ValueError('unit identities')
    for u in s['units']:
        FrozenSource.model_validate(u['release'])
        order = u['order_link']['snapshot']
        if (u['release']['unit']['serial'] != u['serial'] or u['order_link']['erp_order_id'] != f['order_id'] or
                order['fingerprint'] != fingerprint({k: x for k, x in order.items() if k != 'fingerprint'}) or
                {k: x for k, x in order.items() if k != 'fingerprint'} != s['order']):
            raise ValueError('frozen unit order')
    return v | {'id': row.id, 'fingerprint': row.fingerprint, 'phase': 'packed', 'events': [],
                'seal': None, 'shipment': None, 'receipts': {}, 'incidents': {},'contents_check':None,'contents_required':v.get('contents_required',False)}


def apply_event(box, row):
    e = raw(row); f = e['fields']; actor = e['actor_role']['id']; action = f['action']
    schema=ShipmentContentsAction if action=='check_contents' else ShipmentAction
    if schema.model_validate(f).model_dump(mode='json') != f:
        raise ValueError('action fields')
    expected_previous = box['events'][-1]['id'] if box['events'] else None
    prior_time = box['events'][-1]['occurred_at'] if box['events'] else box['occurred_at']
    if (e['box_id'] != box['id'] or row.box_id != box['id'] or row.action != action or
            row.actor_id != actor or e['box_fingerprint'] != box['fingerprint'] or
            e['previous_event_id'] != expected_previous or timestamp(e['occurred_at']) < timestamp(prior_time)):
        raise ValueError('event chain')
    serials = {i['serial'] for i in box['fields']['items']}
    if set(f['serials']) - serials:
        raise ValueError('serial scope')
    creator = box['actor_role']['id']; phase = box['phase']
    e['id'] = row.id
    if action == 'seal':
        if phase != 'packed' or actor == creator or not contents_ready(box): raise ValueError('independent seal')
        box['phase'] = 'sealed'; box['seal'] = e
    elif action == 'unseal':
        if phase != 'sealed' or actor == creator: raise ValueError('unseal')
        box['phase'] = 'packed'; box['seal'] = None
        box['contents_required']=box['contents_required'] or box['contents_check'] is not None
        box['contents_check']=None
    elif action == 'void':
        if phase != 'packed': raise ValueError('void')
        box['phase'] = 'void'
    elif action == 'ship':
        if phase != 'sealed' or actor != creator or not box['seal'] or not contents_ready(box): raise ValueError('handoff')
        box['phase'] = 'shipped'; box['shipment'] = e
    elif action == 'check_contents':
        if phase!='packed':raise ValueError('only open unshipped boxes can be checked')
        box['contents_check']=e;box['contents_required']=True
    elif action == 'receive':
        if phase != 'shipped' or actor in (creator, box['shipment']['actor_role']['id']): raise ValueError('independent receipt')
        if any(s in box['receipts'] for s in f['serials']): raise ValueError('duplicate receipt')
        if any(a['fields']['action'] == 'receive' and a['fields']['reference'] == f['reference'] for a in box['events']):
            raise ValueError('duplicate receipt reference')
        for serial in f['serials']: box['receipts'][serial] = e
        if len(box['receipts']) == len(serials): box['phase'] = 'delivered'
    elif action == 'report_exception':
        if phase not in ('shipped', 'delivered'): raise ValueError('not shipped')
        serial = f['serials'][0]
        if any(i['serial'] == serial and i['state'] in ('pending', 'approved') for i in box['incidents'].values()):
            raise ValueError('duplicate open incident')
        if f['reason_type'] == 'lost' and serial in box['receipts']: raise ValueError('already received')
        box['incidents'][row.id] = {'id': row.id, 'serial': serial, 'state': 'pending',
                                   'report': e, 'approval': None}
    else:
        incident = box['incidents'].get(f['incident_id'])
        if phase not in ('shipped', 'delivered') or incident is None or actor in (creator, incident['report']['actor_role']['id']):
            raise ValueError('independent replacement review')
        expected = 'approved' if action == 'revoke_replacement' else 'pending'
        if incident['state'] != expected: raise ValueError('replacement transition')
        incident['state'] = {'approve_replacement':'approved', 'reject_replacement':'rejected', 'revoke_replacement':'revoked'}[action]
        if action == 'approve_replacement':
            if incident['report']['fields']['reason_type'] == 'lost' and incident['serial'] in box['receipts']:
                raise ValueError('lost serial received')
            incident['approval'] = e
    box['events'].append(e)


def book(db,check_batches=True):
    """Fail closed on any damaged ledger; a missing reservation never makes a serial free."""
    try:
        boxes = {r.id: decode_box(r) for r in db.query(ShipmentBox).order_by(ShipmentBox.id)}
        keys = {b['request_key'] for b in boxes.values()}
        for row in db.query(ShipmentEvent).order_by(ShipmentEvent.id):
            if row.box_id not in boxes or row.request_key in keys: raise ValueError('orphan or repeated nonce')
            keys.add(row.request_key); apply_event(boxes[row.box_id], row)
        active = {}; replacements = {}; dispatches = {}; allocations = {}
        for box in boxes.values():
            f = box['fields']; source = box['source']
            # Original replacement pointers remain valid history even after a void/revocation.
            for item in f['items']:
                if f['mode'] == 'replacement':
                    origin = boxes.get(item['origin_box_id'])
                    if not origin or origin['id'] >= box['id'] or not origin['shipment'] or origin['fields']['order_id'] != f['order_id'] or origin['source']['recipient'] != source['recipient'] or origin['fields']['dispatch_id'] == f['dispatch_id']:
                        raise ValueError('replacement origin')
                    incident = next((i for i in origin['incidents'].values() if i['serial'] == item['origin_serial'] and i['approval'] and i['approval']['id'] == item['authorization_id']), None)
                    if not incident or timestamp(incident['approval']['occurred_at']) > timestamp(box['occurred_at']):
                        raise ValueError('replacement authorization')
                    if box['phase'] != 'void':
                        origin_key = (origin['id'], item['origin_serial'])
                        if incident['state'] != 'approved' or origin_key in replacements:
                            raise ValueError('duplicate replacement')
                        replacements[origin_key] = {'box_id': box['id'], 'serial': item['serial'], 'authorization_id': item['authorization_id']}
            if box['phase'] == 'void': continue
            for item in f['items']:
                if item['serial'] in active: raise ValueError('duplicate packing')
                active[item['serial']] = box['id']
            dispatch = dispatches.setdefault(f['dispatch_id'], {'count': 0, 'receipt': source['stock_receipt']})
            if dispatch['receipt'] != source['stock_receipt']: raise ValueError('dispatch snapshot mismatch')
            dispatch['count'] += len(f['items'])
            if dispatch['count'] > integer_quantity(source['stock_receipt']['quantity'], source['stock_receipt']['unit']):
                raise ValueError('dispatch over-allocation')
            if f['mode'] == 'initial':
                link = f['dispatch_link_id']; allocations[link] = allocations.get(link, 0) + len(f['items'])
                if allocations[link] > source['capacity']: raise ValueError('order allocation exceeded')
        stored = {r.serial: r.box_id for r in db.query(ShipmentReservation)}
        if stored != active: raise ValueError('reservation inconsistency')
        evidence={'boxes':[(b['id'],b['fingerprint'],[(e['id'],fingerprint(e)) for e in b['events']]) for b in boxes.values()],'active':active}
        repacking={}
        if check_batches:
            from app.manufacturing.shipment_batches import verify_history
            batch_evidence,repacking=verify_history(db,boxes,keys)
            if batch_evidence:evidence['batches']=batch_evidence
        return {'boxes':boxes,'active':active,'replacements':replacements,'dispatch_counts':{k:v['count'] for k,v in dispatches.items()},'link_counts':allocations,'repacking':repacking,'fingerprint':fingerprint(evidence)}
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, HTTPException):
        fail()


def contents_difference(box):
    check=box.get('contents_check')
    if not check:return {'missing':[],'unexpected':[],'checked':False}
    expected={i['serial'] for i in box['fields']['items']};actual=set(check['fields']['observed_serials'])
    return {'missing':sorted(expected-actual),'unexpected':sorted(actual-expected),'checked':True}


def contents_ready(box):
    difference=contents_difference(box)
    return (difference['checked'] or not box.get('contents_required',False)) and not difference['missing'] and not difference['unexpected']


def item_state(box, serial):
    if box['phase'] == 'void': return 'void'
    if serial in box['receipts']: return 'received'
    if box['shipment']: return 'in_transit'
    return box['phase']


def summary(box):
    return {'id': box['id'], 'box_number': box['fields']['box_number'], 'order_id': box['fields']['order_id'],
            'order_number': box['source']['order']['order_no'], 'dispatch_id': box['fields']['dispatch_id'],
            'dispatch_number': box['source']['dispatch']['出库单号'], 'recipient': box['source']['recipient'],
            'package_id': box['fields']['package_id'], 'mode': box['fields']['mode'], 'phase': box['phase'],
            'units': len(box['fields']['items']), 'received_units': len(box['receipts']), 'created_at': box['occurred_at']}
