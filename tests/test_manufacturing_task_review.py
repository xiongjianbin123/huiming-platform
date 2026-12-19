"""Original evidence and current viewer govern queue entry; no access grants or task copies."""
import json
import unittest
from datetime import datetime, timezone, timedelta
from uuid import uuid4
import test_manufacturing_tooling as tools
import test_manufacturing_signals as signals
from app.manufacturing.store import connection
from app.routers import manufacturing_tasks, manufacturing_signals, manufacturing_care


class ReviewQueueTests(unittest.TestCase):
    def setUp(self):
        tools.ToolingTests.setUp(self)
        self.at=datetime.now(timezone.utc);self.actual=(self.at-timedelta(seconds=10)).isoformat()
        for router in (manufacturing_tasks.router,manufacturing_signals.router,manufacturing_care.router):
            self.app.include_router(router,prefix='/m')
    tearDown=tools.ToolingTests.tearDown
    def read(self,**params):
        r=self.client.get('/m/tasks',params=params);self.assertEqual(r.status_code,200,r.text);return r.json()
    def tool(self,**fields):
        r=self.client.post('/m/tooling',json=tools.ToolingTests.payload(self,**fields));self.assertEqual(r.status_code,201,r.text);return r.json()
    def signal(self,**fields):
        r=self.client.post('/m/signals',json=signals.SignalTests.payload(self,**fields));self.assertEqual(r.status_code,201,r.text);return r.json()
    def test_sixteen_scopes_and_exact_links_to_original_real_sources(self):
        t=self.tool();s=self.signal();manual=self.signal(origin='manual',external_device_id='',quality='reported')
        self.signal(origin='simulation',external_device_id='',quality='reported',source_name='PRIVATE-SIMULATION')
        r=self.read();self.assertEqual(len(r['scopes']),16);self.assertEqual(r['total'],3)
        self.assertEqual(next(x for x in r['items'] if x['kind']=='tooling')['href'],f"/manufacturing?section=tooling&tool_id={t['id']}")
        imported=next(x for x in r['items'] if x['kind']=='signal' and x['id']==str(s['id']))
        self.assertIn('equipment=SZ-PROD-007',imported['href']);self.assertIn('signal_origin=import',imported['href']);self.assertIn('signal_record='+str(s['id']),imported['href'])
        self.assertIn('signal_origin=manual',next(x for x in r['items'] if x['id']==str(manual['id']) and x['kind']=='signal')['href'])
        self.assertNotIn('PRIVATE-SIMULATION',json.dumps(r));self.assertEqual(self.read(q='TEST-REFLOW-7')['total'],1)
        self.assertEqual(next(scope for scope in r['scopes'] if scope['kind']=='signal')['records'],2)
        self.assertEqual(self.read(q='TEST-SERIAL')['total'],1)
    def test_admin_identity_not_creator_assignment_or_query_override(self):
        self.tool();self.signal();self.assertEqual(self.read(mode='eligible_review')['total'],0)
        self.user.username='independent-reviewer';r=self.read(mode='eligible_review');self.assertEqual(r['total'],2)
        self.assertTrue(all(x['review_entry']['state']=='eligible' for x in r['items']))
        self.user.is_admin=False
        r=self.read();self.assertEqual(r['total'],2);self.assertEqual(r['summary']['eligible_review'],0)
        self.assertTrue(all(x['review_entry']['state']=='administrator_required' for x in r['items']))
        self.assertEqual(self.client.get('/m/tasks?mode=eligible_review&admin=true&username=test-engineer').json()['total'],0)
    def test_expired_signal_history_review_does_not_become_current_running(self):
        s=self.signal(observed_at=(self.at-timedelta(hours=1)).isoformat(),max_age_seconds=1)
        self.user.username='reviewer';r=self.read(mode='eligible_review');self.assertEqual(r['total'],1)
        self.assertIn('已过期',r['items'][0]['next_step']);self.assertFalse(r['items'][0]['past_due'])
        reviewed=self.client.post(f"/m/signals/records/{s['id']}/actions",json={'request_id':str(uuid4()),'revision':0,'action':'verify','reference':'TEST','evidence':'隔离独立历史核对'})
        self.assertEqual(reviewed.status_code,200,reviewed.text);self.assertEqual(self.read()['total'],0)
        state=self.client.get('/m/signals?equipment=SZ-PROD-007').json()['items'][0]['assessment']
        self.assertEqual(state['state'],'expired');self.assertEqual(state['effective_state'],'unknown')
    def test_original_verify_removes_task_without_new_task_or_access_tables(self):
        t=self.tool();self.user.username='reviewer'
        r=self.client.post(f"/m/tooling/{t['id']}/actions",json={'request_id':str(uuid4()),'revision':0,'action':'verify','reference':'TEST','evidence':'隔离独立实物核对'})
        self.assertEqual(r.status_code,200,r.text);self.assertEqual(self.read()['total'],0)
        with connection() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM tooling_assets').fetchone()[0],1)
            before=list(db.iterdump())
        self.read();self.read(mode='eligible_review')
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
    def test_care_latest_submitter_not_original_creator(self):
        r=self.client.post('/m/care',json={'request_id':str(uuid4()),'equipment_id':'SZ-PROD-001','kind':'check','title':'隔离维护核对','owner':'operator','due_date':self.at.date().isoformat(),'evidence':'隔离原维护依据'})
        self.assertEqual(r.status_code,201,r.text);t=r.json();creator=self.user.username
        def action(name):
            nonlocal t
            r=self.client.post(f"/m/care/{t['id']}/actions",json={'request_id':str(uuid4()),'revision':t['revision'],'action':name,'evidence':'隔离原作业核对依据'})
            self.assertEqual(r.status_code,200,r.text);t=r.json()
        self.user.username='operator';action('start');action('submit')
        self.assertEqual(self.read(mode='eligible_review')['total'],0)
        self.user.username=creator;self.assertEqual(self.read(mode='eligible_review')['total'],1)
        action('reject');action('submit')
        self.assertEqual(self.read(mode='eligible_review')['total'],0)
        self.user.username='operator';self.assertEqual(self.read(mode='eligible_review')['total'],1)
        with connection() as db:db.execute("UPDATE care_events SET payload='PRIVATE-BAD' WHERE task_id=? AND action='submit' AND id=(SELECT max(id) FROM care_events WHERE task_id=?)",(t['id'],t['id']))
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['summary']['eligible_review'],0)
        self.assertEqual(r['items'][0]['review_entry']['state'],'source_unreadable');self.assertNotIn('PRIVATE-BAD',json.dumps(r))
    def test_corrupt_tool_basis_and_signal_do_not_offer_review(self):
        t=self.tool();s=self.signal();self.user.username='reviewer'
        with connection() as db:
            db.execute("UPDATE tooling_assets SET equipment_ids='PRIVATE-BAD' WHERE id=?",(t['id'],))
            db.execute("UPDATE equipment_signals SET source_sha256='PRIVATE-BAD' WHERE id=?",(s['id'],))
        r=self.read(mode='eligible_review');self.assertTrue(r['partial']);self.assertEqual(r['total'],0)
        self.assertEqual(r['problems_total'],2);self.assertNotIn('PRIVATE-BAD',json.dumps(r))
    def test_missing_table_warns_without_erasing_other_scopes(self):
        self.signal();self.user.username='reviewer'
        with connection() as db:db.execute('DROP TABLE tooling_assets')
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['total'],1)
        self.assertEqual(next(x for x in r['scopes'] if x['kind']=='tooling')['state'],'unavailable')
    def test_damaged_manual_record_retains_origin_and_canonical_pointer(self):
        s=self.signal(origin='manual',quality='reported',external_device_id='')
        with connection() as db:db.execute("UPDATE equipment_signals SET source_sha256='PRIVATE-BAD' WHERE id=?",(s['id'],))
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['total'],0)
        href=r['problems'][0]['href'];self.assertIn('signal_origin=manual',href);self.assertIn('equipment=SZ-PROD-007',href)
        self.assertIn('signal_record='+str(s['id']),href);self.assertNotIn('PRIVATE-BAD',json.dumps(r))
    def test_full_history_counts_search_pagination_and_stable_summary(self):
        for i in range(210):self.signal(reference=f'TEST-HISTORY-{i:03}')
        self.user.username='reviewer'
        r=self.read(mode='eligible_review',kind='signal',offset=200,limit=25)
        self.assertEqual(r['total'],210);self.assertEqual(len(r['items']),10);self.assertFalse(r['has_more']);self.assertEqual(r['summary']['eligible_review'],210)
        self.assertEqual(self.read(q='TEST-HISTORY-209')['total'],1)
