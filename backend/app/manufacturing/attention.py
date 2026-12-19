"""Personal attention derived from current authorized original work; no source writes."""
import json
import sqlite3
from datetime import timedelta
from typing import Literal
from uuid import UUID
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from app.manufacturing import tasks
from app.manufacturing.routes import encoded, fingerprint
from app.manufacturing.store import now
from app.manufacturing.search import link

Kind = Literal['issue','care','hold','lab','rework','first_article','release','route','tooling','signal','spare_mapping','spare_plan','spare_stock','environment_point','environment_observation','environment_condition']
Mode = Literal['new','watched','snoozed','seen','all']
TABLES = dict(issue='issues',care='care_tasks',hold='material_holds',lab='lab_tasks',rework='rework_cases',first_article='first_article_gates',release='release_dossiers',route='route_versions',tooling='tooling_assets',signal='equipment_signals',spare_mapping='spare_mappings',spare_plan='spare_plans',spare_stock='spare_mappings',environment_point='environment_points',environment_observation='environment_observations',environment_condition='environment_points')
LINKS = {p.kind:(p.section,p.parameter) for p in tasks.PROVIDERS} | {'spare_mapping':('spares','mapping'),'spare_plan':('spares','plan'),'spare_stock':('spares','mapping'),'environment_point':('environment','env_id'),'environment_condition':('environment','env_id'),'environment_observation':('environment',None)}
PRIVATE = {'route','spare_mapping','spare_plan','spare_stock','environment_point','environment_observation','environment_condition'}
CHILDREN = {'issue':[('events','unit_id')],'care':[('care_events','task_id')],'hold':[('material_hold_events','hold_id')],
            'lab':[('lab_results','task_id'),('lab_actions','task_id')],'rework':[('rework_actions','case_id'),('rework_records','case_id')],
            'first_article':[('first_article_actions','gate_id')],'route':[('route_actions','version_id'),('route_revisions','version_id')],
            'tooling':[('tooling_actions','tool_id'),('tooling_usages','tool_id')],'signal':[('equipment_signal_actions','signal_id')],
            'environment_point':[('environment_point_actions','point_id')],'environment_condition':[('environment_observations','point_id'),('environment_point_actions','point_id')],
            'environment_observation':[('environment_observation_actions','observation_id')]}

def dependencies(db,kind,row,wms):
    result={table:[dict(r) for r in db.execute(f'SELECT * FROM {table} WHERE {key}=? ORDER BY rowid',(row['unit_id'] if kind=='issue' else row['id'],))] for table,key in CHILDREN.get(kind,[])}
    if kind=='release':
        from app.manufacturing.release import evidence
        result['current_evidence']=evidence(db,row['unit_id'])['snapshot_sha256']
    if kind=='environment_observation':
        point=db.execute('SELECT * FROM environment_points WHERE id=?',(row['point_id'],)).fetchone()
        result['current_point']=dict(point) if point else None
    if kind.startswith('spare_'):
        from app.manufacturing import spares
        mapping=spares.mapping(db,wms,row['mapping_id'] if kind=='spare_plan' else row['id'])
        result['current_mapping']={k:v for k,v in mapping.items() if k!='checked_at'}
        if kind=='spare_plan':
            task=db.execute('SELECT * FROM care_tasks WHERE id=?',(row['task_id'],)).fetchone()
            result['current_task']=dict(task) if task else None
    return result

class Action(BaseModel):
    model_config = ConfigDict(extra='forbid')
    request_id: UUID
    kind: Kind
    object_id: StrictInt = Field(ge=1,le=2**63-1)
    revision: StrictInt = Field(ge=0,le=2**63-1)
    source_sha256: str = Field(pattern=r'^([0-9a-f]{64})?$')
    action: Literal['watch','unwatch','ack','snooze']
    snooze_until: str | None = None
    note: str = Field('',max_length=300)

    @model_validator(mode='after')
    def validate_time(self):
        self.note=self.note.strip()
        if self.action=='snooze':
            if not self.snooze_until:raise ValueError('稍后提醒需要明确时间')
            self.snooze_until=tasks.instant(self.snooze_until).isoformat()
        elif self.snooze_until is not None:raise ValueError('仅稍后提醒可登记提醒时间')
        if self.action!='unwatch' and not self.source_sha256:raise ValueError('请核对当前原记录指纹')
        return self

