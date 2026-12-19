import copy,json,unittest
from uuid import uuid4
from types import SimpleNamespace
import test_manufacturing_routes as fixtures
from app.routers import manufacturing_release as release,manufacturing_lab as lab,manufacturing_first_article as fai
from app.manufacturing.store import connection

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProductRouteTests();self.f.setUp();self.c=self.f.client
        for router in (release.router,lab.router,fai.router):self.f.app.include_router(router,prefix='/m')
        self.v=self.f.approved();r,_=self.f.bind(self.f.unit('RELEASE-TEST'),self.v);self.assertEqual(r.status_code,200);self.u=r.json()
    def tearDown(self):self.f.tearDown()
    def check(self):return self.c.get('/m/releases/check/RELEASE-TEST').json()
    def complete(self):
        for index in (0,1):
            r,_=self.f.event(self.u,index=index);self.assertEqual(r.status_code,201,r.text);self.u=r.json()
    def body(self):
        e=self.check();declaration={'reference':'SYNTHETIC-REF','evidence':'合成核验声明，仅测试软件'}
        return {'request_id':str(uuid4()),'unit_id':'RELEASE-TEST','unit_revision':e['snapshot']['unit']['revision'],'snapshot_sha256':e['snapshot_sha256'],'declarations':{k:copy.deepcopy(declaration) for k in ('bom_material','assembly_configuration','labels_packaging','final_test','first_article_basis')}|{'first_article_required':False},'authorization_reference':'SYNTHETIC-RELEASE','authorized_on':'2025-01-01','evidence':'合成完整放行申请，不是实际产品放行'}
    def submit(self,**changes):
        b=self.body();b.update(changes);return self.c.post('/m/releases',json=b),b
    def read(self,d):return self.c.get('/m/releases/'+str(d['id'])).json()
    def act(self,d,a,**changes):
        d=self.read(d);b={'request_id':str(uuid4()),'revision':d['revision'],'action':a,'evidence':'合成独立核验，非真实出厂'}
        if a=='approve':b['snapshot_sha256']=d['snapshot_sha256']
        b.update(changes);return self.c.post('/m/releases/'+str(d['id'])+'/actions',json=b),b
    def reviewer(self):self.f.user.username='independent-release-reviewer'
    def test_incomplete_route_and_no_individual_inspection_cannot_release(self):
        r,_=self.submit();self.assertEqual(r.status_code,409,r.text)
        self.complete();self.assertTrue(self.check()['software_ready']);self.assertEqual(next(c for c in self.check()['checks'] if c['id']=='first_article')['state'],'no_records')
        c=copy.deepcopy(self.f.content);c['steps'][1]['inspection_scope']='sampling'
        v=self.f.approved('SAMPLING-ONLY',content=c)
        r,_=self.f.bind(self.f.unit('OTHER'),v);u=r.json();r,_=self.f.event(u);r,_=self.f.event(r.json(),index=1,inspection_scope='sampling');self.assertEqual(r.status_code,201)
        e=self.c.get('/m/releases/check/OTHER').json();self.assertFalse(next(i for i in e['checks'] if i['id']=='individual')['passed'])
    def test_required_formal_declarations_and_first_article_applicability(self):
        self.complete();b=self.body();del b['declarations']['final_test'];self.assertEqual(self.c.post('/m/releases',json=b).status_code,422)
        b=self.body();b['declarations']['first_article_required']=True;self.assertEqual(self.c.post('/m/releases',json=b).status_code,409)
        b=self.body();b['declarations']['first_article_basis']['reference']='';self.assertEqual(self.c.post('/m/releases',json=b).status_code,422)
        r,_=self.submit(authorized_on='2999-01-01');self.assertEqual(r.status_code,422)
    def test_independent_approval_frozen_snapshot_and_retry(self):
        self.complete();before=self.check()['snapshot'];r,b=self.submit();self.assertEqual(r.status_code,201,r.text);d=r.json()
        self.assertEqual(d['snapshot'],before);self.assertEqual(self.c.post('/m/releases',json=b).json()['id'],d['id'])
        r,_=self.act(d,'approve');self.assertEqual(r.status_code,403)
        self.reviewer();r,_=self.act(d,'approve',snapshot_sha256='x'*64);self.assertEqual(r.status_code,409)
        r,b=self.act(d,'approve');self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['effective_status'],'released')
        self.assertEqual(self.c.post('/m/releases/'+str(d['id'])+'/actions',json=b).json()['revision'],1)
        self.assertEqual(self.c.get('/m/units/RELEASE-TEST').json()['release']['effective_status'],'released')
        self.assertEqual(self.c.get('/m/units/RELEASE-TEST').json()['status'],'recording')
    def test_unrelated_new_unit_does_not_invalidate_and_snapshot_stable_across_reads(self):
        self.complete();self.assertEqual(self.check()['snapshot_sha256'],self.check()['snapshot_sha256'])
        r,_=self.submit();d=r.json();self.reviewer();r,_=self.act(d,'approve');self.assertEqual(r.status_code,200)
        self.f.unit('UNRELATED');self.assertEqual(self.read(d)['effective_status'],'released')
    def test_new_record_invalidates_preserved_release_and_requires_revoke(self):
        self.complete();r,_=self.submit();d=r.json();self.reviewer();r,_=self.act(d,'approve');self.assertEqual(r.status_code,200)
        u=self.c.get('/m/units/RELEASE-TEST').json();r=self.c.post('/m/units/RELEASE-TEST/events',json={'request_id':str(uuid4()),'revision':u['revision'],'kind':'note','title':'合成售后新增记录','evidence':'合成放行后变更记录'});self.assertEqual(r.status_code,201)
        stale=self.read(d);self.assertEqual(stale['effective_status'],'evidence_changed');self.assertEqual(stale['status'],'released');self.assertEqual(stale['snapshot']['unit']['revision'],2+1)
        r,_=self.submit();self.assertEqual(r.status_code,409)
        r,_=self.act(d,'revoke');self.assertEqual(r.status_code,200);self.assertEqual(r.json()['effective_status'],'revoked')
        self.f.user.username='new-release-author';r,_=self.submit();self.assertEqual(r.status_code,201)
        self.assertEqual(len(self.c.get('/m/releases').json()['items']),2)
    def test_submission_change_rejected_and_return_keeps_original(self):
        self.complete();r,_=self.submit();d=r.json()
        with connection() as db:db.execute('UPDATE units SET order_ref=?,revision=revision+1 WHERE id=?',('SYNTHETIC-CHANGED','RELEASE-TEST'))
        self.reviewer();r,_=self.act(d,'approve');self.assertEqual(r.status_code,409)
        r,_=self.act(d,'reject');self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()['snapshot']['unit']['order_ref'],'');self.assertEqual(r.json()['effective_status'],'rejected')
    def test_stale_product_or_evidence_hash_rolls_back(self):
        self.complete();r,_=self.submit(unit_revision=0);self.assertEqual(r.status_code,409)
        r,_=self.submit(snapshot_sha256='x'*64);self.assertEqual(r.status_code,409)
        self.assertEqual(self.c.get('/m/releases').json()['items'],[])
    def test_permissions_missing_and_conflicting_retry(self):
        self.complete();r,b=self.submit();d=r.json();self.assertEqual(self.c.post('/m/releases',json=b|{'evidence':'同编号改变内容'}).status_code,409)
        self.f.user.is_admin=False;r,_=self.act(d,'approve');self.assertEqual(r.status_code,403)
        self.f.app.dependency_overrides.clear()
        for p in ('/m/releases','/m/releases/check/RELEASE-TEST','/m/releases/'+str(d['id'])):self.assertEqual(self.c.get(p).status_code,401)
        self.assertEqual(self.c.post('/m/releases',json=b).status_code,401)
    def test_retired_route_blocks_new_release_and_invalidates_reviewed(self):
        self.complete();r,_=self.submit();d=r.json();self.reviewer();r,_=self.act(d,'approve');self.assertEqual(r.status_code,200)
        r,_=self.f.action(self.v,'retire');self.assertEqual(r.status_code,200)
        self.assertFalse(self.check()['software_ready']);self.assertEqual(self.read(d)['effective_status'],'evidence_changed')
    def test_open_laboratory_task_blocks_and_canceled_task_preserves_evidence(self):
        self.complete();b={'request_id':str(uuid4()),'title':'合成附加检验','owner':'合成检验人员','scope':'individual','product_id':'XQ-FHZD-01','reservation_start':'2025-01-03T00:00:00Z','reservation_end':'2025-01-03T01:00:00Z','evidence':'合成试验软件依据','samples':[{'id':'S1','unit_id':'RELEASE-TEST','description':'合成样品'}],'tests':[{'id':'T','name':'合成试验项目','equipment_id':'SZ-INSP-047','basis':'合成软件检验依据','calibration_required':False}]}
        r=self.c.post('/m/laboratory',json=b);self.assertEqual(r.status_code,201,r.text);t=r.json()
        r,_=self.submit();self.assertEqual(r.status_code,409)
        r=self.c.post('/m/laboratory/'+str(t['id'])+'/actions',json={'request_id':str(uuid4()),'revision':t['revision'],'action':'cancel','evidence':'合成取消未开始的预约'});self.assertEqual(r.status_code,200)
        self.assertTrue(self.check()['software_ready']);self.assertEqual(self.check()['snapshot']['laboratory'][0]['status'],'canceled')
    def test_new_quality_failure_blocks_without_overwriting_release(self):
        self.complete();r,_=self.submit();d=r.json();self.reviewer();r,_=self.act(d,'approve');self.assertEqual(r.status_code,200)
        u=self.c.get('/m/units/RELEASE-TEST').json();r,_=self.f.event(u,index=1,route_step_id=None,route_mode='supplemental',result='fail',measured=20,occurred_at='2025-01-02T00:03:00Z');self.assertEqual(r.status_code,201,r.text)
        self.assertFalse(self.check()['software_ready']);self.assertEqual(self.read(d)['effective_status'],'evidence_changed');self.assertEqual(len(self.read(d)['snapshot']['issues']),0)

    def test_indirect_material_hold_invalidates_preserved_release(self):
        from app.routers import manufacturing_quarantine as quarantine
        self.f.app.include_router(quarantine.router,prefix='/m')
        with connection() as db:
            db.execute("INSERT INTO trace_objects(id,request_id,kind,name,part_no,version_label,lot,evidence,actor,created_at) VALUES ('RELEASE-BOARD',?,'board','合成板件','TEST-PCB','TEST-A','SYNTHETIC','合成初始谱系','synthetic','2025-01-02T00:00:00+00:00')",(str(uuid4()),))
            db.execute("INSERT INTO assembly_links(request_id,parent_kind,parent_id,child_kind,child_id,occurred_at,evidence,actor,created_at) VALUES (?,'unit','RELEASE-TEST','board','RELEASE-BOARD','2025-01-02T00:00:00+00:00','合成初始装配','synthetic','2025-01-02T00:00:00+00:00')",(str(uuid4()),))
            lot=db.execute("INSERT INTO material_lots(request_id,source,source_id,source_snapshot,supplier,supplier_lot,unit,evidence,actor,created_at) VALUES (?,'wms',1,'{}','合成供应商','SYNTHETIC-LOT','pcs','合成初始物料','synthetic','2025-01-01T00:00:00+00:00')",(str(uuid4()),)).lastrowid
            db.execute("INSERT INTO board_material_links(request_id,board_id,lot_id,quantity,occurred_on,evidence,actor,created_at) VALUES (?,'RELEASE-BOARD',?,'1','2025-01-01','合成初始板件用料','synthetic','2025-01-02T00:00:00+00:00')",(str(uuid4()),lot))
        self.complete();r,_=self.submit();self.assertEqual(r.status_code,201,r.text);d=r.json();self.reviewer();r,_=self.act(d,'approve');self.assertEqual(r.status_code,200)
        revision=self.c.get('/m/units/RELEASE-TEST').json()['revision']
        r=self.c.post('/m/material-holds',json={'request_id':str(uuid4()),'lot_id':lot,'title':'合成间接物料隔离','owner':'合成调查人','detected_at':'2025-01-02T00:10:00Z','evidence':'合成新供应商批次异常'});self.assertEqual(r.status_code,201,r.text)
        self.assertGreater(self.c.get('/m/units/RELEASE-TEST').json()['revision'],revision)
        self.assertFalse(next(c for c in self.check()['checks'] if c['id']=='materials')['passed']);self.assertEqual(self.read(d)['effective_status'],'evidence_changed')
    def test_registered_first_article_not_reviewed_blocks_release(self):
        b={'request_id':str(uuid4()),'title':'合成首件试验','owner':'合成首检员','scope':'sampling','product_id':'XQ-FHZD-01','reservation_start':'2025-01-02T00:00:00Z','reservation_end':'2025-01-02T01:00:00Z','evidence':'合成首件检验依据','samples':[{'id':'S1','description':'合成样品','unit_id':'RELEASE-TEST'}],'tests':[{'id':'FAI-T1','name':'合成首件绝缘','equipment_id':'SZ-INSP-047','basis':'合成首件限值，仅测试软件','lower':0,'upper':10,'unit':'V','calibration_required':False}]}
        r=self.c.post('/m/laboratory',json=b);self.assertEqual(r.status_code,201,r.text);t=r.json()
        b={'request_id':str(uuid4()),'title':'合成首件关口','owner':'合成负责人','trigger':'production_start','trigger_basis':'合成开工软件依据','lab_task_id':t['id'],'gate_step_id':'STEP-1','equipment_id':'SZ-PROD-001','member_revisions':{'RELEASE-TEST':self.u['revision']},'evidence':'合成首件范围，仅测试'}
        r=self.c.post('/m/first-articles',json=b);self.assertEqual(r.status_code,201,r.text)
        self.u=self.c.get('/m/units/RELEASE-TEST').json();self.complete()
        self.assertTrue(self.check()['first_article_registered']);self.assertFalse(next(c for c in self.check()['checks'] if c['id']=='first_article')['passed'])
        r,_=self.submit();self.assertEqual(r.status_code,409)

    def test_changed_engineering_original_invalidates_without_new_unit_record(self):
        from unittest.mock import patch
        from app.routers.manufacturing_routes import DOCUMENTS
        doc=next(k for k,v in DOCUMENTS.items() if v['process_ids']==['H-SOP-01'] and v['state']!='conflict')
        content=copy.deepcopy(self.f.content);content['steps'][0]['document_ids']=[doc]
        with patch('app.routers.manufacturing_routes.source_state',return_value='available'):
            v=self.f.approved('DOC-RELEASE',content=content)
        r,_=self.f.bind(self.f.unit('RELEASE-DOC'),v);u=r.json()
        for index in (0,1):r,_=self.f.event(u,index=index);self.assertEqual(r.status_code,201);u=r.json()
        with patch('app.manufacturing.release.source_state',return_value='available'):
            e=self.c.get('/m/releases/check/RELEASE-DOC').json();b=self.body()|{'unit_id':'RELEASE-DOC','unit_revision':u['revision'],'snapshot_sha256':e['snapshot_sha256']}
            r=self.c.post('/m/releases',json=b);self.assertEqual(r.status_code,201,r.text);d=r.json()
            self.reviewer();r,_=self.act(d,'approve');self.assertEqual(r.status_code,200,r.text)
        with patch('app.manufacturing.release.source_state',return_value='changed'):
            e=self.c.get('/m/releases/check/RELEASE-DOC').json();self.assertFalse(e['software_ready']);self.assertEqual(self.read(d)['effective_status'],'evidence_changed')
        self.assertEqual(self.c.get('/m/units/RELEASE-DOC').json()['revision'],u['revision'])
