from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import unittest
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import test_manufacturing as fixture
from app.database import Base, get_db
from app.database_wms import WmsBase, get_wms_db
from app.deps_wms_auth import get_current_wms_user
from app.models.production_order import ProductionOrder
from app.models.bom import BOM
from app.models.inventory import Inventory
from app.models.wms import WmsProduct, WmsInventory, WmsWarehouse
from app.routers import manufacturing_trace


class TraceTests(unittest.TestCase):
    create = fixture.ManufacturingTests.create

    def setUp(self):
        fixture.ManufacturingTests.setUp(self)
        root = Path(self.temp.name)
        self.erp_engine = create_engine('sqlite:///' + str(root/'erp.db'), connect_args={'check_same_thread': False})
        self.wms_engine = create_engine('sqlite:///' + str(root/'wms.db'), connect_args={'check_same_thread': False})
        Base.metadata.create_all(self.erp_engine)
        WmsBase.metadata.create_all(self.wms_engine)
        self.erp_session = sessionmaker(bind=self.erp_engine)
        self.wms_session = sessionmaker(bind=self.wms_engine)
        def erp():
            with self.erp_session() as db:
                yield db
        def wms():
            with self.wms_session() as db:
                yield db
        self.app.dependency_overrides[get_db] = erp
        self.app.dependency_overrides[get_wms_db] = wms
        self.app.include_router(manufacturing_trace.router, prefix='/m')
        with self.erp_session() as db:
            db.add(ProductionOrder(id=1, 生产订单号='TEST-MO-001', 产品编码='ERP-S001', 产品名称='测试订单', 规格型号='测试型号', 订单数量=Decimal(3), 生产状态='待生产'))
            db.add_all([BOM(id=1, 生产产品编码='ERP-S001', 物料编码='M01', 物料名称='电阻', 单位='个', 用量=Decimal(2), 损耗率=Decimal(0)), BOM(id=2, 生产产品编码='ERP-S001', 物料编码='M01', 物料名称='电阻', 单位='个', 用量=Decimal(3), 损耗率=Decimal(0))])
            db.add_all([Inventory(id=1, 物料编码='M01', 物料名称='电阻', 单位='个', 仓库编码='W1', 可用库存=Decimal(6)), Inventory(id=2, 物料编码='M01', 物料名称='电阻', 单位='个', 仓库编码='W2', 可用库存=Decimal(4))])
            db.commit()
        with self.wms_session() as db:
            db.add(WmsProduct(id=1, sku='WMS01', name='测试物料', unit='个'))
            db.add(WmsWarehouse(id=1, code='TEST-WMS', name='测试库'))
            db.flush()
            db.add(WmsInventory(product_id=1, warehouse_id=1, quantity=10))
            db.commit()

    def tearDown(self):
        self.erp_engine.dispose(); self.wms_engine.dispose()
        fixture.ManufacturingTests.tearDown(self)

    def mapping(self, product_id='XQ-FHZD-01', previous_id=0):
        order = self.client.get('/m/orders/1').json()
        body = {'request_id': str(uuid4()), 'order_id': 1, 'source_fingerprint': order['fingerprint'], 'product_id': product_id, 'previous_id': previous_id, 'evidence': '隔离测试：依据型号记录确认对应关系'}
        response = self.client.post('/m/mappings', json=body)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json(), body

    def link(self, unit, mapping):
        order = self.client.get('/m/orders/1').json()
        body = {'request_id': str(uuid4()), 'revision': unit['revision'], 'order_id': 1, 'source_fingerprint': order['fingerprint'], 'mapping_id': mapping['id'], 'evidence': '隔离测试：核对订单与实际序列号'}
        return self.client.post('/m/units/'+unit['id']+'/order', json=body), body

    def batch(self, expires=None):
        source = self.client.get('/m/materials/source/wms/1').json()
        body = {'request_id': str(uuid4()), 'source': 'wms', 'source_id': 1, 'source_fingerprint': source['fingerprint'], 'supplier': '测试供应商', 'supplier_lot': 'TEST-LOT-001', 'unit': '个', 'received_quantity': '10', 'expires_on': expires, 'evidence': '隔离测试：核对来料标签与批次'}
        response = self.client.post('/m/materials/lots', json=body)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json(), body

    def test_private_source_endpoints_and_mapping_permission(self):
        self.app.dependency_overrides.pop(get_current_wms_user)
        for url in ['/m/orders', '/m/orders/1', '/m/materials/source', '/m/materials/lots']:
            self.assertEqual(self.client.get(url).status_code, 401)
        self.app.dependency_overrides[get_current_wms_user] = lambda: self.user
        order = self.client.get('/m/orders/1').json()
        self.user.is_admin = False
        self.assertEqual(self.client.post('/m/mappings', json={'request_id': str(uuid4()), 'order_id': 1, 'source_fingerprint': order['fingerprint'], 'product_id': 'XQ-FHZD-01', 'evidence': '测试确认依据'}).status_code, 403)

    def test_bom_aggregates_duplicate_component_demands_and_preserves_unknown(self):
        order = self.client.get('/m/orders/1').json()
        self.assertEqual(Decimal(order['bom']['items'][0]['group_required']), Decimal(15))
        self.assertEqual(Decimal(order['bom']['items'][0]['shortfall']), Decimal(5))
        self.assertEqual(order['bom']['items'][1]['check'], 'shortage')
        with self.erp_session() as db:
            db.get(BOM, 1).用量 = None
            db.get(Inventory, 2).单位 = '台'
            db.commit()
        rows = self.client.get('/m/orders/1').json()['bom']['items']
        self.assertIsNone(rows[0]['required'])
        self.assertIsNone(rows[0]['available'])
        self.assertEqual(rows[1]['check'], 'unknown')

    def test_mapping_and_order_snapshot_are_versioned_and_not_guessed(self):
        unit = self.create()
        order = self.client.get('/m/orders/1').json()
        self.assertIsNone(order['mapping'])
        response = self.client.post('/m/units/TEST-001/order', json={'request_id': str(uuid4()), 'revision': 0, 'order_id': 1, 'mapping_id': 999, 'source_fingerprint': order['fingerprint'], 'evidence': '未确认映射不能关联'})
        self.assertEqual(response.status_code, 409)
        mapping, mapping_body = self.mapping()
        self.assertEqual(self.client.post('/m/mappings', json=mapping_body).json()['id'], mapping['id'])
        linked, body = self.link(unit, mapping)
        self.assertEqual(linked.status_code, 201, linked.text)
        self.assertEqual(self.client.post('/m/units/TEST-001/order', json=body).status_code, 201)
        self.assertEqual(len(self.client.get('/m/units/TEST-001').json()['order_links']), 1)
        revised, _ = self.mapping('XL-SEN-WS01', mapping['id'])
        stored = self.client.get('/m/units/TEST-001').json()
        self.assertEqual(stored['order_links'][0]['mapping_id'], mapping['id'])
        self.assertNotEqual(revised['id'], mapping['id'])
        self.assertEqual(self.link(stored, revised)[0].status_code, 409)
        with self.erp_session() as db:
            db.delete(db.get(ProductionOrder, 1)); db.commit()
        self.assertEqual(self.client.get('/m/orders/1').status_code, 404)
        self.assertEqual(self.client.get('/m/units/TEST-001').json()['order_links'][0]['snapshot']['order_no'], 'TEST-MO-001')

    def test_stale_source_and_unit_revision_cannot_link(self):
        unit = self.create(); mapping, _ = self.mapping()
        linked, body = self.link(unit, mapping)
        self.assertEqual(linked.status_code, 201)
        self.assertEqual(self.client.post('/m/units/TEST-001/order', json=body | {'request_id': str(uuid4())}).status_code, 409)
        body.update(request_id=str(uuid4()), revision=linked.json()['revision'])
        with self.erp_session() as db:
            db.get(ProductionOrder, 1).订单数量 = Decimal(99); db.commit()
        self.assertEqual(self.client.post('/m/units/TEST-001/order', json=body).status_code, 409)

    def test_material_genealogy_reverse_lookup_quantity_and_no_stock_mutation(self):
        unit = self.create(); batch, creation = self.batch()
        self.assertEqual(self.client.post('/m/materials/lots', json=creation).status_code, 201)
        self.assertEqual(self.client.post('/m/materials/lots', json=creation | {'request_id': str(uuid4())}).status_code, 409)
        body = {'request_id': str(uuid4()), 'revision': 0, 'lot_id': batch['id'], 'quantity': '3', 'evidence': '测试装配批次记录'}
        linked = self.client.post('/m/units/TEST-001/materials', json=body)
        self.assertEqual(linked.status_code, 201, linked.text)
        self.assertEqual(self.client.post('/m/units/TEST-001/materials', json=body).status_code, 201)
        self.assertEqual(self.client.get('/m/materials/lots/'+str(batch['id'])).json()['linked_quantity'], '3')
        self.assertEqual(self.client.get('/m/materials/lots/'+str(batch['id'])).json()['links'][0]['unit_id'], unit['id'])
        self.assertEqual(self.client.post('/m/units/TEST-001/materials', json=body | {'request_id': str(uuid4()), 'revision': linked.json()['revision'], 'quantity': '8'}).status_code, 409)
        with self.wms_session() as db:
            self.assertEqual(db.query(WmsInventory).first().quantity, 10)
        with self.erp_session() as db:
            self.assertEqual(db.get(Inventory, 1).可用库存, Decimal(6))

    def test_expiry_unit_conversion_and_missing_source_are_rejected(self):
        self.create(); batch, body = self.batch((date.today()-timedelta(days=1)).isoformat())
        self.assertEqual(self.client.post('/m/units/TEST-001/materials', json={'request_id': str(uuid4()), 'revision': 0, 'lot_id': batch['id'], 'quantity': '1', 'evidence': '测试过期物料不可关联'}).status_code, 409)
        self.assertEqual(self.client.post('/m/materials/lots', json=body | {'request_id': str(uuid4()), 'unit': '箱', 'supplier_lot': 'TEST-OTHER'}).status_code, 422)
        self.assertEqual(self.client.get('/m/materials/source/wms/999').status_code, 404)

    def test_historical_assembly_uses_actual_date_at_expiry_boundary(self):
        self.create(); expiry=(date.today()-timedelta(days=1)).isoformat()
        batch,_=self.batch(expiry)
        body={'request_id':str(uuid4()),'revision':0,'lot_id':batch['id'],'quantity':'1','occurred_on':expiry,'evidence':'隔离历史装配：实际发生于有效期结束当天'}
        r=self.client.post('/m/units/TEST-001/materials',json=body)
        self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()['material_links'][0]['occurred_on'],expiry)
        denied=self.client.post('/m/units/TEST-001/materials',json=body|{'request_id':str(uuid4()),'revision':r.json()['revision'],'occurred_on':date.today().isoformat()})
        self.assertEqual(denied.status_code,409)
        self.assertEqual(len(self.client.get('/m/units/TEST-001').json()['material_links']),1)