def identity(row):
    return {k:row[k] for k in ('id','username','kind','object_id','created_at')}

def state(db,row,username,observed):
    empty={'revision':0,'watched':False,'associated':False,'ack_sha256':'','snooze_sha256':'','snooze_until':None,'history':[],'history_total':0,'integrity':'available'}
    if row is None:return empty
    try:
        if row['username']!=username or row['kind'] not in TABLES or type(row['object_id']) is not int or not 0<row['object_id']<2**63:raise ValueError()
        if row['revision']<1 or row['identity_sha256']!=fingerprint(identity(row)):raise ValueError()
        if tasks.instant(row['created_at'])>observed:raise ValueError()
        chain=row['identity_sha256'];previous=tasks.instant(row['created_at']);history=[];result=empty.copy()
        for expected,a in enumerate(db.execute('SELECT * FROM attention_actions WHERE preference_id=? ORDER BY revision',(row['id'],)),1):
            payload=json.loads(a['payload']);body=Action.model_validate(payload|{'request_id':a['request_id'],'revision':expected-1})
            if payload!=body.model_dump(mode='json',exclude={'request_id','revision'}) or body.kind!=row['kind'] or body.object_id!=row['object_id']:raise ValueError()
            at=tasks.instant(a['created_at'])
            if a['actor']!=username or a['revision']!=expected or a['previous_sha256']!=chain or not previous<=at<=observed:raise ValueError()
            snapshot={k:a[k] for k in ('request_id','preference_id','revision','payload','actor','created_at','previous_sha256')}
            if a['content_sha256']!=fingerprint(snapshot):raise ValueError()
            if body.action=='snooze' and not timedelta(minutes=1)<=tasks.instant(body.snooze_until)-at<=timedelta(days=7):raise ValueError()
            result['associated']=body.action!='unwatch'
            if body.action in ('watch','unwatch'):result['watched']=body.action=='watch'
            else:
                result['ack_sha256']=body.source_sha256 if body.action=='ack' else ''
                result['snooze_sha256']=body.source_sha256 if body.action=='snooze' else ''
                result['snooze_until']=body.snooze_until
            history.append({'id':a['id'],'revision':expected,'action':body.action,'note':body.note,'source_sha256':body.source_sha256,'snooze_until':body.snooze_until,'created_at':a['created_at']})
            chain=a['content_sha256'];previous=at
        if len(history)!=row['revision']:raise ValueError()
        return result|{'revision':row['revision'],'history':history[::-1],'history_total':len(history),'chain_sha256':chain}
    except (ValueError,TypeError,KeyError,OverflowError):
        return empty|{'revision':None,'integrity':'unreadable'}

def sources(db,username,admin,wms,observed,apply_responsibility=True):
    queue=tasks.queue(db,username,admin,limit=2**63-1,checked_at=observed.isoformat(),wms=wms,apply_responsibility=apply_responsibility)
    available={s['kind'] for s in queue['scopes'] if s['state']=='available'}
    current={}
    for task in queue['items']:
        row=db.execute(f'SELECT * FROM {TABLES[task["kind"]]} WHERE id=?',(int(task['id']),)).fetchone()
        semantic={k:v for k,v in task.items() if k not in ('assigned_to_me','created_by_me','review_entry','href','original_href')}
        semantic['review_basis_unreadable']=task['review_entry']['state']=='source_unreadable'
        try:sha=fingerprint({'row':dict(row),'task':semantic,'dependencies':dependencies(db,task['kind'],row,wms)}) if row else ''
        except (HTTPException,ValueError,TypeError,KeyError,sqlite3.DatabaseError):
            sha=fingerprint({'row':dict(row),'task':semantic,'dependencies':'unreadable'}) if row else ''
            task=task|{'effective_status':'unreadable','next_step':'原关联依据不可读取，请返回原工作台核查'}
            queue['partial']=True
            if len(queue['problems'])<50:queue['problems'].append({'kind':task['kind'],'id':task['id'],'href':task['href'],'reason':'原关联依据不可读取，请回原工作台核查'})
        if sha:current[(task['kind'],int(task['id']))]=task|{'source_sha256':sha}
    return queue,available,current

