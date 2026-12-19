import json
import unittest
from datetime import datetime,timedelta,timezone
from uuid import uuid4
from unittest.mock import patch
import test_manufacturing as fixture
from app.manufacturing.store import connection
from app.manufacturing.recovery import inventory
from app.routers import manufacturing_timeline as router
from pathlib import Path
import os

class TimelineTests(unittest.TestCase):
    tearDown=fixture.ManufacturingTests.tearDown
    create=fixture.ManufacturingTests.create
    def setUp(self):
        fixture.ManufacturingTests.setUp(self);self.app.include_router(router.router,prefix='/m')
    def get(self,serial='TEST-001',**params):
        r=self.client.get('/m/units/'+serial+'/timeline',params=params);self.assertEqual(r.status_code,200,r.text);return r.json()
    def insert(self,table,**fields):
        with connection() as db:return db.execute('INSERT INTO '+table+'('+','.join(fields)+') VALUES ('+','.join('?' for _ in fields)+')',list(fields.values())).lastrowid
    def event(self,u,kind='inspection',result='fail',happened='2025-01-02T00:00:00Z',**changes):
        body={'request_id':str(uuid4()),'revision':u['revision'],'kind':kind,'title':'合成检验项目','equipment_id':'SZ-INSP-047','process_id':'H-SOP-01','evidence':'合成原始测量依据','occurred_at':happened,'result':result,'inspection_scope':'individual','measured':20 if result=='fail' else 5,'lower':0,'upper':10,'unit':'V'}
        if kind!='inspection':body.update(title='合成上板',equipment_id='SZ-PROD-001',result=None,inspection_scope=None,measured=None,lower=None,upper=None,unit='')
        body.update(changes);r=self.client.post('/m/units/'+u['id']+'/events',json=body);self.assertEqual(r.status_code,201,r.text);return r.json()
    def test_auth_unknown_unit_and_cache(self):
        self.create();r=self.client.get('/m/units/TEST-001/timeline');self.assertEqual(r.headers['cache-control'],'no-store');self.assertEqual(r.json()['total'],1)
        self.assertEqual(self.client.get('/m/units/MISSING/timeline').status_code,404);self.app.dependency_overrides.clear();self.assertEqual(self.client.get('/m/units/TEST-001/timeline').status_code,401)
    def test_original_failure_pass_and_quality_action_do_not_overwrite_history(self):
        u=self.event(self.create());issue=u['issues'][0]
        r=self.client.post('/m/issues/'+str(issue['id'])+'/actions',json={'revision':0,'action':'start','owner':'original-owner','evidence':'当次调查记录不能覆盖'});self.assertEqual(r.status_code,200,r.text)
        u=self.client.get('/m/units/TEST-001').json();u=self.event(u,result='pass',happened='2025-01-02T01:00:00Z')
        r=self.client.post('/m/issues/'+str(issue['id'])+'/actions',json={'revision':1,'action':'resolve','owner':'new-owner','evidence':'后续核验记录单列保留'});self.assertEqual(r.status_code,200,r.text)
        t=self.get();self.assertEqual(t['unit']['status'],'reviewed');events=[i for i in t['items'] if i['kind']=='inspection'];self.assertEqual([i['result'] for i in events],['fail','pass'])
        actions=[i for i in t['items'] if i['key'].startswith('issue-action:')];self.assertEqual(actions[0]['evidence'],'当次调查记录不能覆盖');self.assertEqual(actions[0]['facts'][1]['value'],'original-owner')
        self.assertEqual(actions[-1]['browse_evidence']['fail'],1);self.assertEqual(actions[-1]['browse_evidence']['pass'],1)
        self.assertEqual(next(i for i in t['items'] if i['key']=='issue:1')['evidence'],'')
    def test_canonical_equipment_process_and_original_event_link(self):
        u=self.event(self.create(),kind='process');t=self.get();row=next(i for i in t['items'] if i['kind']=='process')
        self.assertEqual(row['href'],'/manufacturing?section=trace&serial=TEST-001&event=1');self.assertEqual(row['equipment_id'],'SZ-PROD-001');self.assertEqual(row['process_id'],'H-SOP-01')
        self.assertIn({'label':'上板机 / SZ-PROD-001','href':'/manufacturing?section=equipment&equipment=SZ-PROD-001'},row['links'])
        self.assertTrue(any('process=H-SOP-01' in l['href'] for l in row['links']))
    def test_actual_and_registration_order_distinguish_backdated_occurrence(self):
        u=self.event(self.create(),kind='process',happened='2025-01-03T00:00:00Z');u=self.event(u,kind='process',happened='2025-01-02T00:00:00Z')
        recorded=self.get(kind='process');actual=self.get(kind='process',mode='actual')
        self.assertEqual([i['key'] for i in recorded['items']],['event:1','event:2']);self.assertEqual([i['key'] for i in actual['items']],['event:2','event:1']);self.assertTrue(all(i['browse_evidence'] is None for i in actual['items']))
    def test_day_precision_and_missing_actual_time_do_not_become_midnight(self):
        u=self.create();self.event(u,kind='process',happened=None)
        lid=self.insert('material_lots',request_id=str(uuid4()),source='wms',source_id=1,source_snapshot='{}',supplier='合成',supplier_lot='TEST-LOT',unit='个',evidence='合成批次',actor='test',created_at='2025-01-01T00:00:00Z')
        self.insert('material_links',request_id=str(uuid4()),unit_id=u['id'],lot_id=lid,quantity='1',occurred_on='2025-01-02',evidence='仅有日期的合成关联',actor='test',created_at='2025-01-03T00:00:00Z')
        t=self.get(mode='actual');m=next(i for i in t['items'] if i['kind']=='material');self.assertEqual(m['precision'],'day');self.assertEqual(m['occurred_at'],'2025-01-02')
        row=next(i for i in t['items'] if i['key']=='event:1');self.assertIsNone(row['occurred_at']);self.assertEqual(row['precision'],'unknown')
        self.assertFalse(t['partial']);self.assertTrue(all(i['browse_evidence'] is None for i in t['items']))
    def test_filtered_browse_counters_still_include_prior_failed_record(self):
        u=self.event(self.create());u=self.event(u,result='pass',happened='2025-01-02T01:00:00Z');t=self.get(kind='inspection',focus='event:2')
        self.assertEqual(t['total'],2);self.assertEqual(t['selected_key'],'event:2');self.assertEqual(t['items'][-1]['browse_evidence']['fail'],1)
    def test_focus_paging_beyond_recent_200_and_cross_page_neighbors(self):
        self.create();stamp=datetime(2025,1,1,tzinfo=timezone.utc)
        with connection() as db:
            for i in range(240):
                db.execute('INSERT INTO events(unit_id,request_id,payload,created_at,actor) VALUES (?,?,?,?,?)',('TEST-001',str(uuid4()),json.dumps({'kind':'note','title':f'合成历史{i}','evidence':'合成分页'}),(stamp+timedelta(seconds=i)).isoformat(),'test'))
        t=self.get(kind='note',focus='event:226');self.assertEqual(t['offset'],225);self.assertEqual(t['total'],240);self.assertEqual(len(t['items']),15);self.assertFalse(t['has_more']);self.assertEqual(t['items'][0]['previous_key'],'event:225');self.assertIsNone(t['items'][-1]['next_key'])
        self.assertEqual(self.get(kind='note',offset=200)['items'][-1]['next_key'],'event:226')
    def test_foreign_record_and_filtered_focus_rejected(self):
        self.event(self.create());self.create('OTHER');self.assertEqual(self.client.get('/m/units/OTHER/timeline?focus=event:1').status_code,404)
        self.assertEqual(self.client.get('/m/units/TEST-001/timeline?kind=process&focus=event:1').status_code,404)
    def test_private_route_drafts_absent_and_bound_snapshot_kept(self):
        u=self.create();v=self.insert('route_versions',request_id=str(uuid4()),product_id=u['product_id'],version_label='SECRET-DRAFT',status='draft',created_by='test',created_at='2025-01-01T00:00:00Z')
        self.user.is_admin=False;self.assertNotIn('SECRET-DRAFT',json.dumps(self.get()))
        snapshot={'version_label':'FROZEN-ORIGINAL','content_sha256':'original-hash','content':{'bom_version':'BOM-OLD'}}
        self.insert('unit_routes',request_id=str(uuid4()),unit_id=u['id'],version_id=v,snapshot=json.dumps(snapshot),evidence='原绑定依据',actor='test',created_at='2025-01-01T00:00:00Z')
        t=self.get();self.assertIn('FROZEN-ORIGINAL',json.dumps(t));self.assertNotIn('SECRET-DRAFT',json.dumps(t))
    def test_direct_assembly_only_excludes_sibling_unit_and_preserves_removal(self):
        u=self.create();other=self.create('OTHER')
        for ident,kind in [('BOARD','board'),('BOX','package')]:self.insert('trace_objects',id=ident,request_id=str(uuid4()),kind=kind,name='合成对象',part_no='P',version_label='A',lot='L',evidence='合成',actor='test',created_at='2025-01-01T00:00:00Z')
        for parent,child in [('TEST-001','BOARD'),('BOX','TEST-001'),('BOX','OTHER')]:
            ident=self.insert('assembly_links',request_id=str(uuid4()),parent_kind='package' if parent=='BOX' else 'unit',parent_id=parent,child_kind='board' if child=='BOARD' else 'unit',child_id=child,occurred_at='2025-01-02T00:00:00Z',evidence='合成装入',actor='test',created_at='2025-01-03T00:00:00Z')
            if child=='BOARD':self.insert('assembly_removals',request_id=str(uuid4()),link_id=ident,occurred_at='2025-01-02T01:00:00Z',evidence='原拆出证据',actor='test',created_at='2025-01-04T00:00:00Z')
        t=self.get(kind='assembly');self.assertEqual(t['total'],3);self.assertNotIn('OTHER',json.dumps(t));self.assertEqual(next(i for i in t['items'] if i['key']=='removal:1')['evidence'],'原拆出证据')
    def test_corrupt_json_time_reference_and_evidence_withhold_browse_statistics(self):
        u=self.event(self.create())
        with connection() as db:db.execute("UPDATE events SET payload='[1]' WHERE id=1")
        t=self.get();self.assertTrue(t['partial']);self.assertTrue(all(i['browse_evidence'] is None for i in t['items']));self.assertIn('event:1',[i['key'] for i in t['items']])
        with connection() as db:db.execute('UPDATE events SET payload=? WHERE id=1',(json.dumps({'kind':'inspection','title':'合成','result':'fail','equipment_id':'UNKNOWN','occurred_at':'BAD','evidence':{'broken':True}}),))
        t=self.get();self.assertTrue(t['partial']);item=next(i for i in t['items'] if i['key']=='event:1');self.assertTrue(item['problems']);self.assertEqual(item['evidence'],'')
    def test_corrupt_issue_action_keeps_original_pointer_and_later_action(self):
        u=self.event(self.create());issue=u['issues'][0]
        for n in range(2):
            self.insert('audit',object_type='issue',object_id=str(issue['id']),action='start',detail='[1]' if n==0 else json.dumps({'owner':'later-owner','evidence':'后续原证据'}),actor='test',created_at='2025-01-03T00:00:00Z')
        t=self.get();self.assertTrue(t['partial']);actions=[i for i in t['items'] if i['key'].startswith('issue-action:')]
        self.assertEqual(len(actions),2);self.assertTrue(actions[0]['problems']);self.assertEqual(actions[1]['evidence'],'后续原证据');self.assertTrue(all(i['browse_evidence'] is None for i in t['items']))

    def test_unreadable_source_is_not_healthy_zero_and_no_sql_disclosure(self):
        self.create()
        with connection() as db:db.execute('DROP TABLE unit_orders')
        t=self.get();self.assertTrue(t['partial']);self.assertEqual(next(s for s in t['scopes'] if s['kind']=='order')['state'],'incomplete');self.assertNotIn('no such table',json.dumps(t))
    def test_workflow_creation_and_original_actions_keep_scope_without_current_status_backfill(self):
        u=self.event(self.create());issue=u['issues'][0]
        common={'request_id':str(uuid4()),'title':'合成关联任务','owner':'original-owner','scope':'individual','product_id':u['product_id'],'reservation_start':'2025-01-02T00:00:00Z','reservation_end':'2025-01-02T01:00:00Z','request_payload':json.dumps({'evidence':'原编制证据'}),'plan':'{}','plan_sha256':'original-plan','status':'approved','created_by':'test','created_at':'2025-01-01T00:00:00Z'}
        lab=self.insert('lab_tasks',**common)
        self.insert('lab_samples',task_id=lab,sample_id='SAMPLE',unit_id=u['id'],snapshot='{}')
        gate=self.insert('first_article_gates',request_id=str(uuid4()),title='合成首件',owner='original-owner',lab_task_id=lab,request_payload=common['request_payload'],plan='{}',plan_sha256='gate-plan',status='approved',created_by='test',created_at=common['created_at'])
        self.insert('first_article_members',gate_id=gate,unit_id=u['id'])
        rework=self.insert('rework_cases',request_id=str(uuid4()),unit_id=u['id'],issue_id=issue['id'],owner='original-owner',request_payload=common['request_payload'],plan='{}',plan_sha256='repair-plan',status='closed',created_by='test',created_at=common['created_at'])
        release=self.insert('release_dossiers',request_id=str(uuid4()),unit_id=u['id'],request_payload=common['request_payload'],snapshot='{}',snapshot_sha256='release-original',declarations='[]',authorization_reference='SYNTHETIC-AUTH',authorized_on='2025-01-01',evidence='原放行依据',status='revoked',created_by='test',created_at=common['created_at'])
        for table,column,ident in [('lab_actions','task_id',lab),('first_article_actions','gate_id',gate),('rework_actions','case_id',rework),('release_actions','dossier_id',release)]:
            self.insert(table,request_id=str(uuid4()),**{column:ident},action='approve',payload=json.dumps({'evidence':'当次原核验依据','report_sha256':'frozen-report'}),actor='reviewer',created_at='2025-01-03T00:00:00Z')
        t=self.get();self.assertFalse(t['partial']);self.assertEqual({i['kind'] for i in t['items'] if 'frozen-report' in json.dumps(i)},{'laboratory','first_article','rework','release'})
        self.assertNotIn('revoked',json.dumps(t));self.assertNotIn('closed',json.dumps(t));self.assertNotIn('独立核验',json.dumps(t,ensure_ascii=False))
        self.assertEqual(next(i for i in t['items'] if i['key']==f'rework:{rework}')['evidence'],'原编制证据')

    def test_read_is_no_mutation_and_invalid_bounds_rejected(self):
        self.create();p=Path(os.environ['HM_MANUFACTURING_DB']);before=inventory(p);self.get();self.get(mode='actual');self.assertEqual(inventory(p),before)
        for query in ('limit=0','limit=51','offset=-1','offset=50001','mode=guess','kind=unknown','focus='+('x'*161)):
            self.assertEqual(self.client.get('/m/units/TEST-001/timeline?'+query).status_code,422)

