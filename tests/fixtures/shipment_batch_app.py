"""Registered auth + all-three-database restore proof for multi-box shipping."""
import runpy,json,os
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
v=runpy.run_path(str(Path(__file__).with_name('shipment_app.py')),run_name='shipment_fixture')
f,app=v['f'],v['app'];c=TestClient(app)
from app.database import get_db
from app.database_wms import get_wms_db
from app.manufacturing.recovery import inventory,make_backup,restore_clone
from app.models.inventory import Inventory
from app.manufacturing import shipments as m

def login(name,password):
 r=c.post('/api/wms/auth/login',json={'username':name,'password':password});assert r.status_code==200,r.text
 return {'Authorization':'Bearer '+r.json()['token'],'X-HM-Actor-ID':str(1 if name=='test-engineer' else 2)}
owner=login('test-engineer','fixture-only-ship-owner');peer=login('ship-review','fixture-only-ship-review')
def post(path,body,h=owner,code=200):
 r=c.post('/api/shipments'+path,json=body,headers=h);assert r.status_code==code,r.text;return r.json()
def get(ident,h=owner):
 r=c.get('/api/shipments/'+str(ident),headers=h);assert r.status_code==200,r.text;return r.json()
def batch(plan,h=owner):
 p=post('/batch/preview',plan,h);body=plan|{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint']};return post('/batch',body,h,201),body
def plan(op,**fields):return {'operation':op,'box_ids':[],'plans':[],'handoffs':[],'reference':'SYN-REGISTERED-BATCH','evidence':'隔离注册路由及恢复核验'}|fields
def contents(i,s):return post(f'/{i}/contents',{'request_key':str(uuid4()),'expected_fingerprint':get(i)['expected_fingerprint'],'action':'check_contents','observed_serials':s,'reference':'SYN-PHYSICAL','evidence':'隔离逐件完整实物核对'})
def action(i,kind,h=owner,**fields):return post(f'/{i}/actions',{'request_key':str(uuid4()),'expected_fingerprint':get(i,h)['expected_fingerprint'],'action':kind,'reference':'SYN-'+str(uuid4()),'evidence':'隔离实际凭证路径核验',**fields},h)
try:
 with f.f.f.erp_session() as db:before=m.m.snapshot(db.get(Inventory,3))
 packed,body=batch(plan('pack',plans=[f.plan(('EXEC-001',),box_number='REGISTERED-A'),f.plan(('EXEC-002',),box_number='REGISTERED-B')]))
 for i,s in zip(packed['ids'],('EXEC-001','EXEC-002')):contents(i,[s])
 batch(plan('seal',box_ids=packed['ids']),peer);batch(plan('ship',box_ids=packed['ids'],handoffs=[{'box_id':i,'carrier':'隔离承运','tracking_number':'SYN-REGISTERED-TRACK'} for i in packed['ids']]))
 action(packed['ids'][0],'receive',peer,serials=['EXEC-001'],received_by='隔离收货员')
 with f.f.f.erp_session() as db:assert before==m.m.snapshot(db.get(Inventory,3))
 original=packed['ids'][1];incident=action(original,'report_exception',serials=['EXEC-002'],reason_type='lost')['event_id'];approval=action(original,'approve_replacement',peer,incident_id=incident)['event_id']
 f.user(1);f.dispatch(2)
 repl=f.plan(('EXEC-003',),mode='replacement',dispatch_id=2,dispatch_link_id=None,package_id=v['replacement_packet']['id'],box_number='REGISTERED-REP',items=[{'serial':'EXEC-003','origin_box_id':original,'origin_serial':'EXEC-002','authorization_id':approval}])
 first,first_body=batch(plan('pack',plans=[repl]));fields=get(first['id'])['fields'];repacked,repack_body=batch(plan('repack',box_ids=first['ids'],plans=[fields|{'box_number':'REGISTERED-REP-NEW'}]))
 contents(repacked['id'],['EXEC-003']);batch(plan('seal',box_ids=repacked['ids']),peer);batch(plan('ship',box_ids=repacked['ids'],handoffs=[{'box_id':repacked['id'],'carrier':'隔离承运','tracking_number':'SYN-REPLACEMENT-TRACK'}]));action(repacked['id'],'receive',peer,serials=['EXEC-003'],received_by='隔离收货员')
 snapshot=post('/collection',{'box_ids':packed['ids']+first['ids']+repacked['ids'],'purpose':'manifest'})
 assert c.post('/api/shipments/collection',json={'box_ids':packed['ids']}).status_code==401
 paths={n:Path(p) for n,p in v['metadata']['paths'].items()};before={n:inventory(p) for n,p in paths.items()};bundle=make_backup(paths,Path.cwd()/'proof-backups');target=Path.cwd()/'restored';restore_clone(bundle,target)
 engines={n:create_engine('sqlite:///'+str(target/(n+'.db'))) for n in ('erp','wms')}
 def erp():
  with Session(engines['erp']) as d:yield d
 def wms():
  with Session(engines['wms']) as d:yield d
 app.dependency_overrides[get_db]=erp;app.dependency_overrides[get_wms_db]=wms;os.environ['HM_MANUFACTURING_DB']=str(target/'manufacturing.db')
 assert get(repacked['id'])['phase']=='delivered';assert get(original)['items'][0]['replacement']['box_id']==repacked['id']
 restored=post('/collection',{'box_ids':snapshot['box_ids'],'purpose':'manifest'})
 assert restored['fingerprint']==snapshot['fingerprint'];assert restored['boxes'][2]['repacking']==snapshot['boxes'][2]['repacking']
 for b in (body,first_body,repack_body):assert post('/batch',b,owner,201)['replayed']
 assert c.get('/api/shipments/requests/'+repack_body['request_key'],headers=peer).status_code==404
 assert all(inventory(target/(n+'.db'))==x and inventory(paths[n])==x for n,x in before.items())
 print(json.dumps({'registered_batch_auth':True,'atomic_two_boxes':True,'repacked_replacement_received':True,'three_database_restore':True,'restored_batch_replay':True,'restored_source_replacement_lineage':True,'no_extra_stock_accounting':True}))
finally:f.tearDown()
