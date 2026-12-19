"""Exact original-document and unit selectors; no automatic allocations."""
from fastapi import HTTPException
from app.manufacturing import shipment_ledger as ledger, order_links, delivery, stock_documents, order_execution, sources
from app.models.dispatch import Dispatch
from app.models.order_link import OrderLink
from app.models.production_order import ProductionOrder


def read(db, wms, mf, user, kind, *, order_id=None, dispatch_id=None, package_id=None, q='', page=1, mode='initial', exact_id=None):
    book = ledger.book(db); items = []; problems = 0
    if kind == 'dispatch':
        if mode == 'initial':
            query = db.query(OrderLink).filter_by(kind='dispatch')
            if order_id: query = query.filter_by(order_id=order_id)
            if dispatch_id: query = query.filter_by(source_id=dispatch_id)
            for row in query.order_by(OrderLink.id.desc()):
                try:
                    v = order_links.detail(db, wms, row.id, user); r = v['request']; f = r['fields']
                    if v['history']['state'] != 'approved' or not v['eligible']: continue
                    proof = stock_documents.receipt(db, 'dispatch', f['source_id'])
                    if not proof or proof['document_after'] != r['source'] or proof['unit'] != f['unit']: continue
                    remaining = min(ledger.integer_quantity(f['quantity'], f['unit']) - book['link_counts'].get(row.id, 0),
                                    ledger.integer_quantity(proof['quantity'], proof['unit']) - book['dispatch_counts'].get(row.source_id, 0))
                    if remaining <= 0: continue
                    items.append({'id': row.id, 'dispatch_link_id': row.id, 'dispatch_id': row.source_id,
                                  'order_id': row.order_id, 'label': f"{r['order']['生产订单号']} / {r['source']['出库单号']}",
                                  'code': r['source']['物料编码'], 'remaining': remaining, 'unit': f['unit']})
                except (HTTPException, KeyError, ValueError, TypeError): problems += 1
        elif order_id:
            order = db.get(ProductionOrder, order_id)
            query = db.query(Dispatch).filter_by(物料编码=order.产品编码) if order else db.query(Dispatch).filter(False)
            if dispatch_id: query = query.filter_by(id=dispatch_id)
            for row in query.order_by(Dispatch.id.desc()):
                try:
                    proof = stock_documents.receipt(db, 'dispatch', row.id)
                    if not proof or proof['document_after'] != order_links.m.snapshot(row): continue
                    remaining = ledger.integer_quantity(proof['quantity'], proof['unit']) - book['dispatch_counts'].get(row.id, 0)
                    if remaining <= 0: continue
                    items.append({'id': row.id, 'dispatch_link_id': None, 'dispatch_id': row.id, 'order_id': order_id,
                                  'label': f"{row.出库单号} / {row.客户名称 or '需核对原客户'}", 'code': row.物料编码,
                                  'remaining': remaining, 'unit': proof['unit']})
                except HTTPException: problems += 1
    elif kind in ('package', 'serial'):
        if mf is None: ledger.fail('制造及交付资料暂不可读取，请重新核对', 503)
        if not order_id: return page_result([], 0, page)
        order = sources.get_order(db, order_id)
        rows = mf.execute('SELECT id FROM delivery_packages WHERE status=? ORDER BY id DESC', ('reviewed',)) if kind == 'package' else ([{'id': package_id}] if package_id else [])
        for row in rows:
            try:
                p = delivery.detail(mf, row['id'])
                if p['effective_status'] != 'reviewed' or not p['source_current']: continue
                eligible = []
                for release in p['sources']:
                    serial = release['unit']['serial']
                    relation = mf.execute('SELECT * FROM unit_orders WHERE unit_id=? ORDER BY id DESC LIMIT 1', (serial,)).fetchone()
                    if not relation or relation['erp_order_id'] != order_id or serial in book['active']: continue
                    e = order_execution.execution_item(mf, relation, order)
                    if e['stage'] != 'released' or e['order_source_current'] is not True: continue
                    eligible.append({'id': serial, 'serial': serial, 'release_id': release['release_id'], 'label': serial + ' / ' + release['unit']['product_name']})
                if kind == 'serial': items.extend(eligible)
                elif eligible: items.append({'id': p['id'], 'label': p['document_reference'] + ' / ' + p['recipient_label'], 'recipient': p['recipient_label'], 'eligible_units': len(eligible)})
            except (HTTPException, KeyError, ValueError, TypeError): problems += 1
    elif kind == 'authorization':
        for b in reversed(list(book['boxes'].values())):
            if order_id and b['fields']['order_id'] != order_id: continue
            for incident in b['incidents'].values():
                if incident['state'] != 'approved' or (b['id'], incident['serial']) in book['replacements']: continue
                if incident['report']['fields']['reason_type'] == 'lost' and incident['serial'] in b['receipts']: continue
                items.append({'id': incident['approval']['id'], 'origin_box_id': b['id'], 'origin_serial': incident['serial'], 'order_id': b['fields']['order_id'], 'recipient': b['source']['recipient'], 'label': b['fields']['box_number'] + ' / ' + incident['serial'] + ' / ' + b['source']['recipient']})
    tokens = q.casefold().split()
    filtered = [item for item in items if (exact_id is None or item['id'] == exact_id) and all(t in ' '.join(str(v) for v in item.values()).casefold() for t in tokens)]
    return page_result(filtered, problems, page)


def page_result(items, problems, page):
    return {'items': items[(page-1)*25:page*25], 'total': len(items), 'page': page, 'page_size': 25,
            'partial': bool(problems), 'unreadable': problems, 'checked_at': order_links.c.stamp()}
