"""Append-only physical tooling registration, independent verification and use ledger."""
import json
import sqlite3
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field, field_validator, model_validator
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import audit, connection, now
from app.manufacturing import tooling as m
from app.routers.manufacturing import Body
router=APIRouter()

def encode(v):return json.dumps(v,ensure_ascii=False,sort_keys=True)

def actual_time(v):
    if v.tzinfo is None or v.utcoffset() is None or v>datetime.now(timezone.utc):
        raise ValueError('实际发生时间需包含时区，且不能晚于当前时间')
    return v.astimezone(timezone.utc)

class AssetBody(Body):
    request_id: UUID
    code: str=Field(min_length=1,max_length=80)
    physical_serial: str=Field(min_length=1,max_length=120)
    title: str=Field(min_length=2,max_length=120)
    kind: Literal['fixture','stencil','nozzle','mold','other']
    model: str=Field(default='',max_length=120)
    product_id: str=''
    equipment_ids: list[str]=Field(min_length=1,max_length=76)
    process_ids: list[str]=Field(default_factory=list,max_length=11)
    count_definition: str=Field(min_length=4,max_length=1000)
    life_limit: int=Field(strict=True,ge=1,le=m.MAX)
    warning_remaining: int=Field(strict=True,ge=0,le=m.MAX)
    initial_count: int=Field(strict=True,ge=0,le=m.MAX)
    baseline_at: datetime
    reference: str=Field(min_length=1,max_length=120)
    evidence: str=Field(min_length=4,max_length=4000)
    previous_id: int|None=Field(default=None,strict=True,gt=0)
    _time=field_validator('baseline_at')(actual_time)
    @model_validator(mode='after')
    def scope(self):
        for values,allowed in ((self.equipment_ids,m.EQUIPMENT),(self.process_ids,m.PROCESSES)):
            if len(values)!=len(set(values)) or any(v not in allowed for v in values):raise ValueError('适用范围须为三维台账中的不重复设备/工序')
        if self.product_id and self.product_id not in m.PRODUCTS:raise ValueError('产品须与基地目录一致')
        if self.warning_remaining>self.life_limit:raise ValueError('剩余预警次数不能大于寿命限值')
        return self

class ActionBody(Body):
    request_id: UUID
    revision: int=Field(strict=True,ge=0)
    action: Literal['verify','retire']
    reference: str=Field(min_length=1,max_length=120)
    evidence: str=Field(min_length=4,max_length=4000)
    occurred_at: datetime|None=None
    @field_validator('occurred_at')
    @classmethod
    def time(cls,v):return actual_time(v) if v is not None else None
    @model_validator(mode='after')
    def retirement(self):
        if (self.action=='retire')!=(self.occurred_at is not None):raise ValueError('仅停用操作须填实际停用时间')
        return self

class UsageBody(Body):
    request_id: UUID
    revision: int=Field(strict=True,ge=0)
    count: int=Field(strict=True,ge=1,le=m.MAX)
    equipment_id: str
    process_id: str=''
    product_id: str=''
    occurred_at: datetime
    reference: str=Field(min_length=1,max_length=120)
    evidence: str=Field(min_length=4,max_length=4000)
    source_event_id: int|None=Field(default=None,strict=True,gt=0)
    _time=field_validator('occurred_at')(actual_time)
    @model_validator(mode='after')
    def scope(self):
        if self.equipment_id not in m.EQUIPMENT or self.process_id and self.process_id not in m.PROCESSES or self.product_id and self.product_id not in m.PRODUCTS:raise ValueError('请选择三维基地中的设备、工序与产品')
        return self

class VoidBody(Body):
    request_id: UUID
    revision: int=Field(strict=True,ge=0)
    evidence: str=Field(min_length=4,max_length=4000)

def revision(p,b):
    if p['revision']!=b.revision:raise HTTPException(409,'工装记录已更新，请刷新后提交；当前填写内容请保留')

