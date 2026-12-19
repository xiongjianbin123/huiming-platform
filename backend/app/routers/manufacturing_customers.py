"""Internal administrators prepare and independently approve customer access."""
from typing import Annotated
import secrets
from fastapi import APIRouter,Depends,HTTPException,Path,Query
from app.deps_wms_auth import get_current_wms_admin
from app.models.wms import WmsUser
from app.manufacturing.store import connection,now,audit
from app.manufacturing.routes import encoded,fingerprint
from app.manufacturing.delivery import detail as packet_detail
from app.manufacturing.customer_models import IdentityCreate,PublicationCreate,AccessAction
from app.manufacturing import customer_access as m

router=APIRouter(route_class=m.PrivateRoute)
Ident=Annotated[int,Path(ge=1,le=2**63-1)]

def listed(db,table,read,q,offset,limit):
    items=[];problems=[]
    for row in db.execute(f'SELECT id FROM {table} ORDER BY id DESC'):
        try:item=read(db,row['id'])
        except HTTPException:problems.append({'id':row['id'],'reason':'原记录暂不可核对'});continue
        text=' '.join(str(item.get(k) or '') for k in ('id','username','display_name','company','package_id','customer_name','authorization_reference'))
        if 'public_preview' in item:text+=' '+item['public_preview']['title']+' '+item['public_preview']['document_reference']
        if q.casefold() not in text.casefold():continue
        items.append(item)
    return {'items':items[offset:offset+limit],'total':len(items),'offset':offset,'limit':limit,'has_more':offset+limit<len(items),'partial':bool(problems),'problems':problems[:25],'checked_at':now()}

@router.get('/customer-identities')
def identities(q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),user:WmsUser=Depends(get_current_wms_admin)):
    with connection() as db:
        db.execute('BEGIN');return listed(db,'customer_identities',m.identity,q,offset,limit)|{'viewer_username':user.username}

@router.get('/customer-identities/{ident}')
def identity(ident:Ident,user:WmsUser=Depends(get_current_wms_admin)):
    with connection() as db:
        db.execute('BEGIN');return m.identity(db,ident)|{'viewer_username':user.username}

@router.post('/customer-identities',status_code=201)
def create_identity(body:IdentityCreate,user:WmsUser=Depends(get_current_wms_admin)):
    fields=body.model_dump(mode='json',exclude={'request_id','initial_password'});password=body.initial_password.get_secret_value()
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT * FROM customer_identities WHERE request_id=?',(str(body.request_id),)).fetchone()
        if old:
            if old['created_by']!=user.username or old['request_payload']!=encoded(fields) or not m.password_matches(password,old['initial_hash']):raise HTTPException(409,'提交编号已用于另一项客户身份准备')
            return m.identity(db,old['id'])
        m.future(body.valid_until)
        if db.execute('SELECT 1 FROM customer_identities WHERE username=?',(body.username,)).fetchone():raise HTTPException(409,'客户登录名已登记，请核查原身份；未替换原凭证')
        hashed=m.password_hash(password);created=now()
        ident=db.execute('INSERT INTO customer_identities(request_id,username,display_name,company,valid_until,request_payload,initial_hash,password_hash,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',(str(body.request_id),body.username,body.display_name,body.company,body.valid_until,encoded(fields),hashed,hashed,'',user.username,created)).lastrowid
        sha=fingerprint({'id':ident,'fields':fields,'created_by':user.username,'created_at':created});db.execute('UPDATE customer_identities SET content_sha256=? WHERE id=?',(sha,ident))
        audit(db,'customer',ident,'customer_identity_prepared',{'content_sha256':sha},user.username)
        return m.identity(db,ident)

@router.post('/customer-identities/{ident}/actions')
def identity_action(ident:Ident,body:AccessAction,user:WmsUser=Depends(get_current_wms_admin)):
    fields=body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT * FROM customer_identity_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if old:
            if old['customer_id']!=ident or old['actor']!=user.username or old['payload']!=encoded(fields):raise HTTPException(409,'提交编号已用于另一项客户授权')
            return m.identity(db,ident)
        c=m.identity(db,ident)
        if body.revision!=c['revision'] or body.content_sha256!=c['content_sha256']:raise HTTPException(409,'原客户身份已变化，请重读后核对；原输入请保留')
        if body.action=='activate':
            if c['status']!='draft':raise HTTPException(409,'仅未开通身份可以核对开通')
            if c['created_by']==user.username:raise HTTPException(403,'身份编制人与开通核对人须分离')
            m.future(c['valid_until']);after='active'
        elif body.action=='suspend':
            if c['status']=='suspended':raise HTTPException(409,'客户身份已经停用')
            after='suspended';db.execute('UPDATE customer_sessions SET revoked_at=? WHERE customer_id=? AND revoked_at IS NULL',(now(),ident))
        else:raise HTTPException(422,'客户身份操作不适用')
        db.execute('INSERT INTO customer_identity_actions(request_id,customer_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),ident,body.action,encoded(fields),user.username,now()))
        db.execute('UPDATE customer_identities SET status=?,revision=revision+1 WHERE id=?',(after,ident));audit(db,'customer',ident,'customer_'+body.action,{'content_sha256':c['content_sha256']},user.username)
        return m.identity(db,ident)

@router.get('/customer-publications')
def publications(q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),user:WmsUser=Depends(get_current_wms_admin)):
    with connection() as db:
        db.execute('BEGIN');return listed(db,'customer_publications',m.publication,q,offset,limit)|{'viewer_username':user.username}

