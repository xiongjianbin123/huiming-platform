"""Fresh temporary test databases, synthetic identities only."""
import sys,json
from pathlib import Path
from uuid import uuid4
import inventory_correction_app as fixture
base=fixture.base
from app.manufacturing.store import connection,now
from app.manufacturing.sources import erp_material,fingerprint
from app.models.production_order import ProductionOrder
from app.models.operation_plan import OperationPlan
from app.models.operation_report import OperationReport
from app.models.finished_goods_receipt import FinishedGoodsReceipt
with base.SessionLocal() as db:
 source=erp_material(db.get(base.Inventory,2));source['fingerprint']=fingerprint(source)
 db.add(ProductionOrder(id=1,生产订单号='SYN-MO',产品编码='SYN-P',产品名称='隔离测试智能终端',订单数量=5,生产状态='生产中'))
 db.add(OperationPlan(生产订单号='SYN-MO',工序计划号='SYN-PLAN',工序名称='波峰焊',工序状态='待执行'))
 db.add(OperationReport(生产订单号='SYN-MO',汇报单号='SYN-REPORT',工序名称='装配',合格数量=2,工序状态='执行中'))
 db.add(FinishedGoodsReceipt(生产订单号='SYN-MO',成品入库单号='SYN-FINISHED',产品编码='SYN-P',入库数量=2,单据状态='草稿'));db.commit()
