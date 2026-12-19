"""Private monitoring website registry; never probes a target or stores credentials."""
import json,re,sqlite3
from datetime import datetime,timezone
from typing import Literal
from urllib.parse import urlsplit,unquote,parse_qsl
from uuid import UUID
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictInt,field_validator,model_validator
from app.manufacturing.store import CATALOG,now,audit
from app.manufacturing.routes import encoded,fingerprint

EQUIPMENT={r['id']:r for r in CATALOG['equipment']}
ZONES={r['id']:r for r in CATALOG['zones']}
SECRET_KEYS={'user','username','account','password','passwd','pwd','secret','key','apikey','token','accesstoken','refreshtoken','auth','authorization','jwt','session','sessionid','signature','code','ticket','credential'}

def website(value):
    try:
        if value!=value.strip() or len(value)>2000:raise ValueError()
        decoded=value
        for _ in range(3):
            if any(ord(c)<33 or ord(c)==127 for c in decoded) or any(c in decoded for c in '\\<>"'):raise ValueError()
            decoded=unquote(decoded)
        p=urlsplit(value)
        if p.scheme not in ('http','https') or not p.hostname or p.username is not None or p.password is not None or p.port==0:raise ValueError()
        host=p.hostname.encode('idna').decode('ascii')
        if not re.fullmatch(r'[A-Za-z0-9._:\-]+',host) or len(host)>253:raise ValueError()
        for component in (p.query,p.fragment,decoded.split('?',1)[-1] if '?' in decoded else ''):
            for key,_ in parse_qsl(re.sub(r'[?#]','&',component.lstrip('/?')),keep_blank_values=True):
                if re.sub(r'[^a-z0-9]','',key.casefold()) in SECRET_KEYS:raise ValueError()
        if re.search(r'https?://[^/\s]*@',decoded,re.I):raise ValueError()
        # Known platform/API addresses cannot be used as a monitoring iframe origin.
        if p.hostname in ('localhost','127.0.0.1','::1') and (p.port or (443 if p.scheme=='https' else 80)) in (5173,5193,8000,8012):raise ValueError()
        return value
    except (ValueError,UnicodeError):raise ValueError('请输入不含账号、密码或登录令牌的HTTP(S)监控网页地址；不能使用本平台或API地址') from None

