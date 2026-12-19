"""Independent customer identities, immutable explicit grants and current-source checks."""
from app.private_route import PrivateRoute
import hashlib,json,os,secrets
from datetime import datetime,timedelta,timezone
from fastapi import HTTPException,Request
from app.manufacturing.store import now
from app.manufacturing.routes import fingerprint
from app.manufacturing.delivery import detail as packet_detail,PublicUnit
from app.manufacturing.customer_models import IdentityFields,PublicationCreate,AccessAction,instant

COOKIE='hm_customer_session'
COOKIE_PATH='/api/customer'
ZERO_UUID='00000000-0000-0000-0000-000000000001'
HASH_PREFIX='customer-scrypt'

def clock():return datetime.now(timezone.utc)
def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def password_hash(password):
    salt=secrets.token_hex(16)
    value=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**15,r=8,p=3,maxmem=64*1024*1024,dklen=32).hex()
    return f'{HASH_PREFIX}$32768$8$3${salt}${value}'
def hash_parts(stored):
    prefix,n,r,p,salt,value=stored.split('$')
    if (prefix,n,r,p)!=(HASH_PREFIX,'32768','8','3') or len(salt)!=32 or len(value)!=64 or any(c not in '0123456789abcdef' for c in salt+value):raise ValueError('invalid credential hash')
    return salt,value
def password_matches(password,stored):
    try:
        salt,value=hash_parts(stored)
        check=hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**15,r=8,p=3,maxmem=64*1024*1024,dklen=32).hex()
        return secrets.compare_digest(check,value)
    except (ValueError,TypeError,AttributeError):return False
DUMMY_HASH=password_hash(secrets.token_urlsafe(32))


def origin(request:Request):
    allowed={v.strip() for v in os.environ.get('HM_CUSTOMER_ORIGINS','http://127.0.0.1:5173').split(',') if v.strip()}
    value=request.headers.get('origin');site=request.headers.get('sec-fetch-site')
    if value and value not in allowed or site in ('cross-site','same-site') and value not in allowed:raise HTTPException(403,'请求来源不允许')
    # CLI clients without browser headers still need credentials and mutation CSRF.

def future(value):
    deadline=instant(value);current=clock()
    if not current<deadline<=current+timedelta(days=365):raise HTTPException(422,'有效期必须在未来且不超过一年')
    return deadline

def _actual(value):
    stamp=instant(value)
    if stamp>clock():raise ValueError('future history')
    return stamp

def actions(db,table,column,ident,creator,created_at,sha,kind):
    state='draft';result=[];prior=_actual(created_at)
    allowed={'identity':{'activate':('draft','active'),'suspend':(None,'suspended')},'publication':{'publish':('draft','published'),'revoke':(None,'revoked')}}[kind]
    for row in db.execute(f'SELECT * FROM {table} WHERE {column}=? ORDER BY id',(ident,)):
        item=dict(row);payload=json.loads(item['payload']);stamp=_actual(item['created_at'])
        AccessAction.model_validate(payload|{'request_id':ZERO_UUID,'revision':0})
        if item['action']!=payload['action'] or payload['content_sha256']!=sha or not item['actor'] or stamp<prior or item['action'] not in allowed:raise ValueError('action evidence')
        before,after=allowed[item['action']]
        if before and state!=before or not before and state==after:raise ValueError('transition')
        if item['action'] in ('activate','publish') and creator==item['actor']:raise ValueError('independence')
        state=after;prior=stamp;item['payload']=payload;result.append(item)
    return state,result

def identity(db,ident):
    row=db.execute('SELECT * FROM customer_identities WHERE id=?',(ident,)).fetchone()
    if not row:raise HTTPException(404,'客户身份不存在')
    try:
        fields=json.loads(row['request_payload']);IdentityFields.model_validate(fields|{'request_id':ZERO_UUID})
        if any(fields[k]!=row[k] for k in ('username','display_name','company','valid_until')):raise ValueError('identity fields')
        created=_actual(row['created_at']);deadline=instant(row['valid_until'])
        if not created<deadline<=created+timedelta(days=365):raise ValueError('deadline')
        sha=fingerprint({'id':ident,'fields':fields,'created_by':row['created_by'],'created_at':row['created_at']})
        if sha!=row['content_sha256'] or not row['created_by']:raise ValueError('identity fingerprint')
        hash_parts(row['initial_hash']);hash_parts(row['password_hash'])
        if row['password_changed_at'] and not created<=_actual(row['password_changed_at']):raise ValueError('password change time')
        state,history=actions(db,'customer_identity_actions','customer_id',ident,row['created_by'],row['created_at'],sha,'identity')
        if state!=row['status'] or len(history)!=row['revision']:raise ValueError('history state')
        return {k:row[k] for k in ('id','username','display_name','company','valid_until','content_sha256','status','revision','created_by','created_at')}|{
            'authorization_reference':fields['authorization_reference'],'evidence':fields['evidence'],'password_change_required':not bool(row['password_changed_at']),
            'effective_status':'expired' if deadline<=clock() and state!='suspended' else state,'actions':history,'checked_at':now()}
    except (ValueError,TypeError,KeyError,OverflowError):raise HTTPException(409,'客户身份或原授权历史不可核对') from None

