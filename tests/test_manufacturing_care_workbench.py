import json,unittest
from uuid import uuid4
from unittest.mock import patch
import test_manufacturing_care as fixture
from app.manufacturing.store import connection

class CareWorkbenchTests(unittest.TestCase):
    setUp=fixture.EquipmentCareTests.setUp
    tearDown=fixture.EquipmentCareTests.tearDown
    task=fixture.EquipmentCareTests.task
    action=fixture.EquipmentCareTests.action
    certificate=fixture.EquipmentCareTests.certificate

    def insert(self,**changes):
        fields={'request_id':str(uuid4()),'equipment_id':'SZ-PROD-001','kind':'check','title':'合成维护任务','owner':'test-owner','due_date':'2025-01-02','evidence':'隔离软件验收专用记录','status':'planned','revision':0,'created_at':'2025-01-01T00:00:00Z','created_by':'test-engineer'}|changes
        with connection() as db:return db.execute('INSERT INTO care_tasks('+','.join(fields)+') VALUES ('+','.join('?' for _ in fields)+')',list(fields.values())).lastrowid
    def read(self,**params):
        with patch('app.manufacturing.care.now',return_value='2025-01-02T16:00:00Z'):
            r=self.client.get('/m/care',params=params);self.assertEqual(r.status_code,200,r.text);return r.json()
    def pending(self,kind='check'):
        t,_=self.task(kind);t=self.action(t,'start').json();return self.action(t,'submit',**(self.certificate() if kind=='calibration' else {})).json()

    def test_full_history_summary_paging_stable_after_200(self):
        ids=[self.insert(title=f'合成维护-{i:03}') for i in range(240)]
        first=self.read();self.assertEqual(first['total'],240);self.assertEqual(first['summary']['open'],240)
        self.assertEqual([t['id'] for t in first['tasks']],list(reversed(ids))[:25]);self.assertTrue(first['has_more'])
        last=self.read(offset=225);self.assertEqual(len(last['tasks']),15);self.assertFalse(last['has_more']);self.assertEqual(last['tasks'][-1]['id'],ids[0]);self.assertEqual(last['summary'],first['summary'])
    def test_search_equipment_name_id_owner_literal_and_combined_filters(self):
        ident=self.insert(title='原_任务 100%',kind='maintenance');self.insert(equipment_id='SZ-PROD-002',owner='second')
        for q in ('上板机','100%',str(ident),'TEST-OWNER'):
            r=self.read(q=q,kind='maintenance',equipment='SZ-PROD-001');self.assertEqual(r['total'],1);self.assertEqual(r['tasks'][0]['id'],ident)
        self.assertEqual(self.read(q='%')['total'],1);self.assertEqual(self.read(q='_')['total'],1)
    def test_state_and_overdue_filters_do_not_change_summary(self):
        self.insert();self.insert(status='closed');self.insert(status='pending_review',due_date='2025-01-03');self.insert(due_date='2025-01-04')
        r=self.read();self.assertEqual(r['summary'],{'records':4,'open':3,'overdue':1,'pending_review':1})
        filtered=self.read(status='pending_review');self.assertEqual(filtered['total'],1);self.assertEqual(filtered['summary'],r['summary'])
        self.assertEqual(self.read(overdue=True)['total'],1);self.assertEqual(self.read(status='closed',overdue=True)['total'],0)
    def test_beijing_deadline_not_host_or_utc_date(self):
        self.insert(due_date='2025-01-02');self.insert(due_date='2025-01-03')
        r=self.read();self.assertEqual(r['as_of'],'2025-01-03');self.assertEqual(r['timezone'],'Asia/Shanghai');self.assertEqual(r['summary']['overdue'],1)
    def test_unknown_filter_bounds_and_no_store_auth(self):
        for params in ({'kind':'UNKNOWN'},{'status':'UNKNOWN'},{'equipment':'UNKNOWN'},{'offset':-1},{'offset':5001},{'limit':101},{'limit':0},{'q':'x'*121}):self.assertEqual(self.client.get('/m/care',params=params).status_code,422)
        t,_=self.task('check');self.assertEqual(self.client.get('/m/care').headers['cache-control'],'no-store');self.assertEqual(self.client.get('/m/care/'+str(t['id'])).headers['cache-control'],'no-store')
        self.app.dependency_overrides.clear();self.assertEqual(self.client.get('/m/care').status_code,401)
    def test_bad_task_retains_pointer_and_withholds_range_counts(self):
        bad=self.insert(due_date='PRIVATE-BAD-DATE');good=self.insert()
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['total'],1);self.assertEqual(r['tasks'][0]['id'],good);self.assertEqual(r['problems'][0]['task_id'],bad);self.assertTrue(all(v is None for v in r['summary'].values()));self.assertNotIn('PRIVATE-BAD-DATE',json.dumps(r))
        self.assertEqual(self.client.get('/m/care/'+str(bad)).status_code,409)
    def test_query_scope_excludes_unrelated_corrupt_task(self):
        self.insert(kind='fault',due_date='BAD');self.insert(kind='maintenance');self.assertFalse(self.read(kind='maintenance')['partial'])
    def test_latest_submission_requires_other_admin_no_partial_write(self):
        t=self.pending();before=t['revision'];self.assertEqual(self.action(t,'approve').status_code,409)
        r=self.client.get('/m/care/'+str(t['id'])).json();self.assertEqual(r['revision'],before);self.assertEqual(len(r['events']),2)
        self.user.username='independent-reviewer';self.user.is_admin=False;self.assertEqual(self.action(t,'approve').status_code,403)
        self.user.is_admin=True;approved=self.action(t,'approve').json();self.assertEqual(approved['status'],'closed')
    def test_reject_and_resubmit_independence_uses_latest_submitter(self):
        t=self.pending();t=self.action(t,'reject').json();self.user.username='second-submitter';t=self.action(t,'submit').json()
        self.assertEqual(self.action(t,'approve').status_code,409);self.user.username='test-engineer';r=self.action(t,'approve');self.assertEqual(r.status_code,200,r.text);self.assertEqual(len(r.json()['events']),5)
    def test_approve_idempotency_and_stale_revision(self):
        t=self.pending();self.user.username='reviewer';request=str(uuid4());r=self.action(t,'approve',request_id=request);self.assertEqual(r.status_code,200)
        self.assertEqual(self.action(t,'approve',request_id=request).status_code,200);self.assertEqual(self.action(t,'approve').status_code,409)
        self.assertEqual(self.action(t,'approve',request_id=request,evidence='不同证据不得重用').status_code,409)
    def test_corrupt_submission_is_controlled_error_no_approval(self):
        t=self.pending();rid=t['events'][-1]['id']
        with connection() as db:db.execute('UPDATE care_events SET payload=? WHERE id=?',('PRIVATE-SOURCE-SECRET',rid))
        r=self.client.get('/m/care/'+str(t['id']));self.assertEqual(r.status_code,409);self.assertNotIn('PRIVATE-SOURCE-SECRET',r.text)
        self.user.username='other';self.assertEqual(self.action(t,'approve').status_code,409)
        with connection() as db:self.assertEqual(db.execute('SELECT status FROM care_tasks WHERE id=?',(t['id'],)).fetchone()[0],'pending_review')
    def test_calibration_independent_metadata_and_old_self_review_preserved(self):
        t=self.pending('calibration');self.user.username='reviewer';t=self.action(t,'approve').json()
        c=self.client.get('/m/care').json()['calibration']['SZ-INSP-046'];self.assertTrue(c['independent_review']);self.assertEqual(c['submitted_by'],'test-engineer');self.assertEqual(c['reviewer'],'reviewer')
        with connection() as db:db.execute('UPDATE care_events SET actor=? WHERE id=?',('test-engineer',t['events'][-1]['id']))
        c=self.client.get('/m/care').json()['calibration']['SZ-INSP-046'];self.assertFalse(c['independent_review']);self.assertEqual(c['certificate'],'TEST-CERT-001')
    def test_corrupt_latest_certificate_does_not_fall_back_to_old_valid_one(self):
        t=self.pending('calibration');self.user.username='reviewer';self.action(t,'approve')
        self.user.username='author';t=self.pending('calibration');self.user.username='reviewer';t=self.action(t,'approve').json()
        with connection() as db:db.execute('UPDATE care_events SET payload=? WHERE id=?',('{}',t['events'][-2]['id']))
        r=self.client.get('/m/care').json();self.assertEqual(r['calibration'],{});self.assertEqual(r['calibration_problems_total'],1);self.assertEqual(r['calibration_problems'][0]['task_id'],t['id'])
    def test_reads_leave_original_rows_schema_sequences_unchanged(self):
        self.pending();
        with connection() as db:before=list(db.iterdump())
        self.read();self.client.get('/m/care/1')
        with connection() as db:self.assertEqual(list(db.iterdump()),before)
    def test_compact_date_does_not_sort_as_an_iso_plan(self):
        self.insert(due_date='20250102');r=self.read();self.assertTrue(r['partial']);self.assertIsNone(r['summary']['overdue'])
    def test_corrupted_approval_evidence_is_not_current_certificate(self):
        t=self.pending('calibration');self.user.username='reviewer';t=self.action(t,'approve').json()
        with connection() as db:db.execute('UPDATE care_events SET payload=? WHERE id=?',('PRIVATE-APPROVAL-CORRUPT',t['events'][-1]['id']))
        r=self.client.get('/m/care').json();self.assertEqual(r['calibration'],{});self.assertEqual(r['calibration_problems_total'],1);self.assertNotIn('PRIVATE-APPROVAL-CORRUPT',json.dumps(r))
