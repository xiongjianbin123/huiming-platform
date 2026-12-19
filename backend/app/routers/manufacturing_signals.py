import json
import sqlite3
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query,Response
from pydantic import Field
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import audit,connection
from app.manufacturing import signals as m
from app.routers.manufacturing import Body
router=APIRouter()
class RecordBody(m.SignalPayload):request_id:UUID
class ActionBody(Body):
    request_id:UUID
    revision:int=Field(strict=True,ge=0)
    action:Literal['verify','void']
    reference:str=Field(min_length=1,max_length=120)
    evidence:str=Field(min_length=4,max_length=4000)

Origin=Literal['manual','import','simulation']
State=Literal['','missing','fresh','expired','unreviewed','void','quality_unknown','unknown','conflict','unreadable']
@router.get('/signals')
def listing(response:Response,origin:Origin='import',q:str=Query(default='',max_length=120),zone:str='',process:str='',state:State='',equipment:str='',_user:WmsUser=Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    if zone and zone not in m.ZONES or process and process not in m.PROCESSES or equipment and equipment not in m.EQUIPMENT:raise HTTPException(422,'设备、区域和工序须与三维基地一致')
    try:
        with connection() as db:return m.matrix(db,origin,q,zone,process,state,equipment)
    except sqlite3.Error:raise HTTPException(503,'设备状态来源暂不能读取，请恢复服务后重新核对') from None
@router.get('/signals/equipment/{equipment_id}')
def history(equipment_id:str,response:Response,origin:Origin='import',offset:int=Query(default=0,ge=0,le=5000),limit:int=Query(default=25,ge=1,le=100),_user:WmsUser=Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    try:
        with connection() as db:return m.history(db,equipment_id,origin,offset,limit)
    except sqlite3.Error:raise HTTPException(503,'设备状态历史暂不能读取，请恢复服务后重新核对') from None
@router.get('/signals/records/{signal_id}')
def reading(signal_id:int,response:Response,_user:WmsUser=Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    try:
        with connection() as db:return m.read_record(db,signal_id)
    except sqlite3.Error:raise HTTPException(503,'原状态依据暂不能读取，请恢复服务后重新核对') from None
@router.post('/signals',status_code=201)
def create(body:RecordBody,user:WmsUser=Depends(get_current_wms_user)):
    payload=body.model_dump(mode='json',exclude={'request_id'});encoded=m.encode(payload)
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM equipment_signals WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['payload']!=encoded or previous['created_by']!=user.username:raise HTTPException(409,'提交编号已用于另一条原记录')
            return m.read_record(db,previous['id'])
        # A packet/reference replay cannot become a new observation with a new receive time.
        for r in db.execute('SELECT id,payload FROM equipment_signals WHERE equipment_id=? AND origin=?',(body.equipment_id,body.origin)):
            try:p=json.loads(r['payload'])
            except (ValueError,TypeError):raise HTTPException(409,'该设备原来源记录需核查，暂不补登记') from None
            if isinstance(p,dict) and (p.get('source_name'),p.get('external_device_id'),p.get('reference'))==(body.source_name,body.external_device_id,body.reference):raise HTTPException(409,'相同来源的原报文/观察依据已登记，重放不能延长有效期')
        ident=db.execute('INSERT INTO equipment_signals(request_id,equipment_id,origin,payload,source_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?)',(str(body.request_id),body.equipment_id,body.origin,encoded,m.sha(payload),user.username,m.clock().isoformat())).lastrowid
        audit(db,'signal',ident,'signal_create',payload,user.username)
        return m.read_record(db,ident)
@router.post('/signals/records/{signal_id}/actions')
def action(signal_id:int,body:ActionBody,user:WmsUser=Depends(get_current_wms_user)):
    if not user.is_admin:raise HTTPException(403,'核对或作废需要管理员权限')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        prior=db.execute('SELECT * FROM equipment_signal_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if prior:
            if prior['signal_id']!=signal_id or prior['actor']!=user.username or any(prior[k]!=getattr(body,k) for k in ('action','reference','evidence')):raise HTTPException(409,'提交编号已用于另一项动作')
            return m.read_record(db,signal_id)
        p=m.read_record(db,signal_id)
        if p['revision']!=body.revision:raise HTTPException(409,'原记录已更新，请读取最新记录后提交；当前输入请保留')
        if p['status']=='void' or body.action=='verify' and p['status']!='pending':raise HTTPException(409,'当前记录状态不允许此操作')
        if body.action=='verify' and p['created_by']==user.username:raise HTTPException(409,'来源和状态证据须由另一位授权管理员核对')
        db.execute('INSERT INTO equipment_signal_actions(request_id,signal_id,action,reference,evidence,original_sha256,actor,created_at) VALUES (?,?,?,?,?,?,?,?)',(str(body.request_id),signal_id,body.action,body.reference,body.evidence,p['source_sha256'],user.username,m.clock().isoformat()))
        db.execute('UPDATE equipment_signals SET status=?,revision=revision+1 WHERE id=?',('verified' if body.action=='verify' else 'void',signal_id))
        audit(db,'signal',signal_id,'signal_'+body.action,body.model_dump(mode='json',exclude={'request_id'}),user.username)
        return m.read_record(db,signal_id)
