"""First article production gate; an approved lab report alone never unlocks it."""
import json
from datetime import datetime
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from pydantic import Field,model_validator
from app.models.wms import WmsUser
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import connection,audit,now
from app.manufacturing.routes import unit_route,encoded,fingerprint
from app.manufacturing.first_article import detail,sample_ready
from app.routers.manufacturing import Body
from app.routers.manufacturing_routes import editor
from app.routers.manufacturing_lab import detail as lab_detail

router=APIRouter()

class Plan(Body):
    request_id:UUID
    title:str=Field(min_length=2,max_length=120)
    owner:str=Field(min_length=1,max_length=80)
    trigger:Literal['production_start','version_change','equipment_change','restart','other']
    trigger_basis:str=Field(min_length=4,max_length=2000)
    lab_task_id:int=Field(gt=0)
    gate_step_id:str
    equipment_id:str
    member_revisions:dict[str,int]=Field(min_length=1,max_length=200)
    previous_id:int|None=Field(default=None,gt=0)
    evidence:str=Field(min_length=4,max_length=4000)
    @model_validator(mode='after')
    def revisions(self):
        if any(v<0 for v in self.member_revisions.values()):raise ValueError('产品版本无效')
        return self

class Action(Body):
    request_id:UUID
    revision:int=Field(ge=0)
    member_revisions:dict[str,int]
    action:Literal['submit','approve','reject','revoke']
    evidence:str=Field(min_length=4,max_length=4000)
    report_sha256:str=Field(default='',max_length=64)
    @model_validator(mode='after')
    def report(self):
        if self.action=='approve' and not self.report_sha256:raise ValueError('核验需查阅当前首件报告指纹')
        if self.action!='approve' and self.report_sha256:raise ValueError('报告指纹仅用于首件核验')
        return self

def check_members(db,members,revisions):
    if set(members)!=set(revisions):raise HTTPException(422,'适用单件范围与并发版本清单不一致')
    for u in members:
        r=db.execute('SELECT revision FROM units WHERE id=?',(u,)).fetchone()
        if not r:raise HTTPException(404,'适用产品档案不存在：'+u)
        if r['revision']!=revisions[u]:raise HTTPException(409,'适用单件已更新，请重新读取首件状态')

def report_ready(db,d):
    lab=d['laboratory'];plan=d['plan']
    if lab['status']!='closed' or lab['plan_sha256']!=plan['laboratory']['plan_sha256']:raise HTTPException(409,'先完成并核验冻结首件试验报告')
    if len(lab['latest_results'])!=lab['expected_results'] or any(r['payload']['result']!='pass' for r in lab['latest_results']):raise HTTPException(409,'首件全部样品与项目的最新结果须满足冻结条件')
    from app.manufacturing.quarantine import blockers
    holds=blockers(db)
    for u in plan['members']:
        if db.execute("SELECT 1 FROM issues WHERE unit_id=? AND status!='resolved'",(u,)).fetchone() or holds.get('unit:'+u):raise HTTPException(409,'首件适用范围仍有质量或物料异常，请独立核验后再提交')
    for u in plan['samples']:sample_ready(db,plan,u)
    submitted=next(a for a in reversed(lab['actions']) if a['action']=='submit')
    reviewed=next(a for a in reversed(lab['actions']) if a['action']=='approve')
    return {'plan_sha256':d['plan_sha256'],'laboratory_report':submitted['payload']['report'],'laboratory_report_sha256':submitted['payload']['report_sha256'],'laboratory_approval':reviewed,'unit_states':d['unit_states'],'completed_at':submitted['payload']['report']['completed_at']}

@router.get('/first-articles')
def listing(_user:WmsUser=Depends(get_current_wms_user)):
    with connection() as db:return {'items':[{k:v for k,v in dict(r).items() if k not in ('plan','request_payload')} for r in db.execute('SELECT * FROM first_article_gates ORDER BY id DESC LIMIT 200')],'limit':200}

