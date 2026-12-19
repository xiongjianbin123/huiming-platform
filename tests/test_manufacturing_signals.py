import json
import sqlite3
import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from uuid import uuid4
import test_manufacturing as fixture
from app.manufacturing import signals as m
from app.manufacturing.store import connection
from app.routers import manufacturing_signals

class SignalTests(unittest.TestCase):
    tearDown=fixture.ManufacturingTests.tearDown
    def setUp(self):
        fixture.ManufacturingTests.setUp(self);self.app.include_router(manufacturing_signals.router,prefix='/m')
        self.at=datetime.now(timezone.utc);self.actual=(self.at-timedelta(seconds=10)).isoformat()
    def payload(self,**fields):
        return {'request_id':str(uuid4()),'equipment_id':'SZ-PROD-007','origin':'import','state':'running','observed_at':self.actual,'max_age_seconds':300,'source_name':'验收合成采集','external_device_id':'TEST-REFLOW-7','reference':str(uuid4()),'evidence':'隔离数据库的合成状态记录，不是实际采集','quality':'good'}|fields
    def record(self,**fields):
        p=self.payload(**fields);r=self.client.post('/m/signals',json=p);self.assertEqual(r.status_code,201,r.text);return r.json(),p
    def action(self,r,action='verify',**fields):
        return self.client.post(f"/m/signals/records/{r['id']}/actions",json={'request_id':str(uuid4()),'revision':r['revision'],'action':action,'reference':'TEST-CHECK','evidence':'另一验收人员核对来源、实际采集时间和声明'}|fields)
    def verified(self,**fields):
        self.user.username='test-observer';r,_=self.record(**fields);self.user.username='independent-reviewer';response=self.action(r);self.assertEqual(response.status_code,200,response.text);return response.json()
    def state(self,**fields):
        r=self.client.get('/m/signals',params={'equipment':'SZ-PROD-007',**fields});self.assertEqual(r.status_code,200,r.text);return r.json()['items'][0]
    def test_canonical_equipment_zone_process_filters(self):
        r=self.client.get('/m/signals').json();self.assertEqual(r['total'],76);self.assertEqual(r['summary']['equipment'],76);self.assertEqual(r['summary']['fresh'],0)
        self.assertTrue(all(e['assessment']['state']=='missing' for e in r['items']))
        self.assertEqual(self.client.get('/m/signals?process=H-SOP-04').json()['items'][0]['equipment_id'],'SZ-PROD-007')
        self.assertEqual(self.client.get('/m/signals?q=回流焊炉操作').json()['items'][0]['equipment_id'],'SZ-PROD-007')
        for fields in [{'equipment_id':'FAKE'},{'origin':'live'},{'state':'normal'},{'max_age_seconds':True},{'max_age_seconds':'300'},{'max_age_seconds':0},{'observed_at':'2026-01-01'},{'observed_at':'2999-01-01T00:00:00Z'},{'external_device_id':''},{'quality':'reported'},{'yield':99},{'retained':'true'}]:
            self.assertEqual(self.client.post('/m/signals',json=self.payload(**fields)).status_code,422,fields)
    def test_independent_review_before_effective_state(self):
        r,_=self.record();self.assertEqual(self.state()['assessment']['state'],'unreviewed');self.assertEqual(self.state()['assessment']['effective_state'],'unknown')
        self.assertEqual(self.action(r).status_code,409);self.user.username='reviewer';self.user.is_admin=False;self.assertEqual(self.action(r).status_code,403)
        self.user.is_admin=True;r=self.action(r).json();self.assertTrue(r['review_after_capture']);s=self.state();self.assertEqual(s['assessment']['state'],'fresh');self.assertEqual(s['assessment']['effective_state'],'running');self.assertFalse(s['assessment']['operational_connection'])
    def test_expiry_exact_boundary_and_late_review_do_not_refresh(self):
        r=self.verified(max_age_seconds=60);expiry=datetime.fromisoformat(r['expires_at'])
        with patch.object(m,'clock',return_value=expiry-timedelta(microseconds=1)):self.assertEqual(self.state()['assessment']['state'],'fresh')
        with patch.object(m,'clock',return_value=expiry):self.assertEqual(self.state()['assessment']['state'],'expired');self.assertEqual(self.state()['assessment']['effective_state'],'unknown')
        late=self.verified(max_age_seconds=1,observed_at=(self.at-timedelta(hours=1)).isoformat());self.assertEqual(self.state()['latest']['id'],r['id'])
        self.assertEqual(m.assessment(late,m.clock())['state'],'expired')
    def test_capture_separate_from_last_change_and_receive_time(self):
        old=(self.at-timedelta(days=10)).isoformat();r=self.verified(source_changed_at=old)
        self.assertEqual(r['payload']['source_changed_at'],old.replace('+00:00','Z'))
        self.assertEqual(self.state()['assessment']['state'],'fresh')
        future=(self.at+timedelta(seconds=10)).isoformat();self.assertEqual(self.client.post('/m/signals',json=self.payload(source_changed_at=future)).status_code,422)
        self.assertEqual(self.client.post('/m/signals',json=self.payload(source_changed_at=self.at.isoformat())).status_code,422)
    def test_bad_uncertain_unknown_quality_never_effective_running(self):
        for i,quality in enumerate(('bad','uncertain','unknown')):
            r=self.verified(quality=quality,observed_at=(self.at-timedelta(seconds=3-i)).isoformat());s=self.state();self.assertEqual(s['latest']['id'],r['id']);self.assertEqual(s['assessment']['effective_state'],'unknown');self.assertEqual(s['assessment']['state'],'quality_unknown')
    def test_manual_simulation_and_import_separate_no_connected_inference(self):
        for origin in ('manual','simulation'):
            r=self.verified(origin=origin,quality='reported',external_device_id='');s=self.state(origin=origin);self.assertEqual(s['latest']['id'],r['id']);self.assertFalse(s['assessment']['operational_connection'])
        self.assertEqual(self.state()['assessment']['state'],'missing');self.assertEqual(self.client.get('/m/overview').json()['connected_equipment'],0)
        self.assertEqual(self.client.post('/m/signals',json=self.payload(origin='manual')).status_code,422)
    def test_replayed_packet_reference_and_idempotency(self):
        r,p=self.record(retained=True);self.assertEqual(self.client.post('/m/signals',json=p).json()['id'],r['id'])
        self.assertEqual(self.client.post('/m/signals',json=p|{'state':'fault'}).status_code,409)
        self.assertEqual(self.client.post('/m/signals',json=p|{'request_id':str(uuid4())}).status_code,409)
        self.user.username='reviewer';self.assertEqual(self.client.post('/m/signals',json=p).status_code,409)
        r=self.action(r).json();self.assertTrue(r['payload']['retained']);self.assertEqual(r['payload']['observed_at'],self.actual.replace('+00:00','Z'))
    def test_older_late_import_does_not_replace_latest(self):
        new=self.verified();old=self.verified(observed_at=(self.at-timedelta(days=1)).isoformat(),state='fault');s=self.state();self.assertEqual(s['latest']['id'],new['id']);self.assertEqual(s['assessment']['effective_state'],'running')
        h=self.client.get('/m/signals/equipment/SZ-PROD-007').json();self.assertEqual([r['id'] for r in h['items']],[new['id'],old['id']])
    def test_pending_newest_does_not_fallback_to_verified_running(self):
        self.verified(observed_at=(self.at-timedelta(minutes=1)).isoformat());r,_=self.record(state='fault',observed_at=(self.at-timedelta(seconds=1)).isoformat())
        self.assertEqual(self.state()['latest']['id'],r['id']);self.assertEqual(self.state()['assessment']['effective_state'],'unknown')
    def test_void_latest_keeps_original_without_running_fallback(self):
        self.verified(observed_at=(self.at-timedelta(minutes=1)).isoformat());r=self.verified(state='fault');v=self.action(r,'void').json();self.assertEqual(v['payload']['state'],'fault');self.assertEqual(len(v['actions']),2)
        s=self.state();self.assertEqual(s['assessment']['state'],'void');self.assertEqual(s['assessment']['effective_state'],'unknown')
        self.assertEqual(self.action(v).status_code,409)
    def test_same_capture_conflict_holds_effective_state(self):
        one=self.verified();two=self.verified(state='fault');s=self.state();self.assertEqual(s['assessment']['state'],'conflict');self.assertEqual(s['assessment']['effective_state'],'unknown');self.assertEqual({p['signal_id'] for p in s['problems']},{one['id'],two['id']})
    def test_action_idempotency_stale_revision_and_sha_freeze(self):
        r,_=self.record();self.user.username='reviewer';p={'request_id':str(uuid4()),'revision':0,'action':'verify','reference':'TEST-VERIFY','evidence':'合成状态独立核对'};url=f"/m/signals/records/{r['id']}/actions"
        self.assertEqual(self.client.post(url,json=p).status_code,200);self.assertEqual(len(self.client.post(url,json=p).json()['actions']),1)
        self.assertEqual(self.client.post(url,json=p|{'evidence':'不同核对证据'}).status_code,409)
        self.assertEqual(self.client.post(url,json=p|{'request_id':str(uuid4()),'action':'void'}).status_code,409)
        with connection() as db:db.execute("UPDATE equipment_signal_actions SET original_sha256='invalid' WHERE signal_id=?",(r['id'],))
        self.assertEqual(self.client.get(f"/m/signals/records/{r['id']}").status_code,409);self.assertEqual(self.state()['assessment']['state'],'unreadable')
    def test_corrupt_history_never_hidden_as_no_records_or_old_running(self):
        first=self.verified(observed_at=(self.at-timedelta(days=1)).isoformat());self.verified()
        with connection() as db:db.execute("UPDATE equipment_signals SET payload='private-invalid-payload' WHERE id=?",(first['id'],))
        s=self.state();self.assertEqual(s['assessment']['state'],'unreadable');self.assertEqual(s['assessment']['effective_state'],'unknown');self.assertNotIn('private-invalid-payload',json.dumps(s))
        h=self.client.get('/m/signals/equipment/SZ-PROD-007').json();self.assertTrue(h['partial']);self.assertEqual(h['original_total'],2);self.assertEqual(h['total'],1)
    def test_unassignable_original_makes_summary_partial(self):
        self.verified(observed_at=(self.at-timedelta(minutes=1)).isoformat())
        r,_=self.record()
        with connection() as db:db.execute("UPDATE equipment_signals SET equipment_id='UNASSIGNABLE' WHERE id=?",(r['id'],))
        s=self.client.get('/m/signals').json();self.assertTrue(s['partial']);self.assertIsNone(s['summary']['fresh']);self.assertEqual(s['summary']['equipment'],76);self.assertEqual(s['unassigned_problems'][0]['signal_id'],r['id'])
        self.assertTrue(all(e['assessment']['effective_state']=='unknown' for e in s['items']))
        h=self.client.get('/m/signals/equipment/SZ-PROD-007').json();self.assertTrue(h['partial']);self.assertEqual(h['current']['assessment']['state'],'unreadable');self.assertEqual(h['unassigned_problems'][0]['signal_id'],r['id'])
    def test_history_beyond_200_full_count_and_latest(self):
        with connection() as db:
            for i in range(240):
                payload={k:v for k,v in self.payload(observed_at=(self.at-timedelta(minutes=240-i)).isoformat(),reference=str(i)).items() if k!='request_id'}
                payload=m.SignalPayload.model_validate(payload).model_dump(mode='json');db.execute('INSERT INTO equipment_signals(request_id,equipment_id,origin,payload,source_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?)',(str(uuid4()),'SZ-PROD-007','import',m.encode(payload),m.sha(payload),'test',m.clock().isoformat()))
        r=self.client.get('/m/signals/equipment/SZ-PROD-007?offset=225').json();self.assertEqual(r['total'],240);self.assertEqual(len(r['items']),15);self.assertFalse(r['has_more']);self.assertEqual(r['current']['latest']['id'],240)
    def test_private_nostore_and_bounds(self):
        r,_=self.record();self.assertEqual(self.client.get('/m/signals').headers['cache-control'],'no-store')
        for q in ('origin=live','state=invalid','zone=FAKE','process=FAKE','equipment=FAKE'):self.assertEqual(self.client.get('/m/signals?'+q).status_code,422)
        for q in ('offset=-1','limit=101'):self.assertEqual(self.client.get('/m/signals/equipment/SZ-PROD-007?'+q).status_code,422)
        self.app.dependency_overrides.clear()
        for p in ('/m/signals','/m/signals/equipment/SZ-PROD-007',f"/m/signals/records/{r['id']}"):self.assertEqual(self.client.get(p).status_code,401)
    def test_missing_database_table_is_controlled_not_zero(self):
        with patch.object(m,'matrix',side_effect=sqlite3.OperationalError('private-database-path')):
            response=self.client.get('/m/signals');self.assertEqual(response.status_code,503);self.assertNotIn('private-database-path',response.text)
    def test_revision_and_registration_order_corruption_hold_state(self):
        r=self.verified()
        with connection() as db:db.execute('UPDATE equipment_signals SET revision=9 WHERE id=?',(r['id'],))
        self.assertEqual(self.state()['assessment']['state'],'unreadable')
        with connection() as db:db.execute('UPDATE equipment_signals SET revision=1,created_at=? WHERE id=?',((self.at-timedelta(days=1)).isoformat(),r['id']))
        self.assertEqual(self.state()['assessment']['state'],'unreadable')
    def test_void_action_cannot_precede_verification(self):
        r=self.verified();r=self.action(r,'void').json()
        with connection() as db:db.execute('UPDATE equipment_signal_actions SET created_at=? WHERE id=?',(r['created_at'],r['actions'][-1]['id']))
        self.assertEqual(self.state()['assessment']['state'],'unreadable')
