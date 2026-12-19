from datetime import datetime, timezone, date
from decimal import Decimal
from typing import Literal
from uuid import UUID
import json
import hashlib
import io
from pathlib import Path
from urllib.parse import quote
from fastapi import APIRouter, Depends, Query, Response, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import Field, field_validator, model_validator
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.routers.manufacturing import Body
from app.routers.manufacturing_engineering import engineering_user, source_state, source_path
from app.manufacturing.store import connection, audit, now
from app.manufacturing import energy as e

router=APIRouter()
REFERENCE=json.loads((Path(__file__).parents[1]/'manufacturing/energy_load_reference.json').read_text())


class MeterBody(Body):
    request_id: UUID
    code: str = Field(min_length=2,max_length=64,pattern=r'^[\w.\-]+$')
    title: str = Field(min_length=2,max_length=120)
    physical_serial: str = Field(min_length=2,max_length=120)
    zone_id: str
    equipment_id: str = Field(default='',max_length=64)
    register_label: str = Field(min_length=2,max_length=120)
    multiplier: str = Field(pattern=r'^\d{1,7}(\.\d{1,6})?$',max_length=14)
    max_interval_minutes: int = Field(ge=1,le=10080,strict=True)
    evidence: str = Field(min_length=4,max_length=4000)

    @field_validator('multiplier')
    @classmethod
    def multiplier_valid(cls,v):
        if not 0<Decimal(v)<=1000000: raise ValueError('倍率需大于0且不超过1000000')
        return e.text(Decimal(v))