def preferences(db,username,admin):
    # Restrict before retrieving a former administrator's private personal metadata.
    allowed=list(TABLES.keys() if admin else TABLES.keys()-PRIVATE)
    try:
        return list(db.execute(f'SELECT * FROM attention_preferences WHERE username=? AND kind IN ({",".join("?" for _ in allowed)})',(username,*allowed)))
    except sqlite3.DatabaseError:raise HTTPException(503,'个人关注记录暂不可读取，请核查来源') from None

def present(db,kind,ident,task,row,username,observed,available):
    s=state(db,row,username,observed)
    sha=task['source_sha256'] if task else ''
    if not task:status='source_unknown'
    elif s['integrity']!='available':status='preference_unknown'
    elif s['ack_sha256']==sha:status='seen'
    elif s['snooze_sha256']==sha and s['snooze_until'] and tasks.instant(s['snooze_until'])>observed:status='snoozed'
    else:status='new'
    section,param=LINKS[kind]
    href=task['href'] if task else link('spares',sp_kind='plans' if kind=='spare_plan' else 'mappings',sp_id=ident) if kind.startswith('spare_') else link(section,**({param:ident} if param else {}))
    history=s.pop('history');s.pop('chain_sha256',None);s.pop('ack_sha256',None);s.pop('snooze_sha256',None)
    confirmation=next((a for a in history if a['action'] in ('ack','snooze')),None)
    changed=bool(task and s['integrity']=='available' and confirmation and confirmation['source_sha256']!=sha)
    return {'kind':kind,'id':str(ident),'task':task,'href':href,'status':status,'source_sha256':sha,'source_changed':changed,'source_available':kind in available,'personal':s,'history':history,
            'reason':'当前待办未列出，请回原工作台核查；不能据此判断业务已关闭。' if not task else '个人确认依据不可读取，当前工作继续提示。' if s['integrity']!='available' else '原版本或当前状态已变化，请重新查看。' if changed else '个人已查看记录不改变原任务状态。'}

def listing(db,username,admin,wms,mode='new',kind='',q='',offset=0,limit=25,checked_at=None):
    observed=tasks.instant(checked_at or now());queue,available,current=sources(db,username,admin,wms,observed)
    saved={(r['kind'],r['object_id']):r for r in preferences(db,username,admin)}
    result=[]
    for key in current.keys()|saved.keys():
        task=current.get(key);row=saved.get(key);item=present(db,*key,task,row,username,observed,available)
        relevant=task and (task['assigned_to_me'] or task['created_by_me'] or task['review_entry']['state']=='eligible' or admin and task['kind'] in ('spare_stock','environment_condition'))
        if not (relevant or item['personal']['associated'] or item['personal']['integrity']!='available'):continue
        if kind and key[0]!=kind:continue
        text=' '.join([key[0],str(key[1]),task['title'] if task else '',task['owner'] if task else '',*(task['context'] if task else [])]).casefold()
        if not all(t in text for t in q.casefold().split()):continue
        item.pop('history');result.append(item)
    result.sort(key=lambda r:({'preference_unknown':0,'source_unknown':1,'new':2,'snoozed':3,'seen':4}[r['status']],r['kind'],int(r['id'])))
    filters={'all':lambda r:True,'new':lambda r:r['status'] in ('new','preference_unknown','source_unknown'),'watched':lambda r:r['personal']['watched'],'snoozed':lambda r:r['status']=='snoozed','seen':lambda r:r['status']=='seen'}
    counts={k:sum(test(r) for r in result) for k,test in filters.items()};selected=[r for r in result if filters[mode](r)]
    reminders=[r['personal']['snooze_until'] for r in result if r['status']=='snoozed']
    return {'items':selected[offset:offset+limit],'total':len(selected),'counts':counts,'offset':offset,'limit':limit,'has_more':offset+limit<len(selected),'checked_at':observed.isoformat(),'next_reminder_at':min(reminders,key=tasks.instant) if reminders else None,'viewer':queue['viewer'],'scopes':queue['scopes'],'partial':queue['partial'] or any(r['status'] in ('source_unknown','preference_unknown') for r in result),'source_problems':queue['problems'],'basis':'默认提示本人负责、本人创建、符合独立核验入口的原工作，以及授权管理员可读的环境条件与备件库存核查；也可主动关注其他可读原任务。已查看与稍后提醒仅对本人和当时原版本生效；状态、版本、关联或期限变化会重新提示。未列入当前待办的关注记录一律待核查，不推定完成。无外部通知或设备控制。'}