def publication(db,ident):
    row=db.execute('SELECT * FROM customer_publications WHERE id=?',(ident,)).fetchone()
    if not row:raise HTTPException(404,'客户资料授权不存在')
    try:
        fields=json.loads(row['request_payload']);PublicationCreate.model_validate(fields|{'request_id':ZERO_UUID})
        if any(fields[k]!=row[k] for k in ('customer_id','package_id','valid_until')):raise ValueError('grant fields')
        preview=json.loads(row['preview'])
        if set(preview)!={'title','recipient_label','document_reference','note','units'} or not isinstance(preview['units'],list) or not 1<=len(preview['units'])<=100:raise ValueError('preview fields')
        for unit in preview['units']:PublicUnit.model_validate(unit)
        if any(not isinstance(preview[k],str) for k in ('title','recipient_label','document_reference','note')):raise ValueError('preview text')
        created=_actual(row['created_at']);deadline=instant(row['valid_until'])
        if not created<deadline<=created+timedelta(days=365):raise ValueError('deadline')
        sha=fingerprint({'id':ident,'public_id':row['public_id'],'fields':fields,'identity_sha256':row['identity_sha256'],'package_sha256':row['package_sha256'],'preview':preview,'created_by':row['created_by'],'created_at':row['created_at']})
        if sha!=row['content_sha256'] or not row['created_by'] or len(row['public_id'])!=32 or any(c not in '0123456789abcdef' for c in row['public_id']):raise ValueError('frozen grant')
        state,history=actions(db,'customer_publication_actions','publication_id',ident,row['created_by'],row['created_at'],sha,'publication')
        if state!=row['status'] or len(history)!=row['revision']:raise ValueError('grant history')
        current=True;reasons=[];customer=None;packet=None
        try:
            customer=identity(db,row['customer_id']);packet=packet_detail(db,row['package_id'])
            if customer['content_sha256']!=row['identity_sha256'] or customer['effective_status']!='active' or instant(customer['valid_until'])<deadline:reasons.append('客户身份不再有效或授权范围已变化')
            if packet['status']!='reviewed' or not packet['source_current'] or packet['content_sha256']!=row['package_sha256'] or packet['public_preview']!=preview or customer['company']!=preview['recipient_label']:reasons.append('资料内容或原放行依据已变化')
            for action in history:
                if action['action']=='publish' and action['actor'] in (packet['created_by'],packet['latest_submitter']):raise ValueError('publication independence')
        except HTTPException:reasons.append('原客户身份或资料包暂不可核对')
        current=not reasons
        effective=state
        if state=='published' and not current:effective='source_changed'
        elif state!='revoked' and deadline<=clock():effective='expired'
        return {k:row[k] for k in ('id','public_id','customer_id','package_id','identity_sha256','package_sha256','content_sha256','valid_until','status','revision','created_by','created_at')}|{
            'effective_status':effective,'source_current':current,'source_problems':reasons,'public_preview':preview,'actions':history,'authorization_reference':fields['authorization_reference'],'evidence':fields['evidence'],'shipment_tracking':fields.get('shipment_tracking',False),
            'publication_reviewers_excluded':list(dict.fromkeys([row['created_by']]+([packet['created_by'],packet['latest_submitter']] if packet else []))),'customer_name':customer['display_name'] if customer else None,'company':customer['company'] if customer else None,'checked_at':now()}
    except (ValueError,TypeError,KeyError,OverflowError):raise HTTPException(409,'资料授权冻结内容或原历史不可核对') from None

def session(db,request:Request,write=False):
    origin(request);raw=request.cookies.get(COOKIE,'')
    if not raw.startswith('customer_') or len(raw)>100:raise HTTPException(401,'客户登录已失效，请重新登录')
    row=db.execute('SELECT * FROM customer_sessions WHERE token_sha256=?',(digest(raw),)).fetchone()
    try:
        if not row or row['revoked_at'] or instant(row['expires_at'])<=clock():raise ValueError('session')
        customer=identity(db,row['customer_id'])
        if customer['effective_status']!='active':raise ValueError('identity')
        created=_actual(row['created_at']);expires=instant(row['expires_at'])
        if not created<expires<=created+timedelta(hours=8) or expires>instant(customer['valid_until']):raise ValueError('session lifetime')
        if customer['password_change_required'] is False:
            changed=db.execute('SELECT password_changed_at FROM customer_identities WHERE id=?',(customer['id'],)).fetchone()[0]
            if instant(changed)>created:raise ValueError('credential changed')
        if write and not secrets.compare_digest(request.headers.get('x-customer-csrf',''),row['csrf_secret']):raise HTTPException(403,'请求核验失败，请重新读取当前登录')
        return customer,dict(row)
    except (ValueError,TypeError,KeyError,HTTPException) as e:
        if isinstance(e,HTTPException) and e.status_code==403:raise
        raise HTTPException(401,'客户登录已失效，请重新登录') from None

def readable(db,customer,public_id):
    if customer['password_change_required']:raise HTTPException(403,'请先修改初始客户密码')
    row=db.execute('SELECT id FROM customer_publications WHERE public_id=? AND customer_id=?',(public_id,customer['id'])).fetchone()
    if row:
        try:
            p=publication(db,row['id'])
            if p['effective_status']=='published' and p['source_current']:
                published=next(a['created_at'] for a in p['actions'] if a['action']=='publish')
                result={'id':p['public_id'],'preview':p['public_preview'],'published_at':published,'expires_at':p['valid_until'],'checked_at':now()}
                if p['shipment_tracking']:result['shipment_tracking']=True
                return result
        except (HTTPException,StopIteration):pass
    raise HTTPException(404,'资料暂不可访问，请联系服务人员')
