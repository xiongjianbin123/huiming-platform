import unittest
from app.models.production_order import ProductionOrder
from app.deps_wms_auth import get_current_wms_user
import test_manufacturing_trace as fixture


class OrderDirectoryTests(unittest.TestCase):
    setUp = fixture.TraceTests.setUp
    tearDown = fixture.TraceTests.tearDown

    def seed(self):
        with self.erp_session() as db:
            db.add_all([ProductionOrder(id=i, 生产订单号=f'PAGE-{i:03}', 产品编码='PAGE-CODE', 产品名称='分页合成订单', 订单数量=1) for i in range(2, 132)])
            db.add(ProductionOrder(id=132, 生产订单号='LITERAL_%', 产品编码='SPECIAL', 产品名称='字面搜索'))
            db.commit()

    def test_every_order_is_reachable_once_in_stable_id_order(self):
        self.seed(); ids=[]
        for offset in range(0, 132, 25):
            r=self.client.get('/m/orders',params={'offset':offset,'limit':25});self.assertEqual(r.status_code,200)
            b=r.json();self.assertEqual(b['total'],132);self.assertEqual(b['offset'],offset)
            self.assertEqual(b['has_more'],offset+25<132);ids.extend(i['id'] for i in b['items'])
        self.assertEqual(ids,list(range(132,0,-1)))

    def test_search_applies_before_count_and_page_and_wildcards_are_literal(self):
        self.seed()
        b=self.client.get('/m/orders',params={'q':'PAGE-CODE','limit':25,'offset':125}).json()
        self.assertEqual(b['total'],130);self.assertEqual(len(b['items']),5);self.assertFalse(b['has_more'])
        b=self.client.get('/m/orders',params={'q':'_%'}).json()
        self.assertEqual(b['total'],1);self.assertEqual(b['items'][0]['id'],132)
        b=self.client.get('/m/orders',params={'q':'NONE'}).json();self.assertEqual(b['total'],0);self.assertEqual(b['items'],[])

    def test_invalid_page_and_query_rejected(self):
        for params in ({'offset':-1},{'offset':2147483648},{'limit':0},{'limit':101},{'q':'a'*101}):
            self.assertEqual(self.client.get('/m/orders',params=params).status_code,422)

    def test_default_page_compatibility_and_past_end(self):
        self.seed()
        b=self.client.get('/m/orders').json();self.assertEqual(b['limit'],100);self.assertEqual(len(b['items']),100)
        b=self.client.get('/m/orders?offset=999').json();self.assertEqual(b['items'],[]);self.assertEqual(b['total'],132);self.assertFalse(b['has_more'])

    def test_ordinary_read_only_and_anonymous_denied(self):
        self.seed();self.user.is_admin=False
        with self.erp_engine.connect() as db:before=list(db.connection.driver_connection.iterdump())
        self.assertEqual(self.client.get('/m/orders?offset=125&limit=25').status_code,200)
        with self.erp_engine.connect() as db:self.assertEqual(list(db.connection.driver_connection.iterdump()),before)
        self.app.dependency_overrides.pop(get_current_wms_user)
        self.assertEqual(self.client.get('/m/orders?offset=125').status_code,401)
