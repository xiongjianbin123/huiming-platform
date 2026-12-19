"""Original environmental evidence, frozen criteria and independent review; no controls."""
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
import json
from fastapi import HTTPException
from app.manufacturing.store import CATALOG,now
from app.manufacturing.routes import encoded,fingerprint
from app.manufacturing.environment_models import EnvironmentPoint,EnvironmentObservation,EnvironmentAction,physical
from app.routers.manufacturing_engineering import EVIDENCE,source_state

FIXED_UUID='00000000-0000-0000-0000-000000000001'
ZONES={r['id']:r for r in CATALOG['zones']};EQUIPMENT={r['id']:r for r in CATALOG['equipment']};PROCESSES={r['id']:r for r in CATALOG['processes']}
METRICS={'temperature':('温度','°C'),'humidity':('相对湿度','%RH'),'wrist_resistance':('腕带系统电阻','Ω'),'surface_resistance':('工作台对地电阻','Ω'),'floor_resistance':('地面对地电阻','Ω'),'ground_resistance':('接地连接电阻','Ω')}
BEIJING=ZoneInfo('Asia/Shanghai')

def fail(message='原环境记录、指纹或核对历史不可核查，请重新读取原记录'):raise HTTPException(409,message)
def instant(v):
 d=datetime.fromisoformat(v)
 if d.tzinfo is None or d.utcoffset() is None or d>datetime.fromisoformat(now()):raise ValueError('time')
 return d
def named(v):
 if not isinstance(v,str) or not v.strip():raise ValueError('name')
 return v
def fields(payload,model,extras=None):
 f=json.loads(payload) if isinstance(payload,str) else payload
 normalized=model.model_validate(f|{'request_id':FIXED_UUID}|(extras or {})).model_dump(mode='json',exclude={'request_id'}|set(extras or {}))
 if normalized!=f:raise ValueError('canonical fields')
 return f
def topology(f):
 if f['zone_id'] not in ZONES:raise ValueError('zone')
 e=EQUIPMENT.get(f['equipment_id']);p=f['process_id']
 if f['equipment_id'] and (e is None or e['zoneId']!=f['zone_id']):raise ValueError('equipment/zone')
 if p and (p not in PROCESSES or e and e.get('sopId')!=p or not e and not any(x['zoneId']==f['zone_id'] and x.get('sopId')==p for x in EQUIPMENT.values())):raise ValueError('process')
def source(f):
 if not f['document_id']:return {'state':'reference_only','document':None,'current':True}
 d=next((x for x in EVIDENCE['documents'] if x['id']==f['document_id']),None)
 if not d or d['sha256']!=f['document_sha256']:return {'state':'changed','document':None,'current':False}
 state=source_state(d)
 return {'state':state,'document':{'id':d['id'],'filename':d['filename'],'sha256':d['sha256']},'current':state=='available'}
def snapshot(p):return {k:p[k] for k in ('id','fields','content_sha256','created_by','created_at')}
def check_snapshot(s):
 if set(s)!=set(('id','fields','content_sha256','created_by','created_at')):raise ValueError('snapshot fields')
 f=fields(s['fields'],EnvironmentPoint);topology(f);named(s['created_by']);instant(s['created_at'])
 if type(s['id']) is not int or s['id']<1 or fingerprint({k:s[k] for k in ('id','fields','created_by','created_at')})!=s['content_sha256']:raise ValueError('snapshot')
 return s
def history(db,item,point):
 table='environment_point_actions' if point else 'environment_observation_actions';fk='point_id' if point else 'observation_id'
 transitions={'approve':(('draft',),'active'),'retire':(('draft','active'),'retired')} if point else {'review':(('pending',),'reviewed'),'void':(('pending','reviewed'),'voided')}
 state='draft' if point else 'pending';last=instant(item['created_at']);actions=[]
 for row in db.execute(f'SELECT * FROM {table} WHERE {fk}=? ORDER BY id',(item['id'],)):
  a=dict(row);f=fields(a['payload'],EnvironmentAction,{'revision':0});named(a['actor']);at=instant(a['created_at'])
  if at<last or f['content_sha256']!=item['content_sha256'] or f['action'] not in transitions:raise ValueError('action')
  allowed,after=transitions[f['action']]
  if state not in allowed or f['action'] in ('approve','review') and a['actor']==item['created_by']:raise ValueError('independence')
  a['fields']=f;actions.append(a);state=after;last=at
 if type(item['revision']) is not int or len(actions)!=item['revision'] or state!=item['status']:raise ValueError('status')
 return actions
