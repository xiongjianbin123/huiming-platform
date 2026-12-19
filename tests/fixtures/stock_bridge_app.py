"""Only temporary synthetic databases. API, recovery and optional browser service."""
import os,sys,json
from pathlib import Path
from uuid import uuid4
os.environ['HM_STOCK_BRIDGE_ENABLED']='0'
import order_flow_app as fixture
base=fixture.base
from app.models.wms import WmsProduct,WmsWarehouse,WmsInventory
from app.models.purchase_receipt import PurchaseReceipt
with base.WmsSessionLocal() as db:
 db.add_all([WmsProduct(id=1,sku='SYN-M',name='合成原料',unit='个',enable_serial=False),WmsProduct(id=2,sku='SYN-P',name='合成成品',unit='个',enable_serial=False),WmsWarehouse(id=1,code='SYN-B',name='合成原料仓',is_active=True),WmsWarehouse(id=2,code='SYN-F',name='合成成品仓',is_active=True),WmsInventory(id=1,product_id=1,warehouse_id=1,quantity=10),WmsInventory(id=2,product_id=2,warehouse_id=2,quantity=5)]);db.commit()
with base.SessionLocal() as db:
 db.add(PurchaseReceipt(id=2,采购入库单号='SYN-BRIDGE-PO',物料编码='SYN-M',收货数量=3,合格数量=3,不合格数量=0,单据状态='已审核'));db.commit()
from fastapi.responses import JSONResponse
@base.app.middleware('http')
async def failures(request,call_next):
 if request.method=='GET' and 'stock-bridge' in request.url.path and Path('bridge-fail-read').exists():return JSONResponse({'detail':'合成测试读取失败'},status_code=503)
 response=await call_next(request)
 if request.method=='POST' and 'stock-bridge' in request.url.path and response.status_code==200 and Path('bridge-lost-response').exists():return JSONResponse({'detail':'合成测试提交后响应丢失'},status_code=503)
 return response

