"""Evidence-based material isolation. Historical exposure is retained after disassembly."""
import json
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from app.manufacturing import genealogy as g
from app.manufacturing.store import now


def impact(db, lot_id):
    seeds = {}
    for table, column, kind in [('material_links','unit_id','unit'),('board_material_links','board_id','board')]:
        for row in db.execute(f'SELECT {column} AS ident,occurred_on FROM {table} WHERE lot_id=?',(lot_id,)):
            earliest = datetime.combine(datetime.fromisoformat(row['occurred_on']).date(),time(),ZoneInfo('Asia/Shanghai')).astimezone(timezone.utc).isoformat()
            key = g.key(kind,row['ident'])
            seeds[key] = min(seeds.get(key,earliest),earliest)
    # Once an object may have used the material, disassembly cannot prove it unaffected.
    reached = dict(seeds)
    pending = list(seeds)
    all_edges = g.edges(db)
    while pending:
        child = pending.pop()
        for edge in all_edges:
            if g.key(edge['child_kind'],edge['child_id']) != child:
                continue
            earliest = max(reached[child],edge['occurred_at'])
            if edge['removed_at'] and edge['removed_at'] <= earliest:
                continue
            parent = g.key(edge['parent_kind'],edge['parent_id'])
            if parent not in reached or earliest < reached[parent]:
                reached[parent] = earliest
                pending.append(parent)
    current = set()
    active = g.edges(db,now())
    for seed in seeds:
        current |= g.closure(active,seed,True)
    return [g.node(db,*key.split(':',1)) | {'association':'current' if key in current else 'historical','first_possible_exposure_at':reached[key]} for key in sorted(reached)]


def blockers(db):
    result = {}
    for row in db.execute("SELECT h.*,m.supplier_lot FROM material_holds h JOIN material_lots m ON m.id=h.lot_id WHERE h.status!='closed' ORDER BY h.id"):
        hold = {key:row[key] for key in ['id','lot_id','title','status','owner','supplier_lot']}
        for item in impact(db,row['lot_id']):
            result.setdefault(g.key(item['kind'],item['id']),[]).append(hold | {'association':item['association']})
    return result


def require_unblocked(db, *keys, lot_id=None):
    if lot_id is not None and db.execute("SELECT 1 FROM material_holds WHERE lot_id=? AND status!='closed'",(lot_id,)).fetchone():
        raise HTTPException(409,'该物料批次正在隔离，需完成调查及管理员核验后再登记新的装配用料')
    affected = blockers(db)
    if any(affected.get(key) for key in keys):
        raise HTTPException(409,'装配对象涉及未关闭的物料隔离单，请先完成处置；拆出与检验记录仍可登记')


def detail(db, ident):
    row = db.execute('SELECT h.*,m.supplier_lot,m.supplier,m.source_snapshot FROM material_holds h JOIN material_lots m ON m.id=h.lot_id WHERE h.id=?',(ident,)).fetchone()
    if not row:
        raise HTTPException(404,'物料隔离单不存在')
    closed = db.execute('SELECT * FROM material_hold_closures WHERE hold_id=?',(ident,)).fetchone()
    return dict(row) | {'source_snapshot':json.loads(row['source_snapshot']),'objects':json.loads(closed['objects_snapshot']) if closed else impact(db,row['lot_id']),'impact_captured_at':closed['captured_at'] if closed else None,'events':[dict(item) for item in db.execute('SELECT * FROM material_hold_events WHERE hold_id=? ORDER BY id',(ident,))], 'basis':('核验关闭时的潜在影响快照，之后装配不会改写本单范围。' if closed else '按登记用料和装拆历史计算潜在影响；物料时间按日，历史关联保留至核验关闭。')+'关联对象需现场核查，不等于已确认不合格。', 'operational_scope':'隔离未关闭时，平台拦截新的用料、装入登记及明确关联ERP库存位置的发料；ERP/WMS余额不自动冻结或同步。现场隔离、退货及客户处置仍需在原业务流程执行。'}
