"""Current order-to-unit execution from original frozen records; never a shipping claim."""
import json
import sqlite3
from collections import Counter
from urllib.parse import urlencode

from fastapi import HTTPException
from app.manufacturing import release, sources
from app.manufacturing.routes import fingerprint
from app.manufacturing.store import now

STAGES = {
    'awaiting_route': '待关联工艺', 'in_process': '路线执行中',
    'awaiting_release': '待提交放行', 'pending_review': '放行待核验',
    'released': '已有有效放行', 'attention': '存在待处理项', 'unknown': '原记录待核查',
}


def link(section, **fields):
    return '/manufacturing?' + urlencode({'section': section, **fields})


def execution_item(db, row, order):
    serial = row['unit_id']
    result = {'serial': serial, 'stage': 'unknown', 'route': None, 'release': None,
              'next_step': None, 'issues': [], 'order_source_current': None,
              'trace_href': link('trace', serial=serial),
              'timeline_href': link('timeline', timeline_serial=serial), 'problem': ''}
    try:
        frozen = json.loads(row['snapshot'])
        recorded_hash = frozen.pop('fingerprint')
        if frozen['id'] != row['erp_order_id'] or sources.fingerprint(frozen) != recorded_hash:
            raise ValueError('order snapshot')
        mapping = db.execute('SELECT * FROM product_mappings WHERE id=?', (row['mapping_id'],)).fetchone()
        if not mapping or mapping['erp_code'] != frozen['product_code']:
            raise ValueError('mapping missing')
        evidence = release.evidence(db, serial)
        unit = evidence['snapshot']['unit']
        if mapping['product_id'] != unit['product_id']:
            raise ValueError('mapping identity')
        result['product_id'] = unit['product_id']
        result['lot'] = unit['lot']
        result['order_source_current'] = sources.fingerprint(order) == recorded_hash
        result['order_link_id'] = row['id']
        result['order_linked_at'] = row['created_at']
        route = evidence['snapshot']['route']
        if route:
            content = route['snapshot']['content']
            if (not content['steps'] or len(route['progress']) != len(content['steps']) or
                    fingerprint(content) != route['snapshot']['content_sha256'] or
                    route['snapshot']['product_id'] != unit['product_id']):
                raise ValueError('route progress')
            result['route'] = {'version_id': route['version_id'],
                               'version_label': route['snapshot']['version_label'],
                               'status': route['version_status'], 'completed': route['completed'],
                               'completed_steps': sum(bool(p['completed']) for p in route['progress']),
                               'total_steps': len(content['steps'])}
            step = route['next_step']
            if step:
                result['next_step'] = {k: step[k] for k in ('id', 'name', 'kind', 'process_id', 'equipment_ids')}
        last = db.execute('SELECT id FROM release_dossiers WHERE unit_id=? ORDER BY id DESC LIMIT 1', (serial,)).fetchone()
        dossier = release.dossier(db, last['id'], current=evidence) if last else None
        if dossier:
            result['release'] = {k: dossier[k] for k in ('id', 'status', 'effective_status', 'evidence_current')}
        checks = {c['id']: c for c in evidence['checks']}
        blocked = [c for c in evidence['checks'] if not c['passed'] and
                   (c['id'] not in ('route', 'individual', 'version') or
                    c['id'] == 'individual' and route and route['completed'] or
                    c['id'] == 'version' and route)]
        targets = {'quality': 'issues', 'materials': 'holds', 'rework': 'reworks',
                   'laboratory': 'laboratory', 'first_article': 'firstArticles',
                   'engineering': 'engineering', 'version': 'routes', 'individual': 'trace'}
        labels = {'quality': '质量异常待核验', 'materials': '物料隔离待处置', 'rework': '返工任务未结束',
                  'laboratory': '关联试验需处理', 'first_article': '首件范围需核查',
                  'engineering': '工程原件需核对', 'version': '工艺版本需核对', 'individual': '逐件检验依据不足'}
        snap = evidence['snapshot']
        holds = release.blockers(db)
        focus = {'quality': [('issue', i['id']) for i in snap['issues'] if i['status'] != 'resolved'],
                 'materials': [('hold', h['id']) for h in snap['material_holds']],
                 'rework': [('rework', c['id']) for c in snap['reworks'] if c['status'] not in ('closed', 'canceled')],
                 'laboratory': [('lab_task', t['id']) for t in snap['laboratory']
                                if not (t['status'] in ('closed', 'canceled') and
                                        (not t['results'] or len(t['latest_results']) == t['expected_results'] and
                                         all(r['payload']['result'] == 'pass' for r in t['latest_results'])))],
                 'first_article': [('first_article', g['id']) for g in snap['first_articles']
                                   if g['status'] != 'superseded' and
                                   (g['status'] != 'released' or any(s['status'] == 'held' or holds.get('unit:' + u)
                                                                  for u, s in g['unit_states'].items()))],
                 'version': [('version', route['version_id'])] if route else []}
        for check in blocked:
            ids = focus.get(check['id'], [])
            target = result['trace_href'] if check['id'] == 'individual' else link(targets[check['id']], **dict(ids[:1]))
            result['issues'].append({'kind': check['id'], 'label': labels[check['id']], 'reason': check['detail'], 'href': target})
        if dossier and dossier['effective_status'] in ('evidence_changed', 'rejected', 'revoked'):
            result['issues'].append({'kind': 'release', 'label': '放行依据需处理',
                                    'reason': '查看原放行核验、撤回或证据变化。',
                                    'href': link('releases', release=dossier['id'])})
        # Every positive state comes from the same checks used by the release workflow.
        if result['issues']:
            result['stage'] = 'attention'
        elif not route:
            result['stage'] = 'awaiting_route'
        elif not route['completed']:
            result['stage'] = 'in_process'
        elif not checks['individual']['passed'] or not evidence['software_ready']:
            result['stage'] = 'attention'
        elif dossier and dossier['effective_status'] == 'released':
            result['stage'] = 'released'
        elif dossier and dossier['effective_status'] == 'pending_review':
            result['stage'] = 'pending_review'
        else:
            result['stage'] = 'awaiting_release'
        result['release_href'] = link('releases', **({'release': dossier['id']} if dossier else {'release_unit': serial}))
    except (sqlite3.DatabaseError, HTTPException, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, OSError):
        # Do not retain partially computed positive states or leak malformed source payloads.
        result = {k: result[k] for k in ('serial', 'trace_href', 'timeline_href')}
        result.update(stage='unknown', route=None, release=None, next_step=None, issues=[],
                      order_source_current=None, problem='原订单关联、工艺或放行依据无法完整读取，请进入原档案核查。')
    return result