def row(db,table,ident):
 r=db.execute(f'SELECT * FROM {table} WHERE id=?',(ident,)).fetchone()
 if r is None:raise HTTPException(404,'环境原记录不存在')
 out=dict(r);named(out['created_by']);instant(out['created_at'])
 if type(out['id']) is not int or out['id']<1:raise ValueError('id')
 return out
def point(db,ident):
 try:
  p=row(db,'environment_points',ident);p['fields']=fields(p['payload'],EnvironmentPoint);topology(p['fields'])
  if p['code']!=p['fields']['code'] or fingerprint({k:p[k] for k in ('id','fields','created_by','created_at')})!=p['content_sha256']:raise ValueError('point fingerprint')
  p['actions']=history(db,p,True);p['source']=source(p['fields']);p['metric_label'],p['unit']=METRICS[p['fields']['metric']]
  return p
 except (ValueError,TypeError,KeyError,OverflowError):fail()
def observation(db,ident,p=None):
 try:
  r=row(db,'environment_observations',ident);r['fields']=fields(r['payload'],EnvironmentObservation,{'point_revision':0})
  s=check_snapshot(json.loads(r['point_snapshot']));r['point']=s;f=r['fields'];physical(s['fields']['metric'],f['value'])
  if s['id']!=r['point_id'] or f['point_id']!=r['point_id'] or f['point_sha256']!=s['content_sha256']:raise ValueError('association')
  if instant(r['created_at'])<instant(s['created_at']) or instant(f['observed_at'])>instant(r['created_at']):raise ValueError('chronology')
  if fingerprint({'id':r['id'],'fields':f,'point':s,'created_by':r['created_by'],'created_at':r['created_at']})!=r['content_sha256']:raise ValueError('observation fingerprint')
  r['actions']=history(db,r,False);p=p or point(db,r['point_id']);r['source_current']=snapshot(p)==s and p['source']['current']
  r['assessment']=assessment(p,r);r['original_assessment']=None
  if any(a['fields']['action']=='review' for a in r['actions']):
   original={'fields':s['fields'],'status':'active','source':{'current':True}}
   if readiness(original,instant(f['observed_at'])) or f['origin']=='simulation' or f['origin']=='import' and f['quality']!='good':raise ValueError('review preparation')
   r['original_assessment']=limit_result(s['fields'],f['value'])
  r['metric_label'],r['unit']=METRICS[s['fields']['metric']]
  return r
 except (ValueError,TypeError,KeyError,OverflowError):fail()
def readiness(p,at):
 f=p['fields'];day=at.astimezone(BEIJING).date().isoformat()
 if not p['source']['current']:return 'source_changed'
 if p['status']!='active':return 'point_unverified' if p['status']=='draft' else 'retired'
 if f['lower'] is None and f['upper'] is None or not f['criterion_reference'] or not f['criterion_version'] or not f['valid_from'] or not f['valid_until']:return 'criteria_unknown'
 if day<f['valid_from'] or day>f['valid_until']:return 'criteria_outside_date'
 if not f['calibration_reference'] or not f['calibration_until']:return 'calibration_unknown'
 if day>f['calibration_until']:return 'calibration_expired'
 return ''
def limit_result(cfg,value):
 value=Decimal(value)
 inside=(cfg['lower'] is None or value>=Decimal(cfg['lower'])) and (cfg['upper'] is None or value<=Decimal(cfg['upper']))
 return {'state':'within_limits' if inside else 'outside_limits','within_registered_limits':inside}
