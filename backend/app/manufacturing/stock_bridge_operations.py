"""Read-only complete triage, scoped to original reviewed records."""
from fastapi import HTTPException
from app.manufacturing import stock_bridge as b
from app.manufacturing.stock_bridge_runtime import BridgeMonitor

STATES = ('all', 'blocked', 'unknown', 'review', 'pending', 'stale', 'consistent', 'resolved')
RANK = {v: n for n, v in enumerate(STATES[1:])}


def report(erp, wms, user, state='all', q='', page=1):
    started = BridgeMonitor.stamp()
    b.c.begin_read(erp)
    b.c.begin_read(wms)
    requests = wms.query(b.BridgeRequest).order_by(b.BridgeRequest.id).all()
    positions = wms.query(b.BridgePosition).all()
    active = {p.mapping_id for p in positions}
    source_error = None
    source_index = {}
    if positions or requests:
        try:
            # Parse and validate each ERP receipt once for this consistent read.
            source_index = b.sources(erp, {r[0] for r in erp.query(b.Inventory.id)})
        except HTTPException as e:
            source_error = str(e.detail)
    reviews = {r.source_key: r for r in wms.query(b.BridgeEvent).filter(b.BridgeEvent.source_key.like('review:%'))}
    actor = b.c.role(wms, user.id)
    items = []
    seen = set()
    for row in requests:
        ident = row.id
        seen.add(ident)
        item = {'id': ident, 'state': 'unknown', 'name': None, 'sku': None,
                'unit': None, 'warehouse': None, 'erp_ids': [], 'wms_id': None,
                'kind': None, 'mapping_id': None, 'balances': None,
                'can_review': False, 'reason': '原联动记录待核查'}
        try:
            req = b.decode(row)
            fields, original = req['fields'], req['snapshot']
            mapping = fields['mapping_id'] or ident
            item.update(kind=fields['kind'], mapping_id=mapping, erp_ids=fields['erp_ids'],
                        wms_id=fields['wms_id'], name=original['wms']['name'],
                        sku=original['wms']['sku'], unit=original['wms']['unit'],
                        warehouse=original['wms']['warehouse'], occurred_at=req['occurred_at'])
            review_row = reviews.get(f'review:{ident}')
            review = b.decode(review_row) if review_row else None
            if review and (review['snapshot'] != original or review['kind'] != fields['kind'] or review['actor']['id'] == req['actor']['id']):
                b.c.failure('独立核对与原申请依据不能核对')
            if review and review['action'] == 'approve' and fields['kind'] == 'mapping':
                if ident not in active:
                    b.c.failure('批准记录存在但原对应位置缺失，不能判为两账一致')
                status = ({'state': 'blocked', 'pending': None, 'reason': source_error}
                          if source_error else b.status(erp, wms, ident, source_index))
                item.update(state=status['state'], reason=status['reason'], balances=status)
            elif review:
                item.update(state='resolved', reason='已独立核对；继续查看原联动' if review['action'] == 'approve' else '已退回申请；保留原依据')
            else:
                if source_error:b.c.failure(source_error)
                current = b.snapshot(erp, wms, fields['erp_ids'], fields['wms_id'], source_index)
                reasons = []
                if current != original:
                    reasons.append('原库存、身份或回执已变化，需重新登记')
                if b.c.role(wms, req['actor']['id']) != req['role']:
                    reasons.append('登记账号身份或权限已变化')
                item.update(state='stale' if reasons else 'review',
                            reason='；'.join(reasons) if reasons else '等待另一名有效管理员独立核对',
                            can_review=bool(not reasons and actor and actor['active'] and actor['admin'] and actor['id'] != req['actor']['id']))
        except (HTTPException, KeyError, TypeError, ValueError) as e:
            # Retain the original ID, never turn a corrupt row into zero stock.
            item.update(state='unknown', balances=None, can_review=False,
                        reason=str(e.detail) if isinstance(e, HTTPException) else '原记录结构不能核对')
        items.append(item)
    for ident in active - seen:
        items.append({'id': ident, 'state': 'unknown', 'kind': None, 'mapping_id': ident,
                      'erp_ids': [p.erp_id for p in positions if p.mapping_id == ident],
                      'wms_id': None, 'name': None, 'sku': None, 'unit': None,
                      'warehouse': None, 'balances': None, 'can_review': False,
                      'reason': '对应位置存在但原申请缺失，需要核查原库'})
    keyword = q.strip().casefold()
    scoped = [v for v in items if not keyword or keyword in ' '.join(
        str(v.get(k) or '') for k in ('id', 'name', 'sku', 'warehouse', 'erp_ids', 'wms_id')).casefold()]
    counts = {name: sum(v['state'] == name for v in scoped) for name in STATES[1:]}
    filtered = [v for v in scoped if state == 'all' or v['state'] == state]
    filtered.sort(key=lambda v: (RANK[v['state']], -v['id']))
    return {'items': filtered[(page - 1) * 25:page * 25], 'total': len(filtered),
            'scope_total': len(scoped), 'counts': counts, 'page': page, 'page_size': 25,
            'active_groups': len(active), 'read_started_at': started,
            'read_finished_at': BridgeMonitor.stamp(),
            'basis': '计数覆盖当前搜索的全部原申请，分类后稳定分页。当前库存状态与自动接收任务分开核对；不同物料或单位不相加。'}