def execution_items(db, order):
    # Keep orphan links visible as unknown instead of silently losing them through an inner join.
    rows = db.execute('SELECT a.* FROM unit_orders a WHERE a.erp_order_id=? AND '
                      'a.id=(SELECT MAX(b.id) FROM unit_orders b WHERE b.unit_id=a.unit_id) '
                      'ORDER BY a.unit_id', (order['id'],)).fetchall()
    return [execution_item(db, row, order) for row in rows]


def board(db, order, q='', stage='', offset=0):
    items = execution_items(db, order)
    counts = Counter(i['stage'] for i in items)
    tokens = q.casefold().split()
    filtered = [i for i in items if (not stage or i['stage'] == stage) and
                all(t in ' '.join(str(i.get(k, '')) for k in ('serial', 'product_id', 'lot')).casefold() for t in tokens)]
    return {'order_id': order['id'], 'order_fingerprint': sources.fingerprint(order),
            'checked_at': now(), 'registered_units': len(items),
            'stage_counts': {key: counts[key] for key in STAGES},
            'changed_order_links': sum(i['order_source_current'] is False for i in items),
            'partial': bool(counts['unknown']), 'total': len(filtered),
            'offset': offset, 'has_more': offset + 25 < len(filtered), 'items': filtered[offset:offset+25],
            'basis': '按每件产品最近一次明确订单关联汇总，保留关联时的订单快照。路线进度按冻结节点计算；有效放行来自原放行核验及当前证据，不代表已发货。未关联的现场产品不在此清单，档案数量不能换算订单完工率。'}
