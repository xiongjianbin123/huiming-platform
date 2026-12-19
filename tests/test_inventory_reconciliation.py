import sys
import unittest
from pathlib import Path
from decimal import Decimal
from unittest.mock import patch
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.database import Base
from app.database_wms import WmsBase
from app.models.inventory import Inventory
from app.models.wms import WmsProduct, WmsWarehouse, WmsInventory
from app.manufacturing import inventory_reconciliation as m


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.engines = [create_engine('sqlite:///:memory:') for _ in range(2)]
        Base.metadata.create_all(self.engines[0]); WmsBase.metadata.create_all(self.engines[1])
        self.erp, self.wms = [Session(engine) for engine in self.engines]
        self.erp.add_all([Inventory(id=1, 物料编码='SYN-M', 物料名称='合成材料', 单位='个', 仓库编码='E', 仓库名称='测试ERP仓', 库位='A', 现有数量=Decimal('0.0001'), 可用库存=0), Inventory(id=2, 物料编码='SYN-M', 物料名称='合成材料', 单位='个', 仓库编码='E', 仓库名称='测试ERP仓', 库位='B', 现有数量=Decimal('2.9999'), 可用库存=0)])
        self.wms.add(WmsProduct(id=1, sku='SYN-M', name='合成材料', unit='个'))
        self.wms.add(WmsWarehouse(id=1, code='W', name='测试WMS仓', is_active=True))
        self.wms.flush();self.wms.add(WmsInventory(id=1, product_id=1, warehouse_id=1, quantity=2))
        self.erp.commit();self.wms.commit()
    def tearDown(self):
        self.erp.close();self.wms.close()
        for engine in self.engines:engine.dispose()
    def result(self, **kwargs):return m.report(self.erp, self.wms, **kwargs)
    def row(self):return self.result()['items'][0]

    def test_on_hand_comparison_does_not_substitute_available_or_merge_balances(self):
        row=self.row()
        self.assertEqual(row['state'],'candidate_difference')
        self.assertEqual(Decimal(row['erp_on_hand']),3)
        self.assertEqual(Decimal(row['wms_quantity']),2)
        self.assertEqual(Decimal(row['candidate_difference']),1)
        self.assertEqual(row['mapping_status'],'unconfirmed')
        self.assertEqual(self.erp.get(Inventory,1).可用库存,0)

    def test_zero_is_known_but_missing_wms_inventory_is_not_zero(self):
        self.erp.get(Inventory,1).现有数量=0;self.erp.get(Inventory,2).现有数量=0;self.erp.commit()
        self.wms.get(WmsInventory,1).quantity=0;self.wms.commit()
        self.assertEqual(self.row()['state'],'candidate_equal')
        self.wms.delete(self.wms.get(WmsInventory,1));self.wms.commit()
        row=self.row();self.assertIsNone(row['wms_quantity']);self.assertIsNone(row['candidate_difference'])

    def test_missing_negative_and_non_integer_quantities_remain_unknown(self):
        for value in (None,-1):
            self.erp.get(Inventory,1).现有数量=value;self.erp.commit()
            row=self.row();self.assertEqual(row['state'],'unknown');self.assertIsNone(row['candidate_difference'])
        self.erp.get(Inventory,1).现有数量=0;self.erp.commit()
        self.wms.get(WmsInventory,1).quantity=1.5;self.wms.commit()
        self.assertEqual(self.row()['state'],'unknown')
        for value in ('Infinity','NaN','-1','0.00001',None):self.assertIsNone(m.quantity(value))

    def test_multiple_wms_products_and_unit_mismatch_never_create_false_equal(self):
        self.wms.get(WmsProduct,1).unit='台';self.wms.commit()
        self.assertIsNone(self.row()['candidate_difference'])
        self.wms.get(WmsProduct,1).unit='个';self.wms.add(WmsProduct(id=2,sku='SYN-M',name='另一个身份',unit='个'));self.wms.commit()
        self.assertEqual(self.row()['state'],'unknown')

    def test_duplicate_erp_position_and_missing_warehouse_are_not_summed(self):
        self.erp.get(Inventory,2).库位='A';self.erp.commit()
        self.assertIsNone(self.row()['erp_on_hand'])
        self.erp.get(Inventory,2).库位='B';self.erp.commit()
        self.wms.query(WmsWarehouse).filter_by(id=1).delete(synchronize_session=False);self.wms.commit()
        self.assertIsNone(self.row()['wms_quantity'])

    def test_orphan_inventory_and_uncoded_rows_are_retained_individually(self):
        self.erp.add_all([Inventory(id=3,物料名称='无料号1'),Inventory(id=4,物料名称='无料号2')]);self.erp.commit()
        self.wms.add(WmsInventory(id=2,product_id=999,warehouse_id=1,quantity=3));self.wms.commit()
        result=self.result()
        self.assertEqual(result['total'],4);self.assertEqual(result['source_totals']['wms_positions'],2)
        self.assertEqual(len({r['key'] for r in result['items']}),4)
        self.assertEqual(result['counts']['unknown'],3)

    def test_search_selects_material_then_all_positions_and_literal_wildcards(self):
        row=self.result(keyword='A')['items'][0]
        self.assertEqual(len(row['erp']),2)
        self.erp.add(Inventory(id=3,物料编码='LIT%_',物料名称='特殊字符',单位='个',仓库编码='E',库位='C',现有数量=7));self.erp.commit()
        self.assertEqual(self.result(keyword='%_')['total'],1)
        self.assertEqual(self.result(keyword='missing')['total'],0)

    def test_single_ledger_records_are_not_treated_as_zero_shortages(self):
        self.wms.get(WmsProduct,1).sku='DIFFERENT';self.wms.commit()
        rows=self.result()['items'];self.assertEqual({r['state'] for r in rows},{'erp_only','wms_only'})
        self.assertTrue(all(r['candidate_difference'] is None for r in rows))

    def test_inactive_warehouse_preserved_and_changes_invalidate_fingerprint(self):
        before=self.row()['fingerprint'];self.wms.get(WmsWarehouse,1).is_active=False;self.wms.commit()
        after=self.row();self.assertNotEqual(before,after['fingerprint']);self.assertTrue(after['notes'])
        self.assertEqual(Decimal(after['wms_quantity']),2)

    def test_pages_and_classification_count_all_sources_and_bound_failure_does_not_truncate(self):
        for ident in range(3,134):self.erp.add(Inventory(id=ident,物料编码=f'ONLY-{ident}',单位='个',仓库编码='E',库位=str(ident),现有数量=1))
        self.erp.commit();result=self.result(category='erp_only',page=6,page_size=25)
        self.assertEqual(result['total'],131);self.assertEqual(len(result['items']),6)
        with patch.object(m,'LIMIT',2):
            with self.assertRaises(HTTPException):self.result()
        self.assertEqual(self.result(keyword='ONLY-133')['total'],1)

    def test_independent_snapshot_fingerprint_stable_across_repeated_reads(self):
        before=self.result();after=self.result()
        self.assertEqual(before['source_fingerprint'],after['source_fingerprint'])
        self.assertEqual(self.erp.get(Inventory,2).现有数量,Decimal('2.9999'))
        self.assertEqual(self.wms.get(WmsInventory,1).quantity,2)

    def test_large_aggregate_and_wms_int64_quantity_remain_exact(self):
        self.erp.get(Inventory,1).现有数量=Decimal('99999999999999')
        self.erp.get(Inventory,2).现有数量=Decimal('99999999999999');self.erp.commit()
        self.wms.get(WmsInventory,1).quantity=2**63-1;self.wms.commit()
        row=self.row()
        self.assertEqual(Decimal(row['erp_on_hand']),Decimal('199999999999998'))
        self.assertEqual(Decimal(row['wms_quantity']),Decimal(2**63-1))
        self.assertEqual(Decimal(row['candidate_difference']),Decimal('199999999999998')-Decimal(2**63-1))

    def test_blank_units_and_whitespace_warehouse_identity_are_unknown(self):
        for row in self.erp.query(Inventory):row.单位=' '
        self.erp.commit();self.wms.get(WmsProduct,1).unit=' ';self.wms.commit()
        result=self.row();self.assertIsNone(result['unit']);self.assertIsNone(result['candidate_difference'])
        for row in self.erp.query(Inventory):row.单位='个';row.仓库编码=' ';row.仓库名称=' '
        self.erp.commit();self.wms.get(WmsProduct,1).unit='个';self.wms.commit()
        self.assertIsNone(self.row()['erp_on_hand'])

    def test_readable_single_ledger_subtotal_is_separate_from_unconfirmed_identity(self):
        self.wms.add(WmsProduct(id=2,sku='SYN-M',name='独立原品项',unit='个'));self.wms.flush()
        self.wms.add(WmsInventory(id=2,product_id=2,warehouse_id=1,quantity=3));self.wms.commit()
        result=self.row();self.assertEqual(result['state'],'unknown')
        self.assertEqual(Decimal(result['wms_quantity']),5);self.assertIsNone(result['candidate_difference'])
        self.assertEqual(result['wms_unit'],'个')

    def test_blank_codes_do_not_make_distinct_named_warehouses_duplicate_positions(self):
        first=self.erp.get(Inventory,1);second=self.erp.get(Inventory,2)
        first.仓库编码=second.仓库编码=' ';first.库位=second.库位='A'
        second.仓库名称='另一个ERP仓';self.erp.commit()
        self.assertEqual(Decimal(self.row()['erp_on_hand']),3)
