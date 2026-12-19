import json, unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from uuid import uuid4
from sqlalchemy.exc import OperationalError
import test_manufacturing_trace as fixture
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import connection, now, CATALOG
from app.models.production_order import ProductionOrder
from app.routers import manufacturing_search


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.TraceTests();self.f.setUp();self.c=self.f.client
        self.f.app.include_router(manufacturing_search.router,prefix='/m')
    def tearDown(self):self.f.tearDown()
    def find(self,q='',**args):
        r=self.c.get('/m/search',params={'q':q,**args});self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_authentication_and_engineering_role_scope(self):
        self.f.app.dependency_overrides.pop(get_current_wms_user)
        self.assertEqual(self.c.get('/m/search').status_code,401)
        self.f.app.dependency_overrides[get_current_wms_user]=lambda:self.f.user
        self.f.user.is_admin=False
        r=self.find('来料',kind='document');self.assertEqual(r['total'],0);self.assertFalse(r['items']);self.assertEqual(next(s for s in r['scopes'] if s['kind']=='document')['state'],'restricted')
        serialized=json.dumps(r,ensure_ascii=False);self.assertNotIn('relative_path',serialized);self.assertNotIn('source_root',serialized)
        self.f.user.is_admin=True;r=self.find('来料',kind='document');self.assertGreater(r['total'],0)
        self.assertNotIn('relative_path',json.dumps(r));self.assertNotIn('sha256',json.dumps(r))
        self.assertEqual(self.c.get('/m/search').headers['Cache-Control'],'no-store')
    def test_nonadmin_route_search_hides_draft_titles_ids_and_counts(self):
        with connection() as db:
            for status,label in [('draft','SENSITIVE-DRAFT'),('pending_review','SENSITIVE-PENDING'),('reviewed','VISIBLE-REVIEWED'),('retired','VISIBLE-RETIRED')]:
                db.execute('INSERT INTO route_versions(request_id,product_id,version_label,status,created_by,created_at) VALUES (?,?,?,?,?,?)',(str(uuid4()),'XQ-FHZD-01',label,status,'test',now()))
        self.f.user.is_admin=False
        r=self.find(kind='route');self.assertEqual(r['total'],2);self.assertEqual(next(s for s in r['scopes'] if s['kind']=='route')['records'],2)
        self.assertEqual({x['title'] for x in r['items']},{'VISIBLE-REVIEWED','VISIBLE-RETIRED'})
        self.assertEqual(self.find('SENSITIVE')['total'],0);self.assertNotIn('SENSITIVE',json.dumps(r))
        self.f.user.is_admin=True;self.assertEqual(self.find(kind='route')['total'],4)
    def test_canonical_catalog_identity_counts_and_links(self):
        r=self.find();counts={s['kind']:s['records'] for s in r['scopes']}
        for kind,key in [('equipment','equipment'),('product','products'),('process','processes'),('zone','zones')]:self.assertEqual(counts[kind],len(CATALOG[key]))
        r=self.find('sz-prod-001');self.assertEqual(r['items'][0]['id'],'SZ-PROD-001');self.assertTrue(r['items'][0]['exact']);self.assertIn('equipment=SZ-PROD-001',r['items'][0]['href'])
        found=self.find('玄锜',kind='product')
        self.assertEqual({item['id'] for item in found['items']},{p['id'] for p in CATALOG['products'] if p['family']=='玄锜'})
        self.assertIn('XQ-FHZD-01',{item['id'] for item in found['items']})
        self.assertEqual(self.find('Z1-LOAD',kind='zone')['items'][0]['href'],'/manufacturing?section=equipment&zone=Z1-LOAD')
        self.assertEqual(self.find('H-SOP-01',kind='process')['items'][0]['href'],'/manufacturing?section=processes&process=H-SOP-01')
    def test_energy_meter_physical_serial_and_canonical_equipment_lookup(self):
        with connection() as db:
            ident=db.execute('INSERT INTO energy_meters(request_id,code,title,physical_serial,zone_id,equipment_id,register_label,multiplier,max_interval_minutes,evidence,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(str(uuid4()),'SYNTHETIC-METER','合成计量点','SERIAL-ENERGY-7','Z1-LOAD','SZ-PROD-001','正向有功累计','2',60,'合成映射证据','test',now())).lastrowid
        self.f.user.is_admin=False
        r=self.find('serial-energy-7',kind='energy_meter');self.assertEqual(r['total'],1)
        self.assertEqual(r['items'][0]['href'],f'/manufacturing?section=energy&energy_id={ident}')
        self.assertEqual(r['items'][0]['matched_fields'],['物理仪表编号']);self.assertEqual(r['items'][0]['status'],'mapping_pending')
        self.assertEqual(self.find('SZ-PROD-001',kind='energy_meter')['total'],1)
        self.assertEqual(next(s for s in self.find()['scopes'] if s['kind']=='energy_meter')['records'],1)

    def test_literal_wildcards_and_sql_injection_not_expanded(self):
        percent=self.find('%');self.assertEqual([i['id'] for i in percent['items']],['SZ-PROD-030'])
        for q in ["' OR 1=1 --",'UNMATCHED_']:
            self.assertEqual(self.find(q)['total'],0)
        self.f.create('ID_100');self.f.create('ID-A100')
        r=self.find('ID_');self.assertEqual([i['id'] for i in r['items']],['ID_100'])
        with connection() as db:self.assertEqual(db.execute('SELECT count(*) FROM units').fetchone()[0],2)
    def test_pagination_searches_beyond_latest_200_and_stable_counts(self):
        with connection() as db:
            db.executemany('INSERT INTO units(id,product_id,lot,order_ref,created_at,created_by) VALUES (?,?,?,?,?,?)',[(f'PAGED-{i:03}','XQ-FHZD-01','PG','',now(),'test') for i in range(240)])
        r=self.find('PAGED',kind='unit',offset=200,limit=25);self.assertEqual(r['total'],240);self.assertEqual(len(r['items']),25);self.assertTrue(r['has_more']);self.assertEqual(r['items'][0]['id'],'PAGED-200')
        last=self.find('PAGED',kind='unit',offset=225,limit=25);self.assertEqual(len(last['items']),15);self.assertFalse(last['has_more'])
        exact=self.find('PAGED-001',kind='unit');self.assertEqual(exact['items'][0]['id'],'PAGED-001')
    def test_multiword_and_unicode_casefold(self):
        with connection() as db:
            db.execute('INSERT INTO units(id,product_id,lot,order_ref,created_at,created_by) VALUES (?,?,?,?,?,?)',('UNICODE-1','XQ-FHZD-01','Straße','订单 甲',now(),'test'))
        r=self.find('strasse 订单',kind='unit');self.assertEqual(r['total'],1);self.assertEqual(r['items'][0]['matched_fields'],['批次','人工订单备注'])
        self.assertEqual(self.find('strasse 丙',kind='unit')['total'],0)
        with self.f.erp_session() as db:
            db.add(ProductionOrder(生产订单号='Unicode-Straße',产品名称='测试'));db.commit()
        self.assertEqual(self.find('STRASSE',kind='order')['total'],1)
    def test_unit_matches_registered_order_and_historical_equipment(self):
        u=self.f.create();m,_=self.f.mapping();r,_=self.f.link(u,m);self.assertEqual(r.status_code,201)
        r=self.find('TEST-MO-001');self.assertEqual({i['kind'] for i in r['items']},{'order','unit'})
        u=r=self.c.get('/m/units/TEST-001').json()
        data={'request_id':str(uuid4()),'revision':u['revision'],'kind':'process','title':'合成上板记录','equipment_id':'SZ-PROD-001','process_id':'H-SOP-01','evidence':'软件测试记录'}
        self.assertEqual(self.c.post('/m/units/TEST-001/events',json=data).status_code,201)
        r=self.find('SZ-PROD-001');self.assertTrue({'equipment','unit','event'}<= {i['kind'] for i in r['items']})
        item=self.find('合成上板',kind='event')['items'][0];self.assertIn('serial=TEST-001&event=1',item['href'])
    def test_original_failed_event_and_new_failure_remain_searchable(self):
        u=self.f.create();b={'request_id':str(uuid4()),'revision':0,'kind':'inspection','title':'软件失效检验','equipment_id':'SZ-INSP-046','evidence':'合成测试记录','result':'fail','inspection_scope':'individual'}
        r=self.c.post('/m/units/TEST-001/events',json=b);self.assertEqual(r.status_code,201,r.text)
        b.update(request_id=str(uuid4()),revision=1,result='pass');self.assertEqual(self.c.post('/m/units/TEST-001/events',json=b).status_code,201)
        r=self.find('软件失效',kind='event');self.assertEqual(r['total'],2);self.assertEqual({i['status'] for i in r['items']},{'pass','fail'})
        issue=self.find('软件失效',kind='issue')['items'][0];self.assertIn('event=1',issue['href']);self.assertEqual(issue['status'],'open')
    def test_material_and_board_package_link_routing(self):
        lot,_=self.f.batch();r=self.find('TEST-LOT-001',kind='lot');self.assertEqual(r['items'][0]['href'],'/manufacturing?section=materials&lot='+str(lot['id']))
        with connection() as db:
            for k in ('board','package'):db.execute('INSERT INTO trace_objects(id,request_id,kind,name,part_no,version_label,lot,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',(f'{k}-1',str(uuid4()),k,'合成封装板件','P','A','L','合成测试','test',now()))
        for k in ('board','package'):
            r=self.find('封装',kind=k);self.assertEqual(r['total'],1);self.assertIn('node_kind='+k+'&node='+k+'-1',r['items'][0]['href'])
    def test_task_types_metadata_and_encoded_links(self):
        self.f.create('TASK-UNIT')
        with connection() as db:
            db.execute('INSERT INTO care_tasks(request_id,equipment_id,kind,title,owner,due_date,evidence,created_at,created_by) VALUES (?,?,?,?,?,?,?,?,?)',(str(uuid4()),'SZ-PROD-001','check','全局合成点检','人员甲','2025-01-01','合成',now(),'test'))
            db.execute('INSERT INTO route_versions(request_id,product_id,version_label,created_by,created_at) VALUES (?,?,?,?,?)',(str(uuid4()),'XQ-FHZD-01','全局合成版本','test',now()))
            db.execute('INSERT INTO lab_tasks(request_id,title,owner,scope,reservation_start,reservation_end,request_payload,plan,plan_sha256,created_at,created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?)',(str(uuid4()),'全局合成试验','人员甲','individual','2025-01-01','2025-01-02','{}','{}','test',now(),'test'))
            db.execute('INSERT INTO lab_samples(task_id,sample_id,unit_id,snapshot) VALUES (1,?,?,?)',('SAMPLE/SPECIAL','TASK-UNIT','{}'))
            db.execute('INSERT INTO first_article_gates(request_id,title,owner,lab_task_id,request_payload,plan,plan_sha256,created_at,created_by) VALUES (?,?,?,?,?,?,?,?,?)',(str(uuid4()),'全局合成首件','人员甲',1,'{}','{}','test',now(),'test'))
            db.execute('INSERT INTO first_article_members VALUES (1,?)',('TASK-UNIT',))
            db.execute('INSERT INTO release_dossiers(request_id,unit_id,request_payload,snapshot,snapshot_sha256,declarations,authorization_reference,authorized_on,evidence,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',(str(uuid4()),'TASK-UNIT','{}','{}','test','{}','全局合成依据','2025-01-01','合成','test',now()))
        r=self.find('全局合成');self.assertTrue({'care','route','lab','first_article','release'} <= {i['kind'] for i in r['items']})
        self.assertEqual(self.find('SAMPLE/SPECIAL',kind='lab')['total'],1)
        self.assertEqual(self.find('TASK-UNIT',kind='first_article')['total'],1)
        item=self.find('全局合成依据',kind='release')['items'][0];self.assertEqual(item['status'],'pending_review');self.assertNotIn('effective_status',item)
    def test_rework_and_hold_metadata_point_to_original_workflows(self):
        self.f.create();lot,_=self.f.batch()
        body={'request_id':str(uuid4()),'revision':0,'kind':'inspection','title':'合成原失败','equipment_id':'SZ-INSP-046','evidence':'合成测试记录','result':'fail','inspection_scope':'individual'}
        self.assertEqual(self.c.post('/m/units/TEST-001/events',json=body).status_code,201)
        with connection() as db:
            db.execute('INSERT INTO rework_cases(request_id,unit_id,issue_id,owner,request_payload,plan,plan_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(uuid4()),'TEST-001',1,'全局返工人员','{}','{}','test','test',now()))
            db.execute('INSERT INTO material_holds(request_id,lot_id,title,owner,initial_owner,detected_at,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(str(uuid4()),lot['id'],'合成全局隔离','人员甲','人员甲','2025-01-01','合成','test',now()))
        r=self.find('全局返工',kind='rework');self.assertEqual(r['total'],1);self.assertEqual(r['items'][0]['href'],'/manufacturing?section=reworks&rework=1')
        r=self.find('合成全局隔离',kind='hold');self.assertEqual(r['total'],1);self.assertEqual(r['items'][0]['href'],'/manufacturing?section=holds&hold=1')
        self.assertEqual(self.find('TEST-LOT-001',kind='hold')['total'],1)
    def test_empty_engineering_associations_are_not_implementation_syntax(self):
        r=self.find('来料检验报告--PCBA',kind='document');self.assertEqual(r['total'],1)
        self.assertFalse(any(field['value']=='[]' for field in r['items'][0]['context']))

    def test_erp_unavailable_is_explicit_partial_and_other_sources_survive(self):
        with patch('app.manufacturing.search.order_items',side_effect=OperationalError('test',{},Exception('secret connection'))):
            r=self.find('上板');self.assertTrue(r['partial']);self.assertTrue(r['items']);self.assertEqual(next(s for s in r['scopes'] if s['kind']=='order')['state'],'unavailable');self.assertNotIn('secret connection',json.dumps(r))
            self.assertFalse(self.find('上板',kind='equipment')['partial'])
    def test_damaged_record_is_explicitly_partial_without_hiding_other_objects(self):
        self.f.create()
        with connection() as db:
            db.execute('INSERT INTO events(unit_id,request_id,payload,created_at,actor) VALUES (?,?,?,?,?)',('TEST-001',str(uuid4()),'INVALID-JSON-SECRET',now(),'test'))
        r=self.find('SZ-PROD-001');self.assertTrue(r['partial']);self.assertTrue(any(i['kind']=='equipment' for i in r['items']))
        self.assertEqual(next(s for s in r['scopes'] if s['kind']=='unit')['state'],'unavailable')
        self.assertNotIn('INVALID-JSON-SECRET',json.dumps(r))
        self.assertFalse(self.find('SZ-PROD-001',kind='equipment')['partial'])
        with connection() as db:self.assertEqual(db.execute('SELECT payload FROM events').fetchone()[0],'INVALID-JSON-SECRET')

    def test_request_bounds_invalid_kind_and_empty_filtered_scope(self):
        for p in [{'q':'x'*121},{'kind':'account'},{'limit':51},{'limit':0},{'offset':-1},{'offset':5001},{'q':' '.join(['a']*17)}]:self.assertEqual(self.c.get('/m/search',params=p).status_code,422)
        self.assertEqual(self.find(kind='unit')['total'],0)
        self.assertTrue(self.find()['total']>0)
    def test_search_does_not_mutate_any_business_database(self):
        def dump():
            with connection() as db:records=list(db.iterdump())
            with self.f.erp_engine.connect() as db:erp=list(db.connection.driver_connection.iterdump())
            with self.f.wms_engine.connect() as db:wms=list(db.connection.driver_connection.iterdump())
            return records,erp,wms
        before=dump();self.find('测试');self.find('SZ-PROD-001');self.assertEqual(before,dump())

    def test_physical_tooling_search_canonical_scope_and_deeplink(self):
        from app.routers import manufacturing_tooling
        from test_manufacturing_tooling import ToolingTests
        self.f.app.include_router(manufacturing_tooling.router,prefix='/m')
        payload=ToolingTests.payload(type('Example',(),{'baseline':'2026-01-01T00:00:00Z'})(),code='TOOL-SOURCE',physical_serial='UNIQUE-TOOL-55',process_ids=['H-SOP-10'])
        response=self.c.post('/m/tooling',json=payload);self.assertEqual(response.status_code,201,response.text)
        self.f.user.is_admin=False
        result=self.find('unique-tool-55',kind='tooling');self.assertEqual(result['total'],1)
        self.assertEqual(result['items'][0]['href'],f"/manufacturing?section=tooling&tool_id={response.json()['id']}")
        self.assertEqual(result['items'][0]['status'],'tooling_pending')
        self.assertEqual(self.find('SZ-INSP-046',kind='tooling')['total'],1)
        self.assertEqual(self.find('H-SOP-10',kind='tooling')['total'],1)
        self.assertEqual(next(s for s in self.find()['scopes'] if s['kind']=='tooling')['records'],1)

    def test_signal_original_device_code_lookup_and_source_deeplink(self):
        from app.routers import manufacturing_signals
        from test_manufacturing_signals import SignalTests
        self.f.app.include_router(manufacturing_signals.router,prefix='/m')
        helper=SignalTests();helper.at=datetime.now(timezone.utc);helper.actual=(helper.at-timedelta(seconds=10)).isoformat()
        payload=helper.payload(external_device_id='SYNTHETIC-SIGNAL-UNIQUE')
        response=self.c.post('/m/signals',json=payload);self.assertEqual(response.status_code,201,response.text)
        result=self.find('synthetic-signal-unique',kind='signal');self.assertEqual(result['total'],1)
        self.assertEqual(result['items'][0]['href'],f"/manufacturing?section=signals&equipment=SZ-PROD-007&signal_origin=import&signal_record={response.json()['id']}")
        self.assertEqual(result['items'][0]['status'],'signal_indexed')
        self.assertEqual(self.find('SZ-PROD-007',kind='signal')['total'],1)