@router.get('/customer-publications/{ident}')
def publication(ident:Ident,user:WmsUser=Depends(get_current_wms_admin)):
    with connection() as db:
        db.execute('BEGIN');return m.publication(db,ident)|{'viewer_username':user.username}

@router.post('/customer-publications',status_code=201)
def create_publication(body:PublicationCreate,user:WmsUser=Depends(get_current_wms_admin)):
    fields=body.model_dump(mode='json',exclude={'request_id'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT * FROM customer_publications WHERE request_id=?',(str(body.request_id),)).fetchone()
        if old:
            if old['created_by']!=user.username or old['request_payload']!=encoded(fields):raise HTTPException(409,'提交编号已用于另一份资料授权')
            return m.publication(db,old['id'])
        deadline=m.future(body.valid_until);c=m.identity(db,body.customer_id);p=packet_detail(db,body.package_id)
        if c['effective_status']!='active' or deadline>m.instant(c['valid_until']):raise HTTPException(409,'客户身份未开通、已到期或资料期限超出身份授权')
        if p['status']!='reviewed' or not p['source_current']:raise HTTPException(409,'资料内容未核对或原放行依据已变化')
        if c['company']!=p['public_preview']['recipient_label']:raise HTTPException(409,'资料交付对象与客户公司不一致，请核查原内容')
        public_id=secrets.token_hex(16);created=now()
        ident=db.execute('INSERT INTO customer_publications(public_id,request_id,customer_id,package_id,request_payload,identity_sha256,package_sha256,preview,content_sha256,valid_until,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(public_id,str(body.request_id),body.customer_id,body.package_id,encoded(fields),c['content_sha256'],p['content_sha256'],encoded(p['public_preview']),'',body.valid_until,user.username,created)).lastrowid
        sha=fingerprint({'id':ident,'public_id':public_id,'fields':fields,'identity_sha256':c['content_sha256'],'package_sha256':p['content_sha256'],'preview':p['public_preview'],'created_by':user.username,'created_at':created});db.execute('UPDATE customer_publications SET content_sha256=? WHERE id=?',(sha,ident))
        audit(db,'customer_publication',ident,'customer_publication_prepared',{'customer_id':c['id'],'package_id':p['id'],'content_sha256':sha},user.username)
        return m.publication(db,ident)

@router.post('/customer-publications/{ident}/actions')
def publication_action(ident:Ident,body:AccessAction,user:WmsUser=Depends(get_current_wms_admin)):
    fields=body.model_dump(mode='json',exclude={'request_id','revision'})
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');old=db.execute('SELECT * FROM customer_publication_actions WHERE request_id=?',(str(body.request_id),)).fetchone()
        if old:
            if old['publication_id']!=ident or old['actor']!=user.username or old['payload']!=encoded(fields):raise HTTPException(409,'提交编号已用于另一项资料发布核对')
            return m.publication(db,ident)
        p=m.publication(db,ident)
        if body.revision!=p['revision'] or body.content_sha256!=p['content_sha256']:raise HTTPException(409,'原资料授权已更新，请重新读取；原输入请保留')
        if body.action=='publish':
            if p['status']!='draft' or not p['source_current']:raise HTTPException(409,'当前资料授权不能发布，请核查客户和原放行')
            original=packet_detail(db,p['package_id'])
            if user.username in (p['created_by'],original['created_by'],original['latest_submitter']):raise HTTPException(403,'授权编制、资料编制/提交人与发布核对人须分离')
            m.future(p['valid_until']);after='published'
        elif body.action=='revoke':
            if p['status']=='revoked':raise HTTPException(409,'资料授权已经撤销')
            after='revoked'
        else:raise HTTPException(422,'资料授权操作不适用')
        db.execute('INSERT INTO customer_publication_actions(request_id,publication_id,action,payload,actor,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),ident,body.action,encoded(fields),user.username,now()))
        db.execute('UPDATE customer_publications SET status=?,revision=revision+1 WHERE id=?',(after,ident));audit(db,'customer_publication',ident,'customer_'+body.action,{'content_sha256':p['content_sha256']},user.username)
        return m.publication(db,ident)
