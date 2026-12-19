"""Full registered order chain and logistics, synthetic temporary databases only."""
import sys,json,os
from pathlib import Path
from uuid import uuid4
import inventory_disposition_app as fixture
base=fixture.base
from app.models.forecast import Forecast
from app.models.purchase_request import PurchaseRequest
from app.models.purchase_receipt import PurchaseReceipt
from app.models.dispatch import Dispatch
with base.SessionLocal() as db:
 db.add_all([Forecast(id=1,单据编号='SYN-SALES-001',物料编码='SYN-P',数量=5,单位='个'),PurchaseRequest(id=1,采购申请单号='SYN-PR-001',物料编码='SYN-M',申请数量=5),PurchaseReceipt(id=1,采购入库单号='SYN-PO-001',物料编码='SYN-M',收货数量=5),Dispatch(id=1,出库单号='SYN-D-001',物料编码='SYN-P',出库数量=5,仓库编码='SYN-F',仓库名称='合成成品仓',库位='F',单据状态='已审核'),base.Inventory(id=4,物料编码='SYN-P',物料名称='合成测试成品',单位='个',仓库编码='SYN-F',仓库名称='合成成品仓',库位='F',现有数量=5,可用库存=5,冻结数量=0)]);db.commit()
from fastapi.responses import JSONResponse
@base.app.middleware('http')
async def link_failures(request,call_next):
 if request.method=='GET' and 'order-links' in request.url.path and (Path.cwd()/'fail-read').exists():return JSONResponse({'detail':'合成验收：读取失败'},status_code=503)
 r=await call_next(request)
 if request.method=='POST' and 'order-links' in request.url.path and r.status_code==200 and (Path.cwd()/'lost-response').exists():return JSONResponse({'detail':'合成验收：成功后响应丢失'},status_code=503)
 return r

