import json
import unittest
from uuid import uuid4
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

import test_manufacturing_order_execution as execution_fixture
import test_order_links as link_fixture
from app.database import get_db
from app.database_wms import get_wms_db
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing import order_control as m
from app.manufacturing.store import connection
from app.models.wms import WmsUser
from app.models.production_order import ProductionOrder
from app.models.dispatch import Dispatch
from app.routers import order_control, manufacturing_delivery


class OrderControlTests(unittest.TestCase):
    def setUp(self):
        self.f = execution_fixture.OrderExecutionTests(); self.f.setUp()
        self.f.user.id = 1
        with self.f.wms_session() as db:
            db.add(WmsUser(id=1, username=self.f.user.username, display_name='隔离核查员', password_hash='synthetic-no-login', is_admin=True, is_active=True)); db.commit()
        self.f.app.include_router(order_control.router, prefix='/orders')
        self.f.app.include_router(manufacturing_delivery.router, prefix='/m')
    def tearDown(self): self.f.tearDown()
    def read(self, **params):
        r = self.f.client.get('/orders/1/control', params=params)
        self.assertEqual(r.status_code, 200, r.text); self.assertEqual(r.headers['cache-control'], 'no-store')
        return r.json()
    def release(self):
        self.f.complete(self.f.unit(route=True)); d = self.f.submit('EXEC-001')
        self.f.user.username = 'independent-checker'
        body = {'request_id':str(uuid4()), 'revision':d['revision'], 'action':'approve', 'snapshot_sha256':d['snapshot_sha256'], 'evidence':'隔离独立检验放行核验'}
        r = self.f.client.post(f"/m/releases/{d['id']}/actions", json=body); self.assertEqual(r.status_code, 200, r.text)
        return r.json()
    def package(self, released):
        self.f.user.username = 'packet-author'
        r = self.f.client.post('/m/delivery', json={'request_id':str(uuid4()), 'title':'隔离合成交付资料', 'recipient_label':'隔离客户', 'document_reference':'SYN-PACKET', 'public_note':'仅隔离验收使用', 'release_ids':[released['id']]})
        self.assertEqual(r.status_code, 201, r.text); p = r.json()
        for action in ('submit', 'review'):
            self.f.user.username = 'packet-submitter' if action == 'submit' else 'packet-reviewer'
            r = self.f.client.post(f"/m/delivery/{p['id']}/actions", json={'request_id':str(uuid4()), 'revision':p['revision'], 'action':action, 'content_sha256':p['content_sha256'], 'reference':'SYN-CHECK', 'evidence':'隔离独立核对客户资料'})
            self.assertEqual(r.status_code, 200, r.text); p = r.json()
        return p
    def test_empty_never_claims_readiness_or_percent_and_read_is_immutable(self):
        with connection() as db: before = list(db.iterdump())
        b = self.read(); self.assertEqual(b['registered_units'], 0)
        self.assertTrue(all(c['state'] == 'missing' for c in b['checks']))
        self.assertIn('逐件装箱绑定', b['basis'])
        with connection() as db: self.assertEqual(before, list(db.iterdump()))
    def test_actual_route_failure_and_retest_keep_quality_blocker(self):
        u = self.f.unit(route=True)
        r, _ = self.f.rf.event(u); u = r.json()
        r, _ = self.f.rf.event(u, index=1, result='fail', measured=20); u = r.json()
        r, _ = self.f.rf.event(u, index=1, occurred_at='2025-01-02T00:02:00Z'); self.assertEqual(r.status_code, 201, r.text)
        b = self.read(); self.assertEqual(b['counts']['attention'], 1)
        self.assertIn('quality', [i['kind'] for i in b['units'][0]['issues']])
        self.assertIn('待调查', json.dumps(b, ensure_ascii=False))
        from app.manufacturing.order_journey import read as journey
        with self.f.erp_session() as db: self.assertEqual(journey(db,1)['manufacturing']['open_issues'],1)
        with connection() as db: db.execute("UPDATE issues SET status='resolved'")
        with self.f.erp_session() as db: self.assertEqual(journey(db,1)['manufacturing']['open_issues'],0)
    def test_reviewed_package_and_release_change_propagate(self):
        released = self.release(); packet = self.package(released)
        b = self.read(); self.assertEqual(b['packaged_released_units'], 1)
        p = b['units'][0]['packages'][0]
        self.assertEqual(p['state'], 'reviewed'); self.assertIn(f"delivery_id={packet['id']}", p['href'])
        self.assertEqual(next(c for c in b['checks'] if c['key']=='documents')['state'], 'recorded')
        with connection() as db: db.execute("UPDATE units SET lot='SOURCE-CHANGED' WHERE id='EXEC-001'")
        b = self.read(); self.assertEqual(b['counts']['released'], 0)
        self.assertEqual(b['packaged_released_units'], 0)
        self.assertEqual(b['units'][0]['packages'][0]['state'], 'source_changed')
        self.assertEqual(next(c for c in b['checks'] if c['key']=='documents')['state'], 'attention')
        self.assertTrue(any('放行依据' in a['title'] for a in b['actions']))
    def test_changed_erp_order_cannot_count_old_release_as_order_ready(self):
        self.release()
        with self.f.erp_session() as db: db.get(ProductionOrder, 1).订单数量 = 5; db.commit()
        b = self.read(); self.assertEqual(b['counts']['released'], 0)
        self.assertEqual(b['counts']['attention'], 1)
        self.assertEqual(b['units'][0]['issues'][0]['kind'], 'order')
    def test_damaged_original_independent_approval_is_not_counted_as_release(self):
        released = self.release()
        with connection() as db:
            db.execute('UPDATE release_actions SET actor=(SELECT created_by FROM release_dossiers WHERE id=?) WHERE dossier_id=?', (released['id'],released['id']))
        b = self.read(); self.assertEqual(b['counts']['released'], 0)
        self.assertEqual(b['counts']['unknown'], 1)
    def test_ordinary_account_never_reads_or_leaks_delivery_packets(self):
        self.package(self.release())
        with self.f.wms_session() as db: db.get(WmsUser, 1).is_admin = False; db.commit()
        with patch.object(m, 'packets', side_effect=AssertionError('must not read privileged packets')):
            b = self.read()
        self.assertFalse(b['delivery_visible']); self.assertIsNone(b['packaged_released_units'])
        self.assertNotIn('packages', b['units'][0]); self.assertNotIn('SYN-PACKET', json.dumps(b))
        self.assertEqual(next(c for c in b['checks'] if c['key']=='documents')['state'], 'restricted')
    def test_missing_or_damaged_sources_are_unknown_never_zero(self):
        with patch.object(m.quality, 'connection', side_effect=m.quality.Unreadable()): b = self.read()
        self.assertIsNone(b['registered_units']); self.assertIsNone(b['counts']['released'])
        self.assertIsNone(b['unit_total'])
        self.f.unit()
        with connection() as db: db.execute("UPDATE unit_orders SET snapshot='PRIVATE-DAMAGED'")
        b = self.read(); self.assertEqual(b['counts']['unknown'], 1)
        self.assertNotIn('PRIVATE-DAMAGED', json.dumps(b))
    def test_broken_delivery_source_cannot_be_silently_omitted_as_no_gap(self):
        self.package(self.release())
        with connection() as db: db.execute("UPDATE delivery_packages SET source_snapshot='PRIVATE-DAMAGED'")
        b = self.read(); self.assertEqual(b['unreadable_packages'], 1)
        self.assertEqual(next(c for c in b['checks'] if c['key']=='documents')['state'], 'unknown')
        self.assertNotIn('PRIVATE-DAMAGED', json.dumps(b))
    def test_full_counts_and_filtered_pagination_latest_order_only(self):
        self.f.unit()
        with connection() as db:
            u = dict(db.execute('SELECT * FROM units').fetchone()); a = dict(db.execute('SELECT * FROM unit_orders').fetchone())
            for i in range(31):
                serial = f'SYN-PAGE-{i:02}'
                db.execute('INSERT INTO units(id,product_id,lot,order_ref,created_at,created_by) VALUES (?,?,?,?,?,?)', (serial,u['product_id'],u['lot'],u['order_ref'],u['created_at'],u['created_by']))
                db.execute('INSERT INTO unit_orders(request_id,unit_id,erp_order_id,mapping_id,snapshot,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?)', (str(uuid4()),serial,1,a['mapping_id'],a['snapshot'],a['evidence'],a['actor'],a['created_at']))
        first = self.read(); last = self.read(page=2)
        self.assertEqual(last['registered_units'], 32); self.assertEqual(len(last['units']), 7)
        self.assertFalse({u['serial'] for u in first['units']} & {u['serial'] for u in last['units']})
        filtered = self.read(state='released'); self.assertEqual(filtered['unit_total'], 0)
        self.assertEqual(filtered['counts']['awaiting_route'], 32)
    def test_authentication_validation_missing_order_and_no_store(self):
        for url in ('/orders/0/control','/orders/9223372036854775808/control','/orders/1/control?state=invalid','/orders/1/control?page=0'):
            r = self.f.client.get(url); self.assertEqual(r.status_code, 422); self.assertEqual(r.headers['cache-control'], 'no-store')
        self.assertEqual(self.f.client.get('/orders/999/control').status_code, 404)
        self.f.app.dependency_overrides.pop(get_current_wms_user)
        r = self.f.client.get('/orders/1/control'); self.assertEqual(r.status_code, 401); self.assertEqual(r.headers['cache-control'], 'no-store')


