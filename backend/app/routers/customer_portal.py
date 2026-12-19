"""Independent customer cookie realm. No staff token or private dossier is returned."""
import os,secrets
from datetime import timedelta
from typing import Annotated
from fastapi import APIRouter,HTTPException,Path,Query,Request,Response,Depends
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from app.database import get_db
from app.manufacturing.store import connection,now,audit
from app.manufacturing.customer_models import Login,PasswordChange
from app.manufacturing import customer_access as m

router=APIRouter(route_class=m.PrivateRoute)

def cookie_options():
    return {'path':m.COOKIE_PATH,'httponly':True,'samesite':'strict','secure':os.environ.get('HM_CUSTOMER_SECURE_COOKIE','0')=='1'}

def clear(response):response.delete_cookie(m.COOKIE,**cookie_options())

def public_user(customer):
    return {k:customer[k] for k in ('username','display_name','company','valid_until','password_change_required')}

def limited(db,key,limit):
    row=db.execute('SELECT * FROM customer_login_limits WHERE key=?',(key,)).fetchone()
    if row:
        try:
            start=m.instant(row['window_start'])
            if m.clock()-timedelta(minutes=15)<start<=m.clock():return row['attempts']>=limit
        except (ValueError,TypeError):pass
    db.execute('INSERT INTO customer_login_limits(key,attempts,window_start) VALUES (?,0,?) ON CONFLICT(key) DO UPDATE SET attempts=0,window_start=excluded.window_start',(key,now()))
    return False

@router.post('/login')
def login(body:Login,request:Request,response:Response):
    m.origin(request);account='account:'+m.digest(body.username)
    client='client:'+m.digest(request.client.host if request.client else 'unknown')
    failure=None;result=None
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        blocked=limited(db,client,30)
        if not blocked:blocked=limited(db,account,5)
        if blocked:failure=HTTPException(429,'登录尝试过于频繁，请稍后再试',headers={'Retry-After':'900'})
        else:
            db.execute('UPDATE customer_login_limits SET attempts=attempts+1 WHERE key=?',(client,))
            row=db.execute('SELECT * FROM customer_identities WHERE username=?',(body.username,)).fetchone()
            matches=m.password_matches(body.password.get_secret_value(),row['password_hash'] if row else m.DUMMY_HASH)
            customer=None
            if row:
                try:customer=m.identity(db,row['id'])
                except HTTPException:pass
            if not matches or not customer or customer['effective_status']!='active':
                db.execute('UPDATE customer_login_limits SET attempts=attempts+1 WHERE key=?',(account,))
                failure=HTTPException(401,'客户登录名或密码无效，或当前身份不可用')
            else:
                db.execute('UPDATE customer_login_limits SET attempts=0 WHERE key=?',(account,))
                raw='customer_'+secrets.token_urlsafe(32);created=now()
                expires=min(m.instant(created)+timedelta(hours=8),m.instant(customer['valid_until'])).isoformat()
                db.execute('INSERT INTO customer_sessions(token_sha256,customer_id,csrf_secret,created_at,expires_at) VALUES (?,?,?,?,?)',(m.digest(raw),customer['id'],secrets.token_urlsafe(32),created,expires))
                audit(db,'customer',customer['id'],'customer_login',{},'customer:'+str(customer['id']))
                response.set_cookie(m.COOKIE,raw,max_age=max(1,int((m.instant(expires)-m.clock()).total_seconds())),**cookie_options())
                result={'user':public_user(customer),'session_expires_at':expires,'checked_at':now()}
    # Raising outside the transaction preserves failed-attempt counters.
    if failure:raise failure
    return result

@router.get('/me')
def me(request:Request):
    with connection() as db:
        db.execute('BEGIN');customer,s=m.session(db,request)
        return {'user':public_user(customer),'csrf':s['csrf_secret'],'session_expires_at':s['expires_at'],'checked_at':now()}

@router.post('/password')
def change_password(body:PasswordChange,request:Request,response:Response):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');customer,_=m.session(db,request,write=True)
        row=db.execute('SELECT password_hash FROM customer_identities WHERE id=?',(customer['id'],)).fetchone()
        old=body.old_password.get_secret_value();new=body.new_password.get_secret_value()
        if not m.password_matches(old,row['password_hash']):raise HTTPException(401,'当前密码核验失败')
        if secrets.compare_digest(old.encode(),new.encode()):raise HTTPException(422,'新密码须与当前密码不同')
        changed=now();db.execute('UPDATE customer_identities SET password_hash=?,password_changed_at=? WHERE id=?',(m.password_hash(new),changed,customer['id']))
        db.execute('UPDATE customer_sessions SET revoked_at=? WHERE customer_id=? AND revoked_at IS NULL',(changed,customer['id']))
        audit(db,'customer',customer['id'],'customer_password_changed',{},'customer:'+str(customer['id']))
    clear(response);return {'reauthenticate':True,'checked_at':now()}

@router.post('/logout')
def logout(request:Request,response:Response):
    with connection() as db:
        db.execute('BEGIN IMMEDIATE');_,s=m.session(db,request,write=True)
        db.execute('UPDATE customer_sessions SET revoked_at=? WHERE token_sha256=?',(now(),s['token_sha256']))
    clear(response);return {'logged_out':True}

@router.get('/documents')
def documents(request:Request,q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50)):
    with connection() as db:
        db.execute('BEGIN');customer,_=m.session(db,request)
        if customer['password_change_required']:raise HTTPException(403,'请先修改初始客户密码')
        items=[]
        for row in db.execute("SELECT public_id FROM customer_publications WHERE customer_id=? AND status='published' ORDER BY id DESC",(customer['id'],)):
            try:item=m.readable(db,customer,row['public_id'])
            except HTTPException:continue
            p=item['preview'];text=' '.join([p['title'],p['document_reference']]+[u['serial']+' '+u['product_name'] for u in p['units']])
            if q.casefold() in text.casefold():items.append(item)
        return {'items':items[offset:offset+limit],'total':len(items),'offset':offset,'limit':limit,'has_more':offset+limit<len(items),'checked_at':now()}

@router.get('/documents/{public_id}')
def document(public_id:Annotated[str,Path(pattern=r'^[0-9a-f]{32}$')],request:Request):
    with connection() as db:
        db.execute('BEGIN');customer,_=m.session(db,request);return m.readable(db,customer,public_id)


@router.get('/documents/{public_id}/shipments')
def shipments(public_id:Annotated[str,Path(pattern=r'^[0-9a-f]{32}$')],request:Request,erp:Session=Depends(get_db)):
    from app.manufacturing import shipments as shipping
    with connection() as db:
        db.execute('BEGIN');customer,_=m.session(db,request);document=m.readable(db,customer,public_id)
        if document.get('shipment_tracking') is not True:raise HTTPException(404,'未取得本资料的逐件物流追溯授权')
        row=db.execute('SELECT package_id FROM customer_publications WHERE public_id=? AND customer_id=?',(public_id,customer['id'])).fetchone()
        try:
            shipping.c.begin_read(erp)
            return shipping.public_tracking(erp,row['package_id'],{u['serial'] for u in document['preview']['units']})
        except (HTTPException,SQLAlchemyError):
            raise HTTPException(503,'逐件交付依据暂不可读取，请稍后重新核对') from None
