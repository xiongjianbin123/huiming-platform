"""Physical tooling identity and explicitly declared use counts. No production inference."""
import json,hashlib
from urllib.parse import quote
from datetime import datetime
from fastapi import HTTPException
from app.manufacturing.store import CATALOG,now
EQUIPMENT={e['id']:e for e in CATALOG['equipment']}
PROCESSES={p['id']:p for p in CATALOG['processes']}
PRODUCTS={p['id']:p for p in CATALOG['products']}
MAX=1000000000000

def instant(value):
 d=datetime.fromisoformat(value)
 if d.tzinfo is None or d.utcoffset() is None:raise ValueError('timezone')
 return d

def ensure(value):
 if not value:raise ValueError("invalid record")

def sha(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()

def asset(db,ident):
 r=db.execute('SELECT * FROM tooling_assets WHERE id=?',(ident,)).fetchone()
 if not r:raise HTTPException(404,'工装实物未登记')
 p=dict(r)
 try:
  for k,allowed in (('equipment_ids',EQUIPMENT),('process_ids',PROCESSES)):
   v=json.loads(p[k]);ensure(isinstance(v,list) and len(v)==len(set(v)) and all(i in allowed for i in v));p[k]=v
  ensure(p['equipment_ids'] and p['status'] in ('draft','verified','retired') and p['kind'] in ('fixture','stencil','nozzle','mold','other'))
  ensure(not p['product_id'] or p['product_id'] in PRODUCTS)
  ensure(type(p['life_limit']) is int and 1<=p['life_limit']<=MAX and type(p['initial_count']) is int and 0<=p['initial_count']<=MAX and type(p['warning_remaining']) is int and 0<=p['warning_remaining']<=p['life_limit'])
  ensure(instant(p['baseline_at'])<=instant(now()));ensure(type(p['revision']) is int and p['revision']>=0);ensure(all(isinstance(p[k],str) and p[k].strip() for k in ('code','physical_serial','title','count_definition','reference','evidence','created_by')))
 except (AssertionError,ValueError,TypeError,KeyError):raise HTTPException(409,'工装登记配置不可核对，请核查原记录') from None
 return p

def event_snapshot(db,eid):
 r=db.execute('SELECT e.*,u.product_id FROM events e JOIN units u ON u.id=e.unit_id WHERE e.id=?',(eid,)).fetchone()
 if not r:raise HTTPException(409,'引用的原工序或检验记录不存在')
 try:
  p=json.loads(r['payload'])
  if not isinstance(p,dict) or p.get('kind') not in ('process','inspection'):raise ValueError()
  return {'id':r['id'],'unit_id':r['unit_id'],'product_id':r['product_id'],'payload':p,'actor':r['actor'],'created_at':r['created_at']}
 except (ValueError,TypeError):raise HTTPException(409,'引用的原过程记录暂不可解析') from None

def check_source(db,p,fields):
 if fields['equipment_id'] not in p['equipment_ids'] or (p['process_ids'] and fields['process_id'] not in p['process_ids']):raise HTTPException(409,'使用记录与登记的设备/工序适用范围不一致')
 if p['product_id'] and fields['product_id']!=p['product_id']:raise HTTPException(409,'使用记录与登记产品范围不一致')
 source=None
 if fields['source_event_id'] is not None:
  source=event_snapshot(db,fields['source_event_id']);v=source['payload']
  if v.get('equipment_id','')!=fields['equipment_id'] or v.get('process_id','')!=fields['process_id'] or source['product_id']!=fields['product_id']:raise HTTPException(409,'所选使用设备、工序或产品与原过程记录不一致')
  if v.get('occurred_at') and instant(v['occurred_at'])!=instant(fields['occurred_at']):raise HTTPException(409,'使用发生时间与引用原过程记录不一致')
 return source

def detail(db,ident,offset=0,limit=25):
 p=asset(db,ident);actions=[];problems=[]
 for r in db.execute('SELECT * FROM tooling_actions WHERE tool_id=? ORDER BY id',(ident,)):
  a=dict(r)
  try:
   payload=json.loads(a['payload']);ensure(isinstance(payload,dict) and payload['action']==a['action'] and a['action'] in ('verify','retire'));ensure(instant(a['created_at'])<=instant(now()));ensure(all(isinstance(payload.get(k),str) and payload[k].strip() for k in ('reference','evidence')));ensure(a['actor'] and (a['action']!='verify' or a['actor']!=p['created_by']));ensure((a['action']=='verify' and payload.get('occurred_at') is None) or (a['action']=='retire' and instant(p['baseline_at'])<=instant(payload['occurred_at'])<=instant(a['created_at'])));a['payload']=payload
  except (AssertionError,ValueError,TypeError,KeyError):a['payload']=None;problems.append({'usage_id':None,'reason':'原核对或停用动作暂不可解析'})
  actions.append(a)
 verified=any(a['action']=='verify' and a['payload'] for a in actions)
 if sum(a['action']=='verify' for a in actions)>1 or sum(a['action']=='retire' for a in actions)>1 or any(a['action']=='verify' for a in actions[next((i+1 for i,a in enumerate(actions) if a['action']=='retire'),len(actions)):]):problems.append({'usage_id':None,'reason':'原核对/停用顺序需核查'})
 retirement=next((a for a in reversed(actions) if a['action']=='retire' and a['payload']),None)
 try:retired_at=instant(retirement['payload']['occurred_at']) if retirement else None
 except (ValueError,TypeError,KeyError):retired_at=None;problems.append({'usage_id':None,'reason':'停用实际发生时间暂不可解析'})
 if p['status']=='verified' and not verified or p['status']=='retired' and not retirement or p['status']=='draft' and verified or p['status']!='retired' and retirement:problems.append({'usage_id':None,'reason':'登记状态与原核对/停用动作不一致'})
 rows=[];used=p['initial_count'];seen_refs=set();seen_events=set()
 for r in db.execute('SELECT u.*,v.usage_id AS void_id,v.evidence AS void_evidence,v.actor AS void_actor,v.created_at AS void_at FROM tooling_usages u LEFT JOIN tooling_usage_voids v ON v.usage_id=u.id WHERE u.tool_id=? ORDER BY u.occurred_at DESC,u.id DESC',(ident,)):
  row=dict(r);row['state']='void' if row['void_id'] is not None else 'registered';row['source']=None;row['source_sha256']=None
  if row['void_id'] is None:
   try:
    ensure(type(row['count']) is int and 1<=row['count']<=MAX)
    occurred=instant(row['occurred_at']);ensure(occurred>instant(p['baseline_at']) and occurred<=instant(now()) and (not retired_at or occurred<=retired_at))
    ensure(row['reference'] not in seen_refs);seen_refs.add(row['reference'])
    if row['source_event_id'] is not None:ensure(row['source_event_id'] not in seen_events);seen_events.add(row['source_event_id'])
    ensure(all(isinstance(row.get(k),str) and row[k].strip() for k in ('reference','evidence','actor')));ensure(row['equipment_id'] in EQUIPMENT and (not row['process_id'] or row['process_id'] in PROCESSES) and (not row['product_id'] or row['product_id'] in PRODUCTS));source=check_source(db,p,row)
    frozen=json.loads(row['source_snapshot'])
    if source!=frozen:raise ValueError('source changed')
    row['source']=source;row['source_sha256']=sha(source) if source else None;used+=row['count']
   except (AssertionError,ValueError,TypeError,KeyError,HTTPException):row['state']='unreadable';problems.append({'usage_id':row['id'],'reason':'次数、时间、适用范围、重复依据或原过程引用需核对'})
  else:
   try:
    ensure(row['void_actor'] and row['void_evidence'] and instant(row['void_at'])<=instant(now()));row['source']=json.loads(row['source_snapshot'])
   except (ValueError,TypeError):row['state']='unreadable';problems.append({'usage_id':row['id'],'reason':'原作废动作暂不可核对'})
  # Raw snapshot stays in server; return allowlisted pointers only.
  row.pop('source_snapshot',None);row.pop('void_id',None)
  source=row.pop('source');row['source_link']='/manufacturing?section=trace&serial='+quote(source['unit_id'],safe='')+'&event='+str(row['source_event_id']) if isinstance(source,dict) and isinstance(source.get('unit_id'),str) else None
  row['count']=str(row['count']) if type(row['count']) is int else None;rows.append(row)
 remaining=p['life_limit']-used if verified and not problems else None
 state='unreadable' if problems else 'unverified' if not verified else 'exhausted' if remaining<=0 else 'near_limit' if remaining<=p['warning_remaining'] else 'within_limit'
 return p|{'initial_count':str(p['initial_count']),'life_limit':str(p['life_limit']),'warning_remaining':str(p['warning_remaining']),
           'actions':actions,'verified':verified,'usages':rows[offset:offset+limit],'total_usages':len(rows),'offset':offset,'limit':limit,'has_more':offset+limit<len(rows),
           'analysis':{'registered_count':str(used) if not problems else None,'remaining':str(remaining) if remaining is not None else None,'state':state,'partial':bool(problems),'problems':problems,'valid_records':sum(r['state']=='registered' for r in rows)},
           'equipment_links':[{'id':eid,'name':EQUIPMENT[eid]['name'],'href':'/manufacturing?section=equipment&equipment='+eid} for eid in p['equipment_ids']],
           'process_links':[{'id':pid,'name':PROCESSES[pid]['name'],'href':'/manufacturing?section=processes&process='+pid} for pid in p['process_ids']],
           'replacements':[{'id':r['id'],'code':r['code']} for r in db.execute('SELECT id,code FROM tooling_assets WHERE previous_id=? ORDER BY id',(ident,))],
           'checked_at':now(),'basis':'累计=登记基线次数+全部未作废且可核对的人工使用次数。平台核对覆盖实物、适用范围、次数定义及寿命依据；使用记录本身仍为人工声明。寿命提示不是现场可用性、自动停机或允许继续使用的批准。未从产量/流水条数推算次数，补登记不等于执行现场作业。'}

def list_assets(db,q='',equipment='',state='',offset=0,limit=25):
 items=[];problems=[]
 for row in db.execute('SELECT id FROM tooling_assets ORDER BY id DESC'):
  try:d=detail(db,row['id'])
  except HTTPException:problems.append({'tool_id':row['id'],'reason':'原工装配置暂不可核对'});continue
  searchable=' '.join(str(d[k]) for k in ('id','code','title','physical_serial','model'))+' '+' '.join(l['name']+' '+l['id'] for l in d['equipment_links'])
  if q.casefold() not in searchable.casefold() or equipment and equipment not in d['equipment_ids']:continue
  if state and (d['status'] if state in ('draft','verified','retired') else d['analysis']['state'])!=state:continue
  items.append({k:d[k] for k in ('id','code','physical_serial','title','kind','status','revision','life_limit','initial_count','warning_remaining','count_definition','analysis','equipment_links','previous_id')})
 return {'items':items[offset:offset+limit],'total':len(items),'offset':offset,'limit':limit,'has_more':offset+limit<len(items),'problems':problems[:25],'partial':bool(problems),'checked_at':now(),'basis':'按登记原实物逐项核对；不同实物寿命不合计，不将参考限值或人工计数视为现场采集。'}
