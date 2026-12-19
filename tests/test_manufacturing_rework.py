import copy
import json
import unittest
from uuid import uuid4
from unittest.mock import patch
import test_manufacturing_routes as fixtures
from app.routers import manufacturing_rework as rework, manufacturing_care as care
from app.manufacturing.store import connection

class ReworkTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProductRouteTests();self.f.setUp();self.f.app.include_router(rework.router,prefix='/m');self.f.app.include_router(care.router,prefix='/m');self.c=self.f.client
        self.f.content['steps'].append({'id':'STEP-3','name':'合成后续印刷','kind':'process','process_id':'H-SOP-02','equipment_ids':['SZ-PROD-002'],'basis':'隔离合成后续工序'})
        self.repairs=[{'id':'REPAIR-1','name':'合成返工修复','kind':'process','process_id':'H-SOP-01','equipment_ids':['SZ-PROD-001'],'basis':'隔离合成返工依据，非生产作业'}]
    def tearDown(self):self.f.tearDown()
    def certificate(self):
        original=self.f.user.username
        r=self.c.post('/m/care',json={'request_id':str(uuid4()),'equipment_id':'SZ-INSP-047','kind':'calibration','title':'合成计量记录','owner':'合成计量员','due_date':'2025-01-01','evidence':'隔离软件验证证书'});self.assertEqual(r.status_code,201,r.text);t=r.json()
        for action in ('start','submit','approve'):
            b={'request_id':str(uuid4()),'revision':t['revision'],'action':action,'evidence':'合成证书核验记录'}
            if action=='submit':b.update(certificate='SYNTHETIC-CERT-'+uuid4().hex[:8],valid_from='2025-01-01',valid_until='2025-12-31')
            if action=='approve':self.f.user.username=original+'-independent-calibration-reviewer'
            r=self.c.post('/m/care/'+str(t['id'])+'/actions',json=b);self.assertEqual(r.status_code,200,r.text);t=r.json()
        self.f.user.username=original
        return t['events'][-1]['id']
    def failed(self,calibration=False,two_devices=False):
        if calibration:self.f.content['steps'][1]['calibration_required']=True
        if two_devices:self.f.content['steps'][1]['equipment_ids'].append('SZ-INSP-046')
        v=self.f.approved();u=self.f.unit();r,_=self.f.bind(u,v);self.assertEqual(r.status_code,200,r.text)
        r,_=self.f.event(r.json());self.assertEqual(r.status_code,201,r.text)
        if calibration:
            self.approval=self.certificate();r,_=self.f.event(r.json(),1,result='fail',measured=20,calibration_approval_id=self.approval)
        else:r,_=self.f.event(r.json(),1,result='fail',measured=20)
        self.assertEqual(r.status_code,201,r.text)
        if two_devices:r,_=self.f.event(r.json(),1,result='fail',measured=20,equipment_id='SZ-INSP-046',occurred_at='2025-01-02T00:02:00Z')
        u=r.json();return u,u['issues'][0]
    def plan(self,u=None,issue=None,**changes):
        if u is None:u,issue=self.failed()
        b={'request_id':str(uuid4()),'unit_revision':u['revision'],'issue_id':issue['id'],'owner':'合成返工员','repairs':self.repairs,'evidence':'隔离合成返工计划，仅测试软件'};b.update(changes)
        r=self.c.post('/m/reworks',json=b);self.assertEqual(r.status_code,201,r.text);return r.json(),b
    def action(self,d,action,**changes):
        fresh=self.c.get('/m/reworks/'+str(d['id'])).json()
        b={'request_id':str(uuid4()),'revision':d['revision'],'unit_revision':fresh['unit_state']['revision'],'action':action,'evidence':'隔离合成动作证据'}
        if action=='approve':b.update(authorization_reference='SYNTHETIC-REWORK-AUTH',authorized_on='2025-01-01',plan_sha256=d['plan_sha256'])
        if action in ('start','submit_result'):b.update(occurred_at='2025-01-02T00:05:00Z' if action=='start' else '2025-01-02T00:20:00Z')
        if action=='submit_result':b['report_reference']='TEST-REWORK-REPORT'
        if action=='close':b['report_sha256']=next(a for a in reversed(d['actions']) if a['action']=='submit_result')['payload']['report_sha256']
        b.update(changes);return self.c.post('/m/reworks/'+str(d['id'])+'/actions',json=b),b
    def approved(self,u=None,issue=None):
        d,_=self.plan(u,issue);r,_=self.action(d,'submit_plan');self.assertEqual(r.status_code,200,r.text)
        r,_=self.action(r.json(),'approve');self.assertEqual(r.status_code,200,r.text);return r.json()
    def investigate(self,d):
        for issue in self.c.get('/m/reworks/'+str(d['id'])).json()['issues']:
            if issue['status']=='open':
                r=self.c.post('/m/issues/'+str(issue['id'])+'/actions',json={'revision':issue['revision'],'action':'start','owner':'合成返工员','evidence':'隔离合成异常调查'});self.assertEqual(r.status_code,200,r.text)
    def started(self,u=None,issue=None):
        d=self.approved(u,issue);self.investigate(d);r,_=self.action(d,'start');self.assertEqual(r.status_code,200,r.text);return r.json()
    def record(self,d,**changes):
        fresh=self.c.get('/m/reworks/'+str(d['id'])).json();step=d['next_step'] or next(s for s in reversed(d['plan']['steps']) if s['kind']=='inspection')
        b={'request_id':str(uuid4()),'revision':d['revision'],'unit_revision':fresh['unit_state']['revision'],'step_id':step['id'],'equipment_id':step['equipment_ids'][0],'occurred_at':'2025-01-02T00:06:00Z' if step['kind']=='process' else '2025-01-02T00:07:00Z','evidence':'隔离合成返工记录'}
        if step['kind']=='inspection':b.update(measured=5,result='pass')
        b.update(changes);return self.c.post('/m/reworks/'+str(d['id'])+'/records',json=b),b
    def complete(self,d):
        while d['next_step']:
            r,_=self.record(d);self.assertEqual(r.status_code,201,r.text);d=r.json()
        return d
    def resolve(self,d):
        self.investigate(d)
        for i in self.c.get('/m/reworks/'+str(d['id'])).json()['issues']:
            if i['status']!='resolved':
                r=self.c.post('/m/issues/'+str(i['id'])+'/actions',json={'revision':i['revision'],'action':'resolve','owner':'合成质量员','evidence':'同条件复检后的独立质量核验'});self.assertEqual(r.status_code,200,r.text)
        return self.c.get('/m/reworks/'+str(d['id'])).json()
    def test_authentication_and_admin_plan_review(self):
        d,b=self.plan();self.f.user.is_admin=False
        self.assertEqual(self.c.post('/m/reworks',json=b|{'request_id':str(uuid4())}).status_code,403)
        r,_=self.action(d,'submit_plan');self.assertEqual(r.status_code,200,r.text)
        r,_=self.action(r.json(),'approve');self.assertEqual(r.status_code,403)
        self.f.app.dependency_overrides.clear()
        self.assertEqual(self.c.get('/m/reworks').status_code,401);self.assertEqual(self.c.get('/m/reworks/'+str(d['id'])).status_code,401)
    def test_plan_snapshot_exact_retest_catalog_and_no_edit(self):
        d,b=self.plan();self.assertEqual(d['plan']['original_step']['id'],'STEP-2');self.assertEqual(d['plan']['steps'][-1]['measurement']['upper'],10)
        self.assertEqual(d['plan']['steps'][-1]['equipment_ids'],['SZ-INSP-047']);self.assertEqual(self.c.put('/m/reworks/'+str(d['id']),json={}).status_code,405)
        self.assertEqual(self.c.post('/m/reworks',json=b).json()['id'],d['id'])
        self.assertEqual(self.c.post('/m/reworks',json=b|{'evidence':'不同返工记录'}).status_code,409)
        self.assertEqual(self.c.post('/m/reworks',json=b|{'request_id':str(uuid4())}).status_code,409)
        for edit in ({'equipment_ids':['UNKNOWN']},{'process_id':'H-SOP-02'},{'id':'RETEST'},{'kind':'inspection','inspection_scope':'individual'}):
            self.assertEqual(self.c.post('/m/reworks',json=b|{'request_id':str(uuid4()),'repairs':[self.repairs[0]|edit]}).status_code,422)
    def test_requires_planned_failure_and_stale_unit_rolls_back(self):
        u=self.f.unit();r,_=self.f.event(u,1,route_step_id=None,result='fail',measured=20);self.assertEqual(r.status_code,201,r.text)
        b={'request_id':str(uuid4()),'unit_revision':r.json()['revision'],'issue_id':r.json()['issues'][0]['id'],'owner':'合成','repairs':self.repairs,'evidence':'隔离合成返工'}
        self.assertEqual(self.c.post('/m/reworks',json=b).status_code,422)
        # A distinct bound-route unit proves concurrency rollback.
        self.f.unit=lambda:fixtures.ProductRouteTests.unit(self.f,'TEST-ROUTE-2')
        u,i=self.failed();b.update(issue_id=i['id'],unit_revision=0,request_id=str(uuid4()))
        self.assertEqual(self.c.post('/m/reworks',json=b).status_code,409)
        self.assertEqual(self.c.get('/m/reworks').json()['items'],[])
    def test_plan_review_hash_clock_cancel_and_history(self):
        d,_=self.plan();r,_=self.action(d,'submit_plan');d=r.json()
        self.assertEqual(self.action(d,'approve',plan_sha256='bad')[0].status_code,409)
        self.assertEqual(self.action(d,'approve',authorized_on='2070-01-01')[0].status_code,422)
        r,_=self.action(d,'reject');self.assertEqual(r.status_code,200,r.text);d=r.json()
        r,_=self.action(d,'submit_plan');r,b=self.action(r.json(),'approve');self.assertEqual(r.status_code,200,r.text);d=r.json()
        self.assertEqual(self.c.post('/m/reworks/'+str(d['id'])+'/actions',json=b).status_code,200)
        r,_=self.action(d,'cancel');self.assertEqual(r.status_code,200,r.text);self.assertEqual(len(r.json()['actions']),5)
        self.assertEqual(self.c.get('/m/units/TEST-ROUTE').json()['status'],'held')
    def test_start_requires_investigation_and_authorized_date(self):
        d=self.approved();self.assertEqual(self.action(d,'start')[0].status_code,409);self.investigate(d)
        self.assertEqual(self.action(d,'start',occurred_at='2024-01-01T00:00:00Z')[0].status_code,422)
        with patch('app.manufacturing.quarantine.blockers',return_value={'unit:TEST-ROUTE':[{'id':1}]}):self.assertEqual(self.action(d,'start')[0].status_code,409)
        r,_=self.action(d,'start');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.action(r.json(),'cancel')[0].status_code,409)
    def test_repair_sequence_fields_and_retest_limits_transaction(self):
        d=self.started();self.assertEqual(self.record(d,step_id='RETEST-1')[0].status_code,409)
        for edits in ({'equipment_id':'SZ-PROD-002'},{'result':'pass'},{'occurred_at':'2025-01-02T00:04:00Z'},{'unit_revision':0},{'revision':0}):self.assertIn(self.record(d,**edits)[0].status_code,(409,422))
        r,b=self.record(d);self.assertEqual(r.status_code,201,r.text);d=r.json()
        self.assertEqual(self.c.post('/m/reworks/'+str(d['id'])+'/records',json=b).json()['revision'],d['revision'])
        self.assertEqual(self.record(d,measured=20,result='pass')[0].status_code,422)
        self.assertEqual(self.record(d,upper=100)[0].status_code,422)
        self.assertEqual(self.record(d,occurred_at='2025-01-02T00:06:00Z')[0].status_code,422)
        with connection() as db:self.assertEqual(db.execute('select count(*) from rework_records').fetchone()[0],1)
    def test_normal_route_and_quality_cannot_bypass_authorized_repairs(self):
        d=self.approved();u=self.c.get('/m/units/TEST-ROUTE').json()
        self.assertEqual(self.f.event(u,1)[0].status_code,409)
        self.assertEqual(self.f.event(u,1,route_mode='supplemental',route_step_id=None)[0].status_code,201)
        self.investigate(d);issue=self.c.get('/m/reworks/'+str(d['id'])).json()['issues'][0]
        self.assertEqual(self.c.post('/m/issues/'+str(issue['id'])+'/actions',json={'revision':issue['revision'],'action':'resolve','owner':'合成','evidence':'试图跳过修复'}).status_code,409)
    def test_original_failures_retest_failure_report_and_reentry_preserved(self):
        d=self.started();r,_=self.record(d);d=r.json();r,_=self.record(d,measured=20,result='fail');self.assertEqual(r.status_code,201,r.text);d=r.json()
        self.assertEqual(d['failure_history'],1);self.assertFalse(d['measurements_complete'])
        self.assertEqual(self.action(d,'submit_result')[0].status_code,409)
        r,_=self.record(d,occurred_at='2025-01-02T00:08:00Z');d=r.json();self.assertEqual(len(d['issues']),2)
        self.assertEqual(self.action(d,'submit_result')[0].status_code,409);d=self.resolve(d)
        r,_=self.action(d,'submit_result');self.assertEqual(r.status_code,200,r.text);d=r.json()
        self.assertEqual(self.action(d,'close',report_sha256='bad')[0].status_code,409)
        self.assertEqual(self.f.event(self.c.get('/m/units/TEST-ROUTE').json(),2,occurred_at='2025-01-02T00:09:00Z')[0].status_code,409)
        r,_=self.action(d,'close');self.assertEqual(r.status_code,200,r.text)
        u=self.c.get('/m/units/TEST-ROUTE').json();self.assertEqual(u['route']['next_step']['id'],'STEP-3');self.assertEqual(len(u['events']),5)
        r,_=self.f.event(u,2,occurred_at='2025-01-02T00:09:00Z');self.assertEqual(r.status_code,201,r.text);self.assertTrue(r.json()['route']['completed'])
        self.assertEqual(r.json()['route']['snapshot']['content_sha256'],d['plan']['route_snapshot']['content_sha256'])
    def test_multiple_failed_devices_each_need_exact_retest(self):
        u,i=self.failed(two_devices=True);d=self.started(u,i);self.assertEqual(len(d['plan']['issue_ids']),2);self.assertEqual(len(d['plan']['steps']),3)
        r,_=self.record(d);d=r.json();r,_=self.record(d);d=r.json();self.assertFalse(d['measurements_complete'])
        r,_=self.record(d,occurred_at='2025-01-02T00:08:00Z');self.assertEqual(r.status_code,201,r.text);d=r.json();self.assertTrue(d['measurements_complete']);self.resolve(d)
    def test_required_calibration_recheck_and_snapshot(self):
        u,i=self.failed(calibration=True);d=self.started(u,i);r,_=self.record(d);d=r.json()
        self.assertEqual(self.record(d)[0].status_code,422)
        self.assertEqual(self.record(d,calibration_approval_id=9999)[0].status_code,409)
        r,_=self.record(d,calibration_approval_id=self.approval);self.assertEqual(r.status_code,201,r.text)
        cert=r.json()['records'][-1]['payload']['calibration_reference'];self.assertTrue(cert['review_after_inspection']);self.assertEqual(cert['valid_until'],'2025-12-31')
        self.certificate();self.assertEqual(self.c.get('/m/reworks/'+str(d['id'])).json()['records'][-1]['payload']['calibration_reference'],cert)
    def test_return_report_additional_retest_keeps_earlier_submission(self):
        d=self.resolve(self.complete(self.started()));r,_=self.action(d,'submit_result');d=r.json();old=d['actions'][-1]['payload']['report_sha256']
        r,_=self.action(d,'return_result');self.assertEqual(r.status_code,200,r.text);d=r.json()
        r,_=self.record(d,measured=20,result='fail',occurred_at='2025-01-02T00:21:00Z');self.assertEqual(r.status_code,201,r.text);d=r.json()
        r,_=self.record(d,occurred_at='2025-01-02T00:22:00Z');d=self.resolve(r.json())
        r,_=self.action(d,'submit_result',occurred_at='2025-01-02T00:23:00Z');self.assertEqual(r.status_code,200,r.text)
        submissions=[a for a in r.json()['actions'] if a['action']=='submit_result'];self.assertEqual(len(submissions),2);self.assertNotEqual(submissions[-1]['payload']['report_sha256'],old)
    def test_new_original_failure_invalidates_unstarted_frozen_plan(self):
        u,i=self.failed();d,_=self.plan(u,i)
        u=self.c.get('/m/units/TEST-ROUTE').json();r,_=self.f.event(u,1,result='fail',measured=30,occurred_at='2025-01-02T00:02:00Z');self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(self.action(d,'submit_plan')[0].status_code,409)
        r,_=self.action(d,'cancel');self.assertEqual(r.status_code,200,r.text)
        u=self.c.get('/m/units/TEST-ROUTE').json();d,_=self.plan(u,u['issues'][0]);self.assertEqual(len(d['plan']['issue_ids']),2)
    def test_result_review_requires_admin_and_blockers_remain_authoritative(self):
        d=self.resolve(self.complete(self.started()));r,_=self.action(d,'submit_result');self.assertEqual(r.status_code,200,r.text);d=r.json()
        self.f.user.is_admin=False;self.assertEqual(self.action(d,'close')[0].status_code,403);self.f.user.is_admin=True
        with patch('app.manufacturing.quarantine.blockers',return_value={'unit:TEST-ROUTE':[{'id':1}]}):self.assertEqual(self.action(d,'close')[0].status_code,409)
        r,b=self.action(d,'close');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.c.post('/m/reworks/'+str(d['id'])+'/actions',json=b).status_code,200)
        self.assertEqual(self.record(r.json(),occurred_at='2025-01-02T00:24:00Z')[0].status_code,409)
    def test_retest_collision_and_new_material_hold_roll_back(self):
        d=self.started();r,b=self.record(d);d=r.json()
        self.assertEqual(self.record(d,request_id=b['request_id'])[0].status_code,409)
        with patch('app.manufacturing.quarantine.blockers',return_value={'unit:TEST-ROUTE':[{'id':1}]}):self.assertEqual(self.record(d)[0].status_code,409)
        self.assertEqual(len(self.c.get('/m/reworks/'+str(d['id'])).json()['records']),1)

if __name__=='__main__':unittest.main()
