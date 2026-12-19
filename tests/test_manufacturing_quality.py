import json
import unittest
from uuid import uuid4
import test_manufacturing_lab as fixture
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import connection
from app.routers import manufacturing_quality


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.LaboratoryTests();self.f.setUp();self.c=self.f.client
        self.f.app.include_router(manufacturing_quality.router,prefix='/m')
        self.f.unit('QA-001')
    def tearDown(self): self.f.tearDown()
    def read(self,**params):
        response=self.c.get('/m/quality/analysis',params=params)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()
    def event(self,result='pass',at='2025-01-01T08:00:00+08:00',serial='QA-001',**fields):
        revision=self.c.get('/m/units/'+serial).json()['revision']
        body={'request_id':str(uuid4()),'revision':revision,'kind':'inspection','title':'合成判定项目',
              'equipment_id':'SZ-INSP-047','process_id':'H-SOP-01','evidence':'隔离软件验证，非实测',
              'inspection_scope':'individual','result':result,'occurred_at':at}|fields
        r=self.c.post('/m/units/'+serial+'/events',json=body)
        self.assertEqual(r.status_code,201,r.text)
        return r.json()
    def test_authentication_bounds_and_no_store(self):
        self.f.app.dependency_overrides.clear()
        self.assertEqual(self.c.get('/m/quality/analysis').status_code,401)
        self.f.app.dependency_overrides[get_current_wms_user]=lambda:self.f.user
        self.f.user.is_admin=False
        self.assertEqual(self.c.get('/m/quality/analysis').headers['Cache-Control'],'no-store')
        for params in ({'scope':'all'},{'product':'UNKNOWN'},{'equipment':'UNKNOWN'},{'process':'UNKNOWN'},
                       {'start':'2025-01-03','end':'2025-01-01'},{'start':'invalid'},{'limit':51},{'offset':-1},{'offset':5001}):
            self.assertEqual(self.c.get('/m/quality/analysis',params=params).status_code,422)
    def test_empty_is_no_rate_not_perfect_yield(self):
        r=self.read();self.assertEqual(r['total'],0);self.assertIsNone(r['summary']['first_pass_percent']);self.assertFalse(r['partial'])
    def test_fail_then_pass_keeps_original_and_pending_issue(self):
        self.event('fail');self.event('pass','2025-01-01T09:00:00+08:00')
        r=self.read();s=r['summary']
        self.assertEqual((s['attempts'],s['fail'],s['retests'],s['first'],s['first_pass_percent']),(2,1,1,1,0))
        self.assertEqual((s['unresolved'],s['recovered_failures']),(1,1))
        self.assertEqual(next(signal for signal in r['signals'] if signal['code']=='pass_not_closed')['count'],1)
        failure=next(x for x in r['items'] if x['result']=='fail')
        self.assertIn('event=1',failure['href']);self.assertEqual(failure['issue']['status'],'open')
        self.assertEqual(r['items'][0]['first_href'],failure['href'])
    def test_first_attempt_not_reset_by_date_filter_and_no_future_recovery(self):
        self.event('fail');self.event('pass','2025-01-02T08:00:00+08:00')
        r=self.read(start='2025-01-02',end='2025-01-02');self.assertEqual(r['summary']['first'],0)
        self.assertEqual(r['items'][0]['attempt'],2);self.assertIsNone(r['summary']['first_pass_percent'])
        r=self.read(end='2025-01-01');self.assertEqual(r['summary']['recovered_failures'],0)
        self.assertEqual(next(x for x in r['signals'] if x['code']=='pass_not_closed')['count'],0)
    def test_actual_beijing_day_and_backfilled_order(self):
        self.event('pass','2025-01-02T08:00:00+08:00');self.event('fail','2025-01-01T16:10:00+00:00')
        r=self.read(start='2025-01-02',end='2025-01-02');self.assertEqual(r['total'],2)
        self.assertEqual(r['summary']['first_pass_percent'],0)
        self.assertEqual([x['attempt'] for x in r['items']],[2,1])
    def test_changed_conditions_remain_separate(self):
        self.event('pass',lower=0,upper=10,measured=5,unit='V')
        self.event('pass','2025-01-01T09:00:00+08:00',lower=0,upper=20,measured=5,unit='V')
        self.event('pass','2025-01-01T10:00:00+08:00',title='另一个项目')
        r=self.read();self.assertEqual(r['summary']['first'],3);self.assertEqual(r['summary']['retests'],0)
        self.assertEqual(len({x['condition_id'] for x in r['items']}),3)
    def test_four_scopes_not_aggregated(self):
        for i,scope in enumerate(('individual','sampling','type','research')):
            self.event('fail',f'2025-01-01T{8+i:02}:00:00+08:00',inspection_scope=scope)
        for scope in ('individual','sampling','type','research'):
            r=self.read(scope=scope);self.assertEqual(r['total'],1);self.assertEqual(r['items'][0]['scope'],scope)
    def test_device_product_and_process_filters(self):
        self.event('fail');self.event('pass','2025-01-01T09:00:00+08:00',equipment_id='SZ-INSP-046',process_id='')
        self.assertEqual(self.read(equipment='SZ-INSP-046')['total'],1)
        self.assertEqual(self.read(process='H-SOP-01')['total'],1)
        other=next(p['id'] for p in manufacturing_quality.CATALOG['products'] if p['id']!='XQ-FHZD-01')
        self.assertEqual(self.read(product=other)['total'],0)
    def test_laboratory_linked_measurements_count_once(self):
        t=self.f.start(**self.f.product_plan(unit='QA-001'));r,_=self.f.result(t,measured=11,result='fail');self.assertEqual(r.status_code,201,r.text)
        t=r.json();r,_=self.f.result(t,occurred_at='2025-01-02T08:03:00+08:00');self.assertEqual(r.status_code,201,r.text)
        r=self.read();self.assertEqual(r['total'],2);self.assertEqual(r['linked_duplicates'],2)
        self.assertEqual(r['summary']['retests'],1);self.assertEqual(r['summary']['first_pass_percent'],0)
        self.assertEqual({x['kind'] for x in r['items']},{'event'})
    def test_unlinked_research_results_have_original_lab_evidence(self):
        t=self.f.start();r,_=self.f.result(t,measured=11,result='fail');t=r.json()
        r,_=self.f.result(t,occurred_at='2025-01-02T08:03:00+08:00');self.assertEqual(r.status_code,201,r.text)
        data=self.read(scope='research');self.assertEqual(data['total'],2);self.assertEqual(data['linked_duplicates'],0)
        self.assertEqual(data['summary']['retests'],1);self.assertEqual(data['items'][0]['kind'],'laboratory')
        self.assertIn('lab_task=1',data['items'][0]['href']);self.assertEqual(self.read()['total'],0)
    def test_separate_lab_project_ids_with_equal_names_are_not_merged(self):
        test=self.f.plan['tests'][0]
        t=self.f.start(tests=[test,test|{'id':'SECOND-PROJECT'}])
        r,_=self.f.result(t,measured=11,result='fail');self.assertEqual(r.status_code,201,r.text);t=r.json()
        r,_=self.f.result(t,occurred_at='2025-01-02T08:03:00+08:00');self.assertEqual(r.status_code,201,r.text);t=r.json()
        r,_=self.f.result(t,test_id='SECOND-PROJECT');self.assertEqual(r.status_code,201,r.text)
        data=self.read(scope='research');self.assertFalse(data['partial']);self.assertEqual(data['total'],3)
        self.assertEqual(data['summary']['first'],2);self.assertEqual(data['summary']['first_pass_percent'],50)
        self.assertEqual(data['summary']['retests'],1)
    def test_missing_actual_time_flagged_not_registration_fallback(self):
        self.event(at=None);self.event('pass','2025-01-02T08:00:00+08:00')
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['total'],1);self.assertEqual(r['problems_total'],1)
        self.assertIsNone(r['summary']['first_pass_percent']);self.assertIn('event=1',r['problems'][0]['href'])
    def test_malformed_record_source_and_broken_lab_link(self):
        t=self.f.start(**self.f.product_plan(unit='QA-001'));r,_=self.f.result(t);self.assertEqual(r.status_code,201)
        with connection() as db: original=json.loads(db.execute('SELECT payload FROM events').fetchone()[0])
        for field,value in [('measured',8),('inspection_scope','sampling'),('equipment_id','SZ-INSP-046'),('lower',-1)]:
            payload=original|{field:value}
            with connection() as db: db.execute('UPDATE events SET payload=?',(json.dumps(payload),))
            r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['problems_total'],1);self.assertIsNone(r['summary']['first_pass_percent'])
        for field in ('sample_id','test_id','plan_sha256'):
            payload=original|{'lab_reference':original['lab_reference']|{field:'WRONG'}}
            with connection() as db: db.execute('UPDATE events SET payload=?',(json.dumps(payload),))
            r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['problems_total'],1);self.assertIsNone(r['summary']['first_pass_percent'])
        with connection() as db: db.execute("UPDATE events SET payload='PRIVATE-INVALID-JSON'")
        r=self.read();self.assertTrue(r['partial']);self.assertNotIn('PRIVATE-INVALID-JSON',json.dumps(r))
        self.assertEqual(r['problems_total'],2)
        with connection() as db: db.execute('DROP TABLE lab_results')
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(next(x for x in r['sources'] if x['kind']=='laboratory')['state'],'unavailable')
    def test_frozen_calibration_late_review_and_missing_not_invalid_outcome(self):
        approval=self.f.certificate()
        self.event(calibration_approval_id=approval)
        r=self.read();self.assertEqual(next(s for s in r['signals'] if s['code']=='calibration_late')['count'],1)
        self.assertEqual(next(s for s in r['signals'] if s['code']=='calibration_missing')['count'],0)
        self.assertFalse(r['partial']);self.assertEqual(r['summary']['first_pass_percent'],100)
    def test_current_issue_closure_does_not_delete_original_failure(self):
        self.event('fail');self.event('pass','2025-01-01T09:00:00+08:00')
        with connection() as db: db.execute("UPDATE issues SET status='resolved'")
        r=self.read();self.assertEqual(r['summary']['fail'],1);self.assertEqual(r['summary']['unresolved'],0)
        self.assertEqual(next(s for s in r['signals'] if s['code']=='pass_not_closed')['count'],0)
    def test_repeated_failures_latest_failure_hides_no_history(self):
        self.event('fail');self.event('pass','2025-01-01T09:00:00+08:00');self.event('fail','2025-01-01T10:00:00+08:00')
        r=self.read();self.assertEqual(r['summary']['recovered_failures'],0)
        self.assertEqual(next(s for s in r['signals'] if s['code']=='repeat_failure')['count'],2)
    def test_same_time_does_not_invent_attempt_order(self):
        self.event('fail');self.event('pass')
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['total'],0)
        self.assertEqual(r['problems_total'],2);self.assertIsNone(r['summary']['first_pass_percent'])
    def test_route_review_flags_do_not_split_frozen_conditions(self):
        self.event('fail');self.event('pass','2025-01-01T09:00:00+08:00')
        with connection() as db:
            for row in db.execute('SELECT id,payload FROM events').fetchall():
                p=json.loads(row['payload']);p['route_reference']={'binding_id':1,'version_id':1,'content_sha256':'TEST','step_id':'STEP-01','mode':'route','review_after_event':row['id']==1,'first_article_references':[{'irrelevant':row['id']}]}
                db.execute('UPDATE events SET payload=? WHERE id=?',(json.dumps(p),row['id']))
        r=self.read();self.assertEqual(r['summary']['first'],1);self.assertEqual(r['summary']['retests'],1)
        with connection() as db:
            p=json.loads(db.execute('SELECT payload FROM events WHERE id=2').fetchone()[0]);p['route_reference']['content_sha256']='NEW-CONDITION'
            db.execute('UPDATE events SET payload=? WHERE id=2',(json.dumps(p),))
        r=self.read();self.assertEqual(r['summary']['first'],2);self.assertEqual(r['summary']['retests'],0)
    def test_full_counts_pagination_and_read_only(self):
        self.event()
        with connection() as db:
            p=json.loads(db.execute('SELECT payload FROM events').fetchone()[0])
            for i in range(1,240):
                p['occurred_at']=f'2025-01-02T{(i//60):02}:{i%60:02}:00+08:00'
                db.execute('INSERT INTO events(unit_id,request_id,payload,created_at,actor) VALUES(?,?,?,?,?)',('QA-001',str(uuid4()),json.dumps(p),'2026-01-01T00:00:00+00:00','test'))
            before=list(db.iterdump())
        r=self.read(offset=225);self.assertEqual(r['total'],240);self.assertEqual(len(r['items']),15);self.assertFalse(r['has_more'])
        self.assertEqual(r['summary']['retests'],239);self.assertEqual(r['summary']['first'],1)
        with connection() as db: self.assertEqual(before,list(db.iterdump()))
