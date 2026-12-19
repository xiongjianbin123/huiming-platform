from typing import Annotated,Literal
from fastapi import APIRouter,Depends,HTTPException,Path,Query
from app.deps_wms_auth import get_current_wms_admin
from app.models.wms import WmsUser
from app.manufacturing.store import connection,audit,now
from app.manufacturing.routes import encoded,fingerprint
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing.environment_models import EnvironmentPoint,EnvironmentObservation,EnvironmentAction,physical
from app.manufacturing import environment as m

router=APIRouter(route_class=PrivateRoute);Ident=Annotated[int,Path(ge=1,le=2**63-1)]
def previous(db,table,request,actor,payload,fk=None,ident=None):
 r=db.execute(f'SELECT * FROM {table} WHERE request_id=?',(str(request),)).fetchone()
 if r and (r['created_by' if fk is None else 'actor']!=actor or r['payload']!=encoded(payload) or fk and r[fk]!=ident):raise HTTPException(409,'提交编号已用于另一项环境原记录')
 return r
def changed(item,revision,sha):
 if item['revision']!=revision or item['content_sha256']!=sha:raise HTTPException(409,'原记录已更新；请读取最新记录后核查，保留原输入')

@router.get('/environment/points')
def listing(q:str=Query('',max_length=120),zone:str='',metric:str='',offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),user:WmsUser=Depends(get_current_wms_admin)):
 if zone and zone not in m.ZONES or metric and metric not in m.METRICS or len(q.split())>16:raise HTTPException(422,'请核对区域、指标及关键词范围')
 with connection() as db:
  db.execute('BEGIN');return m.listing(db,q,zone,metric,offset,limit)|{'viewer_username':user.username}

@router.get('/environment/points/{ident}')
def detail(ident:Ident,origin:Literal['manual','import','simulation']='manual',offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),user:WmsUser=Depends(get_current_wms_admin)):
 with connection() as db:
  db.execute('BEGIN');return m.detail(db,ident,origin,offset,limit)|{'viewer_username':user.username}

@router.get('/environment/observations/{ident}')
def original_observation(ident:Ident,user:WmsUser=Depends(get_current_wms_admin)):
 with connection() as db:
  db.execute('BEGIN');return m.observation(db,ident)|{'viewer_username':user.username}

@router.post('/environment/points',status_code=201)
def create_point(body:EnvironmentPoint,user:WmsUser=Depends(get_current_wms_admin)):
 f=body.model_dump(mode='json',exclude={'request_id'})
 try:m.topology(f)
 except ValueError:raise HTTPException(422,'点位区域、设备与工序需对应三维基地同一位置关系') from None
 if not m.source(f)['current']:raise HTTPException(409,'关联工程原件不可核对，请先核查原版本')
 with connection() as db:
  db.execute('BEGIN IMMEDIATE');old=previous(db,'environment_points',body.request_id,user.username,f)
  if old:return m.detail(db,old['id'])
  if db.execute('SELECT 1 FROM environment_points WHERE code=?',(body.code,)).fetchone():raise HTTPException(409,'点位编号已登记；更换仪表或限值需新版本编号')
  at=now();ident=db.execute('INSERT INTO environment_points(request_id,code,payload,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?)',(str(body.request_id),body.code,encoded(f),'',user.username,at)).lastrowid
  sha=fingerprint({'id':ident,'fields':f,'created_by':user.username,'created_at':at});db.execute('UPDATE environment_points SET content_sha256=? WHERE id=?',(sha,ident))
  audit(db,'environment_point',ident,'environment_point_create',{'content_sha256':sha},user.username);return m.detail(db,ident)

