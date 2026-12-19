"""Laboratory plans, instrument reservations, immutable measurements and reports."""
import json
from datetime import datetime,timezone
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from pydantic import Field,FiniteFloat,field_validator,model_validator
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.routers.manufacturing import Body,EventBody,PRODUCT_IDS,EQUIPMENT_IDS
from app.manufacturing.store import audit,connection,now
from app.manufacturing.routes import encoded,fingerprint,route_event,unit_route
from app.manufacturing.calibration import inspection_certificate
from app.manufacturing.events import persist_event

router=APIRouter()
Scope=Literal['individual','sampling','type','research']

def utc(value):return value.astimezone(timezone.utc).isoformat(timespec='microseconds')
def past(value):
    if value is not None and (value.tzinfo is None or value>datetime.now(timezone.utc)):raise ValueError('实际时间需包含时区且不能晚于当前时间')
    return value

class Sample(Body):
    id:str=Field(min_length=2,max_length=100,pattern=r'^[\w.\-]+$')
    description:str=Field(min_length=2,max_length=200)
    unit_id:str|None=Field(default=None,max_length=100)
    @field_validator('unit_id',mode='before')
    @classmethod
    def empty_unit(cls,value):return None if isinstance(value,str) and not value.strip() else value

class Test(Body):
    id:str=Field(min_length=1,max_length=40,pattern=r'^[\w.\-]+$')
    name:str=Field(min_length=2,max_length=120)
    equipment_id:str
    basis:str=Field(min_length=4,max_length=2000)
    calibration_required:bool=False
    lower:FiniteFloat|None=None
    upper:FiniteFloat|None=None
    unit:str=Field(default='',max_length=30)
    @model_validator(mode='after')
    def limits(self):
        if self.lower is not None or self.upper is not None or self.unit:
            if self.lower is None or self.upper is None or not self.unit or self.lower>self.upper:raise ValueError('测量限值需要完整的上下限和单位')
        return self

class Plan(Body):
    request_id:UUID
    title:str=Field(min_length=2,max_length=120)
    owner:str=Field(min_length=1,max_length=80)
    scope:Scope
    product_id:str|None=None
    reservation_start:datetime
    reservation_end:datetime
    evidence:str=Field(min_length=4,max_length=4000)
    samples:list[Sample]=Field(min_length=1,max_length=100)
    tests:list[Test]=Field(min_length=1,max_length=32)
    @model_validator(mode='after')
    def valid(self):
        if self.reservation_start.tzinfo is None or self.reservation_end.tzinfo is None or self.reservation_end<=self.reservation_start:raise ValueError('预约需带时区的起止时间，结束晚于开始')
        if len({s.id for s in self.samples})!=len(self.samples) or len({t.id for t in self.tests})!=len(self.tests):raise ValueError('样品和试验项目编号不能重复')
        units=[s.unit_id for s in self.samples if s.unit_id]
        if len(set(units))!=len(units):raise ValueError('同一产品单件不能重复登记为多份样品')
        if self.scope in ('individual','sampling') and (not self.product_id or any(not s.unit_id for s in self.samples)):raise ValueError('逐件或抽样任务需要型号与每份样品的产品档案')
        return self

class Result(Body):
    request_id:UUID
    revision:int=Field(ge=0)
    sample_id:str
    test_id:str
    measured:FiniteFloat|None=None
    result:Literal['pass','fail']
    occurred_at:datetime
    evidence:str=Field(min_length=4,max_length=4000)
    calibration_approval_id:int|None=Field(default=None,gt=0)
    unit_revision:int|None=Field(default=None,ge=0)
    _time=field_validator('occurred_at')(past)

class Action(Body):
    request_id:UUID
    revision:int=Field(ge=0)
    action:Literal['start','submit','approve','reject','cancel']
    evidence:str=Field(min_length=4,max_length=4000)
    occurred_at:datetime|None=None
    report_reference:str=Field(default='',max_length=160)
    report_sha256:str=Field(default='',max_length=64)
    _time=field_validator('occurred_at')(past)
    @model_validator(mode='after')
    def fields(self):
        if self.action in ('start','submit') and self.occurred_at is None:raise ValueError('开始和提交报告需实际发生时间')
        if self.action not in ('start','submit') and self.occurred_at is not None:raise ValueError('该核验动作使用平台登记时间')
        if self.action=='submit' and len(self.report_reference)<4:raise ValueError('请填写报告编号或正式记录定位')
        if self.action!='submit' and self.report_reference:raise ValueError('只有报告提交可以填写报告编号')
        if self.action!='approve' and self.report_sha256:raise ValueError('报告指纹仅用于核验当前提交')
        return self

