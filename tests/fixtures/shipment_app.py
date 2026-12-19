"""Full registered delivery application; synthetic fresh temporary directory only."""
from pathlib import Path
import contextlib,io,json,os,sys
from uuid import uuid4
from datetime import datetime,timedelta,timezone

ROOT=Path(__file__).resolve().parents[2]
if Path.cwd() in (ROOT,ROOT/'backend') or (Path.cwd()/'data').exists():raise RuntimeError('fresh temporary cwd required')
(Path.cwd()/'data').mkdir();sys.path.insert(0,str(ROOT/'tests'))
os.environ['HM_AUTO_BACKUP_ENABLED']='0';os.environ['HM_BACKUP_ROOT']=str(Path.cwd()/'backups')
from test_shipments import ShipmentTests
from app.security import hash_password
from app.models.wms import WmsUser
from app.manufacturing.store import connection
from app.routers import manufacturing_customers,customer_portal
from app.database import get_db
from app.database_wms import get_wms_db

f=ShipmentTests();f.setUp();third=f.release('EXEC-003');replacement_packet=f.make_packet([third['id']],'SYN-REPLACEMENT-003');f.user(1)
f.f.f.app.include_router(manufacturing_customers.router,prefix='/m');f.f.f.app.include_router(customer_portal.router,prefix='/api/customer')
until=lambda days:(datetime.now(timezone.utc)+timedelta(days=days)).isoformat()
f.f.f.user.username='fixture-identity-author'
r=f.c.post('/m/customer-identities',json={'request_id':str(uuid4()),'username':'fixture-customer','display_name':'隔离客户联系人','company':'隔离客户','valid_until':until(30),'authorization_reference':'SYN-IDENTITY','evidence':'隔离浏览器验收身份，非正式客户','initial_password':'fixture-initial-customer-pass'});assert r.status_code==201,r.text;customer=r.json()
f.f.f.user.username='fixture-identity-peer'
r=f.c.post(f"/m/customer-identities/{customer['id']}/actions",json={'request_id':str(uuid4()),'revision':customer['revision'],'action':'activate','content_sha256':customer['content_sha256'],'authorization_reference':'SYN-IDENTITY-REVIEW','evidence':'隔离独立身份范围核对'});assert r.status_code==200,r.text
f.c.post('/api/customer/login',json={'username':'fixture-customer','password':'fixture-initial-customer-pass'})
csrf=f.c.get('/api/customer/me').json()['csrf']
r=f.c.post('/api/customer/password',headers={'X-Customer-CSRF':csrf},json={'old_password':'fixture-initial-customer-pass','new_password':'fixture-customer-private-pass'});assert r.status_code==200,r.text
def grant(packet):
 f.f.f.user.username='fixture-grant-author'
 r=f.c.post('/m/customer-publications',json={'request_id':str(uuid4()),'customer_id':customer['id'],'package_id':packet['id'],'shipment_tracking':True,'valid_until':until(10),'authorization_reference':'SYN-TRACKING-GRANT','evidence':'隔离明确客户资料及逐件物流范围'});assert r.status_code==201,r.text;g=r.json()
 f.f.f.user.username='fixture-grant-peer'
 r=f.c.post(f"/m/customer-publications/{g['id']}/actions",json={'request_id':str(uuid4()),'revision':g['revision'],'action':'publish','content_sha256':g['content_sha256'],'authorization_reference':'SYN-TRACKING-REVIEW','evidence':'隔离独立核对客户资料与逐件物流范围'});assert r.status_code==200,r.text
 return r.json()
original_grant=grant(f.packet);replacement_grant=grant(replacement_packet)
with f.f.f.wms_session() as db:
 for ident,password,label in ((1,'fixture-only-ship-owner','隔离装箱操作员'),(2,'fixture-only-ship-review','隔离独立核对员'),(3,'fixture-only-ship-third','隔离第三核对员')):
  user=db.get(WmsUser,ident);user.password_hash=hash_password(password)
 db.commit()
f.user(1)
with contextlib.redirect_stdout(io.StringIO()):from app.main import app
app.dependency_overrides[get_db]=f.f.f.app.dependency_overrides[get_db]
app.dependency_overrides[get_wms_db]=f.f.f.app.dependency_overrides[get_wms_db]
from fastapi.responses import JSONResponse
@app.middleware('http')
async def failures(request,call_next):
 if request.url.path.startswith('/api/shipments') and request.method=='GET' and (Path.cwd()/'fail-shipping').exists():
  return JSONResponse({'detail':'隔离验收：逐件交付原依据暂不可读取'},status_code=503,headers={'Cache-Control':'no-store'})
 response=await call_next(request)
 if request.url.path.startswith('/api/shipments') and request.method=='POST' and not request.url.path.endswith('/preview') and response.status_code<300 and (Path.cwd()/'lost-shipping').exists():
  (Path.cwd()/'lost-shipping').unlink();return JSONResponse({'detail':'隔离验收：提交后响应丢失，请查询原请求'},status_code=503,headers={'Cache-Control':'no-store'})
 return response
metadata={'paths':{'erp':f.f.f.erp_engine.url.database,'wms':f.f.f.wms_engine.url.database,'manufacturing':os.environ['HM_MANUFACTURING_DB']},'original_packet':f.packet['id'],'replacement_packet':replacement_packet['id'],'original_public_id':original_grant['public_id'],'replacement_public_id':replacement_grant['public_id'],'dispatch_link':f.link}
(Path.cwd()/'fixture-paths.json').write_text(json.dumps(metadata))