def target(db,username,admin,wms,kind,ident,offset=0,checked_at=None):
    if kind in PRIVATE and not admin:raise HTTPException(404,'该原工作不可读取')
    observed=tasks.instant(checked_at or now());_,available,current=sources(db,username,admin,wms,observed)
    row=next((r for r in preferences(db,username,admin) if r['kind']==kind and r['object_id']==ident),None)
    task=current.get((kind,ident))
    if not task and row is None:raise HTTPException(404,'该原工作未列入当前可读待办')
    result=present(db,kind,ident,task,row,username,observed,available)
    result['history']=result['history'][offset:offset+25]
    return result|{'checked_at':observed.isoformat(),'history_offset':offset,'history_has_more':offset+25<result['personal']['history_total'],'viewer_username':username}

def act(db,username,admin,wms,body):
    if body.kind in PRIVATE and not admin:raise HTTPException(404,'该原工作不可读取')
    observed=tasks.instant(now());payload=encoded(body.model_dump(mode='json',exclude={'request_id','revision'}))
    old=db.execute('SELECT a.*,p.username,p.kind,p.object_id FROM attention_actions a JOIN attention_preferences p ON p.id=a.preference_id WHERE a.request_id=?',(str(body.request_id),)).fetchone()
    if old:
        if old['username']!=username or old['actor']!=username or old['payload']!=payload or old['revision']!=body.revision+1:raise HTTPException(409,'提交编号已使用，请核查原动作')
        return target(db,username,admin,wms,body.kind,body.object_id,checked_at=observed.isoformat())
    item=target(db,username,admin,wms,body.kind,body.object_id,checked_at=observed.isoformat())
    if item['personal']['revision']!=body.revision or item['source_sha256']!=body.source_sha256:raise HTTPException(409,'原工作或个人记录已更新，请重读；原输入应保留')
    if body.action!='unwatch' and not item['task']:raise HTTPException(409,'当前原工作待核查，不能登记已查看或稍后提醒')
    if body.action=='snooze' and not timedelta(minutes=1)<=tasks.instant(body.snooze_until)-observed<=timedelta(days=7):raise HTTPException(422,'提醒时间须在服务端当前时间1分钟至7天内')
    row=db.execute('SELECT * FROM attention_preferences WHERE username=? AND kind=? AND object_id=?',(username,body.kind,body.object_id)).fetchone()
    if row is None:
        ident=db.execute('INSERT INTO attention_preferences(username,kind,object_id,created_at,identity_sha256) VALUES (?,?,?,?,?)',(username,body.kind,body.object_id,observed.isoformat(),'')).lastrowid
        row=db.execute('SELECT * FROM attention_preferences WHERE id=?',(ident,)).fetchone()
        db.execute('UPDATE attention_preferences SET identity_sha256=? WHERE id=?',(fingerprint(identity(row)),ident))
        row=db.execute('SELECT * FROM attention_preferences WHERE id=?',(ident,)).fetchone();chain=row['identity_sha256']
    else:
        checked=state(db,row,username,observed)
        if checked['integrity']!='available':raise HTTPException(409,'个人确认记录待核查，不能覆盖原履历')
        chain=checked['chain_sha256']
    record={'request_id':str(body.request_id),'preference_id':row['id'],'revision':body.revision+1,'payload':payload,'actor':username,'created_at':observed.isoformat(),'previous_sha256':chain}
    db.execute('INSERT INTO attention_actions(request_id,preference_id,revision,payload,actor,created_at,previous_sha256,content_sha256) VALUES (?,?,?,?,?,?,?,?)',(*record.values(),fingerprint(record)))
    db.execute('UPDATE attention_preferences SET revision=revision+1 WHERE id=?',(row['id'],))
    return target(db,username,admin,wms,body.kind,body.object_id,checked_at=observed.isoformat())