def detail(db,task_id):
    row=db.execute('SELECT * FROM lab_tasks WHERE id=?',(task_id,)).fetchone()
    if not row:raise HTTPException(404,'实验室任务不存在')
    out={k:v for k,v in dict(row).items() if k!='request_payload'};out['plan']=json.loads(row['plan'])
    out['results']=[dict(r)|{'payload':json.loads(r['payload'])} for r in db.execute('SELECT * FROM lab_results WHERE task_id=? ORDER BY id',(task_id,))]
    out['actions']=[dict(r)|{'payload':json.loads(r['payload'])} for r in db.execute('SELECT * FROM lab_actions WHERE task_id=? ORDER BY id',(task_id,))]
    latest={}
    for result in out['results']:latest[result['sample_id']+'\x1f'+result['test_id']]=result
    out['latest_results']=list(latest.values())
    out['expected_results']=len(out['plan']['samples'])*len(out['plan']['tests'])
    out['failure_history']=sum(r['payload']['result']=='fail' for r in out['results'])
    out['unit_states']={r['unit_id']:dict(db.execute('SELECT id,revision,status FROM units WHERE id=?',(r['unit_id'],)).fetchone()) for r in db.execute('SELECT unit_id FROM lab_samples WHERE task_id=? AND unit_id IS NOT NULL',(task_id,))}
    return out

def conflict(db,plan):
    devices={t.equipment_id for t in plan.tests}
    for row in db.execute("SELECT id,plan FROM lab_tasks WHERE status IN ('planned','in_progress','pending_review') AND reservation_start<? AND reservation_end>?",(utc(plan.reservation_end),utc(plan.reservation_start))):
        if devices & {t['equipment_id'] for t in json.loads(row['plan'])['tests']}:raise HTTPException(409,'仪器预约与任务 #'+str(row['id'])+' 重叠，请调整时间或仪器')

@router.get('/laboratory')
def tasks(q:str='',_user:WmsUser=Depends(get_current_wms_user)):
    needle='%'+q[:100]+'%'
    with connection() as db:
        return {'items':[{k:v for k,v in dict(r).items() if k not in ('plan','request_payload')}|{'equipment_ids':[t['equipment_id'] for t in json.loads(r['plan'])['tests']]} for r in db.execute('SELECT * FROM lab_tasks WHERE title LIKE ? OR owner LIKE ? ORDER BY id DESC LIMIT 200',(needle,needle))],'limit':200,'as_of':now()}

@router.get('/laboratory/{task_id}')
def task_detail(task_id:int,_user:WmsUser=Depends(get_current_wms_user)):
    with connection() as db:return detail(db,task_id)

