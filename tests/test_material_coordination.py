import sys
import unittest
from pathlib import Path
from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.database import Base
from app.database_wms import WmsBase
from app.models.production_order import ProductionOrder
from app.models.bom import BOM
from app.models.inventory import Inventory
from app.models.wms import WmsProduct, WmsWarehouse, WmsInventory
from app.manufacturing.material_coordination import report
from app.routers.production_order import material_coordination


class CoordinationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        WmsBase.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.db.add_all([ProductionOrder(id=i, 生产订单号=f'SYN-{i}', 产品编码='P', 产品名称='隔离产品', 订单数量=6, 生产状态='待生产', 计划完成日期=date(2026, 10, 12+i)) for i in (1,2)])
        self.db.add(BOM(id=1, 生产产品编码='P', 物料编码='M', 物料名称='隔离物料', 单位='个', 用量=1, 损耗率=0))
        self.db.add(Inventory(id=1, 物料编码='M', 单位='个', 仓库编码='W', 仓库名称='ERP隔离仓', 可用库存=10))
        self.db.add_all([WmsWarehouse(id=1, name='WMS隔离仓', is_active=True), WmsProduct(id=1, sku='M', name='同码候选', unit='个')])
        self.db.flush()
        self.db.add(WmsInventory(product_id=1, warehouse_id=1, quantity=1000))
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def read(self, **kwargs):
        return report(self.db, self.db, as_of=date(2026,10,12), **kwargs)

    def test_shared_stock_is_counted_once_and_second_order_has_scenario_shortage(self):
        r=self.read(); item=r['materials'][0]
        self.assertEqual(tuple(Decimal(item[k]) for k in ('required','available','shortfall')), (12,10,2))
        self.assertEqual(r['counts']['shared'],1)
        self.assertEqual([o['scenario'] for o in r['orders']],['kit','shortage'])
        self.assertEqual(Decimal(r['orders'][1]['demands'][0]['before']),4)
        self.assertEqual(Decimal(item['scenario_remaining']),4)
        self.assertEqual(item['wms']['products'][0]['positions'][0]['quantity'],1000)
        self.assertTrue(any('生效日期' in warning for warning in r['warnings']))

    def test_priority_changes_allocation_without_writing_orders_or_stock(self):
        r=self.read(order_ids=[2,1])
        self.assertEqual([o['order']['id'] for o in r['orders']],[2,1])
        self.assertEqual([o['scenario'] for o in r['orders']],['kit','shortage'])
        self.assertEqual(self.db.get(Inventory,1).可用库存,10)
        self.assertTrue(all(o.生产状态=='待生产' for o in self.db.query(ProductionOrder)))
        self.assertEqual(self.db.query(WmsInventory).first().quantity,1000)

    def test_incomplete_priority_and_changed_scope_never_silently_drop_orders(self):
        for ids in ([1], [1,1], [1,3]):
            with self.assertRaises(HTTPException) as error:self.read(order_ids=ids)
            self.assertEqual(error.exception.status_code,409)

    def test_unknown_order_does_not_hold_known_material_for_later_orders(self):
        self.db.get(ProductionOrder,1).产品编码='U'
        self.db.add_all([BOM(生产产品编码='U',物料编码='M',单位='个',用量=1,损耗率=0),BOM(生产产品编码='U',物料编码='X',单位='个',用量=1,损耗率=None)])
        self.db.commit();r=self.read()
        self.assertEqual([o['scenario'] for o in r['orders']],['unknown','kit'])
        self.assertIsNone(r['orders'][0]['demands'][0]['allocated'])
        self.assertEqual(Decimal(r['orders'][1]['demands'][0]['before']),10)
        self.assertIsNone(next(i for i in r['materials'] if i['code']=='X')['shortfall'])

    def test_short_order_is_not_partially_allocated(self):
        self.db.get(ProductionOrder,1).订单数量=11;self.db.commit();r=self.read()
        self.assertEqual([o['scenario'] for o in r['orders']],['shortage','kit'])
        self.assertEqual(r['orders'][0]['demands'][0]['allocated'],'0')
        self.assertEqual(Decimal(r['orders'][1]['demands'][0]['before']),10)

    def test_conflicting_units_and_duplicate_positions_stay_unknown(self):
        self.db.add(Inventory(物料编码='M',单位='台',仓库编码='W2',可用库存=100));self.db.commit()
        self.assertEqual(self.read()['materials'][0]['check'],'unknown')
        self.db.query(Inventory).filter(Inventory.id!=1).delete()
        self.db.add(Inventory(物料编码='M',单位='个',仓库编码='W',可用库存=100));self.db.commit()
        self.assertEqual(self.read()['materials'][0]['check'],'unknown')

    def test_wms_ambiguity_and_orphan_positions_are_preserved_not_merged(self):
        self.db.add(WmsProduct(id=2,sku='M',name='重复SKU候选',unit='台'))
        self.db.add(WmsInventory(product_id=1,warehouse_id=999,quantity=2));self.db.commit()
        item=self.read()['materials'][0]
        self.assertEqual(item['wms']['match'],'ambiguous')
        self.assertEqual(len(item['wms']['products']),2)
        self.assertIsNone(item['wms']['products'][0]['positions'][1]['warehouse'])
        self.assertEqual(Decimal(item['available']),10)

    def test_status_scope_and_missing_bom_have_explicit_counts(self):
        self.db.get(ProductionOrder,2).生产状态='已完成'
        self.db.add(ProductionOrder(id=3,生产订单号='SYN-3',产品编码='EMPTY',订单数量=1,生产状态='生产中'));self.db.commit()
        r=self.read(scope='waiting');self.assertEqual((r['order_count'],r['excluded_count']),(1,2))
        r=self.read(scope='running');self.assertEqual(r['materials'],[]);self.assertEqual(r['orders'][0]['scenario'],'unknown')

    def test_date_filter_and_small_deficit_remain_exact(self):
        self.db.get(BOM,1).开始日期=date(2026,10,13);self.db.commit()
        self.assertEqual(self.read()['materials'],[])
        b=self.db.get(BOM,1);b.开始日期=None;b.用量=Decimal('0.000001')
        self.db.get(ProductionOrder,1).订单数量=1;self.db.get(ProductionOrder,2).订单数量=1
        self.db.get(Inventory,1).可用库存=0;self.db.commit()
        self.assertEqual(Decimal(self.read()['materials'][0]['shortfall']),Decimal('0.000002'))

    def test_endpoint_uses_existing_transaction_without_nested_begin(self):
        self.db.connection().exec_driver_sql('BEGIN')
        r=material_coordination('active',None,date(2026,10,12),self.db,self.db)
        self.assertEqual(r['order_count'],2)
        self.assertFalse(self.db.dirty);self.assertFalse(self.db.new)

    def test_large_scope_refuses_truncation(self):
        self.db.add_all([ProductionOrder(生产订单号=f'SYN-L-{i}',生产状态='待生产') for i in range(499)]);self.db.commit()
        with self.assertRaises(HTTPException) as error:self.read()
        self.assertEqual(error.exception.status_code,409)


if __name__=='__main__':unittest.main()
