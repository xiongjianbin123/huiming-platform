import copy
import json
import unittest
from uuid import uuid4
from unittest.mock import patch

import test_manufacturing_trace as trace_fixture
import test_manufacturing_routes as route_fixture
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import connection
from app.manufacturing import order_execution as m
from app.models.production_order import ProductionOrder
from app.routers import manufacturing_routes, manufacturing_release


class OrderExecutionTests(unittest.TestCase):
    tearDown = trace_fixture.TraceTests.tearDown
    create = trace_fixture.TraceTests.create
    mapping = trace_fixture.TraceTests.mapping
    link = trace_fixture.TraceTests.link

    def setUp(self):
        trace_fixture.TraceTests.setUp(self)
        self.app.include_router(manufacturing_routes.router, prefix='/m')
        self.app.include_router(manufacturing_release.router, prefix='/m')
        self.rf = route_fixture.ProductRouteTests()
        self.rf.app = self.app; self.rf.client = self.client; self.rf.user = self.user
        self.rf.content = {'bom_version':'TEST-BOM', 'pcb_version':'TEST-PCB', 'firmware_version':'TEST-FW',
                           'configuration':'隔离合成配置，不是生产依据', 'steps':[
            {'id':'STEP-1','name':'合成上板','kind':'process','process_id':'H-SOP-01','equipment_ids':['SZ-PROD-001'],'basis':'隔离合成作业依据'},
            {'id':'STEP-2','name':'合成绝缘检验','kind':'inspection','process_id':'','equipment_ids':['SZ-INSP-047'],
             'basis':'隔离合成检验依据','inspection_scope':'individual','measurement':{'lower':0,'upper':10,'unit':'V','basis':'隔离合成限值'}}]}
        self.mapping_value, _ = self.mapping()

    def board(self, order=1, **params):
        r = self.client.get(f'/m/orders/{order}/execution', params=params)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers['cache-control'], 'no-store')
        return r.json()

    def unit(self, serial='EXEC-001', route=False):
        unit = self.create(serial)
        r, _ = self.link(unit, self.mapping_value); self.assertEqual(r.status_code, 201, r.text); unit = r.json()
        if route:
            version = self.rf.approved(serial)
            r, _ = self.rf.bind(unit, version); self.assertEqual(r.status_code, 200, r.text); unit = r.json()
        return unit

    def complete(self, unit):
        for index in (0, 1):
            r, _ = self.rf.event(unit, index=index); self.assertEqual(r.status_code, 201, r.text); unit = r.json()
        return unit

    def submit(self, serial):
        e = self.client.get('/m/releases/check/' + serial).json()
        declaration = {'reference':'SYNTHETIC-REF', 'evidence':'隔离合成依据，不是正式放行'}
        body = {'request_id':str(uuid4()), 'unit_id':serial, 'unit_revision':e['snapshot']['unit']['revision'],
                'snapshot_sha256':e['snapshot_sha256'], 'declarations':{k:copy.deepcopy(declaration) for k in
                ('bom_material','assembly_configuration','labels_packaging','final_test','first_article_basis')} | {'first_article_required':False},
                'authorization_reference':'SYNTHETIC-RELEASE', 'authorized_on':'2025-01-01', 'evidence':'隔离合成完整放行申请'}
        r = self.client.post('/m/releases', json=body); self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_empty_and_free_text_order_never_create_manufacturing_progress(self):
        self.create('UNLINKED')
        b = self.board(); self.assertEqual(b['registered_units'], 0); self.assertFalse(b['partial'])
        self.assertEqual(sum(b['stage_counts'].values()), 0)

    def test_authentication_validation_and_missing_order_are_no_store(self):
        for params, status in [({'stage':'fake'},422), ({'offset':-1},422), ({'offset':5001},422), ({'q':'x '*17},422)]:
            r = self.client.get('/m/orders/1/execution', params=params)
            self.assertEqual(r.status_code, status); self.assertEqual(r.headers['cache-control'], 'no-store')
        self.assertEqual(self.client.get('/m/orders/999/execution').status_code, 404)
        self.app.dependency_overrides.pop(get_current_wms_user)
        r = self.client.get('/m/orders/1/execution?stage=fake'); self.assertEqual(r.status_code, 401)
        self.assertEqual(r.headers['cache-control'], 'no-store')

    def test_next_step_and_route_completion_are_separate_from_release(self):
        u = self.unit(); self.assertEqual(self.board()['items'][0]['stage'], 'awaiting_route')
        v = self.rf.approved(); r, _ = self.rf.bind(u, v); u = r.json()
        item = self.board()['items'][0]; self.assertEqual(item['stage'], 'in_process')
        self.assertEqual(item['next_step']['equipment_ids'], ['SZ-PROD-001'])
        self.complete(u); item = self.board()['items'][0]
        self.assertEqual(item['stage'], 'awaiting_release'); self.assertEqual(item['route']['completed_steps'], 2)
        self.assertIsNone(item['release']); self.assertIn('release_unit=EXEC-001', item['release_href'])
        self.assertIn('timeline_serial=EXEC-001', item['timeline_href'])

    def test_release_approval_revocation_and_changed_evidence_reuse_original_gate(self):
        self.complete(self.unit(route=True)); d = self.submit('EXEC-001')
        self.assertEqual(self.board()['items'][0]['stage'], 'pending_review')
        self.user.username = 'independent-checker'
        body = {'request_id':str(uuid4()), 'revision':d['revision'], 'action':'approve',
                'snapshot_sha256':d['snapshot_sha256'], 'evidence':'隔离独立放行核验'}
        r = self.client.post(f"/m/releases/{d['id']}/actions", json=body); self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.board()['stage_counts']['released'], 1)
        with connection() as db: db.execute("UPDATE units SET lot='SOURCE-CHANGED' WHERE id='EXEC-001'")
        item = self.board()['items'][0]; self.assertEqual(item['stage'], 'attention')
        self.assertEqual(item['release']['effective_status'], 'evidence_changed')
        body.update(request_id=str(uuid4()), revision=r.json()['revision'], action='revoke', snapshot_sha256='')
        r = self.client.post(f"/m/releases/{d['id']}/actions", json=body); self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.board()['items'][0]['release']['effective_status'], 'revoked')

    def test_failure_and_retest_leave_unresolved_issue_visible(self):
        u = self.unit(route=True); r, _ = self.rf.event(u); u = r.json()
        r, _ = self.rf.event(u, index=1, result='fail', measured=20); u = r.json()
        r, _ = self.rf.event(u, index=1, occurred_at='2025-01-02T00:02:00Z'); self.assertEqual(r.status_code, 201, r.text)
        item = self.board()['items'][0]; self.assertEqual(item['stage'], 'attention')
        self.assertIn('quality', [i['kind'] for i in item['issues']]); self.assertEqual(item['route']['completed_steps'], 1)

    def test_latest_order_relation_only_and_original_order_changes_flagged(self):
        u = self.unit()
        with self.erp_session() as db:
            db.add(ProductionOrder(id=2, 生产订单号='TEST-MO-002', 产品编码='ERP-S001', 产品名称='第二合成订单', 订单数量=2))
            db.commit()
        second = self.client.get('/m/orders/2').json()
        r = self.client.post('/m/units/EXEC-001/order', json={'request_id':str(uuid4()), 'revision':u['revision'], 'order_id':2,
             'source_fingerprint':second['fingerprint'], 'mapping_id':self.mapping_value['id'], 'evidence':'隔离订单重新关联'})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(self.board()['registered_units'], 0); self.assertEqual(self.board(2)['registered_units'], 1)
        with self.erp_session() as db:
            db.get(ProductionOrder, 2).订单数量 = 3; db.commit()
        self.assertEqual(self.board(2)['changed_order_links'], 1)

    def test_full_stage_counts_and_last_page_are_independent_of_filter(self):
        self.unit()
        with connection() as db:
            u = dict(db.execute('SELECT * FROM units').fetchone()); original = dict(db.execute('SELECT * FROM unit_orders').fetchone())
            for i in range(1, 121):
                serial = f'EXEC-{i:04d}'
                db.execute('INSERT INTO units(id,product_id,lot,order_ref,created_at,created_by) VALUES (?,?,?,?,?,?)',
                           (serial,u['product_id'],u['lot'],u['order_ref'],u['created_at'],u['created_by']))
                db.execute('INSERT INTO unit_orders(request_id,unit_id,erp_order_id,mapping_id,snapshot,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?)',
                           (str(uuid4()),serial,1,original['mapping_id'],original['snapshot'],original['evidence'],original['actor'],original['created_at']))
        b = self.board(offset=100); self.assertEqual(b['registered_units'], 121); self.assertEqual(len(b['items']), 21)
        self.assertFalse(b['has_more']); self.assertEqual(b['stage_counts']['awaiting_route'], 121)
        b = self.board(q='NO-SUCH-SERIAL'); self.assertEqual(b['total'], 0); self.assertEqual(b['stage_counts']['awaiting_route'], 121)

    def test_corrupt_snapshot_and_orphan_link_are_unknown_and_not_dropped(self):
        self.unit()
        with connection() as db: db.execute("UPDATE unit_orders SET snapshot='PRIVATE-BROKEN-SOURCE'")
        b = self.board(); self.assertTrue(b['partial']); self.assertEqual(b['stage_counts']['unknown'], 1)
        self.assertNotIn('PRIVATE-BROKEN-SOURCE', json.dumps(b))
        # Deliberately corrupt only this isolated fixture to exercise legacy orphan recovery.
        with connection() as db:
            db.execute('PRAGMA foreign_keys=OFF')
            db.execute('DELETE FROM units')
        self.assertEqual(self.board()['registered_units'], 1)

    def test_changed_frozen_route_hash_cannot_show_complete(self):
        self.complete(self.unit(route=True))
        with connection() as db:
            row = db.execute('SELECT * FROM unit_routes').fetchone(); snapshot = json.loads(row['snapshot'])
            snapshot['content']['firmware_version'] = 'CHANGED-WITHOUT-REVIEW'
            db.execute('UPDATE unit_routes SET snapshot=?', (json.dumps(snapshot),))
        self.assertEqual(self.board()['items'][0]['stage'], 'unknown')

    def test_retired_route_requires_attention(self):
        u = self.unit(route=True)
        v = self.client.get('/m/route-versions/' + str(u['route']['version_id'])).json()
        r, _ = self.rf.action(v, 'retire'); self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.board()['items'][0]['stage'], 'attention')

    def test_read_only_employee_visibility_and_no_business_mutations(self):
        self.unit(route=True)
        with connection() as db: before = list(db.iterdump())
        self.user.is_admin = False
        self.assertEqual(self.board()['items'][0]['stage'], 'in_process')
        with connection() as db: self.assertEqual(before, list(db.iterdump()))

    def test_missing_relation_table_returns_controlled_503(self):
        with connection() as db: db.execute('ALTER TABLE unit_orders RENAME TO missing_unit_orders')
        r = self.client.get('/m/orders/1/execution')
        self.assertEqual(r.status_code, 503); self.assertEqual(r.headers['cache-control'], 'no-store')
        self.assertNotIn('missing_unit_orders', r.text)

    def test_blocker_links_skip_completed_lab_and_released_first_article(self):
        self.unit()
        with connection() as db:
            evidence = m.release.evidence(db, 'EXEC-001')
        evidence['snapshot']['laboratory'] = [
            {'id': 10, 'status': 'closed', 'results': []},
            {'id': 11, 'status': 'running', 'results': []}]
        evidence['snapshot']['first_articles'] = [
            {'id': 20, 'status': 'released', 'unit_states': {}},
            {'id': 21, 'status': 'pending_review', 'unit_states': {}}]
        for c in evidence['checks']:
            if c['id'] in ('laboratory', 'first_article'): c['passed'] = False
        with patch.object(m.release, 'evidence', return_value=evidence):
            item = self.board()['items'][0]
        self.assertEqual(item['stage'], 'attention')
        links = {i['kind']: i['href'] for i in item['issues']}
        self.assertTrue(links['laboratory'].endswith('lab_task=11'))
        self.assertTrue(links['first_article'].endswith('first_article=21'))