class CommercialControlTests(unittest.TestCase):
    def setUp(self):
        self.f = link_fixture.OrderLinksTests(); self.f.setUp()
    def tearDown(self): self.f.tearDown()
    def read(self): return m.read(self.f.db, self.f.wms, 1, link_fixture.REVIEWER)
    def test_approved_dispatch_without_original_stock_receipt_is_not_shipped(self):
        s,_ = self.f.create(qty='5'); self.f.act(s)
        d,_ = self.f.create('dispatch','5',s); self.f.act(d)
        b = self.read(); stage = next(s for s in b['commercial'] if s['key']=='dispatch')
        self.assertEqual(stage['active'], 1); self.assertEqual(stage['posted'], 0)
        self.assertEqual(stage['quantities'][0]['quantity'], '5.0000'); self.assertEqual(stage['posted_quantities'], [])
        self.assertEqual(next(c for c in b['checks'] if c['key']=='dispatch')['state'], 'in_progress')
    def test_posted_dispatch_and_partial_then_full_signed_quantities(self):
        from app.manufacturing import stock_documents as stock
        from app.schemas.stock_document import StockDocumentConfirm
        d = self.f.db.get(Dispatch, 1); d.单据状态='已审核'; d.仓库编码='W2'; d.仓库名称='正确仓'; d.库位='B'; self.f.db.commit()
        p = stock.preview(self.f.db,'dispatch',1)
        stock.confirm(self.f.db,'dispatch',1,StockDocumentConfirm(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],allocations=[{'inventory_id':2,'quantity':'5'}],unit_confirmed=True,evidence='隔离原出库确认数量'),link_fixture.OWNER)
        s,_ = self.f.create(qty='5'); self.f.act(s)
        d,_ = self.f.create('dispatch','5',s); self.f.act(d)
        r,_ = self.f.create('customer_receipt','2',d); self.f.act(r)
        b = self.read(); self.assertEqual(next(c for c in b['checks'] if c['key']=='receipt')['state'], 'missing')
        self.assertEqual(next(s for s in b['commercial'] if s['key']=='customer_receipt')['quantities'][0]['quantity'],'2.0000')
        r,_ = self.f.create('customer_receipt','3',d); self.f.act(r)
        b = self.read(); self.assertEqual(next(c for c in b['checks'] if c['key']=='receipt')['state'], 'missing')
        self.assertEqual(b['physical_delivery']['recorded_units'],0)
        self.assertEqual(next(s for s in b['commercial'] if s['key']=='customer_receipt')['quantities'][0]['quantity'], '5.0000')
    def test_damaged_original_link_is_retained_as_unknown(self):
        from app.models.order_link import OrderLink
        ident,_ = self.f.create(); self.f.act(ident)
        self.f.db.get(OrderLink,ident).payload='PRIVATE-DAMAGED'; self.f.db.commit()
        b = self.read(); self.assertEqual(b['commercial'][0]['unknown'], 1)
        self.assertEqual(b['checks'][0]['state'], 'unknown'); self.assertNotIn('PRIVATE-DAMAGED',json.dumps(b))
