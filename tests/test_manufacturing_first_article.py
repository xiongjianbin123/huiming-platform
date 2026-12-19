import copy
import unittest
from uuid import uuid4
import test_manufacturing_routes as fixtures
from app.routers import manufacturing_first_article as fai,manufacturing_lab as lab
from app.manufacturing.store import connection

class FirstArticleTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ProductRouteTests();self.f.setUp();self.c=self.f.client
        self.f.app.include_router(lab.router,prefix='/m');self.f.app.include_router(fai.router,prefix='/m')
        self.f.content['steps'].append({'id':'STEP-3','name':'合成印刷后续','kind':'process','process_id':'H-SOP-02','equipment_ids':['SZ-PROD-002'],'basis':'合成后续作业依据'})
        self.v=self.f.approved();self.units=[]
        for serial in ('FAI-SAMPLE','FAI-MEMBER'):
            r,_=self.f.bind(self.f.unit(serial),self.v);self.assertEqual(r.status_code,200,r.text);self.units.append(serial)
    def tearDown(self):self.f.tearDown()
    def unit(self,u):return self.c.get('/m/units/'+u).json()
    def task(self,sample='FAI-SAMPLE',day='02',**changes):
        b={'request_id':str(uuid4()),'title':'合成首件试验','owner':'合成首检员','scope':'sampling','product_id':'XQ-FHZD-01','reservation_start':f'2025-01-{day}T00:00:00Z','reservation_end':f'2025-01-{day}T01:00:00Z','evidence':'合成首件检验依据','samples':[{'id':'S1','description':'合成样品','unit_id':sample}],'tests':[{'id':'FAI-T1','name':'合成首件绝缘','equipment_id':'SZ-INSP-047','basis':'合成首件限值，仅测试软件','lower':0,'upper':10,'unit':'V','calibration_required':False}]};b.update(changes)
        r=self.c.post('/m/laboratory',json=b);self.assertEqual(r.status_code,201,r.text);return r.json()
    def plan(self,task=None,**changes):
        task=task or self.task();b={'request_id':str(uuid4()),'title':'合成首件生产关口','owner':'合成生产负责人','trigger':'production_start','trigger_basis':'合成开工规则，非正式规范','lab_task_id':task['id'],'gate_step_id':'STEP-1','equipment_id':'SZ-PROD-001','member_revisions':{u:self.unit(u)['revision'] for u in self.units},'evidence':'合成限定两台，非全批放行'};b.update(changes)
        return self.c.post('/m/first-articles',json=b),b
    def read(self,g):return self.c.get('/m/first-articles/'+str(g['id'])).json()
    def act(self,g,action,**changes):
        g=self.read(g);b={'request_id':str(uuid4()),'revision':g['revision'],'member_revisions':{u:s['revision'] for u,s in g['unit_states'].items()},'action':action,'evidence':'合成首件核验依据'}
        if action=='approve':b['report_sha256']=next(a for a in reversed(g['actions']) if a['action']=='submit')['payload']['report_sha256']
        b.update(changes);return self.c.post('/m/first-articles/'+str(g['id'])+'/actions',json=b),b
    def lab_act(self,t,action,**changes):
        t=self.c.get('/m/laboratory/'+str(t['id'])).json();b={'request_id':str(uuid4()),'revision':t['revision'],'action':action,'evidence':'合成试验报告核验'}
        if action in ('start','submit'):b['occurred_at']='2025-01-02T00:02:00Z' if action=='start' else '2025-01-02T00:08:00Z'
        if action=='submit':b['report_reference']='SYNTHETIC-FAI-REPORT'
        if action=='approve':b['report_sha256']=next(a for a in reversed(t['actions']) if a['action']=='submit')['payload']['report_sha256']
        b.update(changes);r=self.c.post('/m/laboratory/'+str(t['id'])+'/actions',json=b);self.assertEqual(r.status_code,200,r.text);return r.json()
    def measurement(self,g,value=5,time='00:03:00',**changes):
        t=self.read(g)['laboratory'];b={'request_id':str(uuid4()),'revision':t['revision'],'sample_id':'S1','test_id':'FAI-T1','measured':value,'result':'pass' if 0<=value<=10 else 'fail','occurred_at':'2025-01-02T'+time+'Z','evidence':'合成首件实际结果','unit_revision':self.unit('FAI-SAMPLE')['revision']};b.update(changes)
        return self.c.post('/m/laboratory/'+str(t['id'])+'/results',json=b)
    def measured_task(self,value=5,task=None):
        r,_=self.plan(task);self.assertEqual(r.status_code,201,r.text);g=r.json()
        r,_=self.f.event(self.unit('FAI-SAMPLE'));self.assertEqual(r.status_code,201,r.text)
        self.lab_act(g['laboratory'],'start');r=self.measurement(g,value);self.assertEqual(r.status_code,201,r.text)
        t=self.lab_act(g['laboratory'],'submit');self.lab_act(t,'approve');return self.read(g)
    def released(self):
        g=self.measured_task();r,_=self.act(g,'submit');self.assertEqual(r.status_code,200,r.text)
        r,_=self.act(g,'approve');self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_freezes_scope_versions_tests_and_exact_retry(self):
        r,b=self.plan();self.assertEqual(r.status_code,201,r.text);g=r.json()
        self.assertEqual(set(g['plan']['members']),set(self.units));self.assertEqual(g['plan']['samples'],['FAI-SAMPLE']);self.assertEqual(g['plan']['route_snapshot']['content']['firmware_version'],'TEST-FW-A')
        self.assertEqual(g['plan']['laboratory']['plan']['tests'][0]['upper'],10)
        self.assertEqual(self.c.post('/m/first-articles',json=b).json()['id'],g['id'])
        self.assertEqual(self.c.post('/m/first-articles',json=b|{'evidence':'同编号换内容'}).status_code,409)
        self.assertEqual(len(self.unit('FAI-MEMBER')['first_article_gates']),1)
    def test_auth_and_admin_roles(self):
        r,_=self.plan();g=r.json();self.f.user.is_admin=False
        r,_=self.plan(g['laboratory']);self.assertEqual(r.status_code,403)
        for a in ('approve','reject','revoke'):
            b={'request_id':str(uuid4()),'revision':0,'member_revisions':{},'action':a,'evidence':'合成权限测试'}
            if a=='approve':b['report_sha256']='x'
            self.assertEqual(self.c.post('/m/first-articles/'+str(g['id'])+'/actions',json=b).status_code,403)
        self.f.app.dependency_overrides.clear();self.assertEqual(self.c.get('/m/first-articles').status_code,401)
    def test_scope_and_unstarted_task_validation(self):
        t=self.task();r,_=self.plan(t,member_revisions={'FAI-MEMBER':self.unit('FAI-MEMBER')['revision']});self.assertEqual(r.status_code,422)
        r,_=self.plan(t,equipment_id='SZ-PROD-002');self.assertEqual(r.status_code,422)
        r,_=self.plan(t,gate_step_id='STEP-2');self.assertEqual(r.status_code,422)
        self.lab_act(t,'start');r,_=self.plan(t);self.assertEqual(r.status_code,422)
    def test_same_lot_version_and_no_retroactive_gate(self):
        with connection() as db:db.execute("UPDATE units SET lot='OTHER' WHERE id='FAI-MEMBER'")
        t=self.task();r,_=self.plan(t);self.assertEqual(r.status_code,422)
        with connection() as db:db.execute("UPDATE units SET lot='SYNTHETIC' WHERE id='FAI-MEMBER'")
        r,_=self.f.event(self.unit('FAI-MEMBER'));self.assertEqual(r.status_code,201)
        r,_=self.plan(t);self.assertEqual(r.status_code,409)
    def test_gate_blocks_other_units_and_sample_after_gate_until_review(self):
        r,_=self.plan();g=r.json();r,_=self.f.event(self.unit('FAI-MEMBER'));self.assertEqual(r.status_code,409)
        r,_=self.f.event(self.unit('FAI-SAMPLE'));self.assertEqual(r.status_code,201,r.text)
        r,_=self.f.event(r.json(),index=1);self.assertEqual(r.status_code,201)
        r,_=self.f.event(r.json(),index=2);self.assertEqual(r.status_code,409)
        # Unlisted units never silently inherit a whole-lot qualification.
        r,_=self.f.bind(self.f.unit('UNLISTED'),self.v);r,_=self.f.event(r.json());self.assertEqual(r.status_code,201)
    def test_measurement_requires_first_piece_process_and_time(self):
        r,_=self.plan();g=r.json();self.lab_act(g['laboratory'],'start')
        self.assertEqual(self.measurement(g).status_code,409)
        r,_=self.f.event(self.unit('FAI-SAMPLE'));self.assertEqual(r.status_code,201)
        self.assertEqual(self.measurement(g,time='00:00:00').status_code,422)
        self.assertEqual(self.measurement(g).status_code,201)
    def test_unknown_sample_or_test_rejected_without_partial_records(self):
        r,_=self.plan();g=r.json();self.lab_act(g['laboratory'],'start')
        before=self.unit('FAI-SAMPLE')
        for change in ({'sample_id':'UNKNOWN'},{'test_id':'UNKNOWN'}):
            r=self.measurement(g,**change);self.assertEqual(r.status_code,422,r.text)
            self.assertIn('冻结计划',r.json()['detail'])
        self.assertEqual(self.read(g)['laboratory']['results'],[])
        self.assertEqual(self.unit('FAI-SAMPLE')['revision'],before['revision'])
        self.assertEqual(self.unit('FAI-SAMPLE')['events'],before['events'])
    def test_report_alone_does_not_open_gate_and_approval_freezes_pointer(self):
        g=self.measured_task();r,_=self.f.event(self.unit('FAI-MEMBER'));self.assertEqual(r.status_code,409)
        r,b=self.act(g,'submit');self.assertEqual(r.status_code,200,r.text);g=r.json()
        r,_=self.act(g,'approve',report_sha256='bad');self.assertEqual(r.status_code,409)
        r,b=self.act(g,'approve');self.assertEqual(r.status_code,200,r.text);g=r.json()
        self.assertEqual(self.c.post('/m/first-articles/'+str(g['id'])+'/actions',json=b).json()['revision'],g['revision'])
        r,_=self.f.event(self.unit('FAI-MEMBER'),occurred_at='2025-01-02T00:10:00Z');self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()['events'][-1]['payload']['route_reference']['first_article_references'][0]['gate_id'],g['id'])
        r,_=self.f.event(self.unit('FAI-SAMPLE'),index=1,occurred_at='2025-01-02T00:11:00Z');self.assertEqual(r.status_code,201)
    def test_failed_report_not_qualified_and_retest_keeps_failure(self):
        g=self.measured_task(20);r,_=self.act(g,'submit');self.assertEqual(r.status_code,409)
        self.assertEqual(len(self.unit('FAI-SAMPLE')['issues']),1)
        # Report review never silently closes the sample's quality failure.
        self.assertEqual(self.unit('FAI-SAMPLE')['status'],'held')
    def test_stale_members_rollback_and_report_change_requires_return(self):
        t=self.task();r,_=self.plan(t,member_revisions={u:0 for u in self.units});self.assertEqual(r.status_code,409)
        self.assertEqual(self.c.get('/m/first-articles').json()['items'],[])
        g=self.measured_task(task=t);r,_=self.act(g,'submit');g=r.json()
        u=self.unit('FAI-MEMBER');self.c.post('/m/units/FAI-MEMBER/events',json={'request_id':str(uuid4()),'revision':u['revision'],'kind':'note','title':'合成备注','evidence':'首件提交后新备注'})
        r,_=self.act(g,'approve');self.assertEqual(r.status_code,409)
        r,_=self.act(g,'reject');self.assertEqual(r.status_code,200)
        r,_=self.act(r.json(),'submit');self.assertEqual(r.status_code,200)
        r,_=self.act(r.json(),'approve');self.assertEqual(r.status_code,200)
    def test_revoke_and_replacement_cannot_shrink_scope(self):
        g=self.released();r,_=self.act(g,'revoke');self.assertEqual(r.status_code,200,r.text);g=r.json()
        r,_=self.f.event(self.unit('FAI-MEMBER'),occurred_at='2025-01-02T00:10:00Z');self.assertEqual(r.status_code,409)
        r,_=self.f.bind(self.f.unit('FAI-NEW-SAMPLE'),self.v);self.assertEqual(r.status_code,200);self.units.append('FAI-NEW-SAMPLE')
        t=self.task(sample='FAI-NEW-SAMPLE',day='03')
        r,_=self.plan(t,previous_id=g['id'],member_revisions={'FAI-NEW-SAMPLE':self.unit('FAI-NEW-SAMPLE')['revision']});self.assertEqual(r.status_code,409)
        r,_=self.plan(t,previous_id=g['id']);self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(self.read(g)['status'],'superseded');self.assertEqual(len(self.read(g)['actions']),4)
        r,_=self.f.event(self.unit('FAI-MEMBER'));self.assertEqual(r.status_code,409)
    def test_post_review_new_failure_blocks_scope_and_time_not_earlier(self):
        g=self.released();r,_=self.f.event(self.unit('FAI-MEMBER'),occurred_at='2025-01-02T00:07:00Z');self.assertEqual(r.status_code,422)
        u=self.unit('FAI-SAMPLE');r,_=self.f.event(u,index=1,result='fail',measured=20,occurred_at='2025-01-02T00:11:00Z');self.assertEqual(r.status_code,201)
        r,_=self.f.event(self.unit('FAI-MEMBER'),occurred_at='2025-01-02T00:12:00Z');self.assertEqual(r.status_code,409)
    def test_replacement_cannot_move_gate_or_admit_new_executed_member(self):
        g=self.released();r,_=self.act(g,'revoke');self.assertEqual(r.status_code,200)
        for u in ('FAI-NEW-SAMPLE','FAI-NEW-EXECUTED'):
            r,_=self.f.bind(self.f.unit(u),self.v);self.assertEqual(r.status_code,200);self.units.append(u)
        r,_=self.f.event(self.unit('FAI-NEW-EXECUTED'));self.assertEqual(r.status_code,201,r.text)
        t=self.task(sample='FAI-NEW-SAMPLE',day='03')
        r,_=self.plan(t,previous_id=g['id'],gate_step_id='STEP-3',equipment_id='SZ-PROD-002');self.assertEqual(r.status_code,409,r.text)
        r,_=self.plan(t,previous_id=g['id']);self.assertEqual(r.status_code,409,r.text)
        self.assertEqual(self.read(g)['status'],'revoked')
        self.assertEqual(len(self.c.get('/m/first-articles').json()['items']),1)
        self.units.remove('FAI-NEW-EXECUTED')
        r,_=self.plan(t,previous_id=g['id']);self.assertEqual(r.status_code,201,r.text)
    def test_different_allowed_production_device_cannot_bypass(self):
        from app.manufacturing.routes import EQUIPMENT
        ids=[e for e,v in EQUIPMENT.items() if v.get('sopId')=='H-SOP-03']
        self.assertGreaterEqual(len(ids),2)
        c=copy.deepcopy(self.f.content);c['steps'][0]['process_id']='H-SOP-03';c['steps'][0]['equipment_ids']=ids[:2]
        v=self.f.approved('MULTI-DEVICE',content=c);self.units=[]
        for u in ('MULTI-SAMPLE','MULTI-MEMBER'):
            r,_=self.f.bind(self.f.unit(u),v);self.assertEqual(r.status_code,200);self.units.append(u)
        t=self.task(sample='MULTI-SAMPLE',day='03');r,_=self.plan(t,equipment_id=ids[0]);self.assertEqual(r.status_code,201,r.text)
        r,_=self.f.event(self.unit('MULTI-SAMPLE'),process_id='H-SOP-03',equipment_id=ids[1]);self.assertEqual(r.status_code,409)
