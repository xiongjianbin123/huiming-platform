import json
from datetime import datetime,timedelta,timezone
import unittest
from uuid import uuid4
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import test_manufacturing as basic
import test_manufacturing_routes as route_fixture
import test_manufacturing_delivery as delivery_fixture
from app.manufacturing.store import connection,now
from app.manufacturing.product_activity import activity
from app.routers import manufacturing_products
from app.database_wms import WmsBase,get_wms_db


class ProductActivityTests(unittest.TestCase):
    def setUp(self):
        self.f=basic.ManufacturingTests();self.f.setUp();self.c=self.f.client
        self.f.app.include_router(manufacturing_products.router,prefix='/m')
    def tearDown(self):self.f.tearDown()
    def read(self,product='XQ-FHZD-01'):
        r=self.c.get('/m/products/'+product+'/activity');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.headers['Cache-Control'],'no-store')
        return {f['kind']:f for f in r.json()['facets']}

    def test_empty_sources_are_separate_from_authentication_and_unknown_product(self):
        facets=self.read();self.assertEqual(len(facets),7)
        self.assertTrue(all(f['count']==0 for f in facets.values()))
        self.assertEqual(self.c.get('/m/products/UNKNOWN/activity').status_code,404)
        self.f.app.dependency_overrides.clear()
        engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        WmsBase.metadata.create_all(engine);sessions=sessionmaker(bind=engine)
        def isolated_wms():
            with sessions() as db:yield db
        self.f.app.dependency_overrides[get_wms_db]=isolated_wms
        try:
            for headers in ({},{'Authorization':'Bearer not-an-employee-session'}):
                r=self.c.get('/m/products/XQ-FHZD-01/activity',headers=headers)
                self.assertEqual(r.status_code,401);self.assertEqual(r.headers['Cache-Control'],'no-store')
        finally:engine.dispose()
    def test_exact_product_full_history_and_bounded_preview(self):
        with connection() as db:
            for i in range(240):
                db.execute('INSERT INTO units(id,product_id,lot,order_ref,status,created_at,created_by) VALUES (?,?,?,?,?,?,?)',(f'REG-{i:03}','XQ-FHZD-01','SYNTHETIC','','held' if i==0 else 'reviewed' if i==1 else 'recording',now(),'synthetic'))
            db.execute('INSERT INTO units(id,product_id,lot,order_ref,status,created_at,created_by) VALUES (?,?,?,?,?,?,?)',('REG-OTHER','D-SM-DW-HTGX','SYNTHETIC','','recording',now(),'synthetic'))
        f=self.read()['units'];self.assertEqual(f['count'],240);self.assertEqual(len(f['items']),5)
        self.assertEqual(f['statuses'],{'recording':238,'held':1,'reviewed':1})
        self.assertEqual(self.read('D-SM-DW-HTGX')['units']['count'],1)
    def test_inspection_retest_and_open_issue_do_not_become_a_yield(self):
        self.f.create();when=datetime.now(timezone.utc)-timedelta(minutes=1)
        for rev,outcome in [(0,'fail'),(1,'pass')]:
            r=self.c.post('/m/units/TEST-001/events',json=self.f.event(rev,outcome,occurred_at=(when+timedelta(seconds=rev)).isoformat()))
            self.assertEqual(r.status_code,201,r.text)
        f=self.read();self.assertEqual(f['inspections']['count'],2)
        self.assertEqual(f['inspections']['statuses'],{'first_record':1,'retest_record':1})
        self.assertEqual(f['issues']['statuses'],{'open':1});self.assertEqual(f['units']['statuses'],{'held':1})
        self.assertNotIn('yield',json.dumps(f));self.assertNotIn('percent',json.dumps(f))
    def test_unreadable_inspection_clears_only_its_scope(self):
        self.f.create()
        with connection() as db:
            db.execute('INSERT INTO events(unit_id,request_id,payload,created_at,actor) VALUES (?,?,?,?,?)',('TEST-001',str(uuid4()),'{broken',now(),'synthetic'))
        f=self.read();self.assertIsNone(f['inspections']['count']);self.assertEqual(f['inspections']['items'],[])
        self.assertEqual(f['units']['count'],1)
    def test_ordinary_reader_does_not_query_private_delivery_records(self):
        self.f.user.is_admin=False
        with connection() as db:
            queries=[];db.set_trace_callback(queries.append)
            out=activity(db,'XQ-FHZD-01',self.f.user)
        delivery=next(f for f in out['facets'] if f['kind']=='delivery')
        self.assertEqual(delivery['state'],'restricted');self.assertIsNone(delivery['count'])
        self.assertFalse(any('delivery_' in q for q in queries));self.assertEqual(delivery['items'],[])
    def test_unknown_unit_state_and_orphan_history_are_not_clean_zero(self):
        self.f.create()
        with connection() as db:db.execute("UPDATE units SET status='BROKEN' WHERE id='TEST-001'")
        f=self.read()['units'];self.assertIsNone(f['count']);self.assertEqual(f['statuses'],{})
        with connection() as db:
            db.execute("UPDATE units SET status='recording' WHERE id='TEST-001'")
            db.execute('INSERT INTO audit(object_type,object_id,action,detail,actor,created_at) VALUES (?,?,?,?,?,?)',('unit','MISSING','create','{}','synthetic',now()))
        self.assertIsNone(self.read()['units']['count'])
    def test_database_content_is_unchanged_by_reads(self):
        self.f.create()
        with connection() as db:before=list(db.iterdump())
        self.read();self.read('D-SM-DW-HTGX')
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
    def test_route_drafts_remain_private_and_reviewed_versions_keep_original_links(self):
        f=route_fixture.ProductRouteTests();f.setUp()
        try:
            f.app.include_router(manufacturing_products.router,prefix='/m')
            draft,_=f.create('PRIVATE-ROUTE');reviewed=f.approved('VISIBLE-ROUTE')
            f.user.is_admin=False
            r=f.client.get('/m/products/XQ-FHZD-01/activity').json();v=next(x for x in r['facets'] if x['kind']=='routes')
            self.assertEqual(v['count'],1);self.assertNotIn('PRIVATE-ROUTE',json.dumps(r))
            self.assertEqual(v['items'][0]['href'],'/manufacturing?section=routes&version='+str(reviewed['id']))
            f.user.is_admin=True
            self.assertEqual(next(x for x in f.client.get('/m/products/XQ-FHZD-01/activity').json()['facets'] if x['kind']=='routes')['count'],2)
        finally:f.tearDown()
    def test_effective_release_and_delivery_change_when_original_evidence_changes(self):
        f=delivery_fixture.DeliveryTests();f.setUp()
        try:
            f.f.f.app.include_router(manufacturing_products.router,prefix='/m')
            packet,_=f.create();r,_=f.act(packet,'submit');self.assertEqual(r.status_code,200,r.text)
            f.user.username='independent-packet-reviewer';r,_=f.act(r.json(),'review');self.assertEqual(r.status_code,200,r.text)
            def read():return {x['kind']:x for x in f.c.get('/m/products/XQ-FHZD-01/activity').json()['facets']}
            before=read();self.assertEqual(before['releases']['statuses'],{'released':1});self.assertEqual(before['delivery']['statuses'],{'reviewed':1})
            unit=f.c.get('/m/units/RELEASE-TEST').json()
            r=f.c.post('/m/units/RELEASE-TEST/events',json={'request_id':str(uuid4()),'revision':unit['revision'],'kind':'note','title':'新原始备注','evidence':'隔离合成新增依据'})
            self.assertEqual(r.status_code,201,r.text)
            after=read();self.assertEqual(after['releases']['statuses'],{'evidence_changed':1});self.assertEqual(after['delivery']['statuses'],{'source_changed':1})
        finally:f.tearDown()


if __name__=='__main__':unittest.main()