def tests():
 from fastapi.testclient import TestClient
 from app.manufacturing.recovery import inventory,make_backup,restore_clone
 from app.database import get_db
 from app.database_wms import get_wms_db
 from sqlalchemy import create_engine
 from sqlalchemy.orm import Session
 c=TestClient(base.app)
 def login(u):
  r=c.post('/api/wms/auth/login',json={'username':'fixture-'+u,'password':'fixture-only-'+u});assert r.status_code==200
  return {'Authorization':'Bearer '+r.json()['token'],'X-HM-Actor-ID':str(r.json()['user']['id'])}
 o,r=login('issue'),login('review')
 def get(path,who=o):
  x=c.get(path,headers=who);assert x.status_code==200,x.text;return x.json()
 def post(path,body,who=o,code=200):
  x=c.post(path,json=body,headers=who);assert x.status_code==code,x.text;return x.json()
 for path in ['/api/stock-bridge/operations','/api/stock-bridge','/api/stock-bridge/positions?side=erp','/api/stock-bridge/preview?erp_ids=2&wms_id=1']:
  x=c.get(path);assert x.status_code==401 and x.headers['cache-control']=='no-store'
 for ids,wid in [([2],1),([4],2)]:
  p=get(f'/api/stock-bridge/preview?erp_ids={ids[0]}&wms_id={wid}');body={'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint'],'kind':'mapping','erp_ids':ids,'wms_id':wid,'mapping_id':None,'evidence':'合成独立测试两系统对应关系依据','confirmed':True}
  ident=post('/api/stock-bridge',body)['id'];assert post('/api/stock-bridge',body)['replayed']
  v=get(f'/api/stock-bridge/{ident}',r);act={'request_key':str(uuid4()),'expected_fingerprint':v['expected_fingerprint'],'action':'approve','evidence':'合成独立核对仓库物料数量'}
  post(f'/api/stock-bridge/{ident}/review',act,r);assert post(f'/api/stock-bridge/{ident}/review',act,r)['replayed']
 # Original actual APIs generate all forward/reverse material movements.
 assert all(fixture.tests().values())
 assert post('/api/stock-bridge/1/sync',{})['applied']==5
 assert post('/api/stock-bridge/2/sync',{})['applied']==1
 assert get('/api/stock-bridge/1')['status']=={'state':'consistent','pending':0,'reason':'两账与原回执一致','erp':7,'wms':7,'available':5,'frozen':2}
 p=get('/api/purchase-receipts/2/stock-preview');post('/api/purchase-receipts/2/confirm',{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint'],'allocations':[{'inventory_id':2,'quantity':'3'}],'unit_confirmed':True,'evidence':'合成采购入库原数量依据'})
 p=get('/api/material-requisitions/1/issue-preview');post('/api/material-requisitions/1/issue',{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint'],'allocations':[{'inventory_id':2,'quantity':'5'}],'unit_confirmed':True})
 p=get('/api/material-requisitions/1/return-preview');post('/api/material-requisitions/1/return',{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint'],'document_number':'SYN-BRIDGE-RETURN','allocations':[{'inventory_id':2,'quantity':'2'}],'frozen_confirmed':True,'evidence':'合成生产退料实际收货凭据'})
 assert post('/api/stock-bridge/1/sync',{})['applied']==3
 state=get('/api/stock-bridge/1')['status'];assert (state['erp'],state['wms'],state['available'],state['frozen'])==(7,7,3,4)
 assert post('/api/stock-bridge/1/sync',{})['applied']==0
 assert get('/api/stock-bridge/operations')['counts']['consistent']==2
 assert get('/api/stock-bridge/operations?q=合成原料&state=consistent')['total']==1
 assert get('/api/stock-bridge/operations')['runtime']['state']=='unknown'
 assert c.get('/api/stock-bridge/operations?state=invalid',headers=o).status_code==422
 native=post('/api/wms/inbound/',{'remark':'合成重复入库拦截测试'})
 post(f"/api/wms/inbound/{native['id']}/items",{'product_id':1,'warehouse_id':1,'quantity':3},code=409)
 assert get(f"/api/wms/inbound/{native['id']}")['items']==[]
 assert get('/api/stock-bridge/1')['status']==state
 # WMS native receiver must not book the same linked material again.
 from app.manufacturing.stock_bridge import guard
 from fastapi import HTTPException
 with base.WmsSessionLocal() as db:
  try:guard(db,1,1)
  except HTTPException as e:assert e.status_code==409
  else:raise AssertionError('duplicate native booking not blocked')
 paths={n:Path.cwd()/'data'/f'{n}.db' for n in ('erp','wms','manufacturing')};before={n:inventory(p) for n,p in paths.items()};bundle=make_backup(paths,Path.cwd()/'bridge-backups');clone=Path.cwd()/'bridge-restored';restore_clone(bundle,clone)
 engines=[create_engine('sqlite:///'+str(clone/f'{n}.db')) for n in ('erp','wms')]
 def erp():
  with Session(engines[0]) as db:yield db
 def wms():
  with Session(engines[1]) as db:yield db
 base.app.dependency_overrides[get_db]=erp;base.app.dependency_overrides[get_wms_db]=wms;original=os.environ['HM_MANUFACTURING_DB'];os.environ['HM_MANUFACTURING_DB']=str(clone/'manufacturing.db')
 try:
  assert get('/api/stock-bridge/operations')['counts']['consistent']==2
  assert post('/api/stock-bridge/1/sync',{})['applied']==0
  assert get('/api/stock-bridge/1')['status']==state
  assert all(inventory(clone/f'{n}.db')==before[n] for n in paths)
 finally:base.app.dependency_overrides.clear();os.environ['HM_MANUFACTURING_DB']=original
 return {'registered_receivers':True,'purchase_issue_return_dispatch_reverse':True,'exact_once':True,'three_balances':True,'restored_no_replay':True}
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='serve':
  print(json.dumps(tests()),flush=True)
  os.environ['HM_STOCK_BRIDGE_ENABLED']='1'
  import uvicorn
  uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
 else:print(json.dumps(tests()))
