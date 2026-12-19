import json
import unittest
from decimal import Decimal
from uuid import uuid4

import test_manufacturing_trace as fixture
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.store import connection
from app.models.inventory import Inventory
from app.models.wms import WmsProduct
from sqlalchemy import text


class MaterialSourceDirectoryTests(unittest.TestCase):
    setUp = fixture.TraceTests.setUp
    tearDown = fixture.TraceTests.tearDown

    def seed(self):
        with self.erp_session() as db:
            for n in range(3, 133):
                db.add(Inventory(id=n, 物料编码='SAME-CODE', 物料名称='分页合成物料', 规格型号=f'MODEL-{n:03}',
                                 仓库编码=f'WAREHOUSE-{n:03}', 仓库名称='合成测试库', 库位=f'BIN-{n:03}',
                                 单位='个', 可用库存=Decimal(n)))
            db.add(Inventory(id=133, 物料编码='LITERAL_%', 物料名称='字面搜索', 可用库存=None))
            db.commit()
        with self.wms_session() as db:
            db.add_all([WmsProduct(id=n, sku=f'SYNTHETIC-{n:03}', name='WMS分页合成物料',
                                  location=f'SLOT-{n:03}', unit='个', unit_price=123456) for n in range(2, 133)])
            db.add(WmsProduct(id=133, sku='WMS_%', name='字面搜索', location='LITERAL_%'))
            db.commit()

    def read(self, **params):
        r = self.client.get('/m/materials/source-directory', params=params)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers['cache-control'], 'no-store')
        return r.json()

    def test_all_133_records_per_source_reachable_without_merge(self):
        self.seed()
        for source in ('erp', 'wms'):
            ids = []
            for offset in range(0, 133, 25):
                b = self.read(source=source, offset=offset)
                self.assertEqual(b['total'], 133)
                self.assertEqual(b['source'], source)
                self.assertEqual(b['has_more'], offset + 25 < 133)
                self.assertTrue(all(row['source'] == source for row in b['items']))
                ids.extend(row['id'] for row in b['items'])
            self.assertEqual(ids, list(range(1, 134)))

    def test_filter_before_page_and_literal_search_across_location_and_model(self):
        self.seed()
        b = self.read(source='erp', q='SAME-CODE', offset=125)
        self.assertEqual(b['total'], 130)
        self.assertEqual([r['id'] for r in b['items']], [128,129,130,131,132])
        for q in ('BIN-132', 'WAREHOUSE-132', 'MODEL-132'):
            self.assertEqual([r['id'] for r in self.read(source='erp', q=q)['items']], [132])
        self.assertEqual(self.read(source='erp', q='_%')['total'], 1)
        self.assertEqual(self.read(source='wms', q='SLOT-132')['items'][0]['id'], 132)
        self.assertEqual(self.read(source='wms', q='_%')['total'], 1)

    def test_explicit_inventory_identity_no_price_and_no_guessed_wms_quantity(self):
        self.seed()
        row = self.read(source='erp', q='BIN-132')['items'][0]
        self.assertEqual((row['warehouse_code'],row['warehouse_name'],row['bin']), ('WAREHOUSE-132','合成测试库','BIN-132'))
        self.assertEqual(Decimal(row['quantity']), Decimal(132))
        wms = self.read(source='wms', q='SYNTHETIC-132')['items'][0]
        self.assertIsNone(wms['quantity'])
        self.assertNotIn('unit_price', json.dumps(wms))
        self.assertNotIn('123456', json.dumps(wms))
        self.assertEqual(self.client.get('/m/materials/source/wms/1').json()['quantity'], '10')

    def test_last_page_can_register_and_stale_location_is_rejected_without_writes(self):
        self.seed()
        source = self.client.get('/m/materials/source/erp/132').json()
        body = {'request_id':str(uuid4()),'source':'erp','source_id':132,'source_fingerprint':source['fingerprint'],
                'supplier':'隔离测试供应商','supplier_lot':'SYNTHETIC-LAST','unit':'个','received_quantity':'4',
                'evidence':'隔离测试来料标签，不作为正式物料依据'}
        with self.erp_session() as db:
            db.get(Inventory, 132).库位 = 'CHANGED-BIN'; db.commit()
        with connection() as db: before = list(db.iterdump())
        r = self.client.post('/m/materials/lots', json=body)
        self.assertEqual(r.status_code, 409); self.assertEqual(r.headers['cache-control'], 'no-store')
        with connection() as db: self.assertEqual(before, list(db.iterdump()))
        body['source_fingerprint'] = self.client.get('/m/materials/source/erp/132').json()['fingerprint']
        r = self.client.post('/m/materials/lots', json=body)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()['source_snapshot']['bin'], 'CHANGED-BIN')
        self.assertEqual(r.json()['received_quantity'], '4')
        self.assertEqual(self.client.post('/m/materials/lots', json=body).json()['id'], r.json()['id'])
        with self.erp_session() as db: self.assertEqual(db.get(Inventory, 132).可用库存, Decimal(132))

    def test_invalid_bounds_errors_and_anonymous_no_store(self):
        for params in ({'source':'all'},{'offset':-1},{'offset':2147483648},{'limit':0},{'limit':101},{'q':'x'*101}):
            r = self.client.get('/m/materials/source-directory', params=params)
            self.assertEqual(r.status_code,422); self.assertEqual(r.headers['cache-control'],'no-store')
        self.app.dependency_overrides.pop(get_current_wms_user)
        for path in ('/m/materials/source-directory', '/m/materials/source/wms/1'):
            r = self.client.get(path); self.assertEqual(r.status_code,401)
            self.assertEqual(r.headers['cache-control'],'no-store')

    def test_ordinary_read_only_empty_and_past_end(self):
        self.user.is_admin = False
        def dump(engine):
            with engine.connect() as db: return list(db.connection.driver_connection.iterdump())
        before = (dump(self.erp_engine), dump(self.wms_engine))
        self.assertEqual(self.read(source='erp')['total'],2)
        self.assertEqual(self.read(source='wms',q='ABSENT')['items'],[])
        b = self.read(source='erp',offset=999)
        self.assertEqual(b['total'],2); self.assertEqual(b['items'],[]); self.assertFalse(b['has_more'])
        self.assertEqual(before,(dump(self.erp_engine),dump(self.wms_engine)))
        r = self.client.get('/m/materials/source/erp/999')
        self.assertEqual(r.status_code,404); self.assertEqual(r.headers['cache-control'],'no-store')

    def test_legacy_array_route_keeps_compatibility(self):
        self.seed()
        b = self.client.get('/m/materials/source').json()
        self.assertIsInstance(b, list); self.assertEqual(len(b),60)
        self.assertEqual(sum(r['source']=='erp' for r in b),30)

    def test_bad_original_quantity_denies_directory_detail_and_registration_without_replacement(self):
        original = self.client.get('/m/materials/source/erp/1').json()
        with self.erp_engine.begin() as db:
            db.execute(text('UPDATE inventory SET "可用库存"=:bad WHERE id=1'), {'bad':'PRIVATE-CORRUPT-NUMBER'})
        with connection() as db: before = list(db.iterdump())
        for path in ('/m/materials/source-directory?source=erp', '/m/materials/source/erp/1'):
            r = self.client.get(path)
            self.assertEqual(r.status_code,503); self.assertEqual(r.headers['cache-control'],'no-store')
            self.assertNotIn('PRIVATE-CORRUPT',r.text)
        body = {'request_id':str(uuid4()),'source':'erp','source_id':1,'source_fingerprint':original['fingerprint'],
                'supplier':'隔离测试','supplier_lot':'SYNTHETIC-BAD','unit':'个','evidence':'测试坏原记录不得补零'}
        r = self.client.post('/m/materials/lots',json=body)
        self.assertEqual(r.status_code,503); self.assertEqual(r.headers['cache-control'],'no-store')
        with connection() as db: self.assertEqual(before,list(db.iterdump()))
        with self.erp_engine.connect() as db:
            self.assertEqual(db.execute(text('SELECT "可用库存" FROM inventory WHERE id=1')).scalar(),'PRIVATE-CORRUPT-NUMBER')