@router.post('/laboratory',status_code=201)
def create(body:Plan,user:WmsUser=Depends(get_current_wms_user)):
    if body.product_id is not None and body.product_id not in PRODUCT_IDS:raise HTTPException(422,'产品编号不在目录中')
    if any(t.equipment_id not in EQUIPMENT_IDS for t in body.tests):raise HTTPException(422,'仪器编号不在三维基地目录中')
    fields=body.model_dump(mode='json',exclude={'request_id'});request=encoded(fields)
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM lab_tasks WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['request_payload']!=request or previous['created_by']!=user.username:raise HTTPException(409,'提交编号已用于另一项任务')
            return detail(db,previous['id'])
        conflict(db,body);snapshots={}
        for sample in body.samples:
            snapshot=sample.model_dump(mode='json')
            if sample.unit_id:
                unit=db.execute('SELECT * FROM units WHERE id=?',(sample.unit_id,)).fetchone()
                if not unit:raise HTTPException(404,'样品关联的产品档案不存在')
                if body.product_id is None or unit['product_id']!=body.product_id:raise HTTPException(422,'样品产品与任务型号不一致')
                route=unit_route(db,sample.unit_id)
                snapshot['unit_snapshot']={'id':unit['id'],'product_id':unit['product_id'],'lot':unit['lot'],'revision':unit['revision'],'route_version_id':route['version_id'] if route else None,'route_sha256':route['snapshot']['content_sha256'] if route else None}
            snapshots[sample.id]=snapshot
        plan=fields|{'sample_snapshots':snapshots};plan_sha=fingerprint(plan)
        task_id=db.execute('INSERT INTO lab_tasks(request_id,title,owner,scope,product_id,reservation_start,reservation_end,request_payload,plan,plan_sha256,created_at,created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(str(body.request_id),body.title,body.owner,body.scope,body.product_id,utc(body.reservation_start),utc(body.reservation_end),request,encoded(plan),plan_sha,now(),user.username)).lastrowid
        for sample in body.samples:db.execute('INSERT INTO lab_samples(task_id,sample_id,unit_id,snapshot) VALUES (?,?,?,?)',(task_id,sample.id,sample.unit_id,encoded(snapshots[sample.id])))
        audit(db,'laboratory',task_id,'lab_create',{'scope':body.scope,'plan_sha256':plan_sha},user.username)
        return detail(db,task_id)

@router.post('/laboratory/{task_id}/results',status_code=201)
def record_result(task_id:int,body:Result,user:WmsUser=Depends(get_current_wms_user)):
    fields=body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM lab_results WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['task_id']!=task_id or json.loads(previous['payload'])['request_payload']!=fields or previous['actor']!=user.username:raise HTTPException(409,'提交编号已用于另一条测量记录')
            return detail(db,task_id)
        task=detail(db,task_id)
        if task['revision']!=body.revision:raise HTTPException(409,'实验室任务已更新，请刷新后提交')
        if task['status']!='in_progress':raise HTTPException(409,'只有执行中的任务可以登记测量')
        sample=next((s for s in task['plan']['samples'] if s['id']==body.sample_id),None)
        test=next((t for t in task['plan']['tests'] if t['id']==body.test_id),None)
        if not sample or not test:raise HTTPException(422,'样品或试验项目不在冻结计划中')
        from app.manufacturing.first_article import laboratory_guard
        laboratory_guard(db,task_id,sample['unit_id'],body.occurred_at)
        started=next(a for a in task['actions'] if a['action']=='start')['payload']['occurred_at']
        if body.occurred_at<datetime.fromisoformat(started):raise HTTPException(422,'测量时间不能早于任务实际开始')
        previous_pair=[r for r in task['results'] if r['sample_id']==body.sample_id and r['test_id']==body.test_id]
        if previous_pair and body.occurred_at<=datetime.fromisoformat(previous_pair[-1]['payload']['occurred_at']):raise HTTPException(422,'复测时间需晚于原记录，原记录不会覆盖')
        if test['lower'] is not None:
            expected='pass' if body.measured is not None and test['lower']<=body.measured<=test['upper'] else 'fail'
            if body.measured is None or body.result!=expected:raise HTTPException(422,'测量值与冻结限值或登记结论不一致')
        elif body.measured is not None:raise HTTPException(422,'该项目未登记完整测量限值，不能临时追加数值判定')
        if test['calibration_required'] and body.calibration_approval_id is None:raise HTTPException(422,'本项目需要覆盖实际测量时间的已核验校准证书')
        certificate=inspection_certificate(db,body.calibration_approval_id,test['equipment_id'],body.occurred_at) if body.calibration_approval_id else None
        traces=task['scope'] in ('individual','sampling')
        if traces and body.unit_revision is None:raise HTTPException(422,'产品检验登记需要当前产品档案版本')
        if not traces and body.unit_revision is not None:raise HTTPException(422,'型式/研发任务不直接改变产品质量状态')
        payload=fields|{'request_payload':fields,'test_snapshot':test,'plan_sha256':task['plan_sha256'],'calibration_reference':certificate}
        result_id=db.execute('INSERT INTO lab_results(task_id,request_id,sample_id,test_id,payload,actor,created_at) VALUES (?,?,?,?,?,?,?)',(task_id,str(body.request_id),body.sample_id,body.test_id,encoded(payload),user.username,now())).lastrowid
        if traces:
            event=EventBody(request_id=body.request_id,revision=body.unit_revision,kind='inspection',title=test['name'],equipment_id=test['equipment_id'],inspection_scope=task['scope'],result=body.result,measured=body.measured,lower=test['lower'],upper=test['upper'],unit=test['unit'],occurred_at=body.occurred_at,evidence=body.evidence,calibration_approval_id=body.calibration_approval_id,route_mode='supplemental')
            trace_payload=event.model_dump(mode='json',exclude={'request_id','revision'})|{'source':'laboratory','lab_reference':{'task_id':task_id,'sample_id':body.sample_id,'test_id':body.test_id,'result_id':result_id,'plan_sha256':task['plan_sha256']},'lab_test_snapshot':test,'calibration_reference':certificate,'calibration_reference_status':'not_linked' if certificate is None else 'reviewed_after_inspection' if certificate['review_after_inspection'] else 'linked'}
            reference=route_event(db,sample['unit_id'],event)
            if reference:trace_payload['route_reference']=reference
            event_id=persist_event(db,sample['unit_id'],trace_payload,body.request_id,user.username,body.unit_revision)
            db.execute('UPDATE lab_results SET unit_event_id=? WHERE id=?',(event_id,result_id))
        db.execute('UPDATE lab_tasks SET revision=revision+1 WHERE id=?',(task_id,))
        audit(db,'laboratory',task_id,'lab_result',{'result_id':result_id,'sample_id':body.sample_id,'test_id':body.test_id},user.username)
        return detail(db,task_id)

@router.post('/laboratory/{task_id}/actions')
def action(task_id:int,body:Action,user:WmsUser=Depends(get_current_wms_user)):
    if body.action in ('approve','reject') and not user.is_admin:raise HTTPException(403,'报告核验需要管理员权限')
    fields=body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM lab_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['task_id']!=task_id or json.loads(previous['payload'])['request_payload']!=fields or previous['actor']!=user.username:raise HTTPException(409,'提交编号已用于另一条任务动作')
            return detail(db,task_id)
        task=detail(db,task_id)
        if task['revision']!=body.revision:raise HTTPException(409,'任务已更新，请刷新后提交')
        transitions={'start':('planned','in_progress'),'submit':('in_progress','pending_review'),'approve':('pending_review','closed'),'reject':('pending_review','in_progress'),'cancel':('planned','canceled')}
        before,after=transitions[body.action]
        if task['status']!=before:raise HTTPException(409,'当前任务状态不允许此操作')
        payload=fields|{'request_payload':fields}
        if body.action=='cancel' and not user.is_admin and task['created_by']!=user.username:raise HTTPException(403,'只有创建人或管理员可以取消预约')
        if body.action=='start':
            if not datetime.fromisoformat(task['reservation_start'])<=body.occurred_at<datetime.fromisoformat(task['reservation_end']):raise HTTPException(422,'实际开始需在预约时段内；开始前可取消并重新预约')
            devices={t['equipment_id'] for t in task['plan']['tests']}
            for row in db.execute("SELECT id,plan FROM lab_tasks WHERE status='in_progress' AND id!=?",(task_id,)):
                if devices & {t['equipment_id'] for t in json.loads(row['plan'])['tests']}:raise HTTPException(409,'仪器仍有执行中的任务 #'+str(row['id'])+'，请先核对实际占用')
        if body.action=='submit':
            if len(task['latest_results'])!=task['expected_results']:raise HTTPException(409,'每份样品的全部试验项目需登记结果后再提交报告')
            if body.occurred_at<max(datetime.fromisoformat(r['payload']['occurred_at']) for r in task['results']):raise HTTPException(422,'报告完成时间不能早于测量记录')
            report={'plan':task['plan'],'plan_sha256':task['plan_sha256'],'results':task['results'],'latest_result_ids':[r['id'] for r in task['latest_results']],'failure_history':task['failure_history'],'report_reference':body.report_reference,'completed_at':fields['occurred_at']}
            payload['report']=report;payload['report_sha256']=fingerprint(report)
        if body.action=='approve':
            submitted=next(a for a in reversed(task['actions']) if a['action']=='submit')
            if body.report_sha256!=submitted['payload']['report_sha256']:raise HTTPException(409,'核验报告指纹与当前提交不一致')
            payload['submission_id']=submitted['id']
        db.execute('INSERT INTO lab_actions(task_id,request_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(task_id,str(body.request_id),body.action,encoded(payload),user.username,now()))
        db.execute('UPDATE lab_tasks SET status=?,revision=revision+1 WHERE id=?',(after,task_id))
        audit(db,'laboratory',task_id,'lab_'+body.action,{'report_reference':body.report_reference,'report_sha256':payload.get('report_sha256')},user.username)
        return detail(db,task_id)
