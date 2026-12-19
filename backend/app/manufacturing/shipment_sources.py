"""Cross-system source checks for a packing manifest; never write source records."""
import json
from app.manufacturing import inventory_correction as c, material_issue as m, order_links, order_execution
from app.manufacturing import delivery, sources, stock_documents
from app.manufacturing import shipment_ledger as ledger
from app.models.production_order import ProductionOrder
from app.models.dispatch import Dispatch


def source(db, wms, mf, plan, book, user, exclude=None):
    if mf is None: ledger.fail('制造与放行依据暂不可读取，不能装箱、封箱或交接')
    if not plan['unit_confirmed']: ledger.fail('请确认一件产品对应一个原计数单位', 422)
    order = db.get(ProductionOrder, plan['order_id'])
    dispatch = db.get(Dispatch, plan['dispatch_id'])
    if not order or not dispatch: ledger.fail('原订单或出库行不存在', 404)
    if not order.生产订单号 or db.query(ProductionOrder).filter_by(生产订单号=order.生产订单号).count() != 1:
        ledger.fail('原订单号缺失或不唯一，不能推断逐件关联')
    current_order = sources.order_snapshot(order); current_dispatch = m.snapshot(dispatch)
    proof = stock_documents.receipt(db, 'dispatch', dispatch.id)
    if not proof or proof['document_after'] != current_dispatch or proof['document_after']['单据状态'] != '已确认':
        ledger.fail('需完整且与原行一致的实际出库库存回执；文字状态不能代替过账')
    if not order.产品编码 or dispatch.物料编码 != order.产品编码:
        ledger.fail('原订单产品编码与出库原行不一致')
    capacity = ledger.integer_quantity(proof['quantity'], proof['unit'])
    packet = delivery.detail(mf, plan['package_id'])
    if packet['effective_status'] != 'reviewed' or not packet['source_current']:
        ledger.fail('交付资料需已独立核对且原放行依据仍有效')
    recipient = packet['recipient_label']
    if dispatch.客户名称 and dispatch.客户名称 != recipient:
        ledger.fail('原出库客户与交付资料对象不同，不能混箱或跨客户补发')
    linked = None; authorizations = []
    if plan['mode'] == 'initial':
        link = order_links.detail(db, wms, plan['dispatch_link_id'], user)
        req = link['request']; fields = req['fields']
        if (link['history']['state'] != 'approved' or not link['eligible'] or req['order']['id'] != order.id or
                fields['kind'] != 'dispatch' or fields['source_id'] != dispatch.id or fields['unit'] != proof['unit']):
            ledger.fail('需同订单、同出库原行、原单位一致的有效独立发货关联')
        parent = order_links.record(db, fields['parent_id'])
        customers = [v for v in (dispatch.客户名称, parent['source'].get('客户名称')) if v]
        if any(v != recipient for v in customers) or not customers and fields['counterparty'] != recipient:
            ledger.fail('需先核对销售/出库原客户与资料交付对象；不能按物料猜客户')
        capacity = min(capacity, ledger.integer_quantity(fields['quantity'], fields['unit']))
        linked = {'request': req, 'history': link['history']}
        allocated = sum(len(b['fields']['items']) for b in book['boxes'].values() if b['id'] != exclude and
                        b['phase'] != 'void' and b['fields']['dispatch_link_id'] == plan['dispatch_link_id'])
        if allocated + len(plan['items']) > capacity: ledger.fail('装箱单件数超过本订单已核对发货关联剩余数量')
    else:
        if dispatch.客户名称 != recipient: ledger.fail('补发的新出库原行必须明确同一客户')
        for item in plan['items']:
            origin = book['boxes'].get(item['origin_box_id'])
            if (not origin or not origin['shipment'] or origin['fields']['order_id'] != order.id or
                    origin['source']['recipient'] != recipient or origin['fields']['dispatch_id'] == dispatch.id or
                    ledger.timestamp(proof['occurred_at']) <= ledger.timestamp(origin['shipment']['occurred_at'])):
                ledger.fail('补发需同一原订单/客户，以及原交接之后新的实际出库回执；不能复用原扣库凭证')
            incident = next((i for i in origin['incidents'].values() if i['serial'] == item['origin_serial'] and
                             i['approval'] and i['approval']['id'] == item['authorization_id']), None)
            if not incident or incident['state'] != 'approved': ledger.fail('原单件异常尚无有效独立补发核对')
            consumed = book['replacements'].get((origin['id'], item['origin_serial']))
            if consumed and consumed['box_id'] != exclude: ledger.fail('该原交付单件已安排补发，不能再次使用授权')
            if incident['report']['fields']['reason_type'] == 'lost' and item['origin_serial'] in origin['receipts']:
                ledger.fail('原报失单件已有签收，请先核查并撤回未使用补发授权，不能继续交接')
            review = incident['approval']['actor_role']
            if c.role(wms, review['id']) != review: ledger.fail('原补发核对账号身份或权限已变化')
            authorizations.append({'origin_box_id': origin['id'], 'origin_serial': item['origin_serial'],
                                   'approval': incident['approval']})
    used = sum(len(b['fields']['items']) for b in book['boxes'].values() if b['id'] != exclude and
               b['phase'] != 'void' and b['fields']['dispatch_id'] == dispatch.id)
    if used + len(plan['items']) > ledger.integer_quantity(proof['quantity'], proof['unit']):
        ledger.fail('装箱数量超过原出库回执尚未分配数量')
    frozen = {u['unit']['serial']: u for u in packet['sources']}
    units = []
    for item in plan['items']:
        serial = item['serial']
        if serial in book['active'] and book['active'][serial] != exclude:
            ledger.fail('序列号已在其他有效包装箱中或已有交接记录，不能重复装箱')
        release = frozen.get(serial)
        if release is None: ledger.fail('序列号不在所选已核对交付资料包中')
        relation = mf.execute('SELECT * FROM unit_orders WHERE unit_id=? ORDER BY id DESC LIMIT 1', (serial,)).fetchone()
        if not relation or relation['erp_order_id'] != order.id: ledger.fail('序列号最新订单登记与原生产订单不一致')
        execution = order_execution.execution_item(mf, relation, current_order)
        if execution['stage'] != 'released' or execution['order_source_current'] is not True:
            ledger.fail('单件工艺、质量、放行或原订单关联已变化，需先处理原依据')
        if delivery.source(mf, release['release_id']) != release: ledger.fail('单件原放行依据已变化')
        frozen_relation = dict(relation); frozen_relation['snapshot'] = json.loads(relation['snapshot'])
        units.append({'serial': serial, 'release': release, 'order_link': frozen_relation})
    return {'order': current_order, 'dispatch': current_dispatch, 'stock_receipt': proof,
            'dispatch_link': linked, 'capacity': capacity, 'recipient': recipient,
            'package': {k: packet[k] for k in ('id', 'recipient_label', 'document_reference', 'content_sha256')},
            'units': units, 'replacement_approvals': authorizations}
