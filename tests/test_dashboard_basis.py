import unittest
import sys
from pathlib import Path
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database_wms import WmsBase
from app.database import Base
from app.models.wms import WmsWarehouse,WmsProduct,WmsInventory,WmsSerialNumber,WmsStockTransaction,WmsWriteoffOrder,WmsWriteoffItem
from app.models.production_order import ProductionOrder
from app.routers import dashboard,wms_dashboard,wms_inventory

class DashboardBasisTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite:///:memory:');WmsBase.metadata.create_all(self.engine);Base.metadata.create_all(self.engine);self.db=Session(self.engine)
        self.db.add_all([WmsWarehouse(id=1,name='启用仓',is_active=True),WmsWarehouse(id=2,name='停用仓',is_active=False)])
        self.db.add_all([WmsProduct(id=1,sku='A',name='序列设备',category='设备',unit='台',unit_price=100,enable_serial=True),WmsProduct(id=2,sku='B',name='零件',category='设备',unit='个',unit_price=None,min_stock=20)])
        self.db.flush()
    def tearDown(self):self.db.close();self.engine.dispose()
    def test_serial_identity_is_not_added_to_inventory_again(self):
        self.db.add(WmsInventory(product_id=1,warehouse_id=1,quantity=2))
        self.db.add_all([WmsSerialNumber(serial_no=f'SYN-{i}',product_id=1,warehouse_id=1,status='in_stock') for i in range(2)]);self.db.commit()
        r=wms_dashboard.get_overview(self.db)
        self.assertEqual(r['totalQuantity'],2);self.assertEqual(r['totalValue'],200);self.assertEqual(r['categories'][0]['quantity'],2)
    def test_categories_and_alerts_match_active_warehouse_scope_and_units_stay_separate(self):
        self.db.add_all([WmsInventory(product_id=1,warehouse_id=1,quantity=2),WmsInventory(product_id=2,warehouse_id=1,quantity=7),WmsInventory(product_id=2,warehouse_id=2,quantity=99)]);self.db.commit()
        r=wms_dashboard.get_overview(self.db)
        self.assertEqual(r['totalQuantity'],9);self.assertEqual(sum(c['quantity'] for c in r['categories']),9)
        self.assertEqual({i['unit']:i['quantity'] for i in r['quantityByUnit']},{'台':2,'个':7})
        self.assertEqual(r['unpricedPositions'],1);self.assertEqual(r['outsideWarehousePositions'],1);self.assertEqual(r['lowStockCount'],1)
        self.assertEqual(r['totalValue'],200)
        inv=wms_inventory.list_inventory(active_only=True,alert_only=True,page=1,page_size=20,db=self.db)
        self.assertEqual(inv['total'],1);self.assertEqual(inv['items'][0]['warehouse']['id'],1)
    def test_unpriced_is_not_the_same_as_zero_price(self):
        self.db.get(WmsProduct,1).unit_price=0;self.db.add(WmsInventory(product_id=1,warehouse_id=1,quantity=3));self.db.commit()
        r=wms_dashboard.get_overview(self.db);self.assertEqual(r['unpricedPositions'],0);self.assertEqual(r['totalValue'],0)
    def test_months_start_at_midnight_china_time_and_totals_equal_active_warehouse_breakdown(self):
        rows=[(1,datetime(2026,7,31,15,59,59),9),(1,datetime(2026,7,31,16),2),(1,datetime(2026,8,1,0),3),(1,datetime(2026,9,30,16),4),(2,datetime(2026,10,1),8),(1,datetime(2026,10,20),16)]
        self.db.add_all([WmsStockTransaction(product_id=1,warehouse_id=w,type='in',quantity=q,balance=q,created_at=t) for w,t,q in rows]);self.db.commit()
        with patch.object(wms_dashboard,'_local_now',return_value=datetime(2026,10,11,14,15,tzinfo=ZoneInfo('Asia/Shanghai'))):r=wms_dashboard.get_monthly(months=3,db=self.db)
        self.assertEqual(r['months'],['2026-08','2026-09','2026-10']);self.assertEqual(r['inboundTotal'],[5,0,4]);self.assertEqual(r['inboundByWarehouse'][0]['data'],r['inboundTotal'])
    def test_writeoff_month_uses_china_boundary_confirmed_only_and_frozen_price(self):
        times=[datetime(2026,9,30,15,59,59),datetime(2026,9,30,16),datetime(2026,10,20),datetime(2026,10,1)]
        for i,t in enumerate(times):
            order=WmsWriteoffOrder(order_no=f'SYN-{i}',warehouse_id=2,writeoff_type='scrap',status='draft' if i==3 else 'confirmed',confirmed_at=t)
            self.db.add(order);self.db.flush();self.db.add(WmsWriteoffItem(order_id=order.id,product_id=1,quantity=2,unit_price_snapshot=15))
        self.db.commit()
        with patch.object(wms_dashboard,'_local_now',return_value=datetime(2026,10,11,14,15,tzinfo=ZoneInfo('Asia/Shanghai'))):r=wms_dashboard.get_overview(self.db)
        self.assertEqual(r['monthlyScrapValue'],30);self.assertEqual(r['monthlyLossValue'],0)

    def test_no_orders_has_no_completion_ratio_and_counts_are_explicit(self):
        r=dashboard.get_stats(self.db);self.assertIsNone(r['production_completion_rate']);self.assertEqual(r['total_production_orders'],0)
        self.db.add_all([ProductionOrder(生产订单号='SYN-1',生产状态='已完成'),ProductionOrder(生产订单号='SYN-2',生产状态='生产中')]);self.db.commit()
        r=dashboard.get_stats(self.db);self.assertEqual(r['production_completion_rate'],.5);self.assertEqual(r['completed_production_orders'],1);self.assertEqual(r['total_production_orders'],2)

if __name__=='__main__':unittest.main()
