"""Recorded next process from frozen routes; no inferred location or permission to operate."""
import sqlite3
from fastapi import APIRouter, Depends, HTTPException, Query
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing.store import connection, now
from app.manufacturing.routes import unit_route, fingerprint

router = APIRouter(route_class=PrivateRoute)


@router.get('/process-board')
def board(process: str = '', q: str = Query('', max_length=100), offset: int = Query(0, ge=0, le=2147483647),
          _user=Depends(get_current_wms_user)):
    from app.routers.manufacturing import CATALOG
    processes = CATALOG['processes']; ids = {p['id'] for p in processes}
    if process and process not in ids: raise HTTPException(404, '工序不存在')
    queue = []; scope = {key: 0 for key in ('total', 'without_route', 'completed_route', 'without_process', 'unreadable')}
    try:
        with connection() as db:
            db.execute('BEGIN')
            for unit in db.execute('SELECT * FROM units ORDER BY id').fetchall():
                scope['total'] += 1
                try:
                    route = unit_route(db, unit['id'])
                    if not route:
                        scope['without_route'] += 1; continue
                    snap = route['snapshot']; content = snap['content']
                    if not content['steps'] or snap['product_id'] != unit['product_id'] or fingerprint(content) != snap['content_sha256']:
                        raise ValueError('invalid frozen source')
                    if route['completed']:
                        scope['completed_route'] += 1; continue
                    step = route['next_step']; pid = step['process_id']
                    if not pid:
                        scope['without_process'] += 1; continue
                    if pid not in ids: raise ValueError('unknown process')
                    queue.append({'serial': unit['id'], 'product_id': unit['product_id'], 'lot': unit['lot'],
                                  'process_id': pid, 'step_id': step['id'], 'step_name': step['name'],
                                  'equipment_ids': step['equipment_ids'], 'version_id': route['version_id'],
                                  'version_label': snap['version_label'], 'version_status': route['version_status'],
                                  'unit_status': unit['status'], 'completed_steps': sum(bool(p['completed']) for p in route['progress']),
                                  'total_steps': len(content['steps'])})
                except (ValueError, TypeError, KeyError, IndexError, AttributeError, HTTPException):
                    scope['unreadable'] += 1
            scope['assigned_next_process'] = len(queue)
            items = []
            for p in sorted(processes, key=lambda p: p['order']):
                related = [r for r in queue if r['process_id'] == p['id']]
                items.append(dict(p, equipment_ids=[e['id'] for e in CATALOG['equipment'] if e['sopId'] == p['id']],
                                  pending_count=len(related), held_count=sum(r['unit_status'] == 'held' for r in related),
                                  retired_count=sum(r['version_status'] != 'reviewed' for r in related)))
            selected = next((p for p in items if p['id'] == process), None)
            rows = [r for r in queue if r['process_id'] == process and q.casefold() in ' '.join((r['serial'],r['product_id'],r['lot'])).casefold()]
            return {'items': items, 'selected': selected, 'units': rows[offset:offset+25], 'total': len(rows),
                    'offset': offset, 'has_more': offset+25 < len(rows), 'scope': scope, 'checked_at': now(),
                    'basis': '按单件冻结路线的下一未完成节点归集。目录设备来自基地原编号；节点设备来自冻结路线。此清单不代表实时工位、排产顺序或作业许可，开始作业前仍需核对原档案中的质量、隔离、首件和返工关口。'}
    except sqlite3.DatabaseError:
        raise HTTPException(503, '工序执行来源暂不可读取，请重新读取') from None
