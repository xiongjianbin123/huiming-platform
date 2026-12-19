import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.deps_wms_auth import get_current_wms_user
from app.routers import manufacturing,manufacturing_care,manufacturing_routes,manufacturing_lab
from app.manufacturing.store import connection

class LaboratoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,HM_MANUFACTURING_DB=str(Path(self.temp.name)/'manufacturing.db'));self.env.start()
        self.user=SimpleNamespace(username='synthetic-lab-author',is_admin=True)
        self.app=FastAPI()
        for router in (manufacturing.router,manufacturing_care.router,manufacturing_routes.router,manufacturing_lab.router):self.app.include_router(router,prefix='/m')
        self.app.dependency_overrides[get_current_wms_user]=lambda:self.user;self.client=TestClient(self.app)
        self.plan={'title':'隔离合成绝缘试验','owner':'合成试验员','scope':'research','product_id':'XQ-FHZD-01','reservation_start':'2025-01-02T08:00:00+08:00','reservation_end':'2025-01-02T10:00:00+08:00','evidence':'隔离软件测试计划，不是正式试验规范','samples':[{'id':'TEST-SAMPLE-1','description':'隔离合成样品','unit_id':None}],'tests':[{'id':'TEST-INSULATION','name':'合成绝缘测试','equipment_id':'SZ-INSP-047','basis':'合成规范，软件验证专用','calibration_required':False,'lower':0,'upper':10,'unit':'V'}]}
    def tearDown(self):self.env.stop();self.temp.cleanup()
    def create(self,**fields):
        b=copy.deepcopy(self.plan)|{'request_id':str(uuid4())}|fields;r=self.client.post('/m/laboratory',json=b);self.assertEqual(r.status_code,201,r.text);return r.json(),b
    def action(self,t,action,**fields):
        b={'request_id':str(uuid4()),'revision':t['revision'],'action':action,'evidence':'隔离合成动作记录'}
        if action=='start':b['occurred_at']='2025-01-02T08:01:00+08:00'
        if action=='submit':b.update(occurred_at='2025-01-02T08:10:00+08:00',report_reference='TEST-LAB-REPORT-A')
        if action=='approve':b['report_sha256']=next(a for a in reversed(t['actions']) if a['action']=='submit')['payload']['report_sha256']
        b.update(fields);return self.client.post(f"/m/laboratory/{t['id']}/actions",json=b),b
    def start(self,**fields):
        t,_=self.create(**fields);r,_=self.action(t,'start');self.assertEqual(r.status_code,200,r.text);return r.json()
    def result(self,t,**fields):
        b={'request_id':str(uuid4()),'revision':t['revision'],'sample_id':'TEST-SAMPLE-1','test_id':'TEST-INSULATION','measured':5,'result':'pass','occurred_at':'2025-01-02T08:02:00+08:00','evidence':'隔离合成测量记录'}
        s=t['plan']['samples'][0]
        if t['scope'] in ('individual','sampling'):b['unit_revision']=t['unit_states'][s['unit_id']]['revision']
        b.update(fields);return self.client.post(f"/m/laboratory/{t['id']}/results",json=b),b
    def unit(self,serial='TEST-LAB-UNIT',product='XQ-FHZD-01'):
        r=self.client.post('/m/units',json={'serial':serial,'product_id':product,'lot':'SYNTHETIC'});self.assertEqual(r.status_code,201,r.text);return r.json()
    def product_plan(self,scope='individual',unit='TEST-LAB-UNIT'):
        return {'scope':scope,'samples':[{'id':'TEST-SAMPLE-1','description':'合成单件样品','unit_id':unit}]}
    def certificate(self,valid_from='2025-01-01',valid_until='2025-12-31'):
        original=self.user.username
        r=self.client.post('/m/care',json={'request_id':str(uuid4()),'equipment_id':'SZ-INSP-047','kind':'calibration','title':'合成计量记录','owner':'合成计量员','due_date':'2025-01-01','evidence':'隔离软件验证证书'});t=r.json()
        for action in ('start','submit','approve'):
            b={'request_id':str(uuid4()),'revision':t['revision'],'action':action,'evidence':'合成证书核验记录'}
            if action=='submit':b.update(certificate='TEST-CERT-'+uuid4().hex[:8],valid_from=valid_from,valid_until=valid_until)
            if action=='approve':self.user.username=original+'-independent-calibration-reviewer'
            r=self.client.post(f"/m/care/{t['id']}/actions",json=b);self.assertEqual(r.status_code,200,r.text);t=r.json()
        self.user.username=original
        return t['events'][-1]['id']
    def test_authentication_and_admin_report_review(self):
        t=self.start();r,_=self.result(t);t=r.json();r,_=self.action(t,'submit');t=r.json()
        self.user.is_admin=False
        for action in ('approve','reject'):
            r,_=self.action(t,action);self.assertEqual(r.status_code,403)
        self.app.dependency_overrides.clear()
        for path in ['/m/laboratory',f"/m/laboratory/{t['id']}"]:
            self.assertEqual(self.client.get(path).status_code,401)
        self.assertEqual(self.client.post('/m/laboratory',json=self.plan|{'request_id':str(uuid4())}).status_code,401)
    def test_plan_validation_catalog_samples_products_and_immutable_plan(self):
        changes=[{'product_id':'UNKNOWN'},{'samples':[]},{'scope':'sampling'},{'reservation_start':'2025-01-02T08:00:00'},{'reservation_end':'2025-01-02T07:00:00+08:00'},{'samples':self.plan['samples']*2},{'tests':self.plan['tests']*2},{'tests':[self.plan['tests'][0]|{'equipment_id':'UNKNOWN'}]},{'tests':[self.plan['tests'][0]|{'lower':20}]},{'tests':[self.plan['tests'][0]|{'lower':None}]}]
        for change in changes:
            r=self.client.post('/m/laboratory',json=self.plan|{'request_id':str(uuid4())}|change);self.assertEqual(r.status_code,422,r.text)
        self.unit(product='XQ-SM-02' if 'XQ-SM-02' in manufacturing.PRODUCT_IDS else next(p for p in manufacturing.PRODUCT_IDS if p!='XQ-FHZD-01'))
        r=self.client.post('/m/laboratory',json=self.plan|self.product_plan()|{'request_id':str(uuid4())});self.assertEqual(r.status_code,422)
        r=self.client.post('/m/laboratory',json=self.plan|self.product_plan(unit='MISSING')|{'request_id':str(uuid4())});self.assertEqual(r.status_code,404)
        t,_=self.create(samples=[self.plan['samples'][0]|{'unit_id':''}]);self.assertIsNone(t['plan']['samples'][0]['unit_id'])
        self.assertEqual(self.client.patch(f"/m/laboratory/{t['id']}",json={}).status_code,405)
    def test_create_idempotency_and_conflicting_retries(self):
        t,b=self.create();self.assertEqual(self.client.post('/m/laboratory',json=b).json()['id'],t['id'])
        self.assertEqual(self.client.post('/m/laboratory',json=b|{'title':'另一个计划'}).status_code,409)
        self.user.username='another-actor';self.assertEqual(self.client.post('/m/laboratory',json=b).status_code,409)
        self.assertEqual(len(self.client.get('/m/laboratory').json()['items']),1)
    def test_reservation_overlap_same_instrument_timezone_adjacency_and_cancel(self):
        t,_=self.create()
        b=self.plan|{'request_id':str(uuid4()),'reservation_start':'2025-01-02T00:30:00Z'}
        self.assertEqual(self.client.post('/m/laboratory',json=b).status_code,409)
        second,_=self.create(reservation_start='2025-01-02T10:00:00+08:00',reservation_end='2025-01-02T11:00:00+08:00')
        other,_=self.create(tests=[self.plan['tests'][0]|{'equipment_id':'SZ-INSP-046'}])
        self.assertNotEqual(other['id'],second['id'])
        self.user.is_admin=False;self.user.username='another-actor';r,_=self.action(t,'cancel');self.assertEqual(r.status_code,403)
        self.user.is_admin=True;r,_=self.action(t,'cancel');self.assertEqual(r.status_code,200);self.assertEqual(r.json()['status'],'canceled')
        replacement,_=self.create();self.assertNotEqual(t['id'],replacement['id'])
    def test_start_clock_state_revision_idempotency_and_instrument_overrun(self):
        t,_=self.create()
        r,_=self.action(t,'start',occurred_at='2025-01-02T07:59:00+08:00');self.assertEqual(r.status_code,422)
        r,b=self.action(t,'start');t=r.json();self.assertEqual(self.client.post(f"/m/laboratory/{t['id']}/actions",json=b).json()['revision'],1)
        r,_=self.action(t,'start');self.assertEqual(r.status_code,409)
        second,_=self.create(reservation_start='2025-01-02T10:00:00+08:00',reservation_end='2025-01-02T11:00:00+08:00')
        r,_=self.action(second,'start',occurred_at='2025-01-02T10:01:00+08:00');self.assertEqual(r.status_code,409)
        r,_=self.result(t);t=r.json();r,_=self.action(t,'submit');self.assertEqual(r.status_code,200)
        r,_=self.action(second,'start',occurred_at='2025-01-02T10:01:00+08:00');self.assertEqual(r.status_code,200)
    def test_measurement_fixed_limits_timestamp_and_failure_history(self):
        t=self.start()
        for fields in ({'measured':20},{'measured':None},{'test_id':'UNKNOWN'},{'sample_id':'UNKNOWN'},{'occurred_at':'2025-01-02T08:00:00+08:00'},{'occurred_at':'2070-01-02T08:02:00+08:00'},{'unit_revision':0}):
            r,_=self.result(t,**fields);self.assertEqual(r.status_code,422,r.text)
        r,b=self.result(t,measured=20,result='fail');self.assertEqual(r.status_code,201,r.text);t=r.json()
        self.assertEqual(len(self.client.post(f"/m/laboratory/{t['id']}/results",json=b).json()['results']),1)
        r,_=self.result(t);self.assertEqual(r.status_code,422)
        r,_=self.result(t,occurred_at='2025-01-02T08:03:00+08:00');self.assertEqual(r.status_code,201,r.text);t=r.json()
        self.assertEqual(t['failure_history'],1);self.assertEqual(len(t['results']),2);self.assertEqual(t['latest_results'][0]['payload']['result'],'pass')
    def test_calibration_required_historical_expiry_and_frozen_certificate(self):
        t=self.start(tests=[self.plan['tests'][0]|{'calibration_required':True}]);r,_=self.result(t);self.assertEqual(r.status_code,422)
        approval=self.certificate();r,_=self.result(t,calibration_approval_id=approval);self.assertEqual(r.status_code,201,r.text);t=r.json()
        snapshot=t['results'][0]['payload']['calibration_reference'];self.assertTrue(snapshot['review_after_inspection']);self.assertEqual(snapshot['approval_id'],approval)
        self.certificate();refreshed=self.client.get(f"/m/laboratory/{t['id']}").json();self.assertEqual(refreshed['results'][0]['payload']['calibration_reference'],snapshot)
        with connection() as db:self.assertEqual(db.execute('SELECT count(*) FROM events').fetchone()[0],0)
    def test_calibration_wrong_device_and_beijing_end_date_boundary(self):
        approval=self.certificate();t=self.start(tests=[self.plan['tests'][0]|{'equipment_id':'SZ-INSP-046'}]);r,_=self.result(t,calibration_approval_id=approval);self.assertEqual(r.status_code,409)
        t,_=self.create(reservation_start='2025-12-31T15:00:00Z',reservation_end='2025-12-31T17:00:00Z')
        r,_=self.action(t,'start',occurred_at='2025-12-31T15:30:00Z');t=r.json()
        r,_=self.result(t,occurred_at='2025-12-31T16:00:00Z',calibration_approval_id=approval);self.assertEqual(r.status_code,409)
        self.assertEqual(len(self.client.get(f"/m/laboratory/{t['id']}").json()['results']),0)
    def test_complete_sample_test_matrix_required_and_report_freeze_reject_retest(self):
        samples=self.plan['samples']+[{'id':'TEST-SAMPLE-2','description':'合成第二样品'}]
        t=self.start(samples=samples);r,_=self.action(t,'submit');self.assertEqual(r.status_code,409)
        r,_=self.result(t,measured=20,result='fail');t=r.json();r,_=self.action(t,'submit');self.assertEqual(r.status_code,409)
        r,_=self.result(t,sample_id='TEST-SAMPLE-2');t=r.json();r,_=self.action(t,'submit');self.assertEqual(r.status_code,200,r.text);t=r.json()
        report=t['actions'][-1]['payload']['report'];self.assertEqual(report['failure_history'],1)
        r,_=self.result(t);self.assertEqual(r.status_code,409)
        r,_=self.action(t,'approve',report_sha256='wrong');self.assertEqual(r.status_code,409)
        r,_=self.action(t,'reject');t=r.json();r,_=self.result(t,occurred_at='2025-01-02T08:11:00+08:00');t=r.json()
        r,_=self.action(t,'submit',occurred_at='2025-01-02T08:12:00+08:00',report_reference='TEST-LAB-REPORT-B');t=r.json()
        self.assertEqual(t['actions'][1]['payload']['report'],report)
        r,b=self.action(t,'approve');self.assertEqual(r.status_code,200,r.text);t=r.json();self.assertEqual(t['status'],'closed')
        self.assertEqual(self.client.post(f"/m/laboratory/{t['id']}/actions",json=b).json()['revision'],t['revision'])
        r,_=self.result(t);self.assertEqual(r.status_code,409)
    def test_research_and_type_do_not_write_product_quality(self):
        self.unit()
        for scope,device in [('research','SZ-INSP-047'),('type','SZ-INSP-046')]:
            t=self.start(**self.product_plan(scope),tests=[self.plan['tests'][0]|{'equipment_id':device}]);r,_=self.result(t,measured=20,result='fail');self.assertEqual(r.status_code,201,r.text)
            u=self.client.get('/m/units/TEST-LAB-UNIT').json();self.assertEqual(u['status'],'recording');self.assertEqual(u['events'],[])
            self.assertTrue(any(x['id']==t['id'] for x in u['laboratory_tasks']))
    def test_sampling_updates_only_actual_sample_failure_needs_quality_review(self):
        self.unit();self.unit('TEST-NOT-SAMPLED');t=self.start(**self.product_plan('sampling'))
        r,_=self.result(t,measured=20,result='fail');self.assertEqual(r.status_code,201,r.text);t=r.json()
        u=self.client.get('/m/units/TEST-LAB-UNIT').json();self.assertEqual(u['status'],'held');self.assertEqual(u['events'][0]['payload']['source'],'laboratory')
        self.assertEqual(self.client.get('/m/units/TEST-NOT-SAMPLED').json()['events'],[])
        r,_=self.result(t,occurred_at='2025-01-02T08:03:00+08:00');t=r.json();u=self.client.get('/m/units/TEST-LAB-UNIT').json();self.assertEqual(u['status'],'held')
        r,_=self.action(t,'submit');r,_=self.action(r.json(),'approve');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.get('/m/units/TEST-LAB-UNIT').json()['status'],'held')
        issue=u['issues'][0];b={'revision':0,'action':'start','owner':'合成质量员','evidence':'隔离质量核验'};self.client.post(f"/m/issues/{issue['id']}/actions",json=b)
        r=self.client.post(f"/m/issues/{issue['id']}/actions",json=b|{'revision':1,'action':'resolve'});self.assertEqual(r.status_code,200,r.text)
    def test_stale_unit_or_duplicate_trace_uuid_rolls_back_result_and_task(self):
        self.unit();t=self.start(**self.product_plan())
        r,_=self.result(t,unit_revision=99);self.assertEqual(r.status_code,409)
        self.assertEqual(self.client.get(f"/m/laboratory/{t['id']}").json()['results'],[])
        request=str(uuid4());self.client.post('/m/units/TEST-LAB-UNIT/events',json={'request_id':request,'revision':0,'kind':'note','title':'合成独立记录','evidence':'合成记录依据'})
        r,_=self.result(t,request_id=request,unit_revision=1);self.assertEqual(r.status_code,409)
        refreshed=self.client.get(f"/m/laboratory/{t['id']}").json();self.assertEqual(refreshed['revision'],t['revision']);self.assertEqual(refreshed['results'],[])
    def test_looser_limits_or_different_lab_basis_cannot_close_failure(self):
        self.unit();t=self.start(**self.product_plan());r,_=self.result(t,measured=20,result='fail');t=r.json();u=self.client.get('/m/units/TEST-LAB-UNIT').json()
        event={'request_id':str(uuid4()),'revision':u['revision'],'kind':'inspection','title':'合成绝缘测试','equipment_id':'SZ-INSP-047','inspection_scope':'individual','result':'pass','measured':20,'lower':0,'upper':30,'unit':'V','occurred_at':'2025-01-02T08:03:00+08:00','evidence':'合成不同判定条件'}
        self.assertEqual(self.client.post('/m/units/TEST-LAB-UNIT/events',json=event).status_code,201)
        issue=u['issues'][0];b={'revision':0,'action':'start','owner':'合成质量员','evidence':'合成质量核验'};self.client.post(f"/m/issues/{issue['id']}/actions",json=b)
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions",json=b|{'revision':1,'action':'resolve'}).status_code,409)
        r,_=self.action(t,'submit');self.assertEqual(r.status_code,200,r.text)
        next_task,_=self.create(**self.product_plan(),reservation_start='2025-01-02T10:00:00+08:00',reservation_end='2025-01-02T11:00:00+08:00',tests=[self.plan['tests'][0]|{'basis':'另一份合成试验依据'}])
        r,_=self.action(next_task,'start',occurred_at='2025-01-02T10:01:00+08:00');self.assertEqual(r.status_code,200,r.text);next_task=r.json()
        r,_=self.result(next_task,occurred_at='2025-01-02T10:02:00+08:00');self.assertEqual(r.status_code,201,r.text);next_task=r.json()
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions",json=b|{'revision':1,'action':'resolve'}).status_code,409)
        r,_=self.action(next_task,'submit',occurred_at='2025-01-02T10:10:00+08:00');self.assertEqual(r.status_code,200,r.text)
        matching,_=self.create(**self.product_plan(),reservation_start='2025-01-02T11:00:00+08:00',reservation_end='2025-01-02T12:00:00+08:00')
        r,_=self.action(matching,'start',occurred_at='2025-01-02T11:01:00+08:00');matching=r.json()
        r,_=self.result(matching,occurred_at='2025-01-02T11:02:00+08:00');self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions",json=b|{'revision':1,'action':'resolve'}).status_code,200)
    def test_bound_route_lab_measurement_is_supplemental_never_completes_step(self):
        u=self.unit();content={'bom_version':'TEST-A','pcb_version':'TEST-A','firmware_version':'TEST-A','configuration':'合成路线配置','steps':[{'id':'STEP-1','name':'合成绝缘测试','kind':'inspection','process_id':'','equipment_ids':['SZ-INSP-047'],'basis':'合成规范，软件验证专用','inspection_scope':'individual','measurement':{'lower':0,'upper':10,'unit':'V','basis':'合成限值'}}]}
        r=self.client.post('/m/route-versions',json={'request_id':str(uuid4()),'product_id':u['product_id'],'version_label':'TEST-ROUTE-A','content':content,'evidence':'合成批准路线'});v=r.json()
        for action in ('submit','approve'):
            b={'request_id':str(uuid4()),'revision':v['revision'],'action':action,'evidence':'合成核验记录'}
            if action=='approve':
                self.user.username='independent-lab-route-reviewer'
                b.update(approval_reference='TEST-APPROVAL',approved_on='2025-01-01',content_sha256=v['content_sha256'])
            r=self.client.post(f"/m/route-versions/{v['id']}/actions",json=b);self.assertEqual(r.status_code,200,r.text);v=r.json()
        self.client.post('/m/units/TEST-LAB-UNIT/route',json={'request_id':str(uuid4()),'revision':0,'version_id':v['id'],'evidence':'合成单件路线绑定'})
        t=self.start(**self.product_plan());r,_=self.result(t);self.assertEqual(r.status_code,201,r.text)
        u=self.client.get('/m/units/TEST-LAB-UNIT').json();self.assertFalse(u['route']['completed']);self.assertEqual(u['events'][0]['payload']['route_reference']['mode'],'supplemental')

if __name__=='__main__':unittest.main()
