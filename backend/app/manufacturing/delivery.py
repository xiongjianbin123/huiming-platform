"""Private delivery preparation; an allowlisted preview never grants customer access."""
import json
import sqlite3
from datetime import date,datetime
from typing import Literal
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from app.manufacturing.store import CATALOG,now
from app.manufacturing.routes import fingerprint
from app.manufacturing.release import dossier
from app.routers.manufacturing import Body
from pydantic import Field,StrictInt,field_validator,model_validator

PRODUCTS={p['id']:p for p in CATALOG['products']}
STATES=('draft','submitted','reviewed','withdrawn')
TRANSITIONS={'submit':('draft','submitted'),'reject':('submitted','draft'),'review':('submitted','reviewed')}

class PublicUnit(Body):
    serial:str=Field(min_length=2,max_length=100,pattern=r'^[\w.\-]+$')
    product_id:str
    product_name:str
    product_family:str
    release_date:str
    @field_validator('product_id')
    @classmethod
    def product(cls,v):
        if v not in PRODUCTS:raise ValueError('unknown product')
        return v
    @model_validator(mode='after')
    def canonical(self):
        product=PRODUCTS[self.product_id]
        released=date.fromisoformat(self.release_date)
        if self.product_name!=product['name'] or self.product_family!=product['family'] or released.isoformat()!=self.release_date or released>datetime.now(ZoneInfo('Asia/Shanghai')).date():raise ValueError('invalid product identity or date')
        return self

class FrozenSource(Body):
    release_id:StrictInt=Field(gt=0)
    revision:Literal[1]
    snapshot_sha256:str
    approval_sha256:str
    declarations_sha256:str
    authorization_sha256:str
    unit:PublicUnit
    @field_validator('revision',mode='before')
    @classmethod
    def revision_integer(cls,v):
        if type(v) is not int:raise ValueError('invalid release revision')
        return v
    @field_validator('snapshot_sha256','approval_sha256','declarations_sha256','authorization_sha256')
    @classmethod
    def digest(cls,v):
        if len(v)!=64 or any(c not in '0123456789abcdef' for c in v):raise ValueError('invalid source digest')
        return v

def actual(value):
    d=datetime.fromisoformat(value)
    if d.tzinfo is None or d.utcoffset() is None or d>datetime.fromisoformat(now()):raise ValueError('invalid time')
    return d

def source(db,ident):
    """Validate the original release and freeze pointers, not its private payload in the preview."""
    try:
        d=dossier(db,ident)
        if d['status']!='released' or not d['evidence_current'] or fingerprint(d['snapshot'])!=d['snapshot_sha256']:raise ValueError('not current release')
        unit=d['snapshot']['unit'];product=PRODUCTS[unit['product_id']]
        if unit['id']!=d['unit_id'] or d['revision']!=1 or len(d['actions'])!=1:raise ValueError('release history')
        a=d['actions'][0]
        if a['action']!='approve' or a['payload'].get('action')!='approve' or a['payload'].get('snapshot_sha256')!=d['snapshot_sha256'] or not a['actor'] or a['actor']==d['created_by'] or not a['payload'].get('evidence'):raise ValueError('approval')
        created=actual(d['created_at']);approved=actual(a['created_at'])
        if approved<created:raise ValueError('approval time')
        from app.routers.manufacturing_release import Submit,Action
        raw=json.loads(db.execute('SELECT request_payload FROM release_dossiers WHERE id=?',(ident,)).fetchone()[0])
        Submit.model_validate(raw|{'request_id':'00000000-0000-0000-0000-000000000001','unit_revision':unit['revision']})
        if any(raw[k]!=d[k] for k in ('unit_id','snapshot_sha256','declarations','authorization_reference','authorized_on','evidence')):raise ValueError('declarations changed')
        Action.model_validate(a['payload']|{'request_id':'00000000-0000-0000-0000-000000000001','revision':0})
        public={'serial':unit['id'],'product_id':product['id'],'product_name':product['name'],'product_family':product['family'],
                'release_date':approved.astimezone(ZoneInfo('Asia/Shanghai')).date().isoformat()}
        frozen={'release_id':ident,'revision':d['revision'],'snapshot_sha256':d['snapshot_sha256'],
                'approval_sha256':fingerprint(a),'declarations_sha256':fingerprint(d['declarations']),
                'authorization_sha256':fingerprint({k:d[k] for k in ('authorization_reference','authorized_on','evidence','created_by')}),'unit':public}
        FrozenSource.model_validate(frozen)
        return frozen
    except (HTTPException,ValueError,TypeError,KeyError,OverflowError,IndexError,StopIteration,sqlite3.DatabaseError,OSError):
        raise HTTPException(409,'原放行记录未核验、已撤回、证据变化或原依据不可核对，请先核查原放行工作台') from None

