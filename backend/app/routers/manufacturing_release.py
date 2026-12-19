"""Release review uses frozen evidence and a different authorized reviewer."""
from datetime import date,datetime
from zoneinfo import ZoneInfo
from typing import Literal
from uuid import UUID
import sqlite3
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import Field,model_validator
from app.routers.manufacturing import Body
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import connection,audit,now
from app.manufacturing.routes import encoded
from app.manufacturing.release import evidence,dossier
from app.manufacturing.customer_access import PrivateRoute
router=APIRouter(route_class=PrivateRoute)

class Declaration(Body):
    reference:str=Field(min_length=4,max_length=300)
    evidence:str=Field(min_length=4,max_length=2000)
class Declarations(Body):
    bom_material:Declaration
    assembly_configuration:Declaration
    labels_packaging:Declaration
    final_test:Declaration
    first_article_required:bool=True
    first_article_basis:Declaration
class Submit(Body):
    request_id:UUID
    unit_id:str=Field(min_length=2,max_length=100)
    unit_revision:int=Field(ge=0)
    snapshot_sha256:str=Field(min_length=64,max_length=64)
    declarations:Declarations
    authorization_reference:str=Field(min_length=4,max_length=300)
    authorized_on:date
    evidence:str=Field(min_length=4,max_length=4000)
    @model_validator(mode='after')
    def past_date(self):
        if self.authorized_on>datetime.now(ZoneInfo('Asia/Shanghai')).date():raise ValueError('放行依据日期不能晚于当前日期')
        return self
class Action(Body):
    request_id:UUID
    revision:int=Field(ge=0)
    action:Literal['approve','reject','revoke']
    snapshot_sha256:str=Field(default='',max_length=64)
    evidence:str=Field(min_length=4,max_length=4000)
    @model_validator(mode='after')
    def digest(self):
        if self.action=='approve' and len(self.snapshot_sha256)!=64:raise ValueError('核验需查阅当前冻结证据指纹')
        if self.action!='approve' and self.snapshot_sha256:raise ValueError('仅核验动作需要证据指纹')
        return self

@router.get('/releases')
def listing(_user:WmsUser=Depends(get_current_wms_user)):
    with connection() as db:
        ids=[r[0] for r in db.execute('SELECT id FROM release_dossiers ORDER BY id DESC LIMIT 200')];cache={};items=[]
        for ident in ids:
            serial=db.execute('SELECT unit_id FROM release_dossiers WHERE id=?',(ident,)).fetchone()[0]
            if serial not in cache:cache[serial]=evidence(db,serial)
            d=dossier(db,ident,cache[serial]);items.append({k:v for k,v in d.items() if k not in ('snapshot','declarations','actions')})
        return {'items':items,'limit':200,'as_of':now()}
@router.get('/releases/directory')
def directory(q:str=Query('',max_length=100),offset:int=Query(0,ge=0,le=2147483647),_user:WmsUser=Depends(get_current_wms_user)):
    # Search/count precedes paging. Only the current page evaluates live evidence.
    predicate="instr(lower(CAST(id AS TEXT)||' '||unit_id||' '||authorization_reference||' '||created_by),lower(?))>0"
    try:
        with connection() as db:
            db.execute('BEGIN')
            total=db.execute('SELECT COUNT(*) FROM release_dossiers WHERE '+predicate,(q,)).fetchone()[0]
            rows=db.execute('SELECT id,unit_id FROM release_dossiers WHERE '+predicate+' ORDER BY id DESC LIMIT 25 OFFSET ?',(q,offset)).fetchall()
            cache={};items=[]
            for row in rows:
                serial=row['unit_id']
                if serial not in cache:cache[serial]=evidence(db,serial)
                d=dossier(db,row['id'],cache[serial])
                items.append({k:v for k,v in d.items() if k not in ('snapshot','declarations','actions')})
            return {'items':items,'total':total,'offset':offset,'limit':25,'has_more':offset+25<total,'as_of':now()}
    except (sqlite3.DatabaseError,ValueError,TypeError,KeyError,HTTPException):
        raise HTTPException(503,'放行档案目录暂不可读取，请核查原记录后重试') from None

