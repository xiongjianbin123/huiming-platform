import copy,json,unittest
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy.orm import Session
import test_shipments as fixture
from app.manufacturing import shipment_ledger as ledger,shipments as m,shipment_batches as batches
from app.models.shipment import ShipmentBox,ShipmentBatch,ShipmentEvent
from app.models.inventory import Inventory
from app.schemas.shipment_batch import BatchCreate

class ShipmentBatchTests(unittest.TestCase):
 def setUp(self):self.f=fixture.ShipmentTests();self.f.setUp();self.c=self.f.c
 def tearDown(self):self.f.tearDown()
 def plan(self,operation='pack',**kw):
  return {'operation':operation,'plans':[self.f.plan(('EXEC-001',),box_number='BATCH-A'),self.f.plan(('EXEC-002',),box_number='BATCH-B')] if operation=='pack' else [],'box_ids':[],'handoffs':[],'reference':'SYN-BATCH','evidence':'隔离合成批量实物核对'}|kw
 def preview(self,p,code=200):
  r=self.c.post('/s/batch/preview',json=p);self.assertEqual(r.status_code,code,r.text);return r
 def submit(self,p,code=201):
  r=self.preview(p);body=p|{'request_key':str(uuid4()),'expected_fingerprint':r.json()['expected_fingerprint']}
  r=self.c.post('/s/batch',json=body,headers={'X-HM-Actor-ID':str(self.f.f.f.user.id)});self.assertEqual(r.status_code,code,r.text);return r.json(),body
 def check(self,ident,observed,code=200):
  d=self.f.read(ident);r=self.c.post(f'/s/{ident}/contents',json={'request_key':str(uuid4()),'expected_fingerprint':d['expected_fingerprint'],'action':'check_contents','observed_serials':observed,'reference':'SYN-PHYSICAL','evidence':'隔离实际逐件重新点验'},headers={'X-HM-Actor-ID':str(self.f.f.f.user.id)});self.assertEqual(r.status_code,code,r.text);return r
 def stock(self):
  with self.f.f.f.erp_session() as d:return m.m.snapshot(d.get(Inventory,3))
 def test_pack_atomic_replay_required_physical_and_no_accounting(self):
  before=self.stock();v,body=self.submit(self.plan());self.assertEqual(len(v['ids']),2)
  r=self.c.post('/s/batch',json=body,headers={'X-HM-Actor-ID':'1'});self.assertEqual(r.status_code,201,r.text);self.assertTrue(r.json()['replayed'])
  self.assertEqual(self.c.get('/s/requests/'+body['request_key']).json()['batch_id'],v['batch_id'])
  self.f.user(2);self.preview(self.plan('seal',box_ids=v['ids']),409)
  self.f.user(1)
  for i,s in zip(v['ids'],('EXEC-001','EXEC-002')):self.check(i,[s])
  self.f.user(2);self.submit(self.plan('seal',box_ids=v['ids']))
  self.f.user(1);self.submit(self.plan('ship',box_ids=v['ids'],handoffs=[{'box_id':i,'carrier':'隔离承运方','tracking_number':'SYN-SAME-001'} for i in v['ids']]))
  self.assertEqual(before,self.stock());self.assertTrue(all(self.f.read(i)['phase']=='shipped' for i in v['ids']))
 def test_missing_wrong_recheck_and_unseal_refresh(self):
  v,_=self.submit(self.plan());a=v['ids'][0];self.check(a,['WRONG-001'])
  d=self.f.read(a);self.assertEqual(d['contents_difference'],{'checked':True,'missing':['EXEC-001'],'unexpected':['WRONG-001']})
  self.assertEqual(self.c.get(f'/s/{a}/label').status_code,409)
  scan=self.c.post('/s/scan',json={'purpose':'contents','code':'WRONG-002','box_id':a});self.assertEqual(scan.status_code,200);self.assertTrue(scan.json()['warning'])
  self.check(a,[]);self.check(a,['EXEC-001']);self.f.user(2);self.f.act(a,'seal');self.f.act(a,'unseal')
  self.assertNotIn('seal',self.f.read(a)['allowed_actions']);self.assertEqual(self.f.read(a)['event_total'],5)
  self.check(a,['EXEC-001']);self.f.act(a,'seal');self.assertEqual(self.f.read(a)['phase'],'sealed')
 def test_repack_split_merge_conserves_source_and_history(self):
  before=self.stock();old,_=self.f.create();o=old['id'];fields=self.f.read(o)['fields']
  p=self.plan('repack',box_ids=[o],plans=[fields|{'box_number':'RE-A','items':fields['items'][:1]},fields|{'box_number':'RE-B','items':fields['items'][1:]}]);new,_=self.submit(p)
  self.assertEqual(self.f.read(o)['phase'],'void');self.assertEqual(len(self.f.read(o)['repacking']['into']),2)
  for ident in new['ids']:self.assertEqual(self.f.read(ident)['repacking']['from'][0]['id'],o)
  q=self.plan('repack',box_ids=new['ids'],plans=[fields|{'box_number':'RE-MERGED'}]);merged,_=self.submit(q)
  self.assertEqual(len(self.f.read(merged['id'])['repacking']['from']),2);self.assertEqual(before,self.stock())
  export=self.c.post('/s/collection',json={'box_ids':merged['ids'],'purpose':'manifest'}).json();self.assertEqual({b['id'] for b in export['related_boxes']},{o,*new['ids']});self.assertTrue(all('events' in b and 'frozen_source' in b for b in export['related_boxes']))
  self.assertEqual(self.c.get(f'/s/{o}/label').status_code,409)
 def test_repack_cannot_erase_missing_or_replace_change_source(self):
  old,_=self.f.create();d=self.f.read(old['id']);self.check(old['id'],['EXEC-001'])
  for plans in ([d['fields']|{'box_number':'BAD','items':d['fields']['items'][:1]}],[d['fields']|{'box_number':'BAD','dispatch_id':999}]):self.preview(self.plan('repack',box_ids=[old['id']],plans=plans),409)
  good=self.plan('repack',box_ids=[old['id']],plans=[d['fields']|{'box_number':'RE-FULL'}]);new,_=self.submit(good)
  self.assertTrue(self.f.read(new['id'])['contents_required']);self.f.user(2);self.f.act(new['id'],'seal',403)
 def test_invalid_second_box_and_duplicate_precheck_write_nothing(self):
  p=self.plan();p['plans'][1]['dispatch_id']=999;self.preview(p,404)
  p=self.plan();p['plans'][1]['items']=[{'serial':'EXEC-001'}];self.preview(p,422)
  self.assertEqual(self.c.get('/s').json()['total'],0)
 def test_stale_actor_changed_and_concurrent_replay(self):
  p=self.plan();r=self.preview(p);body=p|{'request_key':str(uuid4()),'expected_fingerprint':r.json()['expected_fingerprint']}
  self.f.user(2);self.assertEqual(self.c.post('/s/batch',json=body,headers={'X-HM-Actor-ID':'1'}).status_code,403)
  self.assertEqual(self.c.post('/s/batch',json=body,headers={'X-HM-Actor-ID':'2'}).status_code,409);self.f.user(1)
  # Use independent sessions for a genuine same-nonce race, no shared HTTP dependency state.
  engine=self.f.f.f.erp_engine if hasattr(self.f.f.f,'erp_engine') else None
  def run(_):
   with self.f.f.f.erp_session() as db,self.f.f.f.wms_session() as wms:return batches.create(db,wms,BatchCreate.model_validate(body),self.f.f.f.user)
  with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,range(2)))
  self.assertEqual({r['batch_id'] for r in results},{1});self.assertEqual(sum(r['replayed'] for r in results),1)
  self.f.user(2);self.assertEqual(self.c.get('/s/requests/'+body['request_key']).status_code,404)
 def test_batch_all_or_nothing_late_failure_and_damaged_history(self):
  v,_=self.submit(self.plan());a,b=v['ids'];self.check(a,['EXEC-001']);self.check(b,['EXEC-002']);self.f.user(2)
  p=self.plan('seal',box_ids=[a,b]);r=self.preview(p);body=p|{'request_key':str(uuid4()),'expected_fingerprint':r.json()['expected_fingerprint']}
  self.check(b,[]);self.assertEqual(self.c.post('/s/batch',json=body,headers={'X-HM-Actor-ID':'2'}).status_code,409);self.assertEqual(self.f.read(a)['phase'],'packed')
  with self.f.f.f.erp_session() as db:db.get(ShipmentBatch,1).creator_id=999;db.commit()
  self.assertEqual(self.c.get('/s').status_code,409);self.assertEqual(self.c.post('/s/collection',json={'box_ids':[a],'purpose':'manifest'}).status_code,409)
 def test_collection_explicit_full_history_and_labels_fail_together(self):
  v,_=self.submit(self.plan());a,b=v['ids']
  for i in range(27):self.check(a,['EXEC-001'])
  r=self.c.post('/s/collection',json={'box_ids':[a,b],'purpose':'manifest'});self.assertEqual(r.status_code,200,r.text)
  self.assertEqual(len(r.json()['boxes'][0]['events']),27);self.assertEqual(r.json()['box_ids'],[a,b]);self.assertEqual(r.headers['cache-control'],'no-store')
  self.check(b,['WRONG-001']);self.assertEqual(self.c.post('/s/collection',json={'box_ids':[a,b],'purpose':'labels'}).status_code,409)
  self.check(b,['EXEC-002']);r=self.c.post('/s/collection',json={'box_ids':[a,b],'purpose':'labels'});self.assertEqual(len(r.json()['labels']),2)
  self.assertEqual(self.c.post('/s/collection',json={'box_ids':[a,a]}).status_code,422)
  self.f.f.f.user.is_admin=False;self.assertEqual(self.c.post('/s/collection',json={'box_ids':[a]}).status_code,403)
 def test_replacement_repack_preserves_original_pointer(self):
  old,_=self.f.create(self.f.plan(('EXEC-001',)));self.f.ship(old['id']);self.preview(self.plan('repack',box_ids=[old['id']],plans=[self.f.read(old['id'])['fields']|{'box_number':'INVALID'}]),409)
  r,_=self.f.act(old['id'],'report_exception',serials=['EXEC-001'],reason_type='lost');self.f.user(2);a,_=self.f.act(old['id'],'approve_replacement',incident_id=r.json()['event_id']);self.f.user(1);self.f.dispatch(2)
  replacement,_=self.f.create(self.f.plan(('EXEC-002',),mode='replacement',dispatch_id=2,dispatch_link_id=None,box_number='REP-OLD',items=[{'serial':'EXEC-002','origin_box_id':old['id'],'origin_serial':'EXEC-001','authorization_id':a.json()['event_id']}]))
  fields=self.f.read(replacement['id'])['fields'];v,_=self.submit(self.plan('repack',box_ids=[replacement['id']],plans=[fields|{'box_number':'REP-NEW'}]))
  self.assertEqual(self.f.read(v['id'])['items'][0]['authorization_id'],a.json()['event_id']);self.assertEqual(self.f.read(old['id'])['items'][0]['replacement']['box_id'],v['id'])
 def test_late_insert_exception_rolls_back_all_and_nonce_safe_retry(self):
  from unittest.mock import patch
  p=self.plan();r=self.preview(p);body=p|{'request_key':str(uuid4()),'expected_fingerprint':r.json()['expected_fingerprint']};original=m.add_box
  def fail_second(db,plan,*args,**kwargs):
   if plan['box_number']=='BATCH-B':raise OSError('synthetic late write failure')
   return original(db,plan,*args,**kwargs)
  with patch.object(m,'add_box',side_effect=fail_second):self.assertEqual(self.c.post('/s/batch',json=body,headers={'X-HM-Actor-ID':'1'}).status_code,503)
  self.assertEqual(self.c.get('/s').json()['total'],0);self.assertEqual(self.c.get('/s/requests/'+body['request_key']).status_code,404)
  self.assertEqual(self.c.post('/s/batch',json=body,headers={'X-HM-Actor-ID':'1'}).status_code,201)
 def test_deleted_action_batch_fails_closed_and_restore_preserves_lineage(self):
  from pathlib import Path
  from tempfile import TemporaryDirectory
  from sqlalchemy import create_engine
  from app.manufacturing import recovery
  old,_=self.f.create();new,_=self.submit(self.plan('repack',box_ids=[old['id']],plans=[self.f.read(old['id'])['fields']|{'box_number':'RESTORE-REPACK'}]))
  self.check(new['id'],['EXEC-001','EXEC-002']);self.f.user(2);sealed,_=self.submit(self.plan('seal',box_ids=[new['id']]))
  with self.f.f.f.erp_session() as db:
   expected=ledger.book(db);path=Path(db.get_bind().url.database)
  # SQLite online backup into independent ERP clone, never overwrite source.
  import sqlite3
  with TemporaryDirectory() as root:
   target=Path(root)/'restored.db'
   with sqlite3.connect(path) as src,sqlite3.connect(target) as dst:src.backup(dst)
   engine=create_engine('sqlite:///'+str(target))
   with Session(engine) as db:self.assertEqual(expected,ledger.book(db))
   self.assertEqual(recovery.inventory(path)['tables'],recovery.inventory(target)['tables']);engine.dispose()
  with self.f.f.f.erp_session() as db:db.delete(db.get(ShipmentBatch,sealed['batch_id']));db.commit()
  self.assertEqual(self.c.get('/s').status_code,409)
