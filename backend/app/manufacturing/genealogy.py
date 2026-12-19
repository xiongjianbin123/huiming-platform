"""Structural genealogy. Inspection state remains a present-day fact, never a historical inference."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal
from fastapi import HTTPException
from app.manufacturing.store import now


def node(db, kind, ident):
    if kind == 'unit':
        row = db.execute('SELECT * FROM units WHERE id=?', (ident,)).fetchone()
        if row:
            return dict(row) | {'kind': 'unit', 'name': ident, 'part_no': row['product_id'], 'version_label': '', 'evidence': ''}
    else:
        row = db.execute('SELECT * FROM trace_objects WHERE id=? AND kind=?', (ident, kind)).fetchone()
        if row:
            return dict(row) | {'status': 'recording'}
    raise HTTPException(404, '该谱系对象不存在')


def key(kind, ident):
    return kind+':'+ident


def edges(db, as_of=None):
    query = 'SELECT a.*,r.id AS removal_id,r.occurred_at AS removed_at,r.evidence AS removal_evidence,r.actor AS removed_by,r.created_at AS removal_created_at FROM assembly_links a LEFT JOIN assembly_removals r ON r.link_id=a.id'
    if as_of:
        return [dict(row) for row in db.execute(query+' WHERE a.occurred_at<=? AND (r.id IS NULL OR r.occurred_at>?) ORDER BY a.id', (as_of, as_of))]
    return [dict(row) for row in db.execute(query+' ORDER BY a.id')]


def closure(active, start, ancestors=False):
    visited = {start}
    pending = [start]
    while pending:
        current = pending.pop()
        for edge in active:
            parent, child = key(edge['parent_kind'], edge['parent_id']), key(edge['child_kind'], edge['child_id'])
            source, target = (child, parent) if ancestors else (parent, child)
            if source == current and target not in visited:
                visited.add(target); pending.append(target)
    return visited


def last_time(db, kind, ident):
    relevant = [edge for edge in edges(db) if (edge['parent_kind'], edge['parent_id']) == (kind, ident) or (edge['child_kind'], edge['child_id']) == (kind, ident)]
    timestamps = [stamp for edge in relevant for stamp in [edge['occurred_at'], edge['removed_at']] if stamp]
    return max(timestamps) if timestamps else None


def touch(db, kind, ident):
    if kind == 'unit':
        db.execute("UPDATE units SET revision=revision+1,status=CASE WHEN status='reviewed' THEN 'recording' ELSE status END WHERE id=?", (ident,))
    else:
        db.execute('UPDATE trace_objects SET revision=revision+1 WHERE id=?', (ident,))


def used_material(db, lot_id):
    quantities = [row['quantity'] for table in ['material_links', 'board_material_links'] for row in db.execute(f'SELECT quantity FROM {table} WHERE lot_id=?', (lot_id,))]
    return sum((Decimal(value) for value in quantities), Decimal(0))


def graph(db, kind, ident, as_of=None):
    root = node(db, kind, ident)
    observed_at = now()
    cutoff = as_of or observed_at
    active = edges(db, cutoff)
    material_day = datetime.fromisoformat(cutoff).astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat()
    origin = key(kind, ident)
    ancestors = closure(active, origin, True)
    descendants = closure(active, origin)
    selected = ancestors | descendants
    nodes = [node(db, *item.split(':', 1)) for item in sorted(selected)]
    from app.manufacturing.quarantine import blockers
    holds = blockers(db)
    nodes = [item | {'material_holds':holds.get(key(item['kind'],item['id']),[])} for item in nodes]
    root = root | {'material_holds':holds.get(origin,[])}
    materials = []
    for item in nodes:
        if key(item['kind'], item['id']) not in descendants:
            continue
        if item['kind'] not in ['board', 'unit']:
            continue
        table, column = ('board_material_links', 'board_id') if item['kind'] == 'board' else ('material_links', 'unit_id')
        for row in db.execute(f'SELECT l.*,m.source_snapshot,m.supplier,m.supplier_lot,m.unit,m.expires_on FROM {table} l JOIN material_lots m ON m.id=l.lot_id WHERE l.{column}=? ORDER BY l.id', (item['id'],)):
            record = dict(row)
            if record['occurred_on'] > material_day:
                continue
            # Material association dates have day precision; don't invent intra-day ordering.
            materials.append(record | {'source_snapshot': json.loads(record['source_snapshot']), 'node_kind': item['kind'], 'node_id': item['id'], 'time_precision': 'day'})
    history = [edge for edge in edges(db) if origin in [key(edge['parent_kind'], edge['parent_id']), key(edge['child_kind'], edge['child_id'])]]
    return {'root': root, 'nodes': nodes, 'edges': [edge for edge in active if key(edge['parent_kind'],edge['parent_id']) in selected and key(edge['child_kind'],edge['child_id']) in selected], 'materials': materials, 'history': history, 'as_of': cutoff, 'observed_at': observed_at, 'quality_basis': '质量状态为当前档案状态；时间回看仅用于装配关系，不回推当时质量或出厂放行', 'material_basis': '物料关联回看到该日，日期精度为天；不推断日内先后，也不据此推断精确历史用料'}
