"""Account-based management responsibility; original plans and approval actors stay intact."""
import json
import sqlite3
from typing import Literal
from uuid import UUID
from fastapi import HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictInt,model_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.manufacturing.store import now,audit
from app.manufacturing.routes import encoded,fingerprint

Kind=Literal['issue','care','hold','lab','rework','first_article']
Mode=Literal['all','assigned','unassigned','unknown','registered']
TABLES={'issue':'issues','care':'care_tasks','hold':'material_holds','lab':'lab_tasks','rework':'rework_cases','first_article':'first_article_gates'}

class Assignment(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id:UUID
    kind:Kind
    object_id:StrictInt=Field(ge=1,le=2**63-1)
    revision:StrictInt=Field(ge=0,le=2**63-1)
    source_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    action:Literal['assign','unassign']
    assignee_id:StrictInt|None=Field(None,ge=1,le=2**63-1)
    assignee_sha256:str=Field('',pattern=r'^([0-9a-f]{64})?$')
    reference:str=Field(min_length=4,max_length=300)
    reason:str=Field(min_length=4,max_length=1000)

    @model_validator(mode='after')
    def valid(self):
        if self.action=='assign' and (self.assignee_id is None or not self.assignee_sha256):raise ValueError('分派需选择当前有效员工账号')
        if self.action=='unassign' and (self.assignee_id is not None or self.assignee_sha256):raise ValueError('撤回分派不能同时指定员工')
        if len(self.reference.strip())<4 or len(self.reason.strip())<4:raise ValueError('请完整登记分派依据与原因')
        self.reference=self.reference.strip();self.reason=self.reason.strip();return self

def instant(value):
    from app.manufacturing.tasks import instant as checked
    return checked(value)

def account(wms,ident):
    try:
        if wms is None:raise ValueError()
        row=wms.execute(text('SELECT id,username,display_name,is_active FROM wms_users WHERE id=:id'),{'id':ident}).mappings().first()
        if row is None:return None
        if type(row['id']) is not int or row['id']<1 or not isinstance(row['username'],str) or not row['username'].strip() or row['username']!=row['username'].strip() or len(row['username'])>64 or not isinstance(row['display_name'],str) or row['is_active'] not in (0,1):raise ValueError()
        return dict(row)|{'is_active':bool(row['is_active'])}
    except (SQLAlchemyError,ValueError,TypeError,KeyError):raise HTTPException(503,'员工账号来源暂不可核对') from None

def directory(wms,q='',offset=0):
    try:
        if wms is None:raise ValueError()
        ids=[r[0] for r in wms.execute(text('SELECT id FROM wms_users ORDER BY id'))]
        items=[]
        for ident in ids:
            a=account(wms,ident)
            if a and a['is_active'] and all(t in (' '.join([str(a['id']),a['username'],a['display_name']])).casefold() for t in q.casefold().split()):items.append(a|{'source_sha256':fingerprint(a)})
        return {'items':items[offset:offset+25],'total':len(items),'q':q.strip(),'offset':offset,'has_more':offset+25<len(items),'checked_at':now(),'basis':'既有有效员工账号，只用于任务责任引用，不调整账号权限或核验资格。'}
    except (SQLAlchemyError,ValueError,TypeError):raise HTTPException(503,'员工账号来源暂不可核对') from None

def entity(db,task):
    row=db.execute(f'SELECT * FROM {TABLES[task["kind"]]} WHERE id=?',(int(task['id']),)).fetchone()
    if row is None:raise ValueError('missing original')
    return {'kind':task['kind'],'id':int(task['id']),'request_id':row['request_id'] if 'request_id' in row.keys() else None,
            'created_by':task['created_by'],'created_at':task['created_at'],'unit_id':row['unit_id'] if 'unit_id' in row.keys() else None,
            'event_id':row['event_id'] if 'event_id' in row.keys() else None}

def identity(row):return {k:row[k] for k in ('id','kind','object_id','source_identity','created_by','created_at')}

def records(db):
    try:
        # Missing action storage or an orphan chain cannot prove "never assigned".
        orphan=db.execute('SELECT a.id FROM responsibility_actions a LEFT JOIN responsibility_records r ON r.id=a.record_id WHERE r.id IS NULL LIMIT 1').fetchone()
        if orphan:raise HTTPException(503,'管理分派身份与履历不一致，请核查来源')
        orphan_audit=db.execute("SELECT a.id FROM audit a LEFT JOIN responsibility_records r ON CAST(r.id AS TEXT)=a.object_id WHERE a.object_type='responsibility' AND r.id IS NULL LIMIT 1").fetchone()
        if orphan_audit:raise HTTPException(503,'管理分派审计与身份记录不一致，请核查来源')
        return {(r['kind'],r['object_id']):r for r in db.execute('SELECT * FROM responsibility_records WHERE kind IN (?,?,?,?,?,?)',tuple(TABLES))}
    except sqlite3.DatabaseError:raise HTTPException(503,'管理分派记录暂不可读取') from None

def state(db,row,task,wms,at):
    original_owner=task['owner'] if task else ''
    base={'state':'registered','record_id':None,'revision':0,'owner':original_owner,'original_owner':original_owner,'account':None,'history_total':0,'history':[],'chain_sha256':'','problem':''}
    if row is None:return base
    try:
        if type(row['revision']) is not int or row['revision']<1 or row['kind'] not in TABLES or type(row['object_id']) is not int or not 0<row['object_id']<2**63 or not isinstance(row['created_by'],str) or not row['created_by'].strip() or row['identity_sha256']!=fingerprint(identity(row)) or instant(row['created_at'])>at:raise ValueError()
        frozen=json.loads(row['source_identity']);chain=row['identity_sha256'];previous=instant(row['created_at']);history=[]
        for n,a in enumerate(db.execute('SELECT * FROM responsibility_actions WHERE record_id=? ORDER BY revision',(row['id'],)),1):
            f=json.loads(a['payload'])
            if set(f)!={'command','source_identity','registered_owner','assignee'}:raise ValueError()
            body=Assignment.model_validate(f['command']|{'request_id':a['request_id'],'revision':n-1})
            if f['command']!=body.model_dump(mode='json',exclude={'request_id','revision'}) or body.kind!=row['kind'] or body.object_id!=row['object_id'] or f['source_identity']!=frozen or not isinstance(f['registered_owner'],str):raise ValueError()
            if body.action=='assign':
                assigned=f['assignee']
                if not isinstance(assigned,dict) or set(assigned)!={'id','username','display_name','is_active'} or assigned['id']!=body.assignee_id or assigned['is_active'] is not True or not isinstance(assigned['username'],str) or not assigned['username'].strip() or fingerprint(assigned)!=body.assignee_sha256:raise ValueError()
            elif f['assignee'] is not None:raise ValueError()
            stamp=instant(a['created_at']);snapshot={k:a[k] for k in ('request_id','record_id','revision','payload','actor','created_at','previous_sha256')}
            if not previous<=stamp<=at or not isinstance(a['actor'],str) or not a['actor'].strip() or a['revision']!=n or a['previous_sha256']!=chain or fingerprint(snapshot)!=a['content_sha256']:raise ValueError()
            history.append({'id':a['id'],'revision':n,'fields':f,'actor':a['actor'],'created_at':a['created_at'],'content_sha256':a['content_sha256']});chain=a['content_sha256'];previous=stamp
        if len(history)!=row['revision']:raise ValueError()
        result=base|{'record_id':row['id'],'revision':row['revision'],'history':history[::-1],'history_total':len(history),'chain_sha256':chain}
        last=history[-1]['fields']
        if task is None:return result|{'state':'source_unknown','owner':'','problem':'当前原工作未列入可读待办，请回原工作台核查；未推定关闭。'}
        if entity(db,task)!=frozen:return result|{'state':'identity_changed','owner':'','problem':'原对象身份已变化，不能把历史分派应用到当前对象。'}
        if not original_readable(db,task):return result|{'state':'source_unreadable','owner':'','problem':'原工作记录或冻结计划不可核对，当前管理责任待核查。'}
        if last['registered_owner']!=original_owner:return result|{'state':'source_changed','owner':'','problem':'原登记负责人已变化，请重新核对后分派；未回退历史负责人。'}
        if last['command']['action']=='unassign':return result|{'state':'unassigned','owner':''}
        current=account(wms,last['assignee']['id'])
        if not current or not current['is_active'] or current['username']!=last['assignee']['username']:return result|{'state':'account_changed','owner':'','problem':'原员工账号已停用、缺失或身份变化，当前责任待核查。'}
        return result|{'state':'assigned','owner':current['username'],'account':current}
    except HTTPException:return result|{'state':'account_unavailable','owner':'','problem':'员工来源暂不可读取，未回退原登记或历史负责人。'}
    except (ValueError,TypeError,KeyError,OverflowError,sqlite3.DatabaseError):return base|{'state':'unreadable','record_id':row['id'],'revision':None,'owner':'','problem':'管理分派身份或履历不可核对，未回退历史负责人。'}

def summary(s):return {k:s[k] for k in ('state','record_id','revision','owner','original_owner','account','history_total','chain_sha256','problem')}

def apply(db,wms,items,problems,at):
    try:saved=records(db)
    except HTTPException:
        saved=None
    originals={(x['kind'],int(x['id'])):x for x in items if x['kind'] in TABLES}
    result=[]
    for task in items:
        key=(task['kind'],int(task['id']));source=task
        if task['kind']=='spare_plan' and (saved is None or saved):
            row=db.execute('SELECT task_id FROM spare_plans WHERE id=?',(int(task['id']),)).fetchone()
            key=('care',row['task_id']) if row else key;source=originals.get(key)
        if key[0] not in TABLES or saved is not None and key not in saved:result.append(task);continue
        s=state(db,saved[key],source,wms,at) if saved is not None else {'state':'unavailable','record_id':None,'revision':None,'owner':'','original_owner':task['owner'],'account':None,'history_total':None,'chain_sha256':'','problem':'管理分派来源暂不可读取，当前负责人待核查。'}
        known=s['state'] in ('assigned','unassigned','registered')
        inherited={'kind':key[0],'id':str(key[1])} if key!=(task['kind'],int(task['id'])) else None
        enriched=task|{'original_owner':task['owner'],'assignment':summary(s)|{'inherited_from':inherited},'owner':s['owner'],'responsibility':'named' if known and s['owner'] else 'unassigned' if known else 'unknown'}
        enriched['context']=[*task['context'],*(['管理分派 '+s['account']['display_name']+' / '+s['owner']] if s['account'] else [])]
        if not known:problems.append({'kind':task['kind'],'id':task['id'],'href':task['href'],'reason':s['problem']})
        result.append(enriched)
    return result

def source(db,wms,username,admin,kind,ident,at):
    from app.manufacturing.attention import sources
    _,_,current=sources(db,username,admin,wms,at,apply_responsibility=False)
    return current.get((kind,ident))

def listing(db,wms,username,admin,kind='',mode='all',q='',offset=0,checked_at=None):
    from app.manufacturing.tasks import queue
    original=queue(db,username,admin,kind=kind,q=q,limit=2**63-1,checked_at=checked_at,wms=wms)
    items=[t for t in original['items'] if t['kind'] in TABLES]
    def classification(t):
        if 'assignment' not in t:return 'registered'
        state=t['assignment']['state']
        return state if state in ('assigned','unassigned','registered') else 'unknown'
    counts={k:sum(classification(t)==k for t in items) for k in ('assigned','unassigned','registered','unknown')};counts['all']=len(items)
    selected=[t for t in items if mode=='all' or classification(t)==mode]
    problems=[p for p in original['problems'] if p['kind'] in TABLES];scopes=[s for s in original['scopes'] if s['kind'] in TABLES]
    return {'items':selected[offset:offset+25],'total':len(selected),'counts':counts,'offset':offset,'has_more':offset+25<len(selected),'checked_at':original['checked_at'],'viewer':original['viewer'],'scopes':scopes,'partial':bool(problems) or any(s['state']=='unavailable' for s in scopes),'problems':problems,'basis':'六类当前原工作，管理责任与原登记/冻结计划分别显示。分派只引用既有员工身份，不授予权限或核验资格。'}

def original_readable(db,task):
    try:
        row=db.execute(f'SELECT * FROM {TABLES[task["kind"]]} WHERE id=?',(int(task['id']),)).fetchone()
        if row is None:return False
        if task['kind']=='care':
            from app.manufacturing.care import detail
            detail(db,int(task['id']))
        if task['kind'] in ('lab','rework','first_article'):
            plan=json.loads(row['plan'])
            if not isinstance(plan,dict) or fingerprint(plan)!=row['plan_sha256'] or plan.get('owner')!=row['owner']:return False
        return True
    except (HTTPException,ValueError,TypeError,KeyError,sqlite3.DatabaseError):return False

def target(db,wms,username,admin,kind,ident,offset=0,checked_at=None):
    from app.manufacturing.tasks import PROVIDERS
    from app.manufacturing.search import link
    at=instant(checked_at or now());task=source(db,wms,username,admin,kind,ident,at);row=records(db).get((kind,ident))
    if task is None and row is None:raise HTTPException(404,'该原工作未列入当前可读待办')
    s=state(db,row,task,wms,at);can_assign=bool(task and s['state'] not in ('unreadable','identity_changed','unavailable','account_unavailable') and task['effective_status']!='unreadable' and task['review_entry']['state']!='source_unreadable' and original_readable(db,task))
    provider=next(p for p in PROVIDERS if p.kind==kind)
    return {'kind':kind,'id':str(ident),'href':link(provider.section,**{provider.parameter:ident}),'task':task,'assignment':summary(s),'history':s['history'][offset:offset+25],'history_offset':offset,'history_has_more':offset+25<s['history_total'],'source_sha256':task['source_sha256'] if task else '', 'can_assign':can_assign,'checked_at':at.isoformat(),'viewer':{'username':username,'is_admin':admin},'basis':'管理分派只更新当前责任引用；原登记负责人、冻结计划、业务阶段、核验人与账号权限保持由原流程管理。'}

def act(db,wms,body,user):
    at=instant(now());old=db.execute('SELECT * FROM responsibility_actions WHERE request_id=?',(str(body.request_id),)).fetchone();command=body.model_dump(mode='json',exclude={'request_id','revision'})
    if old:
        try:same=json.loads(old['payload'])['command']==command and old['actor']==user.username and old['revision']==body.revision+1
        except (ValueError,TypeError,KeyError):same=False
        if not same:raise HTTPException(409,'提交编号已用于另一项管理分派')
        return target(db,wms,user.username,True,body.kind,body.object_id,checked_at=at.isoformat())
    item=target(db,wms,user.username,True,body.kind,body.object_id,checked_at=at.isoformat());task=item['task'];s=item['assignment']
    if not item['can_assign'] or not task or s['revision']!=body.revision or item['source_sha256']!=body.source_sha256:raise HTTPException(409,'原工作或管理分派已变化，请重读核查；保留原输入')
    assigned=account(wms,body.assignee_id) if body.action=='assign' else None
    if body.action=='assign' and (not assigned or not assigned['is_active'] or fingerprint(assigned)!=body.assignee_sha256):raise HTTPException(409,'所选员工账号已变化或停用，请重新核对')
    current_entity=entity(db,task);payload=encoded({'command':command,'source_identity':current_entity,'registered_owner':task['owner'],'assignee':assigned})
    row=records(db).get((body.kind,body.object_id))
    if row is None:
        ident=db.execute('INSERT INTO responsibility_records(kind,object_id,source_identity,created_by,created_at,identity_sha256) VALUES (?,?,?,?,?,?)',(body.kind,body.object_id,encoded(current_entity),user.username,at.isoformat(),'')).lastrowid
        row=db.execute('SELECT * FROM responsibility_records WHERE id=?',(ident,)).fetchone();chain=fingerprint(identity(row));db.execute('UPDATE responsibility_records SET identity_sha256=? WHERE id=?',(chain,ident))
    else:chain=s['chain_sha256']
    record={'request_id':str(body.request_id),'record_id':row['id'],'revision':body.revision+1,'payload':payload,'actor':user.username,'created_at':at.isoformat(),'previous_sha256':chain}
    db.execute('INSERT INTO responsibility_actions(request_id,record_id,revision,payload,actor,created_at,previous_sha256,content_sha256) VALUES (?,?,?,?,?,?,?,?)',(*record.values(),fingerprint(record)))
    db.execute('UPDATE responsibility_records SET revision=revision+1 WHERE id=?',(row['id'],));audit(db,'responsibility',row['id'],'responsibility_'+body.action,{'kind':body.kind,'object_id':body.object_id,'assignee_id':body.assignee_id,'reference':body.reference},user.username)
    return target(db,wms,user.username,True,body.kind,body.object_id,checked_at=at.isoformat())