with connection() as db:
 lot=db.execute('INSERT INTO material_lots(request_id,source,source_id,source_snapshot,supplier,supplier_lot,unit,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',(str(uuid4()),'erp',2,json.dumps(source),'合成测试供应商','SYN-LOT','个','测试原批次标签','fixture-issue',now())).lastrowid
 hold=db.execute('INSERT INTO material_holds(request_id,lot_id,title,owner,initial_owner,detected_at,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(uuid4()),lot,'合成测试来料检验异常','测试负责人','测试负责人',now(),'测试来料检验原记录','fixture-issue',now())).lastrowid
from fastapi.responses import JSONResponse
@base.app.middleware('http')
async def failures(request,call_next):
 if request.method=='GET' and ('disposition' in request.url.path or 'journey' in request.url.path) and (Path.cwd()/'fail-read').exists():return JSONResponse({'detail':'隔离测试：暂不能读取依据'},status_code=503)
 r=await call_next(request)
 if request.method=='POST' and 'disposition' in request.url.path and r.status_code==200 and (Path.cwd()/'lost-response').exists():return JSONResponse({'detail':'隔离测试：提交成功但响应丢失'},status_code=503)
 return r

def tests():
 from fastapi.testclient import TestClient
 from app.manufacturing.recovery import inventory,make_backup,restore_clone
 from app.database import get_db
 from app.database_wms import get_wms_db
 from sqlalchemy import create_engine
 from sqlalchemy.orm import Session
 import os
 c=TestClient(base.app)
 def login(u,p):
  r=c.post('/api/wms/auth/login',json={'username':u,'password':p});assert r.status_code==200
  return {'Authorization':'Bearer '+r.json()['token'],'X-HM-Actor-ID':str(r.json()['user']['id'])}
 owner=login('fixture-issue','fixture-only-issue');reviewer=login('fixture-review','fixture-only-review')
 paths={n:Path.cwd()/'data'/f'{n}.db' for n in ('erp','wms','manufacturing')}
 before={n:inventory(p) for n,p in paths.items()}
 for p in ('/api/inventory/dispositions','/api/production-orders/1/journey'):
  r=c.get(p);assert r.status_code==401 and r.headers['cache-control']=='no-store'
 j=c.get('/api/production-orders/1/journey',headers=owner);assert j.status_code==200,j.text
 assert [s['total'] for s in j.json()['stages'] if s['key'] in ('materials','plans','reports','receipts')]==[1,1,1,1]
 def create(op,qty,hand,avail,frozen,origin=None,lost=False):
  p=c.get('/api/inventory/2/disposition-preview',headers=owner);assert p.status_code==200,p.text
  body={'request_key':str(uuid4()),'expected_fingerprint':p.json()['source_fingerprint'],'document_number':str(uuid4()),'operation':op,'quantity':qty,'hold_id':hold,'origin_id':origin,'on_hand':hand,'available':avail,'frozen':frozen,'reason':'隔离测试处置原因','evidence':'隔离测试报告依据','unit_confirmed':True}
  if lost:(Path.cwd()/'lost-response').touch()
  r=c.post('/api/inventory/2/dispositions',json=body,headers=owner);assert r.status_code==(503 if lost else 200),r.text
  if lost:(Path.cwd()/'lost-response').unlink()
  r=c.get('/api/inventory/disposition-requests/create/'+body['request_key'],headers=owner);assert r.status_code==200,r.text
  return r.json()['request']['id']
 def act(ident,action,who,lost=False):
  path=f'/api/inventory/dispositions/{ident}';v=c.get(path,headers=who);assert v.status_code==200,v.text
  body={'request_key':str(uuid4()),'expected_fingerprint':v.json()['expected_fingerprint'],'action':action,'evidence':'测试独立核对原数量及报告','unit_confirmed':True}
  if lost:(Path.cwd()/'lost-response').touch()
  r=c.post(path+'/actions',json=body,headers=who);assert r.status_code==(503 if lost else 200),r.text
  if lost:(Path.cwd()/'lost-response').unlink()
  return path,body
 ident=create('freeze','3','10','5','5',lost=True);act(ident,'approve',reviewer);path,body=act(ident,'apply',owner,True)
 r=c.post(path+'/actions',json=body,headers=owner);assert r.status_code==200 and r.json()['replayed']
 for revision,action in enumerate(('start','submit','approve')):
  r=c.post(f'/api/manufacturing/material-holds/{hold}/actions',headers=reviewer if action=='approve' else owner,json={'request_id':str(uuid4()),'revision':revision,'action':action,'owner':'测试负责人','evidence':'测试实际复检及处置报告','report_number':'SYN-REPORT'});assert r.status_code==200,r.text
 release=create('release','1','10','6','4',ident);act(release,'approve',reviewer);act(release,'apply',owner)
 scrap=create('scrap','2','8','6','2',ident);act(scrap,'approve',reviewer);path,body=act(scrap,'apply',owner)
 receipt=c.get(path,headers=owner).json()['history']['receipt'];assert receipt['inventory_after']['冻结数量']=='2.0000'
 state={n:inventory(p) for n,p in paths.items()};assert state['wms']==before['wms']
 bundle=make_backup(paths,Path.cwd()/'backups');clone=Path.cwd()/'restored';restore_clone(bundle,clone)
 engines=[create_engine('sqlite:///'+str(clone/f'{n}.db')) for n in ('erp','wms')]
 def erp():
  with Session(engines[0]) as db:yield db
 def wms():
  with Session(engines[1]) as db:yield db
 base.app.dependency_overrides[get_db]=erp;base.app.dependency_overrides[get_wms_db]=wms;os.environ['HM_MANUFACTURING_DB']=str(clone/'manufacturing.db')
 try:
  assert c.get(path,headers=owner).json()['history']['receipt']==receipt
  assert c.post(path+'/actions',json=body,headers=owner).json()['replayed']
  assert all(inventory(clone/f'{n}.db')==state[n] for n in paths)
 finally:base.app.dependency_overrides.clear()
 return {'registered_api':True,'lost_response_once_only':True,'closed_quality_partial_release_scrap':True,'order_original_links':True,'restored_receipt_replay':True}
if __name__=='__main__':
 if len(sys.argv)>1 and sys.argv[1]=='serve':
  import uvicorn
  uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
 else:print(json.dumps(tests()))