@router.get('/first-articles/{gate_id}')
def read(gate_id:int,_user:WmsUser=Depends(get_current_wms_user)):
    with connection() as db:return detail(db,gate_id)

@router.post('/first-articles',status_code=201)
def create(body:Plan,user:WmsUser=Depends(editor)):
    fields=body.model_dump(mode='json',exclude={'request_id','member_revisions'})|{'members':sorted(body.member_revisions)}
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        prior=db.execute('SELECT * FROM first_article_gates WHERE request_id=?',(str(body.request_id),)).fetchone()
        if prior:
            if prior['request_payload']!=encoded(fields) or prior['created_by']!=user.username:raise HTTPException(409,'提交编号已用于另一首件范围')
            return detail(db,prior['id'])
        if db.execute('SELECT 1 FROM first_article_gates WHERE lab_task_id=?',(body.lab_task_id,)).fetchone():raise HTTPException(409,'试验任务已关联另一首件计划')
        lab=lab_detail(db,body.lab_task_id)
        if lab['status']!='planned' or lab['scope'] not in ('individual','sampling'):raise HTTPException(422,'首件须关联尚未执行的逐件或抽样试验任务')
        samples=[s['unit_id'] for s in lab['plan']['samples']]
        if not set(samples).issubset(body.member_revisions):raise HTTPException(422,'全部首件样品须属于明确的适用单件范围')
        check_members(db,body.member_revisions,body.member_revisions)
        previous=detail(db,body.previous_id) if body.previous_id else None
        if previous and previous['status'] not in ('planned','released','revoked'):raise HTTPException(409,'原首件任务正在核验或已替换，不能再次替换')
        if previous and body.gate_step_id!=previous['plan']['gate_step']['id']:raise HTTPException(409,'替换须保留原关口节点，不能后移关口绕过生产限制')
        members={};canonical=None;lot=None;gate=None;gate_index=None
        for u in sorted(body.member_revisions):
            unit=dict(db.execute('SELECT * FROM units WHERE id=?',(u,)).fetchone());route=unit_route(db,u)
            if not route or route['version_status']!='reviewed' or unit['product_id']!=lab['product_id']:raise HTTPException(422,'适用单件须绑定同产品现行已核验工艺版本')
            if canonical is None:
                canonical=route;lot=unit['lot'];gate_index=next((i for i,s in enumerate(route['snapshot']['content']['steps']) if s['id']==body.gate_step_id),None)
                if gate_index is None:raise HTTPException(422,'关口节点不在冻结路线中')
                gate=route['snapshot']['content']['steps'][gate_index]
                if gate['kind']!='process' or body.equipment_id not in gate['equipment_ids']:raise HTTPException(422,'首件关口须为原路线工序及允许设备')
            if route['version_id']!=canonical['version_id'] or route['snapshot']['content_sha256']!=canonical['snapshot']['content_sha256'] or unit['lot']!=lot:raise HTTPException(422,'首件范围必须为同批次、同工艺版本和配置')
            if (not previous or u in samples or u not in previous['plan']['members']) and any(p['events'] for p in route['progress'][gate_index:]):raise HTTPException(409,'首件关口及后续已有过程记录，不能追溯补填首件范围；请选择尚未执行的单件')
            members[u]={'binding_id':route['id'],'version_id':route['version_id'],'lot':lot,'product_id':unit['product_id'],'revision':unit['revision']}
        overlaps={r['gate_id'] for u in members for r in db.execute("SELECT m.gate_id FROM first_article_members m JOIN first_article_gates g ON g.id=m.gate_id WHERE m.unit_id=? AND g.status!='superseded'",(u,))}
        if body.previous_id:
            if not set(previous['plan']['members']).issubset(members) or overlaps!={body.previous_id}:raise HTTPException(409,'替换须包含原完整单件范围并使用尚未过站的新样品；不能缩小范围绕过关口')
        elif overlaps:raise HTTPException(409,'适用单件已有首件关口，需显式替换原完整范围')
        plan=fields|{'samples':samples,'members':members,'route_snapshot':canonical['snapshot'],'route_sha256':canonical['snapshot']['content_sha256'],'gate_index':gate_index,'gate_step':gate,'laboratory':{'id':lab['id'],'title':lab['title'],'plan':lab['plan'],'plan_sha256':lab['plan_sha256']}}
        gate_id=db.execute('INSERT INTO first_article_gates(request_id,title,owner,lab_task_id,request_payload,plan,plan_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(body.request_id),body.title,body.owner,body.lab_task_id,encoded(fields),encoded(plan),fingerprint(plan),user.username,now())).lastrowid
        for u in members:db.execute('INSERT INTO first_article_members(gate_id,unit_id) VALUES (?,?)',(gate_id,u));db.execute('UPDATE units SET revision=revision+1 WHERE id=?',(u,))
        if body.previous_id:
            db.execute("UPDATE first_article_gates SET status='superseded',revision=revision+1 WHERE id=?",(body.previous_id,))
            db.execute('INSERT INTO first_article_actions(request_id,gate_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),body.previous_id,'supersede',encoded({'replacement_id':gate_id,'evidence':body.evidence}),user.username,now()))
        audit(db,'first_article',gate_id,'first_article_create',{'plan_sha256':fingerprint(plan)},user.username)
        return detail(db,gate_id)

@router.post('/first-articles/{gate_id}/actions')
def action(gate_id:int,body:Action,user:WmsUser=Depends(get_current_wms_user)):
    if body.action in ('approve','reject','revoke') and not user.is_admin:raise HTTPException(403,'首件核验与撤回需要管理员权限')
    fields=body.model_dump(mode='json',exclude={'request_id','revision','member_revisions'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        prior=db.execute('SELECT * FROM first_article_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if prior:
            if prior['gate_id']!=gate_id or json.loads(prior['payload']).get('request_payload')!=fields or prior['actor']!=user.username:raise HTTPException(409,'提交编号已用于另一首件动作')
            return detail(db,gate_id)
        d=detail(db,gate_id);check_members(db,d['plan']['members'],body.member_revisions)
        if d['revision']!=body.revision:raise HTTPException(409,'首件任务已变化，请重新读取')
        before,after={'submit':('planned','pending_review'),'approve':('pending_review','released'),'reject':('pending_review','planned'),'revoke':('released','revoked')}[body.action]
        if d['status']!=before:raise HTTPException(409,'当前首件状态不允许该动作')
        payload=fields|{'request_payload':fields}
        if body.action in ('submit','approve'):
            report=report_ready(db,d)
            if body.action=='submit':payload|={'report':report,'report_sha256':fingerprint(report)}
            else:
                submitted=next(a for a in reversed(d['actions']) if a['action']=='submit')
                if body.report_sha256!=submitted['payload']['report_sha256'] or fingerprint(report)!=body.report_sha256:raise HTTPException(409,'首件报告或适用单件状态已变化，请退回后重新提交核验')
                payload|={'report':report,'report_sha256':body.report_sha256,'submission_id':submitted['id']}
        db.execute('INSERT INTO first_article_actions(request_id,gate_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),gate_id,body.action,encoded(payload),user.username,now()))
        db.execute('UPDATE first_article_gates SET status=?,revision=revision+1 WHERE id=?',(after,gate_id))
        # Submit freezes the current unit state. Approval checks it before bumping revisions.
        if body.action!='submit':
            for u in d['plan']['members']:db.execute('UPDATE units SET revision=revision+1 WHERE id=?',(u,))
        audit(db,'first_article',gate_id,'first_article_'+body.action,{'report_sha256':payload.get('report_sha256'),'evidence':body.evidence},user.username)
        return detail(db,gate_id)
