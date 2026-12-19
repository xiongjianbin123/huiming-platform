import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import connection
from app.routers import manufacturing, manufacturing_routes as routes

class ProductRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,HM_MANUFACTURING_DB=str(Path(self.temp.name)/'records.db'));self.env.start()
        self.user=SimpleNamespace(username='synthetic-author',is_admin=True)
        app=FastAPI();app.include_router(manufacturing.router,prefix='/m');app.include_router(routes.router,prefix='/m')
        app.dependency_overrides[get_current_wms_user]=lambda:self.user
        self.app=app;self.client=TestClient(app)
        self.content={'bom_version':'TEST-BOM-A','pcb_version':'TEST-PCB-A','firmware_version':'TEST-FW-A','configuration':'隔离合成配置，非正式工艺','steps':[
            {'id':'STEP-1','name':'测试上板','kind':'process','process_id':'H-SOP-01','equipment_ids':['SZ-PROD-001'],'basis':'隔离合成作业依据'},
            {'id':'STEP-2','name':'合成绝缘测试','kind':'inspection','process_id':'','equipment_ids':['SZ-INSP-047'],'basis':'隔离合成检验规范','inspection_scope':'individual','measurement':{'lower':0,'upper':10,'unit':'V','basis':'合成限值，仅测试'}}]}
    def tearDown(self):self.env.stop();self.temp.cleanup()
    def create(self,label='TEST-A',**changes):
        body={'request_id':str(uuid4()),'product_id':'XQ-FHZD-01','version_label':label,'content':self.content,'evidence':'隔离合成测试依据'};body.update(changes)
        r=self.client.post('/m/route-versions',json=body);self.assertEqual(r.status_code,201,r.text);return r.json(),body
    def action(self,version,action,**changes):
        body={'request_id':str(uuid4()),'revision':version['revision'],'action':action,'evidence':'隔离合成核验记录'}
        if action=='approve':body.update(approval_reference='SYNTHETIC-APPROVAL',approved_on='2025-01-01',content_sha256=version['content_sha256'])
        body.update(changes);return self.client.post(f"/m/route-versions/{version['id']}/actions",json=body),body
    def approved(self,label='TEST-A',**changes):
        if self.user.username == 'synthetic-reviewer': self.user.username = 'synthetic-route-author'
        v,_=self.create(label,**changes);r,_=self.action(v,'submit');self.assertEqual(r.status_code,200,r.text)
        self.user.username='synthetic-reviewer';r,_=self.action(r.json(),'approve');self.assertEqual(r.status_code,200,r.text);return r.json()
    def unit(self,serial='TEST-ROUTE',product='XQ-FHZD-01'):
        r=self.client.post('/m/units',json={'serial':serial,'product_id':product,'lot':'SYNTHETIC'});self.assertEqual(r.status_code,201,r.text);return r.json()
    def bind(self,u,v,**changes):
        b={'request_id':str(uuid4()),'revision':u['revision'],'version_id':v['id'],'evidence':'隔离合成工艺版本关联'};b.update(changes)
        return self.client.post(f"/m/units/{u['id']}/route",json=b),b
    def event(self,u,index=0,**changes):
        step=self.content['steps'][index]
        b={'request_id':str(uuid4()),'revision':u['revision'],'kind':step['kind'],'title':step['name'],'process_id':step['process_id'],'equipment_id':step['equipment_ids'][0],'route_step_id':step['id'],'occurred_at':f'2025-01-02T00:0{index}:00Z','evidence':'隔离合成过站记录'}
        if index==1:b.update(result='pass',inspection_scope='individual',measured=5,lower=0,upper=10,unit='V')
        b.update(changes);return self.client.post(f"/m/units/{u['id']}/events",json=b),b
    def test_authentication_admin_edit_and_draft_visibility(self):
        v,_=self.create();self.user.is_admin=False
        self.assertEqual(self.client.get('/m/route-versions').json(),[])
        self.assertEqual(self.client.get(f"/m/route-versions/{v['id']}").status_code,403)
        r,_=self.action(v,'submit');self.assertEqual(r.status_code,403)
        self.app.dependency_overrides.clear()
        for path in ['/m/route-versions',f"/m/route-versions/{v['id']}"]:
            self.assertEqual(self.client.get(path).status_code,401)
    def test_draft_revisions_preserve_original_and_idempotency(self):
        v,b=self.create();self.assertEqual(self.client.post('/m/route-versions',json=b).json()['id'],v['id'])
        self.assertEqual(self.client.post('/m/route-versions',json=b|{'evidence':'同编号不同依据'}).status_code,409)
        self.assertEqual(self.client.post('/m/route-versions',json=b|{'request_id':str(uuid4())}).status_code,409)
        content=copy.deepcopy(self.content);content['firmware_version']='TEST-FW-B'
        edit={'request_id':str(uuid4()),'revision':0,'content':content,'evidence':'隔离合成修订依据'}
        p=f"/m/route-versions/{v['id']}/revisions";r=self.client.post(p,json=edit);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(self.client.post(p,json=edit).json()['history']),2)
        self.assertEqual(r.json()['history'][0]['content']['firmware_version'],'TEST-FW-A')
        self.assertEqual(self.client.post(p,json=edit|{'request_id':str(uuid4())}).status_code,409)
    def test_references_and_measurement_rules(self):
        for change in [dict(equipment_ids=['UNKNOWN']),dict(process_id='UNKNOWN'),dict(equipment_ids=['SZ-PROD-007']),dict(measurement={'lower':0,'upper':1,'unit':'V','basis':'合成限值'})]:
            c=copy.deepcopy(self.content);c['steps'][0].update(change)
            b={'request_id':str(uuid4()),'product_id':'XQ-FHZD-01','version_label':str(uuid4()),'content':c,'evidence':'隔离合成记录'}
            self.assertEqual(self.client.post('/m/route-versions',json=b).status_code,422)
    def test_missing_baselines_or_conflicted_documents_cannot_submit(self):
        c=copy.deepcopy(self.content);c['bom_version']='';v,_=self.create(content=c);r,_=self.action(v,'submit');self.assertEqual(r.status_code,422)
        conflict=next(k for k,d in routes.DOCUMENTS.items() if d['state']=='conflict')
        c=copy.deepcopy(self.content);c['steps'][0]['document_ids']=[conflict]
        v,_=self.create('TEST-CONFLICT',content=c);r,_=self.action(v,'submit');self.assertEqual(r.status_code,409)
        self.assertEqual(self.client.get(f"/m/route-versions/{v['id']}").json()['status'],'draft')
    def test_changed_source_blocks_approval_and_review_fingerprint_is_required(self):
        v,_=self.create();r,_=self.action(v,'submit');v=r.json()
        self.user.username='independent-source-reviewer'
        r,_=self.action(v,'approve',content_sha256='wrong');self.assertEqual(r.status_code,409)
        r,_=self.action(v,'approve',approval_reference='');self.assertEqual(r.status_code,422)
        c=copy.deepcopy(self.content);doc_id=next(k for k,d in routes.DOCUMENTS.items() if d['process_ids']==['H-SOP-01'])
        c['steps'][0]['document_ids']=[doc_id]
        with patch.object(routes,'source_state',return_value='available'):
            v,_=self.create('TEST-DOC',content=c);r,_=self.action(v,'submit');v=r.json()
        self.user.username='independent-document-reviewer'
        with patch.object(routes,'source_state',return_value='changed'):
            r,_=self.action(v,'approve');self.assertEqual(r.status_code,409)
    def test_submit_freezes_reject_allows_revision_approval_freezes_forever(self):
        v,_=self.create();r,b=self.action(v,'submit');v=r.json()
        self.assertEqual(self.client.post(f"/m/route-versions/{v['id']}/actions",json=b).json()['revision'],v['revision'])
        edit={'request_id':str(uuid4()),'revision':v['revision'],'content':self.content,'evidence':'隔离合成修改'}
        self.assertEqual(self.client.post(f"/m/route-versions/{v['id']}/revisions",json=edit).status_code,409)
        r,_=self.action(v,'reject');v=r.json();edit['revision']=v['revision']
        r=self.client.post(f"/m/route-versions/{v['id']}/revisions",json=edit);self.assertEqual(r.status_code,200)
        r,_=self.action(r.json(),'submit');self.user.username='independent-draft-reviewer';r,_=self.action(r.json(),'approve');v=r.json()
        edit.update(revision=v['revision'],request_id=str(uuid4()));self.assertEqual(self.client.post(f"/m/route-versions/{v['id']}/revisions",json=edit).status_code,409)
    def test_binding_identity_version_and_no_retroactive_execution_claim(self):
        v,_=self.create();u=self.unit();r,_=self.bind(u,v);self.assertEqual(r.status_code,422)
        r,_=self.action(v,'submit');self.user.username='independent-binding-reviewer';r,_=self.action(r.json(),'approve');v=r.json()
        other=next(p for p in manufacturing.PRODUCT_IDS if p!='XQ-FHZD-01');r,_=self.bind(self.unit('TEST-OTHER',other),v);self.assertEqual(r.status_code,422)
        r,b=self.bind(u,v);self.assertEqual(r.status_code,200,r.text);u=r.json()
        self.assertEqual(self.client.post(f"/m/units/{u['id']}/route",json=b).json()['revision'],u['revision'])
        r,_=self.bind(u,v);self.assertEqual(r.status_code,409)
        old=self.unit('TEST-OLD');r,_=self.event(old,route_step_id=None);self.assertEqual(r.status_code,201)
        r,_=self.bind(r.json(),v);self.assertEqual(r.status_code,409)
    def test_execution_cannot_skip_or_replace_device_limits_or_clock(self):
        v=self.approved();r,_=self.bind(self.unit(),v);u=r.json()
        r,_=self.event(u,index=1);self.assertEqual(r.status_code,409)
        for changes in [dict(equipment_id='SZ-PROD-007'),dict(title='另一个项目'),dict(occurred_at=None)]:
            r,_=self.event(u,**changes);self.assertEqual(r.status_code,422)
        r,b=self.event(u);self.assertEqual(r.status_code,201,r.text);u=r.json()
        self.assertEqual(self.client.post(f"/m/units/{u['id']}/events",json=b).json()['revision'],u['revision'])
        for changes in [dict(upper=20),dict(unit='mV'),dict(inspection_scope='type'),dict(occurred_at='2025-01-01T23:59:00Z')]:
            r,_=self.event(u,index=1,**changes);self.assertEqual(r.status_code,422)
        r,_=self.event(u,index=1);self.assertEqual(r.status_code,201,r.text)
        self.assertTrue(r.json()['route']['completed']);self.assertEqual(r.json()['status'],'recording')
        self.assertEqual(r.json()['events'][0]['payload']['route_reference']['content_sha256'],v['content_sha256'])
    def test_failure_retest_does_not_advance_until_issue_review(self):
        v=self.approved();r,_=self.bind(self.unit(),v);r,_=self.event(r.json());u=r.json()
        r,_=self.event(u,index=1,result='fail',measured=20);u=r.json();self.assertEqual(u['route']['next_step']['id'],'STEP-2')
        r,_=self.event(u,index=1,occurred_at='2025-01-02T00:02:00Z');u=r.json()
        self.assertFalse(u['route']['completed']);self.assertEqual(u['status'],'held')
        issue=u['issues'][0];a={'revision':0,'action':'start','owner':'隔离审核','evidence':'合成异常核验'}
        self.client.post(f"/m/issues/{issue['id']}/actions",json=a)
        r=self.client.post(f"/m/issues/{issue['id']}/actions",json=a|{'revision':1,'action':'resolve'});self.assertEqual(r.status_code,200,r.text)
        u=self.client.get(f"/m/units/{u['id']}").json();self.assertTrue(u['route']['completed']);self.assertEqual(len(u['events']),3)
    def test_retired_version_blocks_new_bindings_but_preserves_frozen_history(self):
        v=self.approved();r,_=self.bind(self.unit(),v);snapshot=r.json()['route']['snapshot']
        r,_=self.action(v,'retire');self.assertEqual(r.status_code,200)
        r,_=self.bind(self.unit('TEST-NEW'),r.json());self.assertEqual(r.status_code,422)
        old=self.client.get('/m/units/TEST-ROUTE').json();self.assertEqual(old['route']['snapshot'],snapshot)
        self.assertEqual(old['route']['version_status'],'retired')
        next_version,_=self.create('TEST-B',previous_id=v['id']);self.assertEqual(next_version['previous_id'],v['id'])
    def test_legacy_event_retry_without_new_field_stays_idempotent(self):
        u=self.unit();r,b=self.event(u,route_step_id=None);self.assertEqual(r.status_code,201)
        with connection() as db:
            row=db.execute('SELECT * FROM events').fetchone();payload=json.loads(row['payload']);payload.pop('route_step_id');db.execute('UPDATE events SET payload=? WHERE id=?',(json.dumps(payload),row['id']))
        b.pop('route_step_id');self.assertEqual(self.client.post('/m/units/TEST-ROUTE/events',json=b).status_code,201)
    def test_calibration_requirement_is_enforced(self):
        c=copy.deepcopy(self.content);c['steps'][1]['calibration_required']=True
        v=self.approved(content=c);r,_=self.bind(self.unit(),v);r,_=self.event(r.json());u=r.json()
        r,_=self.event(u,index=1);self.assertEqual(r.status_code,422)
        self.assertEqual(len(self.client.get('/m/units/TEST-ROUTE').json()['events']),1)
    def test_formal_approval_date_and_historical_review_are_explicit(self):
        v=self.approved();r,_=self.bind(self.unit(),v);u=r.json()
        r,_=self.event(u,occurred_at='2024-12-31T10:00:00Z');self.assertEqual(r.status_code,422)
        r,_=self.event(u,occurred_at='2024-12-31T16:00:00Z');self.assertEqual(r.status_code,201,r.text)
        self.assertTrue(r.json()['events'][0]['payload']['route_reference']['review_after_event'])
    def test_supplemental_inspection_cannot_complete_route_or_close_its_failure(self):
        v=self.approved();r,_=self.bind(self.unit(),v);r,_=self.event(r.json());u=r.json()
        r,_=self.event(u,index=1,result='fail',measured=20);u=r.json();issue=u['issues'][0]
        r,_=self.event(u,index=1,route_mode='supplemental',route_step_id=None,upper=100,measured=20,occurred_at='2025-01-02T00:02:00Z')
        self.assertEqual(r.status_code,201,r.text);u=r.json();self.assertFalse(u['route']['completed'])
        a={'revision':0,'action':'start','owner':'隔离审核','evidence':'合成异常调查'}
        self.client.post(f"/m/issues/{issue['id']}/actions",json=a)
        r=self.client.post(f"/m/issues/{issue['id']}/actions",json=a|{'revision':1,'action':'resolve'});self.assertEqual(r.status_code,409)
        r,_=self.event(u,index=1,occurred_at='2025-01-02T00:03:00Z');self.assertEqual(r.status_code,201)
        r=self.client.post(f"/m/issues/{issue['id']}/actions",json=a|{'revision':1,'action':'resolve'});self.assertEqual(r.status_code,200)
        u=self.client.get('/m/units/TEST-ROUTE').json()
        r,_=self.event(u,index=1,route_mode='supplemental',route_step_id=None,occurred_at='2025-01-02T00:04:00Z')
        self.assertEqual(r.status_code,201);self.assertTrue(r.json()['route']['completed'])
        self.assertEqual(len(r.json()['route']['progress'][1]['events']),2)
    def test_new_reviewed_version_does_not_change_bound_limits_or_configuration(self):
        v=self.approved();r,_=self.bind(self.unit(),v);u=r.json();snapshot=copy.deepcopy(u['route']['snapshot'])
        c=copy.deepcopy(self.content);c['firmware_version']='TEST-FW-B';c['steps'][1]['measurement']['upper']=20
        new=self.approved('TEST-B',previous_id=v['id'],content=c);self.assertNotEqual(new['content_sha256'],v['content_sha256'])
        r,_=self.event(u);u=r.json()
        r,_=self.event(u,index=1,upper=20,measured=15);self.assertEqual(r.status_code,422)
        u=self.client.get('/m/units/TEST-ROUTE').json();self.assertEqual(u['route']['snapshot'],snapshot)
        self.assertEqual(len(u['events']),1)
