"""Read-only fulfilment control. Evidence from separate systems is never a shipping permission."""
import json
import sqlite3
from collections import Counter
from sqlalchemy.exc import SQLAlchemyError
from decimal import Decimal, localcontext

from fastapi import HTTPException
from app.manufacturing import material_issue_quality as quality, order_execution, order_links, sources
from app.manufacturing.inventory_correction import begin_read, fixed, stamp
from app.manufacturing.delivery import detail as package_detail, source as release_source
from app.manufacturing.stock_documents import receipt
from app.models.order_link import OrderLink
from app.models.production_order import ProductionOrder


def quantities(values):
    with localcontext() as context:
        context.prec = 80
        grouped = {}
        for code, unit, value in values:
            grouped[code, unit] = grouped.get((code, unit), Decimal(0)) + Decimal(value)
        return [{'code': code, 'unit': unit, 'quantity': fixed(value)}
                for (code, unit), value in sorted(grouped.items())]


def commercial(db, wms, ident, user):
    result = []
    for kind in ('forecast', 'purchase_request', 'purchase_receipt', 'dispatch', 'customer_receipt'):
        active = []; posted = []; unknown = 0; inactive = 0; unposted = 0
        rows = db.query(OrderLink).filter_by(order_id=ident, kind=kind).order_by(OrderLink.id).all()
        for row in rows:
            try:
                v = order_links.detail(db, wms, row.id, user)
                if not v['eligible'] or v['history']['state'] != 'approved':
                    inactive += 1
                    continue
                r = v['request']; f = r['fields']
                value = (r['source']['物料编码'], f['unit'], f['quantity'])
                if kind == 'dispatch':
                    proof = receipt(db, 'dispatch', f['source_id'])
                    if proof is None:
                        unposted += 1
                    elif proof['document_after'] != r['source'] or proof['unit'] != f['unit']:
                        raise ValueError('dispatch receipt changed')
                    else:
                        posted.append(value)
                active.append(value)
            except (HTTPException, ValueError, TypeError, KeyError):
                unknown += 1
        result.append({'key': kind, 'title': order_links.KINDS[kind][4],
                       'href': order_links.KINDS[kind][5], 'total': len(rows),
                       'active': len(active), 'inactive': inactive, 'unknown': unknown,
                       'quantities': quantities(active), 'posted_quantities': quantities(posted),
                       'posted': len(posted), 'unposted': unposted})
    return result


def packets(db, serials):
    """Use exact frozen serials, validate the whole original package, show no other order's units."""
    by_unit = {serial: [] for serial in serials}; unreadable = 0
    for row in db.execute('SELECT id,source_snapshot FROM delivery_packages ORDER BY id DESC'):
        try:
            frozen = json.loads(row['source_snapshot'])
            if not isinstance(frozen, list) or not frozen:
                raise ValueError('sources')
            contained = {s['unit']['serial'] for s in frozen}
            related = serials & contained
            if not related:
                continue
            p = package_detail(db, row['id'])
            record = {'id': p['id'], 'reference': p['document_reference'],
                      'state': p['effective_status'], 'current': p['source_current'],
                      'href': order_execution.link('delivery', delivery_id=p['id'])}
            for serial in related:
                by_unit[serial].append(record)
        except (HTTPException, ValueError, TypeError, KeyError):
            # An unparseable source cannot safely be assigned to any order.
            unreadable += 1
    return by_unit, unreadable


