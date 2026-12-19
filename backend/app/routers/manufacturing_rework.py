"""Authorized rework execution, exact original retest and reviewed re-entry."""
import json
from datetime import date,datetime
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from pydantic import Field,FiniteFloat,field_validator,model_validator
from zoneinfo import ZoneInfo
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import connection,audit,now
from app.manufacturing.routes import unit_route,encoded,fingerprint
from app.manufacturing.rework import case_detail,clear_for_repair,clear_for_resume
from app.manufacturing.events import persist_event
from app.manufacturing.calibration import inspection_certificate
from app.routers.manufacturing import Body,EventBody
from app.routers.manufacturing_routes import RouteStep,RouteContent,snapshot_content,ready,editor
from app.routers.manufacturing_lab import past

router=APIRouter()

class PlanBody(Body):
    request_id:UUID
    unit_revision:int=Field(ge=0)
    issue_id:int=Field(gt=0)
    owner:str=Field(min_length=1,max_length=80)
    repairs:list[RouteStep]=Field(min_length=1,max_length=16)
    evidence:str=Field(min_length=4,max_length=4000)
    @model_validator(mode='after')
    def repair_steps(self):
        if any(s.kind!='process' or s.id.startswith('RETEST') for s in self.repairs) or len({s.id for s in self.repairs})!=len(self.repairs):raise ValueError('修复节点需为互不重复的生产工序，RETEST保留用于原项目复检')
        return self

class ActionBody(Body):
    request_id:UUID
    revision:int=Field(ge=0)
    unit_revision:int=Field(ge=0)
    action:Literal['submit_plan','approve','reject','cancel','start','submit_result','close','return_result']
    evidence:str=Field(min_length=4,max_length=4000)
    authorization_reference:str=Field(default='',max_length=300)
    authorized_on:date|None=None
    plan_sha256:str=Field(default='',max_length=64)
    occurred_at:datetime|None=None
    report_reference:str=Field(default='',max_length=160)
    report_sha256:str=Field(default='',max_length=64)
    _time=field_validator('occurred_at')(past)
    @model_validator(mode='after')
    def relevant_fields(self):
        if self.action=='approve':
            if len(self.authorization_reference)<4 or self.authorized_on is None or self.authorized_on>datetime.now(ZoneInfo('Asia/Shanghai')).date() or not self.plan_sha256:raise ValueError('核验需要返工作业授权依据、实际授权日期和当前计划指纹')
        elif self.authorization_reference or self.authorized_on or self.plan_sha256:raise ValueError('作业授权信息仅用于计划核验')
        if self.action in ('start','submit_result'):
            if self.occurred_at is None:raise ValueError('开始执行和提交结果需要实际发生时间')
        elif self.occurred_at is not None:raise ValueError('核验动作采用平台登记时间')
        if self.action=='submit_result':
            if len(self.report_reference)<4:raise ValueError('请填写返工记录或报告定位')
        elif self.report_reference:raise ValueError('报告定位仅用于提交结果')
        if self.action=='close':
            if not self.report_sha256:raise ValueError('结束核验需要当前报告指纹')
        elif self.report_sha256:raise ValueError('报告指纹仅用于结束核验')
        return self

class RecordBody(Body):
    request_id:UUID
    revision:int=Field(ge=0)
    unit_revision:int=Field(ge=0)
    step_id:str
    equipment_id:str
    occurred_at:datetime
    measured:FiniteFloat|None=None
    result:Literal['pass','fail']|None=None
    calibration_approval_id:int|None=Field(default=None,gt=0)
    evidence:str=Field(min_length=4,max_length=4000)
    _time=field_validator('occurred_at')(past)

def target(db,issue_id):
    issue=db.execute('SELECT * FROM issues WHERE id=?',(issue_id,)).fetchone()
    if not issue:raise HTTPException(404,'质量异常不存在')
    failure=dict(db.execute('SELECT * FROM events WHERE id=?',(issue['event_id'],)).fetchone());failure['payload']=json.loads(failure['payload'])
    ref=failure['payload'].get('route_reference') or {}
    route=unit_route(db,issue['unit_id'])
    if issue['status']=='resolved' or not route or not ref.get('step_id') or ref.get('binding_id')!=route['id'] or failure['payload'].get('inspection_scope') not in ('individual','sampling'):
        raise HTTPException(422,'返工需要原冻结路线中尚未核验的逐件或抽样检验失败；独立实验室异常按对应试验流程处置')
    if not route['next_step'] or route['next_step']['id']!=ref['step_id']:raise HTTPException(409,'原路线当前节点已变化，重新核对返工对象')
    related=[]
    for other in db.execute("SELECT i.*,e.payload FROM issues i JOIN events e ON e.id=i.event_id WHERE i.unit_id=? AND i.status!='resolved'",(issue['unit_id'],)):
        r=json.loads(other['payload']).get('route_reference') or {}
        if all(r.get(k)==ref.get(k) for k in ('binding_id','step_id','content_sha256')):related.append(other['id'])
    return issue,failure,route,related

