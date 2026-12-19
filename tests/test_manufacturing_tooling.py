import json
import unittest
from datetime import datetime,timezone,timedelta
from uuid import uuid4
import test_manufacturing as fixture
from app.routers import manufacturing_tooling
from app.manufacturing.store import connection

class ToolingTests(unittest.TestCase):
    tearDown=fixture.ManufacturingTests.tearDown
    def setUp(self):
        fixture.ManufacturingTests.setUp(self)
        self.app.include_router(manufacturing_tooling.router,prefix='/m')
        self.baseline=(datetime.now(timezone.utc)-timedelta(days=3)).isoformat()
        self.when=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
    def payload(self,**fields):
        return {'request_id':str(uuid4()),'code':'TEST-TOOL','physical_serial':'TEST-SERIAL','title':'验收治具','kind':'fixture','equipment_ids':['SZ-INSP-046'],'process_ids':[],'count_definition':'每完成一次实物测试计一次','life_limit':100,'warning_remaining':10,'initial_count':80,'baseline_at':self.baseline,'reference':'TEST-BASIS','evidence':'独立数据库中的测试寿命依据'}|fields
    def tool(self,**fields):
        p=self.payload(**fields);r=self.client.post('/m/tooling',json=p);self.assertEqual(r.status_code,201,r.text);return r.json(),p
    def action(self,t,action='verify',**fields):
        p={'request_id':str(uuid4()),'revision':t['revision'],'action':action,'reference':'TEST-VERIFY','evidence':'独立数据库中的实物核对证据'}|fields
        return self.client.post(f"/m/tooling/{t['id']}/actions",json=p)
    def verified(self,**fields):
        t,_=self.tool(**fields);self.user.username='independent-reviewer';r=self.action(t);self.assertEqual(r.status_code,200,r.text);return r.json()
    def use_payload(self,t,**fields):
        return {'request_id':str(uuid4()),'revision':t['revision'],'count':5,'equipment_id':'SZ-INSP-046','process_id':'','product_id':'','occurred_at':self.when,'reference':str(uuid4()),'evidence':'独立数据库中的实际使用次数记录'}|fields
    def use(self,t,**fields):return self.client.post(f"/m/tooling/{t['id']}/usages",json=self.use_payload(t,**fields))
    def test_canonical_scope_identity_validation(self):
        for fields in [{'equipment_ids':['FAKE']},{'process_ids':['FAKE']},{'product_id':'FAKE'},{'equipment_ids':['SZ-INSP-046']*2},{'count_definition':'   '},{'initial_count':True},{'life_limit':'100'},{'warning_remaining':101},{'baseline_at':'2026-01-01'},{'baseline_at':'2999-01-01T00:00:00Z'}]:
            self.assertEqual(self.client.post('/m/tooling',json=self.payload(**fields)).status_code,422,fields)
        t,_=self.tool();self.assertEqual(t['equipment_links'][0]['name'],'耐压测试仪')
        self.assertEqual(self.client.post('/m/tooling',json=self.payload()).status_code,409)
        self.assertEqual(self.client.post('/m/tooling',json=self.payload(code='TEST2')).status_code,409)
    def test_independent_review_and_unverified_count(self):
        t,_=self.tool();t=self.use(t).json();self.assertEqual(t['analysis']['registered_count'],'85');self.assertIsNone(t['analysis']['remaining'])
        self.assertEqual(self.action(t).status_code,409)
        self.user.is_admin=False;self.user.username='reviewer';self.assertEqual(self.action(t).status_code,403)
        self.user.is_admin=True;t=self.action(t).json();self.assertEqual(t['analysis']['remaining'],'15');self.assertEqual(t['status'],'verified')
    def test_boundaries_and_overlimit_actual_records(self):
        t=self.verified();t=self.use(t,count=10).json();self.assertEqual(t['analysis']['state'],'near_limit')
        t=self.use(t,count=10).json();self.assertEqual(t['analysis']['remaining'],'0');self.assertEqual(t['analysis']['state'],'exhausted')
        t=self.use(t,count=3).json();self.assertEqual(t['analysis']['remaining'],'-3');self.assertEqual(t['analysis']['registered_count'],'103')
    def test_idempotency_and_stale_revision(self):
        t,p=self.tool();self.assertEqual(self.client.post('/m/tooling',json=p).json()['id'],t['id'])
        self.assertEqual(self.client.post('/m/tooling',json=p|{'title':'变更测试'}).status_code,409)
        p=self.use_payload(t);url=f"/m/tooling/{t['id']}/usages";self.assertEqual(self.client.post(url,json=p).status_code,201)
        self.assertEqual(self.client.post(url,json=p).json()['total_usages'],1)
        self.assertEqual(self.client.post(url,json=p|{'request_id':str(uuid4())}).status_code,409)
        self.assertEqual(self.client.post(url,json=p|{'count':9}).status_code,409)
    def test_usage_scope_time_and_strict_count(self):
        t,_=self.tool(product_id='XQ-FHZD-01',process_ids=['H-SOP-10'])
        for fields in [{'count':0},{'count':1.5},{'count':True},{'count':'5'},{'equipment_id':'SZ-PROD-001'},{'process_id':'H-SOP-09','product_id':'XQ-FHZD-01'},{'process_id':'H-SOP-10','product_id':'XQ-FHGLZD-01'},{'occurred_at':'2000-01-01T00:00:00Z'},{'occurred_at':'2999-01-01T00:00:00Z'}]:
            self.assertIn(self.use(t,**fields).status_code,(409,422),fields)
        self.assertEqual(self.use(t,process_id='H-SOP-10',product_id='XQ-FHZD-01').status_code,201)
    def test_void_correction_preserves_original(self):
        t=self.verified();t=self.use(t,reference='TEST-USE',count=15).json();uid=t['usages'][0]['id']
        self.assertEqual(self.use(t,reference='TEST-USE').status_code,409)
        p={'request_id':str(uuid4()),'revision':t['revision'],'evidence':'原次数录入错误，更正并保留记录'};url=f"/m/tooling/{t['id']}/usages/{uid}/void"
        self.user.is_admin=False;self.assertEqual(self.client.post(url,json=p).status_code,403);self.user.is_admin=True
        t=self.client.post(url,json=p).json();self.assertEqual(t['analysis']['registered_count'],'80')
        self.assertEqual(self.client.post(url,json=p).status_code,200)
        t=self.use(t,reference='TEST-USE',count=5).json();self.assertEqual(t['analysis']['registered_count'],'85');self.assertEqual(t['total_usages'],2)
        original=next(r for r in t['usages'] if r['id']==uid);self.assertEqual(original['count'],'15');self.assertEqual(original['state'],'void')
    def test_retirement_cutoff_and_new_identity_no_reset(self):
        t=self.verified();t=self.use(t).json()
        self.assertEqual(self.action(t,'retire',occurred_at=self.baseline).status_code,409)
        cutoff=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat();t=self.action(t,'retire',occurred_at=cutoff).json()
        self.assertEqual(self.use(t,occurred_at=datetime.now(timezone.utc).isoformat()).status_code,409)
        t=self.use(t,count=2).json();self.assertEqual(t['analysis']['registered_count'],'87')
        self.assertEqual(self.client.post('/m/tooling',json=self.payload(code='TEST-NEW',previous_id=t['id'])).status_code,409)
        new,_=self.tool(code='TEST-NEW',physical_serial='TEST-NEW-SERIAL',previous_id=t['id'],initial_count=9)
        self.assertEqual(new['initial_count'],'9');self.assertEqual(new['status'],'draft');self.assertEqual(new['previous_id'],t['id'])
        old=self.client.get(f"/m/tooling/{t['id']}").json();self.assertEqual(old['analysis']['registered_count'],'87');self.assertEqual(old['replacements'][0]['id'],new['id'])
    def test_full_history_count_independent_of_page_and_large_integer(self):
        t=self.verified(initial_count=0,life_limit=1000000000000)
        with connection() as db:
            for i in range(105):
                db.execute('INSERT INTO tooling_usages(request_id,tool_id,count,equipment_id,process_id,product_id,occurred_at,reference,evidence,source_snapshot,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(str(uuid4()),t['id'],1000000000000,'SZ-INSP-046','','',self.when,str(i),'独立验收计数','null','test',self.when))
        r=self.client.get(f"/m/tooling/{t['id']}?offset=100&limit=25").json();self.assertEqual(len(r['usages']),5);self.assertEqual(r['analysis']['registered_count'],'105000000000000');self.assertFalse(r['has_more'])
        self.assertEqual(self.client.get('/m/tooling?state=exhausted').json()['total'],1)
    def source(self):
        fixture.ManufacturingTests.create(self)
        payload=fixture.ManufacturingTests.event(self,0,'pass',occurred_at=self.when)
        r=self.client.post('/m/units/TEST-001/events',json=payload);self.assertEqual(r.status_code,201,r.text);return r.json()['events'][0]['id']
    def test_original_event_reference_freeze_and_duplicate(self):
        eid=self.source();t=self.verified(product_id='XQ-FHZD-01')
        self.assertEqual(self.use(t,source_event_id=eid,product_id='').status_code,409)
        t=self.use(t,source_event_id=eid,product_id='XQ-FHZD-01').json();self.assertIn('serial=TEST-001',t['usages'][0]['source_link']);self.assertEqual(len(t['usages'][0]['source_sha256']),64)
        self.assertEqual(self.use(t,source_event_id=eid,product_id='XQ-FHZD-01').status_code,409)
        with connection() as db:
            r=db.execute('SELECT payload FROM events WHERE id=?',(eid,)).fetchone();p=json.loads(r['payload']);p['evidence']='原来源记录变化测试';db.execute('UPDATE events SET payload=? WHERE id=?',(json.dumps(p),eid))
        r=self.client.get(f"/m/tooling/{t['id']}").json();self.assertTrue(r['analysis']['partial']);self.assertIsNone(r['analysis']['registered_count']);self.assertIsNone(r['analysis']['remaining'])
    def test_corrupt_count_or_config_never_fabricates_totals(self):
        t=self.verified();t=self.use(t).json()
        with connection() as db:db.execute("UPDATE tooling_usages SET count='corrupt-private-value' WHERE tool_id=?",(t['id'],))
        r=self.client.get(f"/m/tooling/{t['id']}");self.assertEqual(r.status_code,200);self.assertNotIn('corrupt-private-value',r.text);self.assertIsNone(r.json()['analysis']['remaining'])
        with connection() as db:db.execute("UPDATE tooling_assets SET equipment_ids='not-json' WHERE id=?",(t['id'],))
        self.assertEqual(self.client.get(f"/m/tooling/{t['id']}").status_code,409);self.assertTrue(self.client.get('/m/tooling').json()['partial'])
    def test_private_nostore_and_query_validation(self):
        t,_=self.tool();self.assertEqual(self.client.get('/m/tooling').headers['cache-control'],'no-store')
        for query in ['offset=-1','limit=101','equipment=FAKE','state=FAKE']:self.assertEqual(self.client.get('/m/tooling?'+query).status_code,422)
        self.app.dependency_overrides.clear()
        for path in ['/m/tooling',f"/m/tooling/{t['id']}"]:self.assertEqual(self.client.get(path).status_code,401)

    def test_action_idempotency_changed_payload_and_retire_requires_time(self):
        t,_=self.tool();self.user.username='independent-reviewer'
        p={'request_id':str(uuid4()),'revision':0,'action':'verify','reference':'VERIFY-ONCE','evidence':'独立核对实物和限值'}
        url=f"/m/tooling/{t['id']}/actions"
        self.assertEqual(self.client.post(url,json=p).status_code,200)
        self.assertEqual(len(self.client.post(url,json=p).json()['actions']),1)
        self.assertEqual(self.client.post(url,json=p|{'evidence':'不同的核对证据'}).status_code,409)
        t=self.client.get(f"/m/tooling/{t['id']}").json()
        self.assertEqual(self.action(t,'retire').status_code,422)
        self.assertEqual(self.action(t,'verify',occurred_at=self.when).status_code,422)
    def test_bad_void_record_withholds_count_and_review(self):
        t=self.verified();t=self.use(t).json();uid=t['usages'][0]['id']
        with connection() as db:
            db.execute('INSERT INTO tooling_usage_voids(usage_id,request_id,evidence,actor,created_at) VALUES (?,?,?,?,?)',(uid,str(uuid4()),'合成作废','reviewer','broken-date'))
        r=self.client.get(f"/m/tooling/{t['id']}").json();self.assertTrue(r['analysis']['partial']);self.assertIsNone(r['analysis']['registered_count'])
        self.assertEqual(self.action(r,'retire',occurred_at=datetime.now(timezone.utc).isoformat()).status_code,409)
    def test_original_event_actual_time_mismatch_and_missing_time_manual(self):
        eid=self.source();t=self.verified(product_id='XQ-FHZD-01')
        self.assertEqual(self.use(t,source_event_id=eid,product_id='XQ-FHZD-01',occurred_at=self.baseline).status_code,409)
        with connection() as db:
            r=db.execute('SELECT payload FROM events WHERE id=?',(eid,)).fetchone();p=json.loads(r['payload']);p['occurred_at']=None;db.execute('UPDATE events SET payload=? WHERE id=?',(json.dumps(p),eid))
        r=self.use(t,source_event_id=eid,product_id='XQ-FHZD-01');self.assertEqual(r.status_code,201,r.text);self.assertEqual(datetime.fromisoformat(r.json()['usages'][0]['occurred_at']),datetime.fromisoformat(self.when))
    def test_source_pointer_url_encoded_without_raw_snapshot(self):
        from app.manufacturing import tooling
        eid=self.source();t=self.verified(product_id='XQ-FHZD-01');t=self.use(t,source_event_id=eid,product_id='XQ-FHZD-01').json()
        with connection() as db:
            db.execute('INSERT INTO units(id,product_id,lot,order_ref,status,created_at,created_by) VALUES (?,?,?,?,?,?,?)',('TEST/?&','XQ-FHZD-01','test','','recording',self.when,'test'))
            db.execute('UPDATE events SET unit_id=? WHERE id=?',('TEST/?&',eid))
            source=tooling.event_snapshot(db,eid);db.execute('UPDATE tooling_usages SET source_snapshot=? WHERE tool_id=?',(json.dumps(source),t['id']))
        r=self.client.get(f"/m/tooling/{t['id']}").json()['usages'][0];self.assertIn('serial=TEST%2F%3F%26',r['source_link']);self.assertNotIn('source_snapshot',r)
    def test_list_filters_full_history_and_invalid_detail_clear(self):
        t=self.verified();self.tool(code='SECOND',physical_serial='SECOND',equipment_ids=['SZ-PROD-007'],title='回流焊测试工装')
        r=self.client.get('/m/tooling?q=回流焊&equipment=SZ-PROD-007&limit=1').json();self.assertEqual(r['total'],1);self.assertFalse(r['has_more'])
        self.assertEqual(self.client.get('/m/tooling?state=verified').json()['total'],1)
        self.assertEqual(self.client.get('/m/tooling/99999').status_code,404)
        self.assertEqual(self.client.get(f"/m/tooling/{t['id']}?offset=-1").status_code,422)

    def test_baseline_boundary_and_tampered_action_withholds_lifetime(self):
        t=self.verified()
        self.assertEqual(self.use(t,occurred_at=self.baseline).status_code,409)
        with connection() as db:
            r=db.execute('SELECT id,payload FROM tooling_actions WHERE tool_id=?',(t['id'],)).fetchone();payload=json.loads(r['payload']);payload['occurred_at']=self.when
            db.execute('UPDATE tooling_actions SET payload=? WHERE id=?',(json.dumps(payload),r['id']))
        r=self.client.get(f"/m/tooling/{t['id']}").json();self.assertIsNone(r['analysis']['remaining']);self.assertTrue(r['analysis']['partial'])
    def test_exact_total_beyond_browser_safe_integer(self):
        t=self.verified(initial_count=7,life_limit=1000000000000)
        with connection() as db:
            db.executemany('INSERT INTO tooling_usages(request_id,tool_id,count,equipment_id,process_id,product_id,occurred_at,reference,evidence,source_snapshot,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',[(str(uuid4()),t['id'],1000000000000 if i else 999999999999,'SZ-INSP-046','','',self.when,str(i),'独立验收精确整数计数','null','test',self.when) for i in range(9105)])
        r=self.client.get(f"/m/tooling/{t['id']}?limit=1").json()
        self.assertEqual(r['analysis']['registered_count'],'9105000000000006')
        self.assertEqual(r['analysis']['remaining'],'-9104000000000006')
        self.assertEqual(len(r['usages']),1)