def read(db, wms, ident, user, state='', page=1):
    begin_read(db); begin_read(wms)
    row = db.get(ProductionOrder, ident)
    if row is None:
        raise HTTPException(404, '原生产订单不存在')
    if not row.生产订单号 or not row.生产订单号.strip() or db.query(ProductionOrder).filter_by(生产订单号=row.生产订单号).count() != 1:
        raise HTTPException(409, '原订单号缺失或不唯一，请先核查原订单')
    order = sources.order_snapshot(row)
    stages = commercial(db, wms, ident, user)
    actor = order_links.c.role(wms, user.id)
    delivery_visible = bool(actor and actor['active'] and actor['admin'])
    units = []; unreadable_packages = None; manufacturing_readable = False
    manufacturing_at = None
    try:
        # Never initialize/migrate a missing manufacturing database from a GET.
        with quality.connection() as mf:
            units = order_execution.execution_items(mf, order)
            if delivery_visible:
                by_unit, unreadable_packages = packets(mf, {u['serial'] for u in units})
                for u in units:
                    u['packages'] = by_unit[u['serial']]
            for u in units:
                if u['stage'] == 'released':
                    try:
                        release_source(mf, u['release']['id'])
                    except HTTPException:
                        u['stage'] = 'unknown'
                        u['problem'] = '原放行核验历史不可完整核对，请进入原放行档案。'
                if u['order_source_current'] is False:
                    u['stage'] = 'attention'
                    u['issues'].insert(0, {'kind': 'order', 'label': '原订单已变化',
                                          'reason': '先核对单件最近一次订单登记与现行原订单，原放行不能代替订单适用性核对。',
                                          'href': order_execution.link('orders', order=ident)})
            manufacturing_readable = True; manufacturing_at = stamp()
    except (quality.Unreadable, OSError, sqlite3.Error):
        units = []; unreadable_packages = None
    counts = Counter(u['stage'] for u in units)
    physical = {'readable':False,'recorded_units':None,'counts':None}
    if delivery_visible:
        try:
            from app.manufacturing.shipments import order_tracking
            tracking = order_tracking(db, ident)
            states = Counter(item['state'] for item in tracking.values())
            physical = {'readable':True,'recorded_units':len(tracking),
                        'counts':{s:states[s] for s in ('packed','sealed','in_transit','received')}}
            for unit in units: unit['shipping'] = tracking.get(unit['serial'])
        except (HTTPException, SQLAlchemyError): pass
    released = counts['released']
    packaged = sum(u['stage'] == 'released' and any(p['state'] == 'reviewed' and p['current'] for p in u.get('packages', [])) for u in units) if delivery_visible and manufacturing_readable else None
    changed_packets = sum(any(not p['current'] for p in u.get('packages', [])) and
                          not any(p['state'] == 'reviewed' and p['current'] for p in u.get('packages', []))
                          for u in units) if delivery_visible and manufacturing_readable else None
    indexed = {s['key']: s for s in stages}
    checks = []

    def check(key, title, status, detail, href):
        checks.append(dict(key=key, title=title, state=status, detail=detail, href=href))

    check('demand', '销售与采购', 'unknown' if any(s['unknown'] for s in stages[:3]) else 'recorded' if all(s['active'] for s in stages[:3]) else 'missing',
          ' / '.join(f"{s['title']}有效关联 {s['active']} 条" for s in stages[:3]), '/production/orders')
    check('production', '工序执行', 'unknown' if not manufacturing_readable or counts['unknown'] else 'missing' if not units else 'attention' if counts['attention'] else 'in_progress' if counts['in_process'] or counts['awaiting_route'] else 'recorded',
          '制造依据暂不可读取' if not manufacturing_readable else f"关联 {len(units)} 件，待关联工艺 {counts['awaiting_route']} 件，路线执行中 {counts['in_process']} 件，待处理 {counts['attention']} 件",
          order_execution.link('orders', order=ident))
    check('quality', '检验与放行', 'unknown' if not manufacturing_readable or counts['unknown'] else 'missing' if not units else 'attention' if counts['attention'] else 'recorded' if released == len(units) else 'in_progress',
          '检验及放行依据待重读' if not manufacturing_readable else f"有效放行 {released} 件，待核验 {counts['pending_review']} 件，待提交 {counts['awaiting_release']} 件",
          order_execution.link('orders', order=ident))
    check('documents', '客户交付资料', 'restricted' if not delivery_visible else 'unknown' if not manufacturing_readable or unreadable_packages else 'attention' if changed_packets else 'recorded' if released and packaged == released else 'missing',
          '由管理员核对交付资料，当前账号不展示客户资料内容' if not delivery_visible else '资料来源待核查，已核实数量仅为可确认范围' if not manufacturing_readable or unreadable_packages else f"{changed_packets} 件原交付资料依据已变化，需重编核对" if changed_packets else '先完成检验与独立放行核验，再编制交付资料' if not released else f"有效放行中 {packaged} / {released} 件已有有效独立核对资料",
          order_execution.link('delivery'))
    dispatch = indexed['dispatch']; signed = indexed['customer_receipt']
    check('dispatch', '实际出库', 'unknown' if dispatch['unknown'] else 'recorded' if dispatch['posted'] and not dispatch['unposted'] else 'in_progress' if dispatch['active'] else 'missing',
          f"{dispatch['posted']} 条有效关联已有原库存回执，{dispatch['unposted']} 条尚未确认出库", dispatch['href'])
    check('receipt', '客户签收', 'unknown' if signed['unknown'] or dispatch['unknown'] else 'recorded' if signed['active'] and signed['quantities'] == dispatch['posted_quantities'] and not dispatch['unposted'] else 'in_progress' if signed['active'] else 'missing',
          f"{signed['active']} 条有效签收关联；数量按产品及单位核对，保留分批签收", signed['href'])
    if delivery_visible:
        checks[-1].update(title='逐件交付与签收',
                          state='unknown' if not physical['readable'] else 'missing' if not physical['recorded_units'] else 'recorded' if physical['counts']['received']==physical['recorded_units'] else 'in_progress',
                          detail='逐件交付原履历待核查' if not physical['readable'] else f"明确装箱 {physical['recorded_units']} 件，逐件签收 {physical['counts']['received']} 件；原单签收关联 {signed['active']} 条，分别核对")
    actions = []
    for u in units:
        if u['stage'] == 'unknown':
            actions.append(dict(title=f"{u['serial']} 原档案待核查", reason=u['problem'], href=u['trace_href']))
        for issue in u['issues']:
            actions.append(dict(title=f"{u['serial']} · {issue['label']}", reason=issue['reason'], href=issue['href']))
    for c in checks:
        if c['state'] not in ('recorded', 'restricted'):
            actions.append(dict(key=c['key'], title=c['title'], reason=c['detail'], href=c['href']))
    filtered = [u for u in units if not state or u['stage'] == state]
    return {'order': order, 'checked_at': stamp(), 'manufacturing_at': manufacturing_at,
            'manufacturing_readable': manufacturing_readable,
            'registered_units': len(units) if manufacturing_readable else None,
            'counts': {s: counts[s] if manufacturing_readable else None for s in order_execution.STAGES},
            'delivery_visible': delivery_visible, 'packaged_released_units': packaged, 'physical_delivery':physical,
            'unreadable_packages': unreadable_packages, 'checks': checks, 'commercial': stages,
            'actions': actions[:6], 'action_total': len(actions),
            'units': filtered[(page-1)*25:page*25], 'unit_total': len(filtered) if manufacturing_readable else None,
            'page': page, 'page_size': 25,
            'basis': '按明确订单原行和单件最新关联核查；分别读取ERP、WMS账号与制造依据。单件数量不换算订单完成率；资料核对不等于发货。仅已登记的逐件装箱绑定、承运交接与逐件签收可证明对应实物履历，未登记不推断；原单数量签收与逐件签收分别核对。'}
