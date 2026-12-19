"""Time-bounded equipment observation evidence; never infers a live connection or output."""
import hashlib
import json
import sqlite3
from datetime import datetime,timezone,timedelta
from typing import Literal
from urllib.parse import urlencode
from fastapi import HTTPException
from pydantic import Field,field_validator,model_validator
from app.routers.manufacturing import Body
from app.manufacturing.store import CATALOG
EQUIPMENT={r['id']:r for r in CATALOG['equipment']}
ZONES={r['id']:r for r in CATALOG['zones']}
PROCESSES={r['id']:r for r in CATALOG['processes']}

def clock():return datetime.now(timezone.utc)
def encode(v):return json.dumps(v,ensure_ascii=False,sort_keys=True)
def sha(v):return hashlib.sha256(encode(v).encode()).hexdigest()

class SignalPayload(Body):
    equipment_id:str
    origin:Literal['manual','import','simulation']
    state:Literal['running','idle','fault','offline','unknown']
    observed_at:datetime
    source_changed_at:datetime|None=None
    max_age_seconds:int=Field(strict=True,ge=1,le=86400)
    source_name:str=Field(min_length=2,max_length=120)
    external_device_id:str=Field(default='',max_length=120)
    reference:str=Field(min_length=1,max_length=120)
    evidence:str=Field(min_length=4,max_length=4000)
    quality:Literal['reported','good','uncertain','bad','unknown']='reported'
    retained:bool=Field(default=False,strict=True)
    @field_validator('observed_at','source_changed_at')
    @classmethod
    def actual(cls,v):
        if v is not None:
            if v.tzinfo is None or v.utcoffset() is None or v>clock():raise ValueError('实际采集和变更时间须带时区且不晚于现在')
            return v.astimezone(timezone.utc)
        return v
    @model_validator(mode='after')
    def scope(self):
        if self.equipment_id not in EQUIPMENT:raise ValueError('设备须与三维基地台账一致')
        if self.source_changed_at and self.source_changed_at>self.observed_at:raise ValueError('状态最后变更不能晚于本次实际采集')
        if self.origin=='import':
            if not self.external_device_id or self.quality=='reported':raise ValueError('接口导入需原设备编码和明确数据质量')
        elif self.external_device_id or self.retained or self.quality!='reported':raise ValueError('现场观察/演示使用人工记录质量，不填写接口标记')
        return self


def read_record(db,ident):
    row=db.execute('SELECT * FROM equipment_signals WHERE id=?',(ident,)).fetchone()
    if not row:raise HTTPException(404,'设备状态原记录不存在')
    out=dict(row)
    try:
        raw=json.loads(row['payload']);p=SignalPayload.model_validate(raw);payload=p.model_dump(mode='json')
        if payload!=raw or p.equipment_id!=row['equipment_id'] or p.origin!=row['origin'] or sha(payload)!=row['source_sha256'] or row['status'] not in ('pending','verified','void') or type(row['revision']) is not int or row['revision']<0:raise ValueError('source mismatch')
        created=datetime.fromisoformat(row['created_at'])
        if created.tzinfo is None or created>clock() or created<p.observed_at or not row['created_by']:raise ValueError('registration')
        out['payload']=payload;actions=[]
        for action in db.execute('SELECT * FROM equipment_signal_actions WHERE signal_id=? ORDER BY id',(ident,)):
            a=dict(action);when=datetime.fromisoformat(a['created_at'])
            prior_time=datetime.fromisoformat(actions[-1]['created_at']) if actions else created
            if a['action'] not in ('verify','void') or a['original_sha256']!=row['source_sha256'] or when.tzinfo is None or when>clock() or when<prior_time or not all(isinstance(a[k],str) and a[k].strip() for k in ('reference','evidence','actor')) or a['action']=='verify' and a['actor']==row['created_by']:raise ValueError('action')
            actions.append(a)
        codes=[a['action'] for a in actions]
        if codes not in ([],['verify'],['void'],['verify','void']) or row['revision']!=len(actions) or row['status']!=('void' if 'void' in codes else 'verified' if 'verify' in codes else 'pending'):raise ValueError('state')
        out['actions']=actions;out['expires_at']=(p.observed_at+timedelta(seconds=p.max_age_seconds)).isoformat();out['review_after_capture']=any(a['action']=='verify' and datetime.fromisoformat(a['created_at'])>p.observed_at for a in actions)
        return out
    except (ValueError,TypeError,KeyError,OverflowError):raise HTTPException(409,'原状态记录或核对依据暂不可解析，请核查原记录') from None


def assessment(record,at):
    p=record['payload'];expiry=datetime.fromisoformat(record['expires_at'])
    state='void' if record['status']=='void' else 'quality_unknown' if p['quality'] in ('uncertain','bad','unknown') else 'expired' if at>=expiry else 'unreviewed' if record['status']!='verified' else 'unknown' if p['state']=='unknown' else 'fresh'
    # Even verified interface imports are imported evidence, not a live device session.
    return {'state':state,'effective_state':p['state'] if state=='fresh' else 'unknown','expires_at':record['expires_at'],'observed_at':p['observed_at'],'origin':p['origin'],'operational_connection':False}