def tests():
 from fastapi.testclient import TestClient
 from app.manufacturing.recovery import inventory,make_backup,restore_clone
 from app.database import get_db
 from app.database_wms import get_wms_db
 from sqlalchemy import create_engine
 from sqlalchemy.orm import Session
 c=TestClient(base.app)
 def login(u):
  r=c.post('/api/wms/auth/login',json={'username':'fixture-'+u,'password':'fixture-only-'+u});assert r.status_code==200,r.text
  return {'Authorization':'Bearer '+r.json()['token'],'X-HM-Actor-ID':str(r.json()['user']['id'])}
 owner,reviewer=login('issue'),login('review')
 def get(p,who=owner):
  r=c.get(p,headers=who);assert r.status_code==200,r.text;return r.json()
 def post(p,b,who=owner,code=200):
  r=c.post(p,headers=who,json=b);assert r.status_code==code,r.text;return r.json()
 for path in ['/api/order-links/sources?kind=forecast','/api/order-links/orders/1','/api/order-links/orders/1/preview?kind=forecast&source_id=1']:
  r=c.get(path);assert r.status_code==401 and r.headers['cache-control']=='no-store'
 p=get('/api/dispatches/1/stock-preview')
 post('/api/dispatches/1/confirm',{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint'],'allocations':[{'inventory_id':4,'quantity':'5'}],'unit_confirmed':True,'evidence':'合成实物出库凭据核对'})
 stock_before=get('/api/inventory/4')
 def link(kind,qty,parent=None,lost=False):
  p=get(f'/api/order-links/orders/1/preview?kind={kind}&source_id=1');b={'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint'],'kind':kind,'source_id':1,'parent_id':parent,'quantity':qty,'unit':'个','reference':'SYN-'+str(uuid4()),'evidence':'合成原单分配及签收凭证','counterparty':'合成客户','unit_confirmed':True}
  if lost:(Path.cwd()/'lost-response').touch()
  post('/api/order-links/orders/1',b,code=503 if lost else 200)
  if lost:(Path.cwd()/'lost-response').unlink()
  ident=get('/api/order-links/requests/create/'+b['request_key'])['id'];assert post('/api/order-links/orders/1',b)['replayed']
  d=get('/api/order-links/'+str(ident),reviewer);action={'request_key':str(uuid4()),'expected_fingerprint':d['expected_fingerprint'],'action':'approve','evidence':'合成独立核对原凭证数量'}
  post(f'/api/order-links/{ident}/actions',action,reviewer)
  assert post(f'/api/order-links/{ident}/actions',action,reviewer)['replayed']
  return ident,action
 sales,_=link('forecast','5',lost=True);purchase,_=link('purchase_request','5');link('purchase_receipt','5',purchase);dispatch,_=link('dispatch','5',sales);link('customer_receipt','2',dispatch);signed,last=link('customer_receipt','3',dispatch)
 assert stock_before==get('/api/inventory/4')
 p=get('/api/order-links/orders/1/preview?kind=customer_receipt&source_id=1')
 post('/api/order-links/orders/1',{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint'],'kind':'customer_receipt','source_id':1,'parent_id':dispatch,'quantity':'1','unit':'个','reference':'SYN-OVER','evidence':'合成超量签收测试','counterparty':'合成客户','unit_confirmed':True},code=409)
 journey=get('/api/production-orders/1/journey?stage=customer_receipt');assert len(journey['stages'])==9 and len(journey['items'])==2
 def movement(op,qty,hand,available,frozen,origin=None,hold=fixture.hold):
  p=get('/api/inventory/2/disposition-preview');body={'request_key':str(uuid4()),'expected_fingerprint':p['source_fingerprint'],'document_number':'SYN-'+str(uuid4()),'operation':op,'quantity':qty,'hold_id':hold,'origin_id':origin,'on_hand':hand,'available':available,'frozen':frozen,'reason':'合成退供返工物流验证','evidence':'合成实物物流及检验凭据','unit_confirmed':True}
  if op in ('supplier_return','rework_send','rework_receive'):body.update(counterparty='合成供应商',logistics_reference='SYN-LOG-'+str(uuid4()))
  ident=post('/api/inventory/2/dispositions',body)['request']['id'];act(ident,'approve',reviewer);act(ident,'apply',owner);return ident
 def act(ident,action,who,**fields):
  d=get(f'/api/inventory/dispositions/{ident}',who);body={'request_key':str(uuid4()),'expected_fingerprint':d['expected_fingerprint'],'action':action,'evidence':'合成独立签收及数量依据','unit_confirmed':True,**fields}
  r=post(f'/api/inventory/dispositions/{ident}/actions',body,who);assert post(f'/api/inventory/dispositions/{ident}/actions',body,who)['replayed'];return r
 def close(hold):
  for revision,action in enumerate(('start','submit','approve')):post(f'/api/manufacturing/material-holds/{hold}/actions',{'request_id':str(uuid4()),'revision':revision,'action':action,'owner':'合成负责人','evidence':'合成复检合格报告依据','report_number':'SYN-RECHECK'},reviewer if action=='approve' else owner)
 frozen=movement('freeze','5','10','3','7');close(fixture.hold)
 returned=movement('supplier_return','2','8','3','5',frozen);act(returned,'acknowledge',reviewer,received_quantity='1',received_by='合成收货员',receipt_reference='SYN-ACK-1');act(returned,'acknowledge',reviewer,received_quantity='1',received_by='合成收货员',receipt_reference='SYN-ACK-2')
 sent=movement('rework_send','3','5','3','2',frozen);act(sent,'acknowledge',reviewer,received_quantity='3',received_by='合成维修员',receipt_reference='SYN-ACK-3')
 with fixture.connection() as db:
  new_hold=db.execute('INSERT INTO material_holds(request_id,lot_id,title,owner,initial_owner,detected_at,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(uuid4()),fixture.lot,'合成返工复检','合成负责人','合成负责人',fixture.now(),'合成返工回收检验单','fixture-issue',fixture.now())).lastrowid
 received=movement('rework_receive','2','7','3','4',sent,new_hold);close(new_hold);movement('release','2','7','5','2',received,new_hold)
 assert get(f'/api/inventory/dispositions/{sent}')['rework_outstanding']=='1.0000'
 assert get(f'/api/inventory/dispositions/{returned}')['in_transit']=='0.0000'
 paths={n:Path.cwd()/'data'/f'{n}.db' for n in ('erp','wms','manufacturing')};before={n:inventory(p) for n,p in paths.items()}
 bundle=make_backup(paths,Path.cwd()/'backups');clone=Path.cwd()/'restored';restore_clone(bundle,clone)
 engines=[create_engine('sqlite:///'+str(clone/f'{n}.db')) for n in ('erp','wms')]
 def erp():
  with Session(engines[0]) as db:yield db
 def wms():
  with Session(engines[1]) as db:yield db
 base.app.dependency_overrides[get_db]=erp;base.app.dependency_overrides[get_wms_db]=wms;original=os.environ['HM_MANUFACTURING_DB'];os.environ['HM_MANUFACTURING_DB']=str(clone/'manufacturing.db')
 try:
  assert post(f'/api/order-links/{signed}/actions',last,reviewer)['replayed']
  assert get(f'/api/inventory/dispositions/{sent}')['rework_outstanding']=='1.0000'
  assert all(inventory(clone/f'{n}.db')==before[n] for n in paths)
 finally:base.app.dependency_overrides.clear();os.environ['HM_MANUFACTURING_DB']=original
 return {'registered_chain':True,'partial_customer_receipt':True,'lost_response_idempotent':True,'supplier_partial_ack':True,'rework_receive_reinspect_release':True,'restored_no_rebook':True}
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='serve':
  tests()
  import uvicorn
  uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
 else:print(json.dumps(tests()))