def registered_test():
 from fastapi.testclient import TestClient
 from sqlalchemy import create_engine
 from sqlalchemy.orm import Session
 from app.manufacturing.recovery import inventory,make_backup,restore_clone
 client=TestClient(app)
 def login(username,password):
  r=client.post('/api/wms/auth/login',json={'username':username,'password':password});assert r.status_code==200,r.text
  return {'Authorization':'Bearer '+r.json()['token']}
 owner=login('test-engineer','fixture-only-ship-owner')|{'X-HM-Actor-ID':'1'};peer=login('ship-review','fixture-only-ship-review')|{'X-HM-Actor-ID':'2'}
 def get(path,headers=owner):
  r=client.get(path,headers=headers);assert r.status_code==200,r.text;assert r.headers['cache-control']=='no-store';return r.json()
 def post(path,body,headers=owner,code=200):
  r=client.post(path,json=body,headers=headers);assert r.status_code==code,r.text;return r.json()
 def create(plan):
  p=post('/api/shipments/preview',plan);body=plan|{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint']}
  return post('/api/shipments',body,code=201),body
 def action(ident,kind,headers=owner,**fields):
  d=get('/api/shipments/'+str(ident),headers)
  return post(f'/api/shipments/{ident}/actions',{'request_key':str(uuid4()),'expected_fingerprint':d['expected_fingerprint'],'action':kind,'reference':'SYN-'+str(uuid4()),'evidence':'隔离注册API完整实物凭证',**fields},headers)
 assert post('/api/shipments/scan',{'purpose':'pack','code':'EXEC-001','order_id':1,'package_id':f.packet['id']})['item']['id']=='EXEC-001'
 original,body=create(f.plan());ident=original['id'];original_code=get(f'/api/shipments/{ident}/label')['code'];action(ident,'seal',peer);action(ident,'ship',carrier='隔离承运方',tracking_number='SYN-ORIGINAL-TRACK')
 action(ident,'receive',peer,serials=['EXEC-001'],received_by='隔离客户签收人')
 incident=action(ident,'report_exception',serials=['EXEC-002'],reason_type='lost')['event_id']
 approval=action(ident,'approve_replacement',peer,incident_id=incident)['event_id']
 f.user(1);f.dispatch(2)
 replacement,_=create(f.plan(mode='replacement',dispatch_id=2,dispatch_link_id=None,package_id=replacement_packet['id'],box_number='SYN-REGISTERED-REPLACEMENT',items=[{'serial':'EXEC-003','origin_box_id':ident,'origin_serial':'EXEC-002','authorization_id':approval}]))
 action(replacement['id'],'seal',peer);action(replacement['id'],'ship',carrier='隔离承运方',tracking_number='SYN-REPLACEMENT-TRACK')
 action(replacement['id'],'receive',peer,serials=['EXEC-003'],received_by='隔离客户签收人')
 assert post('/api/shipments',body,code=201)['replayed']
 assert client.get('/api/shipments').status_code==401
 assert client.post('/api/shipments/scan',json={'purpose':'locate','code':original_code}).status_code==401
 assert client.get(f'/api/shipments/{ident}/label').status_code==401
 assert client.get('/api/customer/documents/'+original_grant['public_id']+'/shipments',headers=owner).status_code==401
 customer_client=TestClient(app)
 r=customer_client.post('/api/customer/login',json={'username':'fixture-customer','password':'fixture-customer-private-pass'});assert r.status_code==200,r.text
 r=customer_client.get('/api/customer/documents/'+original_grant['public_id']+'/shipments');assert r.status_code==200,r.text
 assert {i['serial'] for i in r.json()['items']}=={'EXEC-001','EXEC-002'} and 'EXEC-003' not in r.text
 assert next(i for i in r.json()['items'] if i['serial']=='EXEC-002')['replacement_shipped']
 assert customer_client.get('/api/shipments').status_code==401
 assert customer_client.get('/api/customer/documents/'+replacement_grant['public_id']+'/shipments').json()['items'][0]['state']=='received'
 paths={n:Path(p) for n,p in metadata['paths'].items()};before={n:inventory(p) for n,p in paths.items()};bundle=make_backup(paths,Path.cwd()/'proof-backups');clone=Path.cwd()/'restored';restore_clone(bundle,clone)
 engines={n:create_engine('sqlite:///'+str(clone/(n+'.db'))) for n in ('erp','wms')}
 def erp():
  with Session(engines['erp']) as db:yield db
 def wms():
  with Session(engines['wms']) as db:yield db
 app.dependency_overrides[get_db]=erp;app.dependency_overrides[get_wms_db]=wms;old=os.environ['HM_MANUFACTURING_DB'];os.environ['HM_MANUFACTURING_DB']=str(clone/'manufacturing.db')
 try:
  assert get('/api/shipments/'+str(replacement['id']))['phase']=='delivered'
  assert get(f'/api/shipments/{ident}/label')['code']==original_code
  assert post('/api/shipments/scan',{'purpose':'locate','code':original_code})['box']['id']==ident
  assert post('/api/shipments',body,code=201)['replayed']
  assert customer_client.get('/api/customer/documents/'+original_grant['public_id']+'/shipments').status_code==200
  assert all(inventory(clone/(n+'.db'))==v and inventory(paths[n])==v for n,v in before.items())
 finally:
  os.environ['HM_MANUFACTURING_DB']=old
  for engine in engines.values():engine.dispose()
 return {'registered_chain':True,'independent_seal':True,'partial_receipt':True,'new_outbound_replacement':True,'customer_scope_isolated':True,'employee_customer_realms_separate':True,'restored_api':True,'restored_replay_no_rebook':True,'stable_box_label_after_restore':True,'exact_scan_authenticated':True}

if __name__=='__main__':
 try:
  if len(sys.argv)>1 and sys.argv[1]=='serve':
   import uvicorn
   uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
  else:print(json.dumps(registered_test()))
 finally:f.tearDown()