def preview(fields,sources):
    return {'title':fields['title'],'recipient_label':fields['recipient_label'],'document_reference':fields['document_reference'],
            'note':fields['public_note'],'units':[s['unit'] for s in sources]}

def content_hash(sources,public):return fingerprint({'sources':sources,'preview':public})

def detail(db,ident):
    r=db.execute('SELECT * FROM delivery_packages WHERE id=?',(ident,)).fetchone()
    if not r:raise HTTPException(404,'交付资料包不存在')
    out=dict(r)
    try:
        fields=json.loads(r['request_payload']);sources=json.loads(r['source_snapshot']);public=json.loads(r['preview'])
        if r['status'] not in STATES or type(r['revision']) is not int or not r['created_by'] or not sources or not isinstance(sources,list):raise ValueError('state')
        from app.routers.manufacturing_delivery import Create,Action
        Create.model_validate(fields|{'request_id':'00000000-0000-0000-0000-000000000001'})
        for frozen in sources:
            FrozenSource.model_validate(frozen)
        if any(fields[k]!=r[k] for k in ('title','recipient_label','document_reference','public_note')) or fields['release_ids']!=[s['release_id'] for s in sources] or public!=preview(fields,sources) or content_hash(sources,public)!=r['content_sha256']:raise ValueError('frozen content')
        if len({s['unit']['serial'] for s in sources})!=len(sources):raise ValueError('duplicate unit')
        state='draft';actions=[];prior=actual(r['created_at']);submitter=None
        for row in db.execute('SELECT * FROM delivery_actions WHERE package_id=? ORDER BY id',(ident,)):
            a=dict(row);a['payload']=json.loads(a['payload']);p=a['payload'];when=actual(a['created_at'])
            Action.model_validate(p|{'request_id':'00000000-0000-0000-0000-000000000001','revision':0})
            if p['action']!=a['action'] or when<prior or not a['actor']:raise ValueError('action')
            if a['action']=='withdraw':
                if state=='withdrawn':raise ValueError('withdrawn')
                state='withdrawn'
            else:
                before,after=TRANSITIONS[a['action']]
                if state!=before or p['content_sha256']!=r['content_sha256']:raise ValueError('transition')
                if a['action']=='submit':submitter=a['actor']
                if a['action']=='review' and a['actor'] in (r['created_by'],submitter):raise ValueError('independence')
                state=after
            prior=when;actions.append(a)
        if state!=r['status'] or len(actions)!=r['revision']:raise ValueError('revision')
        problems=[]
        for frozen in sources:
            try:
                if source(db,frozen['release_id'])!=frozen:raise ValueError('source changed')
            except (HTTPException,ValueError,TypeError,KeyError):
                problems.append({'release_id':frozen['release_id'],'reason':'原放行证据已变化、撤回或不可核对'})
        return {k:v for k,v in out.items() if k not in ('request_payload','source_snapshot','preview')}|{
            'sources':sources,'public_preview':public,'actions':actions,'source_current':not problems,'source_problems':problems,
            'effective_status':'source_changed' if problems and r['status'] in ('submitted','reviewed') else r['status'],
            'latest_submitter':submitter,'checked_at':now(),'preparation_grants_customer_access':False,
            'basis':'内部交付准备与内容核对。预览仅含明确客户文案、资料编号、产品身份、序列号与原放行核验日期；不复制内部工艺、成本、供应商、调查或审批人员。核对不等于发布、发货或客户授权。原证据变化后需重新编制资料包，原决定与预览保留。'}
    except (ValueError,TypeError,KeyError,OverflowError):
        raise HTTPException(409,'资料包冻结内容或原核对历史不可解析，请核查原记录；未执行变更') from None

def listing(db,q='',state='',offset=0,limit=25):
    items=[];problems=[]
    for r in db.execute('SELECT id FROM delivery_packages ORDER BY id DESC'):
        try:d=detail(db,r['id'])
        except HTTPException:problems.append({'package_id':r['id'],'reason':'原资料包暂不可核对'});continue
        text=' '.join([str(d['id']),d['title'],d['recipient_label'],d['document_reference'],*[u['serial']+' '+u['product_name'] for u in d['public_preview']['units']]])
        if q.casefold() not in text.casefold() or state and d['effective_status']!=state:continue
        items.append({k:d[k] for k in ('id','title','recipient_label','document_reference','status','effective_status','source_current','revision','created_at','created_by') }|{'units':len(d['sources'])})
    return {'items':items[offset:offset+limit],'total':len(items),'offset':offset,'limit':limit,'has_more':offset+limit<len(items),'partial':bool(problems),'problems':problems[:25],'checked_at':now()}