class Fields(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    name:str=Field(min_length=2,max_length=100)
    kind:Literal['platform','recorder']
    url:str=Field(min_length=8,max_length=2000)
    login_url:str=Field(min_length=8,max_length=2000)
    embed_enabled:bool=Field(default=False,strict=True)
    equipment_ids:list[str]=Field(default_factory=list,max_length=76)
    zone_ids:list[str]=Field(default_factory=list,max_length=18)
    reference:str=Field(min_length=4,max_length=300)
    evidence:str=Field(min_length=4,max_length=2000)

    @field_validator('url','login_url')
    @classmethod
    def address(cls,value):return website(value)

    @model_validator(mode='after')
    def unique_scope(self):
        if len(set(self.equipment_ids))!=len(self.equipment_ids) or len(set(self.zone_ids))!=len(self.zone_ids):raise ValueError('设备或区域不能重复')
        if any(e not in EQUIPMENT for e in self.equipment_ids) or any(z not in ZONES for z in self.zone_ids):raise ValueError('设备与区域须沿用三维基地台账')
        return self

class Create(Fields):
    request_id:UUID
    source_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
class Action(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    request_id:UUID
    revision:StrictInt=Field(ge=0,le=2**63-1)
    content_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    action:Literal['approve','retire']
    reference:str=Field(min_length=4,max_length=300)
    evidence:str=Field(min_length=4,max_length=2000)

def instant(value):
    stamp=datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp>datetime.now(timezone.utc):raise ValueError('invalid history time')
    return stamp

def catalog(fields):
    return {'equipment':[{k:EQUIPMENT[e].get(k) for k in ('id','name','zoneId','sopId')} for e in fields.equipment_ids],
            'zones':[{k:ZONES[z][k] for k in ('id','name')} for z in fields.zone_ids]}

def scope():
    value={'equipment':[{k:e.get(k) for k in ('id','name','zoneId','sopId')} for e in EQUIPMENT.values()], 'zones':[{k:z[k] for k in ('id','name')} for z in ZONES.values()]}
    return value|{'source_sha256':fingerprint(value)}

def original(row):return {k:row[k] for k in ('id','request_id','payload','catalog_snapshot','catalog_source_sha256','created_by','created_at')}

def source_check(db):
    orphan=db.execute('SELECT a.id FROM monitoring_actions a LEFT JOIN monitoring_connections r ON r.id=a.connection_id WHERE r.id IS NULL LIMIT 1').fetchone()
    orphan_audit=db.execute("SELECT a.id FROM audit a LEFT JOIN monitoring_connections r ON CAST(r.id AS TEXT)=a.object_id WHERE a.object_type='monitoring' AND r.id IS NULL LIMIT 1").fetchone()
    if orphan or orphan_audit:raise HTTPException(503,'监控入口身份与原履历不一致，请核查来源')

def detail(db,ident,user):
    source_check(db)
    row=db.execute('SELECT * FROM monitoring_connections WHERE id=?',(ident,)).fetchone()
    if row is None or not user.is_admin and row['status']!='approved':raise HTTPException(404,'监控入口不可读取')
    try:
        UUID(row['request_id']);at=instant(row['created_at']);raw=json.loads(row['payload']);fields=Fields.model_validate(raw)
        if raw!=fields.model_dump(mode='json') or not isinstance(row['created_by'],str) or not row['created_by'].strip() or fingerprint(original(row))!=row['content_sha256']:raise ValueError()
        snapshot=json.loads(row['catalog_snapshot'])
        if not isinstance(snapshot,dict) or set(snapshot)!={'equipment','zones'}:raise ValueError()
        source_current=snapshot==catalog(fields);status='draft';history=[];chain=row['content_sha256']
        for n,a in enumerate(db.execute('SELECT * FROM monitoring_actions WHERE connection_id=? ORDER BY revision',(ident,)),1):
            payload=json.loads(a['payload']);body=Action.model_validate(payload|{'request_id':a['request_id'],'revision':n-1})
            action_at=instant(a['created_at']);record={k:a[k] for k in ('request_id','connection_id','revision','payload','actor','created_at','previous_sha256')}
            if payload!=body.model_dump(mode='json',exclude={'request_id','revision'}) or body.content_sha256!=row['content_sha256'] or a['revision']!=n or not isinstance(a['actor'],str) or not a['actor'].strip() or action_at<at or a['previous_sha256']!=chain or fingerprint(record)!=a['content_sha256']:raise ValueError()
            if body.action=='approve':
                if status!='draft' or a['actor']==row['created_by']:raise ValueError()
                status='approved'
            else:
                if status=='retired':raise ValueError()
                status='retired'
            history.append({'id':a['id'],'revision':n,'action':body.action,'reference':body.reference,'evidence':body.evidence,'actor':a['actor'],'created_at':a['created_at']});chain=a['content_sha256'];at=action_at
        if row['status']!=status or type(row['revision']) is not int or row['revision']!=len(history):raise ValueError()
        ready=status=='approved' and source_current
        return {'id':ident,'fields':raw if user.is_admin or ready else None,'catalog_snapshot':snapshot if user.is_admin or ready else None,'status':status,'source_current':source_current,'ready':ready,'revision':row['revision'],'content_sha256':row['content_sha256'],'chain_sha256':chain,'created_by':row['created_by'],'created_at':row['created_at'],'actions':history[::-1], 'viewer':{'username':user.username,'is_admin':bool(user.is_admin)},'checked_at':now(),'remote_connection':'unverified','problem':'' if source_current else '设备或区域目录依据已变化，暂停访问，请重新登记并核对。'}
    except (ValueError,TypeError,KeyError,OverflowError):raise HTTPException(503,'监控入口原件或核对履历不可读取，已暂停访问') from None

def listing(db,user,q='',state='',offset=0,limit=25,equipment=''):
    source_check(db)
    # Exclude private draft/retired metadata before reading payloads or counts for ordinary staff.
    ids=[r[0] for r in db.execute('SELECT id FROM monitoring_connections'+('' if user.is_admin else " WHERE status='approved'")+' ORDER BY id DESC')]
    items=[];problems=[]
    for ident in ids:
        try:item=detail(db,ident,user)
        except HTTPException as error:
            if error.status_code==404:continue
            problems.append({'id':ident,'reason':'入口原件或核对履历待核查'});continue
        fields=item['fields'];snapshot=item['catalog_snapshot'];text=' '.join([str(ident),*(str(fields.get(k,'')) for k in ('name','kind','reference') if fields),*(fields['equipment_ids'] if fields else []),*(fields['zone_ids'] if fields else []),*(e['name'] for e in snapshot['equipment'] if snapshot),*(z['name'] for z in snapshot['zones'] if snapshot)]).casefold() if snapshot else str(ident)
        if equipment:
            if snapshot is None:
                problems.append({'id':ident,'reason':'入口原关联范围暂不可核对'});continue
            if equipment not in {e['id'] for e in snapshot['equipment']}:continue
        if not all(token in text for token in q.casefold().split()):continue
        items.append(item)
    counts={s:sum(i['status']==s for i in items) for s in ('draft','approved','retired')};counts['all']=len(items);counts['ready']=sum(i['ready'] for i in items)
    selected=[i for i in items if not state or i['status']==state]
    return {'items':selected[offset:offset+limit],'total':len(selected),'offset':offset,'has_more':offset+limit<len(selected),'counts':counts,'problems':problems[:50],'problems_total':len(problems),'partial':bool(problems),'viewer':{'username':user.username,'is_admin':bool(user.is_admin)},'checked_at':now(),'basis':'数量为登记网页入口，不代表摄像头台数或在线状态。原系统登录、视频与会话由原系统管理；平台不采集凭据、不代理目标网络。'}

def create(db,body,user):
    source_check(db)
    fields=Fields.model_validate(body.model_dump(mode='json',exclude={'request_id','source_sha256'}));payload=encoded(fields.model_dump(mode='json'))
    old=db.execute('SELECT * FROM monitoring_connections WHERE request_id=?',(str(body.request_id),)).fetchone()
    if old:
        if old['payload']!=payload or old['created_by']!=user.username or old['catalog_source_sha256']!=body.source_sha256:raise HTTPException(409,'提交编号已用于另一项监控入口')
        return detail(db,old['id'],user)
    if body.source_sha256!=scope()['source_sha256']:raise HTTPException(409,'设备或区域目录已变化，请重读目录；当前输入请保留')
    ident=db.execute('INSERT INTO monitoring_connections(request_id,payload,catalog_snapshot,catalog_source_sha256,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?)',(str(body.request_id),payload,encoded(catalog(fields)),body.source_sha256,'',user.username,now())).lastrowid
    row=db.execute('SELECT * FROM monitoring_connections WHERE id=?',(ident,)).fetchone();db.execute('UPDATE monitoring_connections SET content_sha256=? WHERE id=?',(fingerprint(original(row)),ident))
    audit(db,'monitoring',ident,'monitoring_create',{'name':fields.name,'reference':fields.reference},user.username)
    return detail(db,ident,user)

def act(db,ident,body,user):
    old=db.execute('SELECT * FROM monitoring_actions WHERE request_id=?',(str(body.request_id),)).fetchone();payload=encoded(body.model_dump(mode='json',exclude={'request_id','revision'}))
    if old:
        if old['connection_id']!=ident or old['payload']!=payload or old['actor']!=user.username or old['revision']!=body.revision+1:raise HTTPException(409,'提交编号已用于另一项核对动作')
        return detail(db,ident,user)
    target=detail(db,ident,user)
    if target['revision']!=body.revision or target['content_sha256']!=body.content_sha256:raise HTTPException(409,'入口或核对履历已变化，请重读；当前输入请保留')
    if target['status']=='retired' or body.action=='approve' and (target['status']!='draft' or not target['source_current']):raise HTTPException(409,'当前入口不能执行此动作')
    if body.action=='approve' and target['created_by']==user.username:raise HTTPException(409,'请由另一位已有授权管理员核对入口')
    record={'request_id':str(body.request_id),'connection_id':ident,'revision':body.revision+1,'payload':payload,'actor':user.username,'created_at':now(),'previous_sha256':target['chain_sha256']}
    db.execute('INSERT INTO monitoring_actions(request_id,connection_id,revision,payload,actor,created_at,previous_sha256,content_sha256) VALUES (?,?,?,?,?,?,?,?)',(*record.values(),fingerprint(record)))
    db.execute('UPDATE monitoring_connections SET status=?,revision=revision+1 WHERE id=?',('approved' if body.action=='approve' else 'retired',ident))
    audit(db,'monitoring',ident,'monitoring_'+body.action,{'reference':body.reference},user.username)
    return detail(db,ident,user)