@router.post('/environment/points/{ident}/actions')
def point_action(ident:Ident,body:EnvironmentAction,user:WmsUser=Depends(get_current_wms_admin)):
 f=body.model_dump(mode='json',exclude={'request_id','revision'})
 with connection() as db:
  db.execute('BEGIN IMMEDIATE');p=m.point(db,ident);old=previous(db,'environment_point_actions',body.request_id,user.username,f,'point_id',ident)
  if old:return m.detail(db,ident)
  changed(p,body.revision,body.content_sha256)
  if body.action=='approve':
   if p['status']!='draft' or p['created_by']==user.username:raise HTTPException(409,'草案需由不同于登记人的管理员核对')
   cfg=p['fields'];ready=m.readiness(p|{'status':'active'},m.instant(now()))
   if ready or len(cfg['criterion_reference'])<4 or len(cfg['criterion_version'])<2 or len(cfg['calibration_reference'])<4:raise HTTPException(409,'限值、版本、适用日期、当前校准依据及原件需完整核对后启用')
   after='active'
  elif body.action=='retire' and p['status']!='retired':after='retired'
  else:raise HTTPException(409,'当前点位状态不允许这项动作')
  db.execute('INSERT INTO environment_point_actions(request_id,point_id,payload,actor,created_at) VALUES (?,?,?,?,?)',(str(body.request_id),ident,encoded(f),user.username,now()))
  db.execute('UPDATE environment_points SET status=?,revision=revision+1 WHERE id=?',(after,ident));audit(db,'environment_point',ident,'environment_point_'+body.action,{'content_sha256':p['content_sha256']},user.username)
  return m.detail(db,ident)

@router.post('/environment/observations',status_code=201)
def create_observation(body:EnvironmentObservation,user:WmsUser=Depends(get_current_wms_admin)):
 f=body.model_dump(mode='json',exclude={'request_id','point_revision'})
 with connection() as db:
  db.execute('BEGIN IMMEDIATE');p=m.point(db,body.point_id);old=previous(db,'environment_observations',body.request_id,user.username,f)
  if old:return m.detail(db,body.point_id,body.origin)
  changed(p,body.point_revision,body.point_sha256)
  if p['status']=='retired' or not p['source']['current']:raise HTTPException(409,'点位已停用或原依据变化，请核查原记录')
  try:physical(p['fields']['metric'],body.value)
  except ValueError:raise HTTPException(422,'原值超出该指标物理范围') from None
  for row in db.execute('SELECT id FROM environment_observations WHERE point_id=?',(body.point_id,)):
   r=m.observation(db,row['id'],p);old_fields=r['fields']
   if old_fields['origin']==body.origin and (body.origin=='import' and old_fields['external_reference']==body.external_reference or r['status']!='voided' and old_fields['observed_at']==f['observed_at']):raise HTTPException(409,'同一来源原报文或有效发生时刻已登记；错误原记录需作废后另登记更正依据')
  at=now();s=m.snapshot(p);ident=db.execute('INSERT INTO environment_observations(request_id,point_id,payload,point_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?)',(str(body.request_id),body.point_id,encoded(f),encoded(s),'',user.username,at)).lastrowid
  sha=fingerprint({'id':ident,'fields':f,'point':s,'created_by':user.username,'created_at':at});db.execute('UPDATE environment_observations SET content_sha256=? WHERE id=?',(sha,ident))
  audit(db,'environment_observation',ident,'environment_observation_create',{'content_sha256':sha,'point_id':body.point_id},user.username);return m.detail(db,body.point_id,body.origin)

@router.post('/environment/observations/{ident}/actions')
def observation_action(ident:Ident,body:EnvironmentAction,user:WmsUser=Depends(get_current_wms_admin)):
 f=body.model_dump(mode='json',exclude={'request_id','revision'})
 with connection() as db:
  db.execute('BEGIN IMMEDIATE');r=m.observation(db,ident);old=previous(db,'environment_observation_actions',body.request_id,user.username,f,'observation_id',ident)
  if old:return m.detail(db,r['point_id'],r['fields']['origin'])
  changed(r,body.revision,body.content_sha256)
  if body.action=='review':
   if r['status']!='pending' or r['created_by']==user.username or r['assessment']['state']!='pending_review':raise HTTPException(409,'需另一管理员核对当前适用、原质量、校准及发生时间；演示和依据缺项不能核对为生产条件')
   after='reviewed'
  elif body.action=='void' and r['status']!='voided':after='voided'
  else:raise HTTPException(409,'当前测量状态不允许这项动作')
  db.execute('INSERT INTO environment_observation_actions(request_id,observation_id,payload,actor,created_at) VALUES (?,?,?,?,?)',(str(body.request_id),ident,encoded(f),user.username,now()))
  db.execute('UPDATE environment_observations SET status=?,revision=revision+1 WHERE id=?',(after,ident));audit(db,'environment_observation',ident,'environment_observation_'+body.action,{'content_sha256':r['content_sha256']},user.username)
  return m.detail(db,r['point_id'],r['fields']['origin'])
