import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
import test_manufacturing_environment as fixture
from app.manufacturing import environment as m, environment_tasks
from app.manufacturing.store import connection
from app.manufacturing.routes import encoded, fingerprint
from app.routers import manufacturing_tasks
from app.database_wms import get_wms_db


class EnvironmentTaskTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.EnvironmentTests();self.f.setUp();self.c=self.f.c
        self.f.f.app.include_router(manufacturing_tasks.router,prefix='/m')
        self.f.f.app.dependency_overrides[get_wms_db]=lambda:None
    def tearDown(self):self.f.tearDown()
    def read(self,**params):
        r=self.c.get('/m/tasks',params=params)
        self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.headers['Cache-Control'],'no-store')
        return r.json()
    def test_draft_independence_preparation_and_no_invented_responsibility(self):
        p,_=self.f.point(False);q=self.read(kind='environment_point');x=q['items'][0]
        self.assertEqual(x['review_entry']['state'],'other_reviewer');self.assertEqual(x['responsibility'],'role')
        self.assertFalse(x['assigned_to_me']);self.assertIsNone(x['deadline']);self.assertEqual(q['summary']['unassigned'],0)
        self.f.f.user.username='independent';self.assertEqual(self.read(kind='environment_point',mode='eligible_review')['total'],1)
        self.assertEqual(x['href'],f"/manufacturing?section=environment&env_id={p['id']}")
        self.f.act(p,'approve','points');self.assertEqual(self.read(kind='environment_point')['total'],0)
        self.f.point(False,criterion_reference='x');self.f.f.user.username='independent'
        self.assertEqual(self.read(kind='environment_point',mode='eligible_review')['total'],0)
    def test_pending_observation_independence_and_exact_original_identity(self):
        p,_=self.f.point();p,_=self.f.observe(p);r=p['observations'][0]
        q=self.read(kind='environment_observation');x=q['items'][0]
        self.assertEqual(x['review_entry']['state'],'other_reviewer');self.assertIn('env_observation='+str(r['id']),x['href'])
        self.assertIn('env_origin=manual',x['href']);self.assertEqual(x['original_href'],x['href'])
        self.f.f.user.username='independent';self.assertEqual(self.read(kind='environment_observation',mode='eligible_review')['total'],1)
        self.f.act(r,'review');self.assertEqual(self.read(kind='environment_observation')['total'],0)
    def test_ordinary_cannot_query_or_disclose_private_tables_and_counts(self):
        p,_=self.f.point(False,title='PRIVATE-POINT');self.f.observe(p,reference='PRIVATE-READING')
        self.f.f.user.is_admin=False
        with connection() as d:
            sql=[];d.set_trace_callback(sql.append)
            items,scopes,problems=environment_tasks.queue(d,'ordinary',False,self.f.t)
        self.assertEqual(sql,[]);self.assertEqual(items,[]);self.assertEqual(problems,[])
        self.assertTrue(all(s['state']=='restricted' and s['records'] is None and s['active'] is None for s in scopes))
        for kind,_ in environment_tasks.SCOPES:
            q=self.read(kind=kind);self.assertEqual(q['total'],0);self.assertFalse(q['partial']);self.assertNotIn('PRIVATE',json.dumps(q))
    def test_simulation_excluded_from_items_counts_and_stats(self):
        p,_=self.f.point();self.f.observe(p,origin='simulation',reference='PRIVATE-SIMULATION')
        q=self.read();self.assertEqual(q['total'],0);self.assertNotIn('PRIVATE-SIMULATION',json.dumps(q))
        self.assertEqual(next(s for s in q['scopes'] if s['kind']=='environment_observation')['records'],0)
        self.assertEqual(self.read(kind='environment_condition')['total'],0)
    def test_bad_quality_and_late_point_review_not_eligible(self):
        p,_=self.f.point();self.f.observe(p,origin='import',quality='bad');self.f.f.user.username='independent'
        x=self.read(kind='environment_observation')['items'][0];self.assertEqual(x['review_entry']['state'],'source_unreadable')
        self.assertEqual(self.read(kind='environment_observation',mode='eligible_review')['total'],0)
        p,_=self.f.point(False);p,_=self.f.observe(p);self.f.f.user.username='independent';self.f.act(p,'approve','points')
        self.assertEqual(self.read(kind='environment_observation',mode='eligible_review')['total'],0)
    def test_expiry_is_condition_attention_not_work_overdue(self):
        p,_=self.f.point();p,_=self.f.observe(p);p=self.f.review(p)
        at=m.instant(p['observations'][0]['fields']['observed_at'])
        for seconds,total in ((59.999,0),(60,1)):
            with patch('app.manufacturing.tasks.now',return_value=(at+timedelta(seconds=seconds)).isoformat()):
                q=self.read(kind='environment_condition');self.assertEqual(q['total'],total)
                if total:
                    x=q['items'][0];self.assertEqual(x['effective_status'],'expired');self.assertFalse(x['past_due']);self.assertIsNone(x['deadline'])
                    self.assertEqual(q['summary']['overdue'],0);self.assertNotIn('当前超限原值',' '.join(x['context']))
    def test_failure_retest_condition_exits_original_failure_kept(self):
        p,_=self.f.point();p,_=self.f.observe(p,'80',seconds=30);p=self.f.review(p)
        x=self.read(kind='environment_condition')['items'][0];self.assertEqual(x['effective_status'],'outside_limits')
        self.assertIn('当前超限原值 80 %RH',x['context'])
        p,_=self.f.observe(p,'50');p=self.f.review(p)
        self.assertEqual(self.read(kind='environment_condition')['total'],0)
        self.assertEqual(p['history_outside_limits'],1);self.assertEqual(p['observations'][1]['original_assessment']['state'],'outside_limits')
    def test_void_latest_remains_unknown_without_old_good_fallback(self):
        p,_=self.f.point();p,_=self.f.observe(p,seconds=30);p=self.f.review(p)
        p,_=self.f.observe(p);p=self.f.review(p);rid=p['observations'][0]['id'];self.f.act(p['observations'][0],'void')
        q=self.read(kind='environment_condition');x=q['items'][0];self.assertEqual(x['effective_status'],'voided')
        self.assertIn('env_observation='+str(rid),x['original_href']);self.assertNotIn('当前超限原值',' '.join(x['context']))
    def test_point_retirement_exits_conditions_preserves_pending_original_work(self):
        p,_=self.f.point();p,_=self.f.observe(p);self.f.act(p,'retire','points')
        self.assertEqual(self.read(kind='environment_condition')['total'],0)
        q=self.read(kind='environment_observation');self.assertEqual(q['total'],1);self.assertEqual(q['summary']['eligible_review'],0)
    def test_source_change_and_calibration_expiry_keep_history(self):
        d=m.EVIDENCE['documents'][0]
        with patch.object(m,'source_state',return_value='available'):
            p,_=self.f.point(document_id=d['id'],document_sha256=d['sha256'],calibration_until=self.f.t.astimezone(m.BEIJING).date().isoformat())
            p,_=self.f.observe(p,'80');p=self.f.review(p)
            with patch('app.manufacturing.tasks.now',return_value=(self.f.t+timedelta(days=1)).isoformat()):
                x=self.read(kind='environment_condition')['items'][0];self.assertEqual(x['effective_status'],'calibration_expired');self.assertFalse(x['past_due'])
        with patch.object(m,'source_state',return_value='changed'):
            q=self.read(kind='environment_condition');self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['effective_status'],'evidence_changed')
            p=self.f.request('/points/'+str(p['id']));self.assertEqual(p['history_outside_limits'],1)
    def test_corruption_controlled_pointers_no_values_and_unrelated_scope_clean(self):
        p,_=self.f.point();p,_=self.f.observe(p);p=self.f.review(p);ident=p['observations'][0]['id']
        with connection() as d:d.execute("UPDATE environment_observations SET payload='PRIVATE-BAD-READING' WHERE id=?",(ident,))
        q=self.read(kind='environment_condition');self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['effective_status'],'unreadable');self.assertNotIn('PRIVATE',json.dumps(q))
        self.assertFalse(self.read(kind='care')['partial'])
        q=self.read(kind='environment_observation');self.assertTrue(q['partial']);self.assertEqual(q['problems'][0]['id'],str(ident))
        self.assertIsNone(next(s for s in q['scopes'] if s['kind']=='environment_observation')['records'])
        with connection() as d:d.execute("UPDATE environment_points SET payload='PRIVATE-BAD-POINT' WHERE id=?",(p['id'],))
        q=self.read(kind='environment_point');self.assertTrue(q['partial']);self.assertEqual(q['total'],0);self.assertNotIn('PRIVATE',json.dumps(q))
    def test_unavailable_environment_does_not_erase_other_work(self):
        with connection() as d:d.execute('DROP TABLE environment_observations')
        q=self.read();self.assertTrue(q['partial']);self.assertTrue(all(s['state']=='unavailable' and s['records'] is None for s in q['scopes'] if s['kind'].startswith('environment_')))
        self.assertFalse(self.read(kind='care')['partial'])
    def test_full_history_210_literal_search_and_exact_lookup_beyond_first_page(self):
        p,_=self.f.point();p,_=self.f.observe(p)
        with connection() as d:
            base=dict(d.execute('SELECT * FROM environment_observations').fetchone())
            for ident in range(2,211):
                f=json.loads(base['payload']);f['reference']='ENV-QUEUE_'+str(ident)+'%';snap=json.loads(base['point_snapshot'])
                sha=fingerprint({'id':ident,'fields':f,'point':snap,'created_by':base['created_by'],'created_at':base['created_at']})
                d.execute('INSERT INTO environment_observations(id,request_id,point_id,payload,point_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?)',(ident,str(uuid4()),p['id'],encoded(f),base['point_snapshot'],sha,base['created_by'],base['created_at']))
        q=self.read(kind='environment_observation',offset=200);self.assertEqual(q['total'],210);self.assertEqual(len(q['items']),10);self.assertFalse(q['has_more'])
        q=self.read(kind='environment_observation',q='ENV-QUEUE_210%');self.assertEqual(q['total'],1);self.assertIn('env_observation=210',q['items'][0]['href'])
        self.assertEqual(self.read(kind='environment_observation',q="' OR 1=1 --")['total'],0)
        self.assertEqual(self.f.request('/observations/210')['fields']['reference'],'ENV-QUEUE_210%')
        self.assertEqual(self.read(kind='environment_condition')['items'][0]['effective_status'],'time_conflict')
    def test_reads_leave_all_original_records_actions_and_audit_unchanged(self):
        p,_=self.f.point();self.f.observe(p)
        with connection() as d:before=list(d.iterdump())
        self.read();self.read(kind='environment_observation',mode='created');self.read(kind='environment_condition')
        with connection() as d:self.assertEqual(before,list(d.iterdump()))