class MeterAction(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    action: Literal['verify','retire']
    reference: str = Field(min_length=2,max_length=160)
    evidence: str = Field(min_length=4,max_length=4000)


class ReadingBody(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    counter: str = Field(pattern=r'^\d{1,15}(\.\d{1,6})?$',max_length=22)
    occurred_at: datetime
    segment_start: bool = Field(default=False,strict=True)
    segment_reason: str = Field(default='',max_length=2000)
    evidence: str = Field(min_length=4,max_length=4000)

    @field_validator('counter')
    @classmethod
    def counter_valid(cls,v): return e.text(e.number(v))

    @field_validator('occurred_at')
    @classmethod
    def actual_time(cls,v):
        if v.tzinfo is None or v.utcoffset() is None or v>datetime.now(timezone.utc):raise ValueError('发生时间需包含时区且不晚于现在')
        return v.astimezone(timezone.utc)

    @model_validator(mode='after')
    def segment_basis(self):
        if self.segment_start and len(self.segment_reason)<4:raise ValueError('新计量段需填写回零或边界依据')
        if not self.segment_start and self.segment_reason:raise ValueError('仅新计量段填写分段依据')
        return self


class VoidBody(Body):
    request_id: UUID
    revision: int = Field(ge=0)
    evidence: str = Field(min_length=4,max_length=4000)


def check_revision(p,revision):
    if p['revision']!=revision:raise HTTPException(409,'计量点记录已变化，请刷新核对后提交')


@router.get('/energy/meters')
def meters(response:Response,q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=100),user:WmsUser=Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN');return e.list_points(db,q,offset,limit)


@router.get('/energy/meters/{ident}')
def meter(ident:int,response:Response,start:date|None=None,end:date|None=None,offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=100),user:WmsUser=Depends(get_current_wms_user)):
    if start and end and start>end or end==date.max:raise HTTPException(422,'请核对起止日期')
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN');return e.detail(db,ident,start.isoformat() if start else '',end.isoformat() if end else '',offset,limit)


@router.post('/energy/meters',status_code=201)
def create_meter(body:MeterBody,user:WmsUser=Depends(get_current_wms_user)):
    if body.zone_id not in e.ZONES or body.equipment_id and (body.equipment_id not in e.EQUIPMENT or e.EQUIPMENT[body.equipment_id]['zoneId']!=body.zone_id):raise HTTPException(422,'区域和设备需对应三维基地同一区域；整区计量可不选设备')
    fields=body.model_dump(mode='json',exclude={'request_id'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM energy_meters WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['created_by']!=user.username or any(previous[k]!=v for k,v in fields.items()):raise HTTPException(409,'提交编号已用于其他计量点')
            return e.detail(db,previous['id'])
        if db.execute('SELECT 1 FROM energy_meters WHERE code=?',(body.code,)).fetchone():raise HTTPException(409,'计量点编号已存在；替换物理仪表需新编号和独立计量段')
        keys=list(fields);ident=db.execute('INSERT INTO energy_meters('+','.join(['request_id',*keys,'created_by','created_at'])+') VALUES ('+','.join('?' for _ in range(len(keys)+3))+')',[str(body.request_id),*fields.values(),user.username,now()]).lastrowid
        audit(db,'energy_meter',ident,'create',fields,user.username);return e.detail(db,ident)


@router.post('/energy/meters/{ident}/actions')
def action_meter(ident:int,body:MeterAction,user:WmsUser=Depends(get_current_wms_user)):
    if not user.is_admin:raise HTTPException(403,'计量映射核对和停用需要管理员')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');p=e.point(db,ident)
        previous=db.execute('SELECT * FROM energy_meter_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        fields=body.model_dump(mode='json',exclude={'request_id','revision'})
        if previous:
            if previous['meter_id']!=ident or previous['actor']!=user.username or any(previous[k]!=v for k,v in fields.items()):raise HTTPException(409,'提交编号已用于其他映射动作')
            return e.detail(db,ident)
        check_revision(p,body.revision)
        if body.action=='verify' and (p['status']!='draft' or p['created_by']==user.username):raise HTTPException(409,'草案需由不同于登记人的授权管理员核对物理仪表、范围、寄存器和倍率')
        if body.action=='retire' and p['status']=='retired':raise HTTPException(409,'计量点已停用')
        db.execute('INSERT INTO energy_meter_actions(request_id,meter_id,action,reference,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?)',(str(body.request_id),ident,body.action,body.reference,body.evidence,user.username,now()))
        db.execute('UPDATE energy_meters SET status=?,revision=revision+1 WHERE id=?',('verified' if body.action=='verify' else 'retired',ident))
        audit(db,'energy_meter',ident,body.action,fields,user.username);return e.detail(db,ident)


@router.post('/energy/meters/{ident}/readings',status_code=201)
def reading(ident:int,body:ReadingBody,user:WmsUser=Depends(get_current_wms_user)):
    fields=body.model_dump(mode='json',exclude={'request_id','revision'})
    fields['occurred_at']=body.occurred_at.isoformat()
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');p=e.point(db,ident)
        previous=db.execute('SELECT * FROM energy_readings WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['meter_id']!=ident or previous['actor']!=user.username or any(previous[k]!=v for k,v in fields.items()):raise HTTPException(409,'提交编号已用于其他读数')
            return e.detail(db,ident)
        check_revision(p,body.revision)
        if p['status']=='retired':raise HTTPException(409,'停用计量点不能新增读数；请登记新计量点')
        if db.execute('SELECT 1 FROM energy_readings r LEFT JOIN energy_reading_voids v ON v.reading_id=r.id WHERE r.meter_id=? AND r.occurred_at=? AND v.reading_id IS NULL',(ident,fields['occurred_at'])).fetchone():raise HTTPException(409,'同一发生时刻已有有效读数；错误记录应先作废，保留原证据')
        keys=list(fields);rid=db.execute('INSERT INTO energy_readings('+','.join(['request_id','meter_id',*keys,'actor','created_at'])+') VALUES ('+','.join('?' for _ in range(len(keys)+4))+')',[str(body.request_id),ident,*fields.values(),user.username,now()]).lastrowid
        db.execute('UPDATE energy_meters SET revision=revision+1 WHERE id=?',(ident,));audit(db,'energy_reading',rid,'record',fields|{'meter_id':ident},user.username)
        return e.detail(db,ident)


@router.post('/energy/readings/{rid}/void')
def void_reading(rid:int,body:VoidBody,user:WmsUser=Depends(get_current_wms_user)):
    if not user.is_admin:raise HTTPException(403,'作废原读数需要管理员核验依据')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');r=db.execute('SELECT * FROM energy_readings WHERE id=?',(rid,)).fetchone()
        if not r:raise HTTPException(404,'原读数不存在')
        p=e.point(db,r['meter_id']);previous=db.execute('SELECT * FROM energy_reading_voids WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['reading_id']!=rid or previous['actor']!=user.username or previous['evidence']!=body.evidence:raise HTTPException(409,'提交编号已用于其他作废记录')
            return e.detail(db,p['id'])
        check_revision(p,body.revision)
        if db.execute('SELECT 1 FROM energy_reading_voids WHERE reading_id=?',(rid,)).fetchone():raise HTTPException(409,'原读数已作废，不覆盖核验依据')
        db.execute('INSERT INTO energy_reading_voids(reading_id,request_id,evidence,actor,created_at) VALUES (?,?,?,?,?)',(rid,str(body.request_id),body.evidence,user.username,now()))
        db.execute('UPDATE energy_meters SET revision=revision+1 WHERE id=?',(p['id'],));audit(db,'energy_reading',rid,'void',{'evidence':body.evidence,'meter_id':p['id']},user.username)
        return e.detail(db,p['id'])


@router.get('/energy/design-reference')
def design_reference(response:Response,user:WmsUser=Depends(engineering_user)):
    response.headers['Cache-Control']='no-store'
    state=source_state(REFERENCE['document'])
    return {k:v for k,v in REFERENCE.items() if k!='document' and (state=='available' or k not in ('rows','checks'))}|{'document':{k:v for k,v in REFERENCE['document'].items() if k!='relative_path'},'source_state':state}


@router.get('/energy/design-reference/file')
def design_file(user:WmsUser=Depends(engineering_user)):
    doc=REFERENCE['document']
    try:data=source_path(doc).read_bytes()
    except OSError:raise HTTPException(404,'原负荷表暂不可用') from None
    if hashlib.sha256(data).hexdigest()!=doc['sha256']:raise HTTPException(409,'原负荷表已变化，需重新登记版本')
    return StreamingResponse(io.BytesIO(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Disposition':"attachment; filename*=UTF-8''"+quote(doc['filename'])})
