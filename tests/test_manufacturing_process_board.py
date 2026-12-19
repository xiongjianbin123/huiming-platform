import unittest
import json
import test_manufacturing_routes as fixture
from app.manufacturing.store import connection
from app.routers.manufacturing import CATALOG


class ProcessBoardTests(unittest.TestCase):
    setUp=fixture.ProductRouteTests.setUp
    tearDown=fixture.ProductRouteTests.tearDown
    create=fixture.ProductRouteTests.create
    action=fixture.ProductRouteTests.action
    approved=fixture.ProductRouteTests.approved
    unit=fixture.ProductRouteTests.unit
    bind=fixture.ProductRouteTests.bind
    event=fixture.ProductRouteTests.event

    def board(self,**params):
        r=self.client.get('/m/process-board',params=params);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.headers['cache-control'],'no-store');return r.json()

    def bound(self,serial='TEST-PROCESS'):
        v=self.approved();u=self.unit(serial);r,_=self.bind(u,v);self.assertEqual(r.status_code,200,r.text);return r.json(),v

    def test_empty_catalog_keeps_original_process_and_equipment_identity(self):
        b=self.board();self.assertEqual([p['id'] for p in b['items']],[p['id'] for p in sorted(CATALOG['processes'],key=lambda p:p['order'])])
        self.assertEqual(b['scope']['total'],0)
        for p in b['items']:
            self.assertEqual(p['equipment_ids'],[e['id'] for e in CATALOG['equipment'] if e['sopId']==p['id']])
            self.assertEqual(p['pending_count'],0)

    def test_unbound_next_unspecified_and_completed_scopes_do_not_infer_process(self):
        self.unit('NO-ROUTE');u,_=self.bound()
        b=self.board(process='H-SOP-01');self.assertEqual(b['scope']['without_route'],1);self.assertEqual(b['total'],1)
        r,_=self.event(u);self.assertEqual(r.status_code,201,r.text);u=r.json()
        b=self.board(process='H-SOP-01');self.assertEqual(b['total'],0);self.assertEqual(b['scope']['without_process'],1)
        r,_=self.event(u,index=1);self.assertEqual(r.status_code,201,r.text)
        b=self.board();self.assertEqual(b['scope']['completed_route'],1);self.assertEqual(b['scope']['assigned_next_process'],0)

    def test_held_and_retired_are_visible_not_permission_to_work(self):
        u,v=self.bound()
        with connection() as db:db.execute("UPDATE units SET status='held' WHERE id=?",(u['id'],))
        r,_=self.action(v,'retire');self.assertEqual(r.status_code,200,r.text)
        b=self.board(process='H-SOP-01');self.assertEqual(b['selected']['held_count'],1);self.assertEqual(b['selected']['retired_count'],1)
        self.assertEqual(b['units'][0]['version_status'],'retired')

    def test_corrupt_frozen_hash_stays_unknown_instead_of_assigned(self):
        self.bound()
        with connection() as db:
            row=db.execute('SELECT snapshot FROM unit_routes').fetchone();s=json.loads(row[0]);s['content']['steps'][0]['process_id']='H-SOP-02'
            db.execute('UPDATE unit_routes SET snapshot=?',(json.dumps(s),))
        b=self.board();self.assertEqual(b['scope']['unreadable'],1);self.assertEqual(b['scope']['assigned_next_process'],0)

    def test_full_counts_pagination_and_search_are_separate(self):
        v=self.approved()
        for i in range(27):
            u=self.unit(f'QUEUE-{i:03}');r,_=self.bind(u,v);self.assertEqual(r.status_code,200,r.text)
        b=self.board(process='H-SOP-01',offset=25);self.assertEqual(b['selected']['pending_count'],27);self.assertEqual(len(b['units']),2)
        self.assertEqual([r['serial'] for r in b['units']],['QUEUE-025','QUEUE-026'])
        b=self.board(process='H-SOP-01',q='QUEUE-026');self.assertEqual(b['total'],1);self.assertEqual(b['selected']['pending_count'],27)
        self.assertEqual(self.board(process='H-SOP-02')['total'],0)

    def test_authenticated_read_only_and_bounded_errors(self):
        self.bound()
        with connection() as db:before=list(db.iterdump())
        self.user.is_admin=False;self.board(process='H-SOP-01')
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
        for params,status in [({'process':'UNKNOWN'},404),({'offset':-1},422),({'q':'x'*101},422)]:
            r=self.client.get('/m/process-board',params=params);self.assertEqual(r.status_code,status);self.assertEqual(r.headers['cache-control'],'no-store')
        self.app.dependency_overrides.clear();r=self.client.get('/m/process-board');self.assertEqual(r.status_code,401);self.assertEqual(r.headers['cache-control'],'no-store')

    def test_missing_source_table_is_controlled_service_failure(self):
        self.unit()
        with connection() as db:db.execute('DROP TABLE unit_routes')
        r=self.client.get('/m/process-board');self.assertEqual(r.status_code,503);self.assertNotIn('unit_routes',r.text)
