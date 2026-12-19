import unittest
import sys
from pathlib import Path
from datetime import date
from decimal import Decimal
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models.bom import BOM
from app.models.inventory import Inventory
from app.models.production_order import ProductionOrder
from app.routers.production_order import bom_readiness, bom_check

class BomReadinessTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.db.add(ProductionOrder(id=1, 生产订单号='SYN-001', 产品编码='P1', 订单数量=3))
        self.db.add_all([BOM(id=i, 生产产品编码='P1', 物料编码='M1', 物料名称='隔离测试物料', 单位='个', 用量=q, 损耗率=0) for i,q in [(1,2),(2,3)]])
        self.db.add_all([Inventory(id=i, 物料编码='M1', 单位='个', 仓库编码=f'W{i}', 可用库存=q) for i,q in [(1,6),(2,4)]])
        self.db.commit()
    def tearDown(self):
        self.db.close(); self.engine.dispose()
    def read(self): return bom_readiness(1, date(2026,10,11), self.db)
    def test_duplicates_aggregate_and_all_warehouses_count(self):
        report=self.read(); self.assertEqual(report['counts'], {'sufficient':0,'shortage':1,'unknown':0})
        item=report['items'][0]
        self.assertEqual(len(item['rows']),2)
        self.assertEqual(tuple(Decimal(item[k]) for k in ('required','available','shortfall')),(15,10,5))
        legacy=bom_check(1,self.db); self.assertEqual(len(legacy),1);self.assertFalse(legacy[0].是否满足)
    def test_zero_and_missing_order_quantity_never_default_to_one(self):
        for q in (0,None,-1):
            self.db.get(ProductionOrder,1).订单数量=q; self.db.commit()
            self.assertEqual(self.read()['counts']['unknown'],1)
            self.assertIsNone(bom_check(1,self.db)[0].是否满足)
    def test_missing_usage_loss_and_stock_do_not_pass(self):
        for column in ('用量','损耗率'):
            row=self.db.get(BOM,1); original=getattr(row,column);setattr(row,column,None);self.db.commit()
            self.assertEqual(self.read()['counts']['unknown'],1)
            setattr(row,column,original);self.db.commit()
        self.db.query(Inventory).delete();self.db.commit()
        self.assertIsNone(self.read()['items'][0]['available'])
    def test_unit_conflict_and_duplicate_location_are_unknown(self):
        stock=self.db.get(Inventory,2);stock.单位='台';self.db.commit()
        self.assertEqual(self.read()['counts']['unknown'],1)
        stock.单位='个';stock.仓库编码='W1';self.db.commit()
        self.assertEqual(self.read()['counts']['unknown'],1)
    def test_effective_dates_inclusive_and_no_effective_bom_is_empty(self):
        for row in self.db.query(BOM):row.开始日期=date(2026,10,11);row.结束日期=date(2026,10,11)
        self.db.commit();self.assertEqual(len(self.read()['items']),1)
        report=bom_readiness(1,date(2026,10,12),self.db)
        self.assertEqual(report['items'],[]);self.assertTrue(report['warnings'])
    def test_decimal_shortfall_is_not_rounded_away(self):
        self.db.get(ProductionOrder,1).订单数量=1
        self.db.get(BOM,1).用量=Decimal('0.000001');self.db.get(BOM,2).用量=0
        for row in self.db.query(Inventory):row.可用库存=0
        self.db.commit();item=self.read()['items'][0]
        self.assertEqual(item['check'],'shortage');self.assertEqual(Decimal(item['shortfall']),Decimal('0.000001'))
    def test_unknown_requirement_does_not_claim_zero_shortfall(self):
        self.db.get(BOM,2).用量=None;self.db.commit();item=self.read()['items'][0]
        self.assertIsNone(item['required']);self.assertIsNone(item['shortfall']);self.assertEqual(item['check'],'unknown')
    def test_nonfinite_source_quantity_cannot_claim_sufficient_stock(self):
        stock=self.db.get(Inventory,1);stock.可用库存=Decimal('Infinity');self.db.commit()
        self.assertEqual(self.read()['items'][0]['check'],'unknown')
        stock.可用库存=6;self.db.get(ProductionOrder,1).订单数量=Decimal('Infinity');self.db.commit()
        self.assertIsNone(self.read()['items'][0]['required'])

if __name__=='__main__': unittest.main()
