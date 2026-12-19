"""Admin-only private packet preparation. No customer accounts, publication or access grants."""
from typing import Annotated,Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Path,Query,Response
from pydantic import Field,StrictInt,field_validator
from app.deps_wms_auth import get_current_wms_admin
from app.models.wms import WmsUser
from app.routers.manufacturing import Body
from app.manufacturing.store import connection,now,audit
from app.manufacturing.routes import encoded
from app.manufacturing import delivery as m

router=APIRouter()
DeliveryId=Annotated[int,Path(ge=1,le=2**63-1)]
class Create(Body):
    request_id:UUID
    title:str=Field(min_length=2,max_length=120)
    recipient_label:str=Field(min_length=2,max_length=120)
    document_reference:str=Field(min_length=4,max_length=120)
    public_note:str=Field(default='',max_length=2000)
    release_ids:list[StrictInt]=Field(min_length=1,max_length=100)
    @field_validator('release_ids')
    @classmethod
    def distinct(cls,value):
        if len(set(value))!=len(value) or any(v<=0 for v in value):raise ValueError('需1至100个不重复的放行编号')
        return value
class Action(Body):
    request_id:UUID
    revision:int=Field(strict=True,ge=0)
    action:Literal['submit','reject','review','withdraw']
    content_sha256:str=Field(default='',max_length=64)
    reference:str=Field(min_length=4,max_length=300)
    evidence:str=Field(min_length=4,max_length=4000)
    @field_validator('content_sha256')
    @classmethod
    def digest(cls,value):
        if value and (len(value)!=64 or any(c not in '0123456789abcdef' for c in value)):raise ValueError('需完整冻结内容指纹')
        return value

@router.get('/delivery')
def listing(response:Response,q:str=Query('',max_length=120),state:Literal['','draft','submitted','reviewed','withdrawn','source_changed']='',offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),_user:WmsUser=Depends(get_current_wms_admin)):
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN');return m.listing(db,q,state,offset,limit)
@router.get('/delivery-candidates')
def candidates(response:Response,q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),_user:WmsUser=Depends(get_current_wms_admin)):
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN');items=[];problems=[]
        for r in db.execute("SELECT id FROM release_dossiers WHERE status='released' ORDER BY id DESC"):
            try:s=m.source(db,r['id'])
            except HTTPException:problems.append({'release_id':r['id'],'reason':'原放行证据变化或不可核对'});continue
            u=s['unit']
            if q.casefold() not in (str(s['release_id'])+' '+u['serial']+' '+u['product_name']+' '+u['product_id']).casefold():continue
            items.append({'release_id':s['release_id'],'unit':u})
        return {'items':items[offset:offset+limit],'total':len(items),'offset':offset,'limit':limit,'has_more':offset+limit<len(items),'partial':bool(problems),'problems':problems[:25],'checked_at':now()}
@router.get('/delivery/{ident}')
def reading(ident:DeliveryId,response:Response,user:WmsUser=Depends(get_current_wms_admin)):
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN');return m.detail(db,ident)|{'viewer_username':user.username}
@router.post('/delivery',status_code=201)
def create(body:Create,user:WmsUser=Depends(get_current_wms_admin)):
    fields=body.model_dump(mode='json',exclude={'request_id'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT * FROM delivery_packages WHERE request_id=?',(str(body.request_id),)).fetchone()
        if old:
            if old['request_payload']!=encoded(fields) or old['created_by']!=user.username:raise HTTPException(409,'提交编号已用于另一份资料包')
            return m.detail(db,old['id'])
        if db.execute('SELECT 1 FROM delivery_packages WHERE document_reference=?',(body.document_reference,)).fetchone():raise HTTPException(409,'资料编号已登记，请用新的版本编号编制；原资料包保持原样')
        sources=[m.source(db,i) for i in body.release_ids]
        if len({s['unit']['serial'] for s in sources})!=len(sources):raise HTTPException(422,'同一单件不能重复进入资料包')
        public=m.preview(fields,sources);digest=m.content_hash(sources,public)
        ident=db.execute('INSERT INTO delivery_packages(request_id,request_payload,title,recipient_label,document_reference,public_note,source_snapshot,preview,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',(str(body.request_id),encoded(fields),body.title,body.recipient_label,body.document_reference,body.public_note,encoded(sources),encoded(public),digest,user.username,now())).lastrowid
        audit(db,'delivery',ident,'delivery_create',{'content_sha256':digest,'release_ids':body.release_ids},user.username)
        return m.detail(db,ident)
@router.post('/delivery/{ident}/actions')
def action(ident:DeliveryId,body:Action,user:WmsUser=Depends(get_current_wms_admin)):
    fields=body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT * FROM delivery_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if old:
            if old['package_id']!=ident or old['actor']!=user.username or old['payload']!=encoded(fields):raise HTTPException(409,'提交编号已用于另一项资料核对')
            return m.detail(db,ident)
        p=m.detail(db,ident)
        if body.revision!=p['revision']:raise HTTPException(409,'资料包已更新，请重新读取；原输入请保留')
        if body.action=='withdraw':
            if p['status']=='withdrawn':raise HTTPException(409,'资料包已经撤回')
            after='withdrawn'
        else:
            before,after=m.TRANSITIONS[body.action]
            if p['status']!=before:raise HTTPException(409,'当前资料包状态不允许此操作')
            if body.content_sha256!=p['content_sha256']:raise HTTPException(409,'需核对当前冻结内容指纹')
            if body.action in ('submit','review') and not p['source_current']:raise HTTPException(409,'原放行证据已变化，重新编制资料包后再核对')
            if body.action=='review' and user.username in (p['created_by'],p['latest_submitter']):raise HTTPException(403,'内容编制、当前提交人与核对人须分离，请由另一位授权管理员核对')
        db.execute('INSERT INTO delivery_actions(request_id,package_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),ident,body.action,encoded(fields),user.username,now()))
        db.execute('UPDATE delivery_packages SET status=?,revision=revision+1 WHERE id=?',(after,ident))
        audit(db,'delivery',ident,'delivery_'+body.action,{'content_sha256':p['content_sha256']},user.username)
        return m.detail(db,ident)