def unit_revision(db,detail,revision):
    row=db.execute('SELECT revision FROM units WHERE id=?',(detail['unit_id'],)).fetchone()
    if row[0]!=revision:raise HTTPException(409,'产品档案已更新，请重新读取任务状态')

@router.get('/reworks')
def list_cases(_user:WmsUser=Depends(get_current_wms_user)):
    with connection() as db:return {'items':[{k:v for k,v in dict(r).items() if k not in ('plan','request_payload')} for r in db.execute('SELECT * FROM rework_cases ORDER BY id DESC LIMIT 200')],'limit':200,'as_of':now()}

@router.get('/reworks/{case_id}')
def read_case(case_id:int,_user:WmsUser=Depends(get_current_wms_user)):
    with connection() as db:return case_detail(db,case_id)

@router.post('/reworks',status_code=201)
def create_case(body:PlanBody,user:WmsUser=Depends(editor)):
    fields=body.model_dump(mode='json',exclude={'request_id','unit_revision'});request=encoded(fields)
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM rework_cases WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['request_payload']!=request or previous['created_by']!=user.username:raise HTTPException(409,'提交编号已用于另一返工计划')
            return case_detail(db,previous['id'])
        issue,failure,route,related=target(db,body.issue_id);unit_revision(db,issue,body.unit_revision)
        if db.execute("SELECT 1 FROM rework_cases WHERE unit_id=? AND status NOT IN ('closed','canceled')",(issue['unit_id'],)).fetchone():raise HTTPException(409,'单件已有未结返工计划，请先核对原计划')
        failures=[dict(db.execute('SELECT e.* FROM events e JOIN issues i ON i.event_id=e.id WHERE i.id=?',(i,)).fetchone()) for i in related]
        for item in failures:item['payload']=json.loads(item['payload'])
        devices=sorted({f['payload']['equipment_id'] for f in failures})
        retests=[dict(route['next_step'])|{'id':'RETEST-'+str(i+1),'equipment_ids':[device]} for i,device in enumerate(devices)]
        base={k:v for k,v in route['snapshot']['content'].items() if k!='document_snapshots'}
        content=RouteContent(**(base|{'steps':[*[s.model_dump(mode='json') for s in body.repairs],*retests]}))
        content=snapshot_content(content);ready(content)
        plan={'unit_id':issue['unit_id'],'issue_ids':related,'failure_event_id':failure['id'],'failure':failure,'failure_snapshots':failures,'route_binding_id':route['id'],'route_snapshot':route['snapshot'],'original_step':route['next_step'],'steps':content['steps'],'document_snapshots':content['document_snapshots'],'owner':body.owner,'evidence':body.evidence}
        case_id=db.execute('INSERT INTO rework_cases(request_id,unit_id,issue_id,owner,request_payload,plan,plan_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(body.request_id),issue['unit_id'],body.issue_id,body.owner,request,encoded(plan),fingerprint(plan),user.username,now())).lastrowid
        db.execute('UPDATE units SET revision=revision+1 WHERE id=?',(issue['unit_id'],))
        audit(db,'rework',case_id,'rework_create',{'unit_id':issue['unit_id'],'plan_sha256':fingerprint(plan)},user.username)
        return case_detail(db,case_id)

@router.post('/reworks/{case_id}/actions')
def act_case(case_id:int,body:ActionBody,user:WmsUser=Depends(get_current_wms_user)):
    if body.action in ('approve','reject','close','return_result') and not user.is_admin:raise HTTPException(403,'返工核验需要管理员权限')
    fields=body.model_dump(mode='json',exclude={'request_id','revision','unit_revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM rework_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['case_id']!=case_id or json.loads(previous['payload'])['request_payload']!=fields or previous['actor']!=user.username:raise HTTPException(409,'提交编号已用于另一返工动作')
            return case_detail(db,case_id)
        detail=case_detail(db,case_id);unit_revision(db,detail,body.unit_revision)
        if detail['revision']!=body.revision:raise HTTPException(409,'返工计划已更新，请重新读取任务状态')
        transitions={'submit_plan':(('draft',),'pending_review'),'approve':(('pending_review',),'ready'),'reject':(('pending_review',),'draft'),'cancel':(('draft','pending_review','ready'),'canceled'),'start':(('ready',),'executing'),'submit_result':(('executing',),'pending_verification'),'close':(('pending_verification',),'closed'),'return_result':(('pending_verification',),'executing')}
        before,after=transitions[body.action]
        if detail['status'] not in before:raise HTTPException(409,'当前返工状态不允许此动作')
        if body.action=='cancel' and not user.is_admin and detail['created_by']!=user.username:raise HTTPException(403,'仅计划创建人或管理员可取消未开始的返工')
        payload=fields|{'request_payload':fields}
        if body.action in ('submit_plan','approve'):
            _,_,_,related=target(db,detail['issue_id'])
            if set(related)!=set(detail['plan']['issue_ids']):raise HTTPException(409,'原节点失败清单已变化，请取消未开始计划后重新编制')
            # Recheck current document availability without rewriting the frozen plan.
            content={k:v for k,v in detail['plan']['route_snapshot']['content'].items() if k!='steps'}|{'steps':detail['plan']['steps'],'document_snapshots':detail['plan']['document_snapshots']}
            ready(content)
        if body.action=='approve' and body.plan_sha256!=detail['plan_sha256']:raise HTTPException(409,'核验指纹与冻结返工计划不同')
        if body.action=='start':
            _,_,_,related=target(db,detail['issue_id'])
            if set(related)!=set(detail['plan']['issue_ids']):raise HTTPException(409,'原节点失败清单已变化，请重新核对计划')
            clear_for_repair(db,detail)
            if any(i['status']!='investigating' for i in detail['issues']):raise HTTPException(409,'请先登记关联质量异常的调查负责人')
            approval=next(a for a in reversed(detail['actions']) if a['action']=='approve')
            failed=max(datetime.fromisoformat(f['payload'].get('occurred_at') or f['created_at']) for f in detail['plan']['failure_snapshots'])
            if body.occurred_at<failed or body.occurred_at.astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat()<approval['payload']['authorized_on']:raise HTTPException(422,'返工开始不能早于原失败或登记的作业授权日期')
        if body.action in ('submit_result','close'):
            if not detail['measurements_complete']:raise HTTPException(409,'先按计划完成全部修复节点和原项目复检')
            clear_for_resume(db,detail)
        if body.action=='submit_result':
            if body.occurred_at<max(datetime.fromisoformat(r['payload']['occurred_at']) for r in detail['records']):raise HTTPException(422,'报告完成时间不能早于返工记录')
            report={'plan_sha256':detail['plan_sha256'],'records':detail['records'],'issues':detail['issues'],'failure_history':detail['failure_history'],'report_reference':body.report_reference,'completed_at':fields['occurred_at']}
            payload['report']=report;payload['report_sha256']=fingerprint(report)
        if body.action=='close':
            submitted=next(a for a in reversed(detail['actions']) if a['action']=='submit_result')
            if body.report_sha256!=submitted['payload']['report_sha256']:raise HTTPException(409,'核验报告与当前提交不一致')
        db.execute('INSERT INTO rework_actions(request_id,case_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),case_id,body.action,encoded(payload),user.username,now()))
        db.execute('UPDATE rework_cases SET status=?,revision=revision+1 WHERE id=?',(after,case_id));db.execute('UPDATE units SET revision=revision+1 WHERE id=?',(detail['unit_id'],))
        audit(db,'rework',case_id,'rework_'+body.action,payload,user.username)
        return case_detail(db,case_id)

@router.post('/reworks/{case_id}/records',status_code=201)
def record(case_id:int,body:RecordBody,user:WmsUser=Depends(get_current_wms_user)):
    request=body.model_dump(mode='json',exclude={'request_id','revision','unit_revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT r.*,e.actor FROM rework_records r JOIN events e ON e.id=r.event_id WHERE e.request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['case_id']!=case_id or previous['request_payload']!=encoded(request) or previous['actor']!=user.username:raise HTTPException(409,'提交编号已用于另一返工记录')
            return case_detail(db,case_id)
        detail=case_detail(db,case_id);unit_revision(db,detail,body.unit_revision)
        if detail['status']!='executing' or detail['revision']!=body.revision:raise HTTPException(409,'返工未执行或记录已更新，请重新读取任务状态')
        step=detail['next_step']
        if step is None:step=next((s for s in detail['plan']['steps'] if s['id']==body.step_id and s['kind']=='inspection'),None)
        if not step or body.step_id!=step['id']:raise HTTPException(409,'请按冻结返工计划的下一节点登记；已完成后仅可追加原项目复检')
        if body.equipment_id not in step['equipment_ids']:raise HTTPException(422,'设备不在当前返工节点中')
        clear_for_repair(db,detail)
        started=next(a for a in detail['actions'] if a['action']=='start')['payload']['occurred_at']
        times=[started]+[r['payload']['occurred_at'] for r in detail['records']]
        original_times=[json.loads(r['payload']).get('occurred_at') for r in db.execute('SELECT payload FROM events WHERE unit_id=?',(detail['unit_id'],))]
        times.extend(t for t in original_times if t)
        if body.occurred_at<max(datetime.fromisoformat(t) for t in times) or detail['records'] and body.occurred_at<=datetime.fromisoformat(detail['records'][-1]['payload']['occurred_at']):raise HTTPException(422,'返工时间不能倒序，复测需晚于原记录')
        limit=step.get('measurement')
        if step['kind']=='process' and (body.measured is not None or body.result is not None or body.calibration_approval_id is not None):raise HTTPException(422,'修复工序不能填写检验结果或校准证书')
        if step['kind']=='inspection' and (not body.result or limit and body.measured is None or not limit and body.measured is not None):raise HTTPException(422,'复检需按原项目的定性或定量条件填写')
        if limit and body.result!=('pass' if limit['lower']<=body.measured<=limit['upper'] else 'fail'):raise HTTPException(422,'复检结论与原冻结限值不一致')
        if step['calibration_required'] and body.calibration_approval_id is None:raise HTTPException(422,'原检验项目要求覆盖实际时间的已核验校准证书')
        event=EventBody(request_id=body.request_id,revision=body.unit_revision,kind=step['kind'],title=step['name'],equipment_id=body.equipment_id,process_id=step['process_id'],evidence=body.evidence,result=body.result,inspection_scope=step['inspection_scope'],measured=body.measured,lower=limit['lower'] if limit else None,upper=limit['upper'] if limit else None,unit=limit['unit'] if limit else '',occurred_at=body.occurred_at,calibration_approval_id=body.calibration_approval_id)
        certificate=inspection_certificate(db,body.calibration_approval_id,body.equipment_id,body.occurred_at) if body.calibration_approval_id else None
        original=detail['plan']['route_snapshot'];approval=next(a for a in detail['actions'] if a['action']=='approve')
        payload=event.model_dump(mode='json',exclude={'request_id','revision'})|{'source':'rework','rework_reference':{'case_id':case_id,'step_id':step['id'],'plan_sha256':detail['plan_sha256'],'authorization':approval,'review_after_event':datetime.fromisoformat(approval['created_at'])>body.occurred_at},'route_reference':{'binding_id':detail['plan']['route_binding_id'],'version_id':original['id'],'version_label':original['version_label'],'content_sha256':original['content_sha256'],'step_id':detail['plan']['original_step']['id'] if step['kind']=='inspection' else None,'step':detail['plan']['original_step'] if step['kind']=='inspection' else None,'mode':'rework'},'calibration_reference':certificate,'calibration_reference_status':'not_linked' if certificate is None else 'reviewed_after_inspection' if certificate['review_after_inspection'] else 'linked'}
        event_id=persist_event(db,detail['unit_id'],payload,body.request_id,user.username,body.unit_revision)
        db.execute('INSERT INTO rework_records(case_id,event_id,step_id,request_payload) VALUES (?,?,?,?)',(case_id,event_id,step['id'],encoded(request)))
        db.execute('UPDATE rework_cases SET revision=revision+1 WHERE id=?',(case_id,));audit(db,'rework',case_id,'rework_record',{'event_id':event_id,'step_id':step['id']},user.username)
        return case_detail(db,case_id)
