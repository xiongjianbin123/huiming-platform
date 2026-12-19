"""Physical-package records. Durations are evidence, never a floor-life or release decision."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from fastapi import HTTPException
from app.manufacturing.store import CATALOG, connection
from app.manufacturing.routes import encoded, fingerprint
from app.manufacturing.sources import fingerprint as source_fingerprint
from app.manufacturing.material_source import source_snapshot
from app.manufacturing.handling_models import PackageBody, HandlingBody, HandlingAction


@contextmanager
def checked():
    try:
        with connection() as db:
            source_check(db)
            yield db
            source_check(db)
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, sqlite3.DatabaseError):
        raise HTTPException(503, '物料处理原依据或履历待核查，请核对原记录；未沿用旧值') from None


def source_check(db):
    orphan_record = db.execute('SELECT r.id FROM handling_records r LEFT JOIN handling_packages p ON p.id=r.package_id WHERE p.id IS NULL LIMIT 1').fetchone()
    orphan_action = db.execute('SELECT a.id FROM handling_actions a LEFT JOIN handling_records r ON r.id=a.record_id WHERE r.id IS NULL LIMIT 1').fetchone()
    orphan_audit = db.execute("SELECT a.id FROM audit a LEFT JOIN handling_packages p ON CAST(p.id AS TEXT)=a.object_id WHERE a.object_type='handling_package' AND p.id IS NULL LIMIT 1").fetchone()
    if orphan_record or orphan_action or orphan_audit:
        raise ValueError('handling identity and retained history disagree')


def lot_basis(db, ident):
    row = db.execute('SELECT * FROM material_lots WHERE id=?', (ident,)).fetchone()
    if not row: raise HTTPException(404, '物料批次不存在')
    fields = dict(row)
    original = source_snapshot(fields.pop('source_snapshot'))
    assert_source = original.get('fingerprint')
    if assert_source != source_fingerprint({k:v for k,v in original.items() if k != 'fingerprint'}):
        raise ValueError('source fingerprint mismatch')
    if fields['received_quantity'] is not None:
        n = Decimal(fields['received_quantity'])
        if not n.is_finite() or n <= 0: raise ValueError('invalid original lot quantity')
    if fields['expires_on']: datetime.strptime(fields['expires_on'], '%Y-%m-%d')
    if original['source'] != fields['source'] or original['id'] != fields['source_id']: raise ValueError('lot identity mismatch')
    basis = fields | {'source_snapshot': original}
    return {'fields': basis, 'sha256': fingerprint(basis)}


def catalog_snapshot(fields):
    result = {}
    for singular, plural in (('equipment','equipment'),('process','processes')):
        ident = fields[singular+'_id']
        result[singular] = next((row for row in CATALOG[plural] if row['id'] == ident), None) if ident else None
    return result


def package(db, ident):
    row = db.execute('SELECT * FROM handling_packages WHERE id=?',(ident,)).fetchone()
    if not row: raise HTTPException(404, '物料包装不存在')
    p = dict(row); fields = json.loads(p.pop('payload')); basis = json.loads(p.pop('lot_snapshot'))
    if PackageBody.model_validate(fields | {'request_id':p['request_id']}).model_dump(mode='json',exclude={'request_id'}) != fields: raise ValueError('changed package fields')
    base = {'id':ident,'fields':fields,'lot':basis,'created_by':p['created_by'],'created_at':p['created_at']}
    if fingerprint(base) != p['content_sha256'] or fields['code'] != p['code'] or fields['lot_id'] != p['lot_id'] or fields['lot_sha256'] != basis['sha256']: raise ValueError('changed package identity')
    count = db.execute('SELECT COUNT(*) FROM handling_records WHERE package_id=?',(ident,)).fetchone()[0]
    actions = db.execute('SELECT COUNT(*) FROM handling_actions a JOIN handling_records r ON r.id=a.record_id WHERE r.package_id=?',(ident,)).fetchone()[0]
    if p['revision'] != count + actions: raise ValueError('missing package history')
    evidence = {r['action']:r['n'] for r in db.execute("SELECT action,COUNT(*) n FROM audit WHERE object_type='handling_package' AND object_id=? GROUP BY action",(str(ident),))}
    if evidence.get('handling_package_create',0)!=1 or evidence.get('handling_record_create',0)!=count or evidence.get('handling_record_review',0)+evidence.get('handling_record_void',0)!=actions:
        raise ValueError('retained handling audit and original records disagree')
    try:
        current = lot_basis(db, p['lot_id'])
    except HTTPException as error:
        if error.status_code == 404: raise ValueError('original lot is missing') from None
        raise
    return p | {'fields':fields,'lot':basis,'basis_current':current['sha256']==basis['sha256']}


def record(db, row, p):
    r = dict(row); fields = json.loads(r.pop('payload')); snap = json.loads(r.pop('package_snapshot')); catalog = json.loads(r.pop('catalog_snapshot'))
    if HandlingBody.model_validate(fields | {'request_id':r['request_id']}).model_dump(mode='json',exclude={'request_id'}) != fields: raise ValueError('changed record fields')
    original = {'id':r['id'],'fields':fields,'package':snap,'catalog':catalog,'created_by':r['created_by'],'created_at':r['created_at']}
    sha = fingerprint(original)
    if sha != r['content_sha256'] or fields['package_sha256'] != p['content_sha256'] or snap != {'id':p['id'],'code':p['code'],'content_sha256':p['content_sha256'],'lot_sha256':p['lot']['sha256']}: raise ValueError('changed record basis')
    state = 'pending'; actions=[]
    for raw in db.execute('SELECT * FROM handling_actions WHERE record_id=? ORDER BY id',(r['id'],)):
        a = dict(raw); f = json.loads(a.pop('payload'))
        if HandlingAction.model_validate(f | {'request_id':a['request_id']}).model_dump(mode='json',exclude={'request_id'}) != f: raise ValueError('changed action fields')
        calculated = fingerprint({'record_id':r['id'],'fields':f,'actor':a['actor'],'created_at':a['created_at'],'previous_sha256':sha})
        if a['previous_sha256'] != sha or a['content_sha256'] != calculated or f['revision'] != len(actions) or f['content_sha256'] != r['content_sha256']: raise ValueError('action chain mismatch')
        if f['action']=='review' and state=='pending' and fields['origin']!='simulation' and a['actor'] not in (p['created_by'],r['created_by']): state='reviewed'
        elif f['action']=='void' and state!='voided': state='voided'
        else: raise ValueError('invalid action history')
        sha = calculated; actions.append(a | {'fields':f})
    if r['status'] != state or r['revision'] != len(actions): raise ValueError('missing action history')
    duration = None
    if fields['ended_at']:
        delta = datetime.fromisoformat(fields['ended_at']) - datetime.fromisoformat(fields['started_at'])
        micros = (delta.days*86400+delta.seconds)*1000000+delta.microseconds
        duration = str((Decimal(micros)/Decimal(60000000)).quantize(Decimal('.000001')))
    return r | {'fields':fields,'catalog':catalog,'actions':actions,'duration_minutes':duration,
                'basis_current':p['basis_current'] and catalog_snapshot(fields)==catalog}


def records(db, p):
    return [record(db,r,p) for r in db.execute('SELECT * FROM handling_records WHERE package_id=? ORDER BY id',(p['id'],))]


def last_record(all_records):
    actual = [r for r in all_records if r['fields']['origin']!='simulation']
    if not actual: return None
    actual.sort(key=record_order,reverse=True)
    chosen=actual[0];at=chosen['fields']['ended_at'] or chosen['fields']['started_at']
    tied=sum((r['fields']['ended_at'] or r['fields']['started_at'])==at for r in actual)>1
    return {'id':chosen['id'],'operation':chosen['fields']['operation'],'occurred_at':at,
            'status':chosen['status'] if not tied and chosen['basis_current'] else 'unknown',
            'basis_current':chosen['basis_current'],'same_time_records':tied}


def record_order(r):
    return datetime.fromisoformat(r['fields']['ended_at'] or r['fields']['started_at']), r['id']


def detail(db, ident, scope='actual', offset=0):
    p=package(db,ident);all_records=records(db,p)
    visible=[r for r in all_records if (r['fields']['origin']=='simulation') == (scope=='simulation')]
    visible.sort(key=record_order,reverse=True)
    return p | {'last_record':last_record(all_records),'records':visible[offset:offset+25],'records_total':len(visible),
                'actual_records':sum(r['fields']['origin']!='simulation' for r in all_records),
                'simulation_records':sum(r['fields']['origin']=='simulation' for r in all_records),
                'record_scope':scope,'record_offset':offset,'has_more':offset+25<len(visible),
                'assessment':'仅保存逐包装处理依据；未形成湿敏暴露预算、锡膏适用限值或生产放行判断'}


def previous(db, table, request_id, actor, fields, key=None, ident=None):
    row=db.execute(f'SELECT * FROM {table} WHERE request_id=?',(str(request_id),)).fetchone()
    if row:
        r=dict(row)
        if r.get('created_by',r.get('actor'))!=actor or json.loads(r['payload'])!=fields or key and r[key]!=ident:
            raise HTTPException(409,'提交编号已用于其他物料处理内容或账号')
        return r
    return None
