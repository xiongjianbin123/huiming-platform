"""Per-unit frozen repair plans; original route and failures remain authoritative."""
import json
from fastapi import HTTPException

ACTIVE = ('draft','pending_review','ready','executing','pending_verification')
LOCKED = ('ready','executing','pending_verification')

def case_detail(db, case_id):
    row=db.execute('SELECT * FROM rework_cases WHERE id=?',(case_id,)).fetchone()
    if not row:raise HTTPException(404,'返工计划不存在')
    out={k:v for k,v in dict(row).items() if k!='request_payload'};out['plan']=json.loads(row['plan'])
    out['records']=[dict(r)|{'payload':json.loads(r['payload'])} for r in db.execute('SELECT e.*,r.step_id FROM rework_records r JOIN events e ON e.id=r.event_id WHERE r.case_id=? ORDER BY e.id',(case_id,))]
    out['actions']=[dict(r)|{'payload':json.loads(r['payload'])} for r in db.execute('SELECT * FROM rework_actions WHERE case_id=? ORDER BY id',(case_id,))]
    progress=[];expected=0
    for step in out['plan']['steps']:
        records=[r for r in out['records'] if r['step_id']==step['id']]
        done=bool(records) and (step['kind']=='process' or records[-1]['payload']['result']=='pass')
        progress.append({'step_id':step['id'],'completed':done,'event_ids':[r['id'] for r in records]})
        if expected==len(progress)-1 and done:expected+=1
    out['progress']=progress;out['next_step']=out['plan']['steps'][expected] if expected<len(progress) else None
    out['measurements_complete']=expected==len(progress)
    ids=set(out['plan']['issue_ids'])
    ids.update(r['id'] for r in db.execute('SELECT i.id FROM issues i JOIN rework_records r ON r.event_id=i.event_id WHERE r.case_id=?',(case_id,)))
    out['issues']=[dict(db.execute('SELECT * FROM issues WHERE id=?',(i,)).fetchone()) for i in sorted(ids)]
    out['unit_state']=dict(db.execute('SELECT id,revision,status FROM units WHERE id=?',(row['unit_id'],)).fetchone())
    out['failure_history']=sum(r['payload'].get('result')=='fail' for r in out['records'])
    return out

def normal_route_guard(db,serial,body):
    if body.kind not in ('process','inspection','rework') or body.route_mode=='supplemental':return
    row=db.execute("SELECT id FROM rework_cases WHERE unit_id=? AND status IN ('ready','executing','pending_verification')",(serial,)).fetchone()
    if row:raise HTTPException(409,'单件有已核验返工计划 #'+str(row['id'])+'，请按返工计划完成修复、复检和独立核验后继续原路线')

def quality_guard(db,issue):
    for row in db.execute("SELECT id FROM rework_cases WHERE unit_id=? AND status IN ('ready','executing','pending_verification')",(issue['unit_id'],)):
        detail=case_detail(db,row['id'])
        if any(i['id']==issue['id'] for i in detail['issues']) and not detail['measurements_complete']:
            raise HTTPException(409,'先完成已核验返工计划中的修复和同条件复检，再核验质量异常')

def clear_for_repair(db,detail):
    from app.manufacturing.quarantine import blockers
    if blockers(db).get('unit:'+detail['unit_id']):raise HTTPException(409,'产品有物料隔离待处置，不能执行返工作业')
    related={i['id'] for i in detail['issues']}
    if any(r['id'] not in related for r in db.execute("SELECT id FROM issues WHERE unit_id=? AND status!='resolved'",(detail['unit_id'],))):
        raise HTTPException(409,'产品还有本返工计划以外的质量异常，请先完成对应处置')

def clear_for_resume(db,detail):
    clear_for_repair(db,detail)
    if any(i['status']!='resolved' for i in detail['issues']):raise HTTPException(409,'返工复检记录已保存，仍需独立核验全部关联质量异常')
