"""Immutable product process revisions and unit route snapshots."""
import hashlib
import json
from fastapi import HTTPException
from app.manufacturing.store import CATALOG

PRODUCTS = {p['id'] for p in CATALOG['products']}
PROCESSES = {p['id'] for p in CATALOG['processes']}
EQUIPMENT = {e['id']: e for e in CATALOG['equipment']}

def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))

def fingerprint(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()

def version_detail(db, version_id):
    row = db.execute('SELECT * FROM route_versions WHERE id=?', (version_id,)).fetchone()
    if not row: raise HTTPException(404, '产品工艺版本不存在')
    out = dict(row)
    try:
        out['history'] = [dict(r) | {'content': json.loads(r['content'])} for r in db.execute('SELECT * FROM route_revisions WHERE version_id=? ORDER BY id', (version_id,))]
        out['actions'] = [dict(r) | {'payload': json.loads(r['payload'])} for r in db.execute('SELECT * FROM route_actions WHERE version_id=? ORDER BY id', (version_id,))]
        if not out['history'] or not isinstance(out['created_by'], str) or not out['created_by'].strip():
            raise ValueError('missing authorship')
        if out['history'][0]['actor'] != out['created_by']:
            raise ValueError('inconsistent authorship')
        participants = {out['created_by']}
        for revision in out['history']:
            content = revision['content']
            if (not isinstance(revision['actor'], str) or not revision['actor'].strip()
                    or not isinstance(content, dict)
                    or any(not isinstance(content.get(k), str) for k in ('bom_version', 'pcb_version', 'firmware_version', 'configuration'))
                    or not isinstance(content.get('steps'), list)
                    or any(not isinstance(step, dict) for step in content['steps'])
                    or fingerprint(content) != revision['content_sha256']):
                raise ValueError('unreadable revision evidence')
            participants.add(revision['actor'])
        for action in out['actions']:
            if (action['action'] not in ('submit', 'approve', 'reject', 'retire')
                    or not isinstance(action['actor'], str) or not action['actor'].strip()
                    or not isinstance(action['payload'], dict)
                    or action['payload'].get('action') != action['action']):
                raise ValueError('unreadable action evidence')
            if action['action'] == 'submit': participants.add(action['actor'])
        out['content'] = out['history'][-1]['content']
        out['content_sha256'] = out['history'][-1]['content_sha256']
        out['review_participants'] = sorted(participants)
    except (ValueError, TypeError, KeyError, IndexError):
        raise HTTPException(503, '工艺版本原修订或操作依据不完整，请核对原记录；未沿用旧内容')
    return out

def review_eligibility(detail, user):
    reason = ('需要工艺管理员核验' if not user.is_admin else
              '当前版本尚未处于待核验状态' if detail['status'] != 'pending_review' else
              '当前账号参与过本版本的建立、修订或提交，请由其他管理员独立核验'
              if user.username in detail['review_participants'] else '')
    return {'can_approve': not reason, 'reason': reason, 'current_account': user.username,
            'independent_approval': independent_approval(detail)}

def independent_approval(detail):
    approval = next((action for action in reversed(detail['actions']) if action['action'] == 'approve'), None)
    return bool(approval and approval['actor'] not in detail['review_participants'])

def unit_route(db, serial):
    row = db.execute('SELECT * FROM unit_routes WHERE unit_id=?', (serial,)).fetchone()
    if not row: return None
    out = dict(row); out['snapshot'] = json.loads(row['snapshot'])
    out['version_status'] = db.execute('SELECT status FROM route_versions WHERE id=?', (row['version_id'],)).fetchone()[0]
    steps = out['snapshot']['content']['steps']; progress = []; expected = 0
    rows = db.execute('SELECT id,payload FROM events WHERE unit_id=? ORDER BY id', (serial,)).fetchall()
    for step in steps:
        records = []
        for event in rows:
            payload = json.loads(event['payload'])
            reference = payload.get('route_reference') or {}
            if reference.get('binding_id') == row['id'] and reference.get('step_id') == step['id']:
                records.append({'event_id': event['id'], 'result': payload.get('result'), 'kind': payload['kind']})
        done = bool(records) and (step['kind'] == 'process' or records[-1]['result'] == 'pass')
        # No next-step progress after any unresolved failure for this specific step.
        failed_ids = [r['event_id'] for r in records if r['result'] == 'fail']
        unresolved = any(db.execute("SELECT 1 FROM issues WHERE event_id=? AND status!='resolved'", (i,)).fetchone() for i in failed_ids)
        done = done and not unresolved
        progress.append({'step_id': step['id'], 'completed': done, 'events': records, 'unresolved_failure': unresolved})
        if expected == len(progress)-1 and done: expected += 1
    out['progress'] = progress; out['next_step'] = steps[expected] if expected < len(steps) else None
    out['completed'] = expected == len(steps)
    return out

def route_event(db, serial, body):
    from app.manufacturing.rework import normal_route_guard
    normal_route_guard(db,serial,body)
    from app.manufacturing.first_article import route_guard
    first_articles=route_guard(db,serial,body)
    route = unit_route(db, serial)
    if not route:
        if body.route_step_id: raise HTTPException(422, '产品尚未关联工艺版本')
        return None
    if body.kind not in ('process', 'inspection'):
        if body.route_step_id: raise HTTPException(422, '只有工序或检验记录可完成路线节点')
        return None
    if body.route_mode == 'supplemental':
        return {'binding_id':route['id'],'version_id':route['version_id'],'version_label':route['snapshot']['version_label'],'content_sha256':route['snapshot']['content_sha256'],'step_id':None,'mode':'supplemental'}
    step = route['next_step']
    if not step: raise HTTPException(409, '路线节点已记录完成，补充检验或返工需另行核验路线')
    if body.route_step_id != step['id'] or body.kind != step['kind']:
        raise HTTPException(409, '请按当前工艺版本的下一节点登记，不能跳过工序')
    if body.process_id != step['process_id'] or body.equipment_id not in step['equipment_ids'] or body.title != step['name']:
        raise HTTPException(422, '工序、设备或项目名称与冻结工艺版本不一致')
    if body.occurred_at is None: raise HTTPException(422, '工艺过站需要实际发生时间')
    from zoneinfo import ZoneInfo
    approval = route['snapshot']['approval']
    if body.occurred_at.astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat() < approval['payload']['approved_on']:
        raise HTTPException(422, '发生时间早于工艺资料登记的正式批准日期')
    previous = [json.loads(r['payload']) for r in db.execute('SELECT payload FROM events WHERE unit_id=? ORDER BY id', (serial,))]
    times = [p['occurred_at'] for p in previous if p.get('route_reference') and p.get('occurred_at')]
    from datetime import datetime
    if times and body.occurred_at < max(datetime.fromisoformat(t) for t in times):
        raise HTTPException(422, '过站时间不能早于已登记路线记录')
    if body.kind == 'process':
        from app.manufacturing.quarantine import blockers
        if db.execute("SELECT 1 FROM issues WHERE unit_id=? AND status!='resolved'", (serial,)).fetchone() or blockers(db).get('unit:'+serial):
            raise HTTPException(409, '产品存在待处置质量或物料异常，先完成处置核验')
    if step['kind'] == 'inspection':
        if body.inspection_scope != step['inspection_scope']: raise HTTPException(422, '检验类别与工艺版本不一致')
        limit = step.get('measurement')
        if limit and (body.measured is None or body.lower != limit['lower'] or body.upper != limit['upper'] or body.unit != limit['unit']):
            raise HTTPException(422, '测量限值与单位必须引用冻结工艺版本')
        if not limit and body.measured is not None: raise HTTPException(422, '该路线节点没有已核验的测量限值')
        if step['calibration_required'] and body.calibration_approval_id is None:
            raise HTTPException(422, '该路线检验需要关联已核验且覆盖检验时间的校准证书')
    return {'binding_id': route['id'], 'version_id': route['version_id'], 'version_label': route['snapshot']['version_label'], 'content_sha256': route['snapshot']['content_sha256'], 'step_id': step['id'], 'step': step, 'mode':'route', 'review_after_event':datetime.fromisoformat(approval['created_at']) > body.occurred_at, 'first_article_references':first_articles}
