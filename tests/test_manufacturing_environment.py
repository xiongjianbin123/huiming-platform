import json,unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from uuid import uuid4
import test_manufacturing as fixture
from app.manufacturing import environment as m
from app.manufacturing.store import connection
from app.manufacturing.routes import encoded,fingerprint
from app.routers import manufacturing_environment as router

class EnvironmentTests(unittest.TestCase):
 def setUp(self):
  self.f=fixture.ManufacturingTests();self.f.setUp();self.c=self.f.client;self.f.app.include_router(router.router,prefix='/m')
  self.t=datetime.now(timezone.utc);self.earlier=(self.t-timedelta(minutes=5)).isoformat()
 def tearDown(self):self.f.tearDown()
 def request(self,path,body=None,status=200):
  r=self.c.post('/m/environment'+path,json=body) if body is not None else self.c.get('/m/environment'+path)
  self.assertEqual(r.status_code,status,r.text);self.assertEqual(r.headers.get('Cache-Control'),'no-store');return r.json()
 def point(self,approve=True,expected_status=201,**changes):
  equipment=m.EQUIPMENT['SZ-PROD-007']
  self.f.user.username='point-author';cfg={'request_id':str(uuid4()),'code':'TEST-ENV-'+str(uuid4()),'title':'合成回流焊区环境','metric':'humidity','zone_id':equipment['zoneId'],'equipment_id':equipment['id'],'process_id':equipment['sopId'],'physical_serial':'SYNTHETIC-TESTER','lower':'20','upper':'70','criterion_reference':'SYNTHETIC-CRITERION','criterion_version':'TEST-V1','valid_from':'2020-01-01','valid_until':'2099-01-01','calibration_reference':'SYNTHETIC-CALIBRATION','calibration_until':'2099-01-01','max_age_minutes':1,'evidence':'隔离合成规范和仪表，不是正式厂区限值'}|changes
  with patch.object(m,'now',return_value=self.earlier),patch.object(router,'now',return_value=self.earlier):p=self.request('/points',cfg,expected_status)
  if approve:
   self.f.user.username='point-reviewer'
   with patch.object(m,'now',return_value=self.earlier),patch.object(router,'now',return_value=self.earlier):p=self.act(p,'approve','points')
  return p,cfg
 def act(self,item,action,kind='observations',status=200):
  body={'request_id':str(uuid4()),'revision':item['revision'],'content_sha256':item['content_sha256'],'action':action,'reference':'SYNTHETIC-REVIEW','evidence':'独立合成核对软件行为，未批准实际现场'}
  return self.request(f"/{kind}/{item['id']}/actions",body,status)
 def observe(self,p,value='50',seconds=20,origin='manual',expected_status=201,**changes):
  self.f.user.username='measurement-author';f={'request_id':str(uuid4()),'point_id':p['id'],'point_revision':p['revision'],'point_sha256':p['content_sha256'],'value':value,'observed_at':(self.t-timedelta(seconds=seconds)).isoformat(),'origin':origin,'quality':'reported' if origin!='import' else 'good','external_reference':'SYNTHETIC-PACKET-'+str(uuid4()) if origin=='import' else '', 'reference':'SYNTHETIC-MEASUREMENT','evidence':'合成原始测量，未声称现场真实采集'}|changes
  return self.request('/observations',f,expected_status),f
 def review(self,p):
  self.f.user.username='measurement-reviewer';return self.act(p['observations'][0],'review')
 def test_empty_and_private_authentication(self):
  self.assertEqual(self.request('/points')['total'],0);self.f.user.is_admin=False;self.request('/points',status=403)
  self.f.app.dependency_overrides.clear();self.request('/points',status=401)
 def test_canonical_topology_rejects_mismatched_location_process(self):
  for changes in ({'zone_id':'UNKNOWN'},{'zone_id':'Z1-LOAD'},{'process_id':'H-SOP-01'},{'equipment_id':'NOT-REGISTERED'}):
   self.point(False,expected_status=422,**changes)
  p,_=self.point();self.assertEqual(p['fields']['equipment_id'],'SZ-PROD-007')
 def test_numeric_physical_and_precision_validation(self):
  _,base=self.point(False)
  for value in ('NaN','Infinity','hello','100.1','-1','1.0000001'):
   self.request('/points',base|{'request_id':str(uuid4()),'code':str(uuid4()),'upper':value},422)
  p,_=self.point(False,lower='20.000000',upper='70.0');self.assertEqual(p['fields']['lower'],'20');self.assertEqual(p['fields']['upper'],'70')
 def test_draft_activation_needs_independent_complete_criteria(self):
  p,_=self.point(False);self.act(p,'approve','points',409)
  for missing in ({'lower':None,'upper':None},{'criterion_version':''},{'calibration_reference':''},{'calibration_until':'2020-01-01'}):
   p,_=self.point(False,**missing);self.f.user.username='independent';self.act(p,'approve','points',409)
 def test_independent_record_review_and_no_pending_current(self):
  p,_=self.point();p,_=self.observe(p);self.assertEqual(p['current']['manual']['state'],'pending_review');self.assertIsNone(p['current']['manual']['value'])
  self.act(p['observations'][0],'review',status=409);p=self.review(p)
  self.assertEqual(p['current']['manual']['state'],'within_limits');self.assertEqual(p['current']['manual']['value'],'50')
 def test_failure_and_retest_keep_original_failure(self):
  p,_=self.point();p,_=self.observe(p,'80',seconds=30);p=self.review(p);self.assertEqual(p['current']['manual']['state'],'outside_limits')
  p,_=self.observe(p,'50',seconds=20);self.assertEqual(p['current']['manual']['state'],'pending_review');p=self.review(p)
  self.assertEqual(p['current']['manual']['state'],'within_limits');self.assertEqual(p['history_outside_limits'],1);self.assertEqual(p['observations'][1]['original_assessment']['state'],'outside_limits')
 def test_actual_time_expiry_boundary_not_review_time(self):
  p,_=self.point();p,_=self.observe(p);p=self.review(p);sample=m.instant(p['observations'][0]['fields']['observed_at'])
  self.assertEqual(m.current(p,p['observations'],'manual',False,sample+timedelta(seconds=59.999))['state'],'within_limits')
  self.assertEqual(m.current(p,p['observations'],'manual',False,sample+timedelta(seconds=60))['state'],'expired')
  self.assertIsNone(m.current(p,p['observations'],'manual',False,sample+timedelta(seconds=60))['value'])
 def test_bad_import_quality_and_simulation_are_not_current_production(self):
  p,_=self.point();p,_=self.observe(p,origin='import',quality='bad');self.assertEqual(p['current']['import']['state'],'source_quality');self.f.user.username='other';self.act(p['observations'][0],'review',status=409)
  p,_=self.observe(p,origin='simulation');self.assertEqual(p['current']['simulation']['state'],'simulation');self.assertEqual(p['current']['manual']['state'],'no_record');self.assertEqual(p['history_pending'],1)
 def test_import_replay_cannot_refresh_or_replace_voided_packet(self):
  p,_=self.point();p,f=self.observe(p,origin='import');obs=p['observations'][0];self.act(obs,'void')
  self.request('/observations',f|{'request_id':str(uuid4()),'observed_at':(self.t-timedelta(seconds=5)).isoformat()},409)
 def test_void_latest_does_not_fall_back_to_previous_good(self):
  p,_=self.point();p,_=self.observe(p,seconds=30);p=self.review(p);p,_=self.observe(p,seconds=20);p=self.review(p)
  p=self.act(p['observations'][0],'void');self.assertEqual(p['current']['manual']['state'],'voided');self.assertIsNone(p['current']['manual']['value']);self.assertEqual(p['observations'][0]['original_assessment']['state'],'within_limits')
 def test_retirement_keeps_failure_and_blocks_new_records(self):
  p,_=self.point();p,_=self.observe(p,'80');p=self.review(p);p=self.act(p,'retire','points')
  self.assertEqual(p['current']['manual']['state'],'retired');self.assertEqual(p['history_outside_limits'],1)
  self.observe(p,expected_status=409)
 def test_document_source_change_preserves_old_result_not_current(self):
  d=m.EVIDENCE['documents'][0]
  with patch.object(m,'source_state',return_value='available'):
   p,_=self.point(document_id=d['id'],document_sha256=d['sha256']);p,_=self.observe(p,'80');p=self.review(p)
  with patch.object(m,'source_state',return_value='changed'):
   p=self.request('/points/'+str(p['id']));self.assertEqual(p['current']['manual']['state'],'source_changed');self.assertEqual(p['history_outside_limits'],1);self.assertEqual(p['observations'][0]['status'],'reviewed')
 def test_corrupt_latest_keeps_pointer_and_no_old_value(self):
  p,_=self.point();p,_=self.observe(p);p=self.review(p);ident=p['observations'][0]['id']
  with connection() as d:d.execute("UPDATE environment_observations SET payload='PRIVATE-BAD-RAW' WHERE id=?",(ident,))
  p=self.request('/points/'+str(p['id']));self.assertTrue(p['partial']);self.assertEqual(p['problems'][0]['id'],ident);self.assertEqual(p['current']['manual']['state'],'unreadable');self.assertNotIn('PRIVATE',json.dumps(p))
 def test_corrupt_point_does_not_leak_old_or_bad_fields(self):
  p,_=self.point()
  with connection() as d:d.execute("UPDATE environment_points SET payload='PRIVATE-BAD-POINT' WHERE id=?",(p['id'],))
  q=self.request('/points');self.assertTrue(q['partial']);self.assertEqual(q['total'],0);self.assertEqual(q['problems'][0]['id'],p['id']);self.assertNotIn('PRIVATE',json.dumps(q));self.request('/points/'+str(p['id']),status=409)
 def test_idempotency_conflict_and_frozen_configuration(self):
  p,b=self.point(False);self.assertEqual(self.request('/points',b,201)['id'],p['id']);self.request('/points',b|{'title':'另一原记录'},409)
  self.f.user.username='other';self.act(p,'approve','points');self.act(p,'retire','points',409)
  self.assertEqual(self.request('/points/'+str(p['id']))['fields']['title'],b['title'])
 def test_full_history_210_last_page_and_time_conflict(self):
  p,_=self.point();p,_=self.observe(p)
  with connection() as d:
   base=dict(d.execute('SELECT * FROM environment_observations').fetchone())
   for ident in range(2,211):
    f=json.loads(base['payload']);f['reference']='SYNTHETIC-HISTORY_'+str(ident)+'%';snap=json.loads(base['point_snapshot'])
    sha=fingerprint({'id':ident,'fields':f,'point':snap,'created_by':base['created_by'],'created_at':base['created_at']})
    d.execute('INSERT INTO environment_observations(id,request_id,point_id,payload,point_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?)',(ident,str(uuid4()),p['id'],encoded(f),base['point_snapshot'],sha,base['created_by'],base['created_at']))
  p=self.request('/points/'+str(p['id'])+'?offset=200');self.assertEqual(p['total_observations'],210);self.assertEqual(len(p['observations']),10);self.assertFalse(p['has_more']);self.assertEqual(p['current']['manual']['state'],'time_conflict')
 def test_strict_identity_and_bounds(self):
  for path in ('/points/0','/points/'+str(2**63),'/points?offset=-1','/points?metric=UNKNOWN','/observations/0'):self.request(path,status=422)
 def test_original_observation_lookup_preserves_identity_without_pagination_and_is_private(self):
  p,_=self.point();p,_=self.observe(p,'80');p=self.review(p);r=p['observations'][0]
  self.assertEqual(self.request('/observations/'+str(r['id']))['original_assessment']['state'],'outside_limits')
  self.request('/observations/99999',status=404);self.f.user.is_admin=False;self.request('/observations/'+str(r['id']),status=403)
 def test_calibration_expiry_current_and_original_history_separate(self):
  day=self.t.astimezone(m.BEIJING).date().isoformat();p,_=self.point(calibration_until=day);p,_=self.observe(p);p=self.review(p)
  with patch.object(m,'now',return_value=(self.t+timedelta(days=1)).isoformat()):p=self.request('/points/'+str(p['id']))
  self.assertEqual(p['current']['manual']['state'],'calibration_expired');self.assertEqual(p['observations'][0]['original_assessment']['state'],'within_limits')
 def test_late_point_review_does_not_certify_previous_measurement(self):
  p,_=self.point(False);p,_=self.observe(p);self.f.user.username='other';p=self.act(p,'approve','points')
  self.assertEqual(p['current']['manual']['state'],'point_review_after_observation');self.act(p['observations'][0],'review',status=409)
 def test_reads_do_not_create_measurements_or_audit(self):
  p,_=self.point();p,_=self.observe(p)
  with connection() as d:before=list(d.iterdump())
  self.request('/points');self.request('/points/'+str(p['id']))
  with connection() as d:self.assertEqual(before,list(d.iterdump()))