def assessment(p,r):
 f=r['fields'];at=instant(f['observed_at']);reason=readiness(p,at)
 approved=next((a for a in p['actions'] if a['fields']['action']=='approve'),None)
 if not r['source_current']:reason='source_changed'
 elif f['origin']=='simulation':reason='simulation'
 elif f['origin']=='import' and f['quality']!='good':reason='source_quality'
 elif r['status']=='voided':reason='voided'
 elif reason:pass
 elif approved and instant(approved['created_at'])>at:reason='point_review_after_observation'
 elif r['status']!='reviewed':reason='pending_review'
 if reason:return {'state':reason,'within_registered_limits':None}
 return limit_result(r['point']['fields'],f['value'])
def current(p,records,origin,partial,checked):
 if partial:return {'state':'unreadable','observation_id':None,'value':None,'observed_at':None,'expires_at':None}
 candidates=[r for r in records if r['fields']['origin']==origin]
 if not candidates:return {'state':'no_record','observation_id':None,'value':None,'observed_at':None,'expires_at':None}
 latest=max(candidates,key=lambda r:(instant(r['fields']['observed_at']),r['id']));f=latest['fields'];at=instant(f['observed_at']);expiry=at+timedelta(minutes=p['fields']['max_age_minutes'])
 state=latest['assessment']['state'];valid=[r for r in candidates if r['status']!='voided']
 if len([r for r in valid if instant(r['fields']['observed_at'])==at])>1:state='time_conflict'
 elif origin!='simulation':state=readiness(p,checked) or state
 if state in ('within_limits','outside_limits') and checked>=expiry:state='expired'
 return {'state':state,'observation_id':latest['id'],'value':f['value'] if state in ('within_limits','outside_limits') else None,'observed_at':f['observed_at'],'expires_at':expiry.isoformat(),'raw_state':latest['assessment']['state']}
def detail(db,ident,origin='manual',offset=0,limit=25):
 p=point(db,ident);records=[];problems=[];checked=instant(now())
 rows=db.execute('SELECT id FROM environment_observations WHERE point_id=? ORDER BY id',(ident,)).fetchall()
 for row_value in rows:
  try:records.append(observation(db,row_value['id'],p))
  except HTTPException:problems.append({'id':row_value['id'],'reason':'原测量或动作不可核对，当前值未回退旧记录'})
 visible=sorted([r for r in records if r['fields']['origin']==origin],key=lambda r:(instant(r['fields']['observed_at']),r['id']),reverse=True)
 p['current']={name:current(p,records,name,bool(problems),checked) for name in ('manual','import','simulation')}
 return p|{'observations':visible[offset:offset+limit],'total_observations':len(rows),'filtered_observations':len(visible),'origin':origin,'offset':offset,'limit':limit,'has_more':offset+limit<len(visible),
           'history_outside_limits':sum(r['original_assessment'] is not None and r['original_assessment']['state']=='outside_limits' for r in records),'history_pending':sum(r['status']=='pending' and r['fields']['origin']!='simulation' for r in records),
           'partial':bool(problems),'problems':problems[:25],'problems_total':len(problems),'checked_at':checked.isoformat()}
def listing(db,q='',zone='',metric='',offset=0,limit=25):
 items=[];problems=[]
 for r in db.execute('SELECT id FROM environment_points ORDER BY id DESC'):
  try:
   p=detail(db,r['id'],limit=1);f=p['fields'];search=' '.join(str(v) for v in f.values())+' '+ZONES[f['zone_id']]['name']+' '+p['metric_label']
   if (not zone or f['zone_id']==zone) and (not metric or f['metric']==metric) and all(t in search.casefold() for t in q.casefold().split()):items.append({k:p[k] for k in ('id','fields','status','revision','content_sha256','metric_label','unit','current','total_observations','partial','problems_total')})
  except HTTPException:problems.append({'id':r['id'],'reason':'点位原身份、配置或核对历史不可读取'})
 return {'items':items[offset:offset+limit],'total':len(items),'offset':offset,'limit':limit,'has_more':offset+limit<len(items),'partial':bool(problems) or any(p['partial'] for p in items),'problems':problems[:25],'problems_total':len(problems),'checked_at':now(),'connection':'awaiting_field_collector','metrics':[{'id':k,'name':v[0],'unit':v[1]} for k,v in METRICS.items()]}