@router.get('/releases/check/{serial}')
def check(serial:str,_user:WmsUser=Depends(get_current_wms_user)):
    try:
        with connection() as db:return evidence(db,serial)
    except (sqlite3.DatabaseError,ValueError,TypeError,KeyError):
        raise HTTPException(503,'当前放行依据暂不可读取，请核查原记录后重试') from None
@router.get('/releases/{ident}')
def read(ident:int,_user:WmsUser=Depends(get_current_wms_user)):
    try:
        with connection() as db:return dossier(db,ident)
    except (sqlite3.DatabaseError,ValueError,TypeError,KeyError):
        raise HTTPException(503,'放行档案暂不可读取，请核查原记录后重试') from None
@router.post('/releases',status_code=201)
def submit(body:Submit,user:WmsUser=Depends(get_current_wms_user)):
    fields=body.model_dump(mode='json',exclude={'request_id','unit_revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        prior=db.execute('SELECT * FROM release_dossiers WHERE request_id=?',(str(body.request_id),)).fetchone()
        if prior:
            if prior['created_by']!=user.username or prior['request_payload']!=encoded(fields):raise HTTPException(409,'提交编号已用于另一放行档案')
            return dossier(db,prior['id'])
        e=evidence(db,body.unit_id)
        if e['snapshot']['unit']['revision']!=body.unit_revision or e['snapshot_sha256']!=body.snapshot_sha256:raise HTTPException(409,'产品或关联证据已更新，重新读取完整放行检查')
        if not e['software_ready']:raise HTTPException(409,'软件检查未完成：'+'、'.join(c['label'] for c in e['checks'] if not c['passed']))
        if body.declarations.first_article_required and not e['first_article_registered']:raise HTTPException(409,'声明首件适用但尚未登记已核验范围，不能提交放行')
        if db.execute("SELECT 1 FROM release_dossiers WHERE unit_id=? AND status IN ('pending_review','released')",(body.unit_id,)).fetchone():raise HTTPException(409,'已有待核验或已放行档案；证据变化需先退回或撤回再重新提交')
        ident=db.execute('INSERT INTO release_dossiers(request_id,unit_id,request_payload,snapshot,snapshot_sha256,declarations,authorization_reference,authorized_on,evidence,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',(str(body.request_id),body.unit_id,encoded(fields),encoded(e['snapshot']),e['snapshot_sha256'],encoded(body.declarations.model_dump()),body.authorization_reference,body.authorized_on.isoformat(),body.evidence,user.username,now())).lastrowid
        audit(db,'release',ident,'release_submit',{'unit_id':body.unit_id,'snapshot_sha256':e['snapshot_sha256']},user.username)
        return dossier(db,ident,e)
@router.post('/releases/{ident}/actions')
def action(ident:int,body:Action,user:WmsUser=Depends(get_current_wms_user)):
    if not user.is_admin:raise HTTPException(403,'最终放行核验、退回和撤回需要管理员权限')
    fields=body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous=db.execute('SELECT * FROM release_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if previous:
            if previous['dossier_id']!=ident or previous['actor']!=user.username or previous['payload']!=encoded(fields):raise HTTPException(409,'提交编号已用于另一放行动作')
            return dossier(db,ident)
        d=dossier(db,ident)
        if d['revision']!=body.revision:raise HTTPException(409,'放行档案已更新，请重新读取')
        before,after={'approve':('pending_review','released'),'reject':('pending_review','rejected'),'revoke':('released','revoked')}[body.action]
        if d['status']!=before:raise HTTPException(409,'当前放行状态不允许该动作')
        if body.action in ('approve','reject') and user.username==d['created_by']:raise HTTPException(403,'放行提交人与核验人必须不同，请由另一位授权管理员核验')
        if body.action=='approve' and (body.snapshot_sha256!=d['snapshot_sha256'] or not d['evidence_current']):raise HTTPException(409,'冻结证据或当前状态已变化，退回后重新提交')
        db.execute('INSERT INTO release_actions(request_id,dossier_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),ident,body.action,encoded(fields),user.username,now()))
        db.execute('UPDATE release_dossiers SET status=?,revision=revision+1 WHERE id=?',(after,ident))
        audit(db,'release',ident,'release_'+body.action,{'unit_id':d['unit_id'],'snapshot_sha256':d['snapshot_sha256']},user.username)
        return dossier(db,ident)