def matrix(db,origin='import',q='',zone='',process='',state='',equipment=''):
    at=clock();grouped={};broken={};unassigned=[]
    for r in db.execute('SELECT id,equipment_id,origin FROM equipment_signals ORDER BY id'):
        if r['origin'] not in ('manual','import','simulation') or r['equipment_id'] not in EQUIPMENT:
            unassigned.append({'signal_id':r['id'],'reason':'原来源或设备身份暂不能与基地目录核对'});continue
        if r['origin']!=origin:continue
        try:grouped.setdefault(r['equipment_id'],[]).append(read_record(db,r['id']))
        except HTTPException:broken.setdefault(r['equipment_id'],[]).append({'signal_id':r['id'],'reason':'原状态记录或核对动作暂不可核对'})
    items=[]
    for eid,e in EQUIPMENT.items():
        text=' '.join(str(e.get(k) or '') for k in ('id','name','brand','model','sopId'))+' '+ZONES[e['zoneId']]['name']+' '+PROCESSES.get(e.get('sopId'),{}).get('name','')
        if q.casefold() not in text.casefold() or zone and e['zoneId']!=zone or process and e.get('sopId')!=process or equipment and eid!=equipment:continue
        records=grouped.get(eid,[]);problems=broken.get(eid,[])
        records.sort(key=lambda r:(datetime.fromisoformat(r['payload']['observed_at']),r['id']),reverse=True)
        latest=records[0] if records else None;condition={'state':'missing','effective_state':'unknown','expires_at':None,'observed_at':None,'origin':origin,'operational_connection':False}
        if latest:condition=assessment(latest,at)
        if problems:condition=condition|{'state':'unreadable','effective_state':'unknown'}
        elif latest:
            ties=[r for r in records if datetime.fromisoformat(r['payload']['observed_at'])==datetime.fromisoformat(latest['payload']['observed_at'])]
            semantics={(r['payload']['state'],r['payload']['source_name'],r['payload']['external_device_id'],r['payload']['quality'],r['payload']['max_age_seconds'],r['payload']['source_changed_at'],r['payload']['retained']) for r in ties}
            if len(semantics)>1:condition=condition|{'state':'conflict','effective_state':'unknown'};problems=[{'signal_id':r['id'],'reason':'同一采集时点存在不同状态、来源或有效期声明'} for r in ties]
        if unassigned:condition=condition|{'state':'unreadable','effective_state':'unknown'}
        items.append({'equipment_id':eid,'name':e['name'],'zone_id':e['zoneId'],'zone_name':ZONES[e['zoneId']]['name'],'process_id':e.get('sopId'),'process_name':PROCESSES.get(e.get('sopId'),{}).get('name'),'assessment':condition,'latest':latest,'records':len(records)+len(broken.get(eid,[])),'problems':problems,'equipment_href':'/manufacturing?'+urlencode({'section':'equipment','equipment':eid})})
    scope=items;summary={'equipment':len(scope),'fresh':sum(r['assessment']['state']=='fresh' for r in scope) if not unassigned else None,'unreviewed':sum(r['assessment']['state']=='unreviewed' for r in scope) if not unassigned else None,'expired':sum(r['assessment']['state']=='expired' for r in scope) if not unassigned else None,'unknown':sum(r['assessment']['state'] not in ('fresh','unreviewed','expired') for r in scope) if not unassigned else None}
    if state:items=[r for r in items if r['assessment']['state']==state]
    return {'items':items,'total':len(items),'scope_assessments':[r['assessment'] for r in scope],'summary':summary,'origin':origin,'partial':bool(unassigned),'unassigned_problems':unassigned[:25],'checked_at':at.isoformat(),'refresh_after_seconds':15,'basis':'按三维基地设备目录和所选来源查看原记录。有效期从实际采集时刻起算，不从导入或核对时刻起算；原状态最后变更时间另列。未核对、质量不明确、过期、作废或冲突不显示有效状态。未据记录条数推定联网、产量、良率或OEE。'}


def history(db,equipment,origin='import',offset=0,limit=25):
    if equipment not in EQUIPMENT:raise HTTPException(404,'设备不在三维基地台账')
    ids=[r['id'] for r in db.execute('SELECT id FROM equipment_signals WHERE equipment_id=? AND origin=? ORDER BY id DESC',(equipment,origin))]
    items=[];problems=[]
    for ident in ids:
        try:items.append(read_record(db,ident))
        except HTTPException:problems.append({'signal_id':ident,'reason':'原状态记录或核对依据暂不可解析'})
    items.sort(key=lambda r:(datetime.fromisoformat(r['payload']['observed_at']),r['id']),reverse=True)
    rows=matrix(db,origin,equipment=equipment)
    return {'equipment_id':equipment,'current':rows['items'][0],'items':items[offset:offset+limit],'total':len(items),'original_total':len(ids),'offset':offset,'limit':limit,'has_more':offset+limit<len(items),'problems':problems,'partial':bool(problems) or rows['partial'],'unassigned_problems':rows['unassigned_problems'],'checked_at':rows['checked_at'],'basis':'按实际采集时间降序展示原历史；晚导入历史不替换更晚的采集。同设备/来源旧记录损坏或原设备身份不能分配时不能确定完整时序，当前状态留空；作废最新记录不回退为较早运行记录。'}
