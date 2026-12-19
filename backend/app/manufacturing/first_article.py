"""Frozen first-article scope, linked to laboratory evidence and route bindings."""
import json
from datetime import datetime
from fastapi import HTTPException
from app.manufacturing.routes import unit_route

def detail(db,gate_id):
    row=db.execute('SELECT * FROM first_article_gates WHERE id=?',(gate_id,)).fetchone()
    if not row:raise HTTPException(404,'首件任务不存在')
    out={k:v for k,v in dict(row).items() if k!='request_payload'}
    out['plan']=json.loads(row['plan'])
    out['actions']=[dict(r)|{'payload':json.loads(r['payload'])} for r in db.execute('SELECT * FROM first_article_actions WHERE gate_id=? ORDER BY id',(gate_id,))]
    out['unit_states']={u:dict(db.execute('SELECT id,revision,status FROM units WHERE id=?',(u,)).fetchone()) for u in out['plan']['members']}
    from app.routers.manufacturing_lab import detail as lab_detail
    out['laboratory']=lab_detail(db,out['lab_task_id'])
    return out

def gates_for_unit(db,serial):
    return [dict(r) for r in db.execute('SELECT g.id,g.title,g.status,g.lab_task_id,g.revision FROM first_article_members m JOIN first_article_gates g ON g.id=m.gate_id WHERE m.unit_id=? ORDER BY g.id DESC',(serial,))]

def sample_ready(db,plan,serial):
    route=unit_route(db,serial)
    member=plan['members'][serial]
    if not route or route['id']!=member['binding_id'] or route['snapshot']['content_sha256']!=plan['route_sha256']:
        raise HTTPException(409,'首件样品执行版本已变化，核对冻结适用范围')
    index=plan['gate_index']
    if any(not p['completed'] for p in route['progress'][:index+1]):raise HTTPException(409,'首件样品须先完成冻结关口及此前路线节点，才能登记首件测量')
    records=[]
    for row in db.execute('SELECT payload FROM events WHERE unit_id=?',(serial,)):
        p=json.loads(row['payload']);ref=p.get('route_reference') or {}
        if ref.get('binding_id')==member['binding_id'] and ref.get('step_id')==plan['gate_step']['id'] and p['kind']=='process':records.append(p)
    if not records or any(p['equipment_id']!=plan['equipment_id'] for p in records):raise HTTPException(409,'首件样品关口设备与冻结生产设备不一致')

def laboratory_guard(db,task_id,serial,occurred_at):
    row=db.execute('SELECT id,status,plan FROM first_article_gates WHERE lab_task_id=?',(task_id,)).fetchone()
    if not row:return
    if row['status']!='planned':raise HTTPException(409,'首件任务未处于执行状态，不能追加测量')
    sample_ready(db,json.loads(row['plan']),serial)
    times=[json.loads(r['payload']).get('occurred_at') for r in db.execute('SELECT payload FROM events WHERE unit_id=?',(serial,))]
    if any(t and occurred_at<datetime.fromisoformat(t) for t in times):raise HTTPException(422,'首件测量实际时间不能早于样品已登记过程')

def route_guard(db,serial,body):
    if body.kind!='process':return None
    refs=[]
    for row in db.execute("SELECT g.* FROM first_article_members m JOIN first_article_gates g ON g.id=m.gate_id WHERE m.unit_id=? AND g.status!='superseded'",(serial,)):
        plan=json.loads(row['plan']);route=unit_route(db,serial)
        if not route or route['id']!=plan['members'][serial]['binding_id']:raise HTTPException(409,'首件适用路线已变化')
        index=next((i for i,s in enumerate(route['snapshot']['content']['steps']) if s['id']==body.route_step_id),None)
        if index is None or index<plan['gate_index']:continue
        if index==plan['gate_index'] and body.equipment_id!=plan['equipment_id']:raise HTTPException(409,'首件关口仅核验冻结生产设备，不能换设备绕过')
        if row['status']!='released':
            if row['status']=='planned' and serial in plan['samples'] and index==plan['gate_index']:continue
            raise HTTPException(409,'首件任务 #'+str(row['id'])+' 尚未核验或已撤回，本范围后续工序暂停登记')
        approval=db.execute("SELECT * FROM first_article_actions WHERE gate_id=? AND action='approve' ORDER BY id DESC LIMIT 1",(row['id'],)).fetchone()
        approved=json.loads(approval['payload'])
        if body.occurred_at is None or body.occurred_at<datetime.fromisoformat(approved['report']['completed_at']):raise HTTPException(422,'后续作业实际时间不能早于首件报告完成时间')
        from app.manufacturing.quarantine import blockers
        holds=blockers(db)
        if any(holds.get('unit:'+u) or db.execute("SELECT 1 FROM issues WHERE unit_id=? AND status!='resolved'",(u,)).fetchone() for u in plan['members']):raise HTTPException(409,'首件范围出现新的质量或物料待处置，请先核验')
        refs.append({'gate_id':row['id'],'plan_sha256':row['plan_sha256'],'approval_id':approval['id'],'report_sha256':approved['report_sha256'],'reviewed_at':approval['created_at'],'review_after_event':datetime.fromisoformat(approval['created_at'])>body.occurred_at})
    return refs or None