def unchanged(previous,tool_id,user,payload):
    if previous['tool_id']!=tool_id or previous['actor']!=user.username or previous['payload']!=encode(payload):raise HTTPException(409,'提交编号已用于另一项记录')

@router.get('/tooling')
def listing(response:Response,q:str=Query(default='',max_length=120),equipment:str='',state:Literal['','draft','verified','retired','unverified','within_limit','near_limit','exhausted','unreadable']='',offset:int=Query(default=0,ge=0,le=5000),limit:int=Query(default=25,ge=1,le=100),_user:WmsUser=Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    if equipment and equipment not in m.EQUIPMENT:raise HTTPException(422,'设备须与三维基地台账一致')
    with connection() as db:return m.list_assets(db,q,equipment,state,offset,limit)

@router.get('/tooling/{tool_id}')
def reading(tool_id:int,response:Response,offset:int=Query(default=0,ge=0,le=5000),limit:int=Query(default=25,ge=1,le=100),_user:WmsUser=Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    with connection() as db:return m.detail(db,tool_id,offset,limit)

@router.post('/tooling',status_code=201)
def create(body:AssetBody,user:WmsUser=Depends(get_current_wms_user)):
    fields=body.model_dump(mode='json',exclude={'request_id'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM tooling_assets WHERE request_id=?',(str(body.request_id),)).fetchone()
        stored=fields|{'equipment_ids':encode(fields['equipment_ids']),'process_ids':encode(fields['process_ids'])}
        if previous:
            if previous['created_by']!=user.username or any(previous[k]!=v for k,v in stored.items()):raise HTTPException(409,'提交编号已用于另一项实物')
            return m.detail(db,previous['id'])
        if body.previous_id:
            old=m.asset(db,body.previous_id)
            if old['status']!='retired' or old['physical_serial']==body.physical_serial:raise HTTPException(409,'更换须指向已停用的另一件实物，不复用旧实物编号')
        columns=['request_id',*stored,'created_by','created_at']
        try:
            ident=db.execute('INSERT INTO tooling_assets('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')',[str(body.request_id),*stored.values(),user.username,now()]).lastrowid
        except sqlite3.IntegrityError:raise HTTPException(409,'工装编号或实物编号已登记，请核对原实物') from None
        audit(db,'tooling',ident,'tooling_create',fields,user.username)
        return m.detail(db,ident)

@router.post('/tooling/{tool_id}/actions')
def action(tool_id:int,body:ActionBody,user:WmsUser=Depends(get_current_wms_user)):
    if not user.is_admin:raise HTTPException(403,'实物核对或停用需要管理员权限')
    payload=body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM tooling_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:unchanged(previous,tool_id,user,payload);return m.detail(db,tool_id)
        p=m.detail(db,tool_id);revision(p,body)
        if p['analysis']['partial']:raise HTTPException(409,'原记录需核查，暂不登记核对或停用结论')
        if body.action=='verify':
            if p['status']!='draft':raise HTTPException(409,'当前状态不允许再次核对')
            if p['created_by']==user.username:raise HTTPException(409,'实物核对须由另一位授权管理员执行')
            after='verified'
        else:
            if p['status']=='retired':raise HTTPException(409,'该实物已停用')
            if body.occurred_at<m.instant(p['baseline_at']):raise HTTPException(409,'停用时间不能早于计数基线')
            for row in db.execute('SELECT u.occurred_at FROM tooling_usages u LEFT JOIN tooling_usage_voids v ON v.usage_id=u.id WHERE u.tool_id=? AND v.usage_id IS NULL',(tool_id,)):
                if m.instant(row['occurred_at'])>body.occurred_at:raise HTTPException(409,'停用时间不能早于已登记的有效使用记录')
            after='retired'
        db.execute('INSERT INTO tooling_actions(request_id,tool_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),tool_id,body.action,encode(payload),user.username,now()))
        db.execute('UPDATE tooling_assets SET status=?,revision=revision+1 WHERE id=?',(after,tool_id))
        audit(db,'tooling',tool_id,'tooling_'+body.action,payload,user.username)
        return m.detail(db,tool_id)

@router.post('/tooling/{tool_id}/usages',status_code=201)
def usage(tool_id:int,body:UsageBody,user:WmsUser=Depends(get_current_wms_user)):
    fields=body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM tooling_usages WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['tool_id']!=tool_id or previous['actor']!=user.username or any(previous[k]!=v for k,v in fields.items()):raise HTTPException(409,'提交编号已用于另一条使用记录')
            return m.detail(db,tool_id)
        p=m.detail(db,tool_id);revision(p,body)
        if body.occurred_at<=m.instant(p['baseline_at']):raise HTTPException(409,'使用时间须晚于基线，避免与初始次数重复计数')
        retirement=next((a for a in reversed(p['actions']) if a['action']=='retire' and a['payload']),None)
        if p['status']=='retired' and (not retirement or body.occurred_at>m.instant(retirement['payload']['occurred_at'])):raise HTTPException(409,'使用发生在实际停用之后，请核查实物')
        if db.execute('SELECT 1 FROM tooling_usages u LEFT JOIN tooling_usage_voids v ON v.usage_id=u.id WHERE u.tool_id=? AND v.usage_id IS NULL AND (u.reference=? OR (? IS NOT NULL AND u.source_event_id=?))',(tool_id,body.reference,body.source_event_id,body.source_event_id)).fetchone():raise HTTPException(409,'该实物已有同一依据或原过程记录的有效计数，请先核查或作废更正')
        try:source=m.check_source(db,p,fields)
        except (ValueError,TypeError):raise HTTPException(409,'原过程时间暂不可核对') from None
        stored=fields|{'source_snapshot':encode(source)}
        columns=['request_id','tool_id',*stored,'actor','created_at']
        db.execute('INSERT INTO tooling_usages('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')',[str(body.request_id),tool_id,*stored.values(),user.username,now()])
        db.execute('UPDATE tooling_assets SET revision=revision+1 WHERE id=?',(tool_id,))
        audit(db,'tooling',tool_id,'tooling_usage',fields,user.username)
        return m.detail(db,tool_id)

@router.post('/tooling/{tool_id}/usages/{usage_id}/void')
def void(tool_id:int,usage_id:int,body:VoidBody,user:WmsUser=Depends(get_current_wms_user)):
    if not user.is_admin:raise HTTPException(403,'作废计数需要管理员权限')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM tooling_usage_voids WHERE request_id=?',(str(body.request_id),)).fetchone()
        row=db.execute('SELECT * FROM tooling_usages WHERE id=? AND tool_id=?',(usage_id,tool_id)).fetchone()
        if not row:raise HTTPException(404,'原使用记录不存在')
        if previous:
            if previous['usage_id']!=usage_id or previous['actor']!=user.username or previous['evidence']!=body.evidence:raise HTTPException(409,'提交编号已用于另一项作废')
            return m.detail(db,tool_id)
        p=m.asset(db,tool_id);revision(p,body)
        if db.execute('SELECT 1 FROM tooling_usage_voids WHERE usage_id=?',(usage_id,)).fetchone():raise HTTPException(409,'该记录已作废，请查阅原记录')
        db.execute('INSERT INTO tooling_usage_voids(usage_id,request_id,evidence,actor,created_at) VALUES (?,?,?,?,?)',(usage_id,str(body.request_id),body.evidence,user.username,now()))
        db.execute('UPDATE tooling_assets SET revision=revision+1 WHERE id=?',(tool_id,))
        audit(db,'tooling',tool_id,'tooling_usage_void',{'usage_id':usage_id,'evidence':body.evidence},user.username)
        return m.detail(db,tool_id)