class TimelineLabIntegration(unittest.TestCase):
    def setUp(self):
        import test_manufacturing_lab as lab
        self.f=lab.LaboratoryTests();self.f.setUp();self.f.app.include_router(router.router,prefix='/m')
    def tearDown(self):self.f.tearDown()
    def test_unit_and_laboratory_copy_is_one_measurement_and_mismatch_explicit(self):
        self.f.unit();t=self.f.start(**self.f.product_plan());r,_=self.f.result(t);self.assertEqual(r.status_code,201,r.text)
        path='/m/units/TEST-LAB-UNIT/timeline';t=self.f.client.get(path).json();self.assertFalse(t['partial']);self.assertEqual(t['counts']['inspection'],1);self.assertFalse(any(i['key'].startswith('lab-result:') for i in t['items']))
        e=next(i for i in t['items'] if i['kind']=='inspection');self.assertTrue(any('实验室原副本' in l['label'] for l in e['links']))
        with connection() as db:
            p=json.loads(db.execute('SELECT payload FROM lab_results WHERE id=1').fetchone()[0]);p['measured']=6;db.execute('UPDATE lab_results SET payload=? WHERE id=1',(json.dumps(p),))
        t=self.f.client.get(path).json();self.assertTrue(t['partial']);self.assertEqual(t['counts']['inspection'],1);self.assertTrue(any(i['key']=='lab-result:1' and i['problems'] for i in t['items']))

    def test_malformed_lab_reference_keeps_result_pointer(self):
        self.f.unit();t=self.f.start(**self.f.product_plan());r,_=self.f.result(t);self.assertEqual(r.status_code,201,r.text)
        with connection() as db:
            event=db.execute('SELECT id,payload FROM events WHERE unit_id=?',('TEST-LAB-UNIT',)).fetchone();p=json.loads(event['payload']);p['lab_reference']=['broken'];db.execute('UPDATE events SET payload=? WHERE id=?',(json.dumps(p),event['id']))
        t=self.f.client.get('/m/units/TEST-LAB-UNIT/timeline').json();self.assertTrue(t['partial']);row=next(i for i in t['items'] if i['key']=='lab-result:1');self.assertTrue(row['problems']);self.assertIn('lab_task=1',row['href']);self.assertTrue(all(i['browse_evidence'] is None for i in t['items']))

if __name__=='__main__':unittest.main()
