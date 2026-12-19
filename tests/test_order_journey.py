import unittest
from fastapi import HTTPException
import test_erp_material_issue as fixture
from app.manufacturing.order_journey import read
from app.models.production_order import ProductionOrder
from app.models.material_requisition import MaterialRequisition
class OrderJourneyTests(unittest.TestCase):
 def setUp(self):
  self.f=fixture.IssueTests();self.f.setUp();self.db=self.f.db
  self.db.add(ProductionOrder(id=1,生产订单号='SYN-ORDER',产品编码='TEST'))
  self.db.add_all([MaterialRequisition(生产订单号='SYN-ORDER',领料单号=f'SYN-{i}',物料编码='M') for i in range(31)])
  self.db.add(MaterialRequisition(生产订单号='SYN-ORDER-OTHER',物料编码='M'));self.db.commit()
 def tearDown(self):self.f.tearDown()
 def test_full_pagination_exact_number_and_unknown_stage_gaps(self):
  first=read(self.db,1);second=read(self.db,1,page=2)
  self.assertEqual(first['stages'][0]['total'],31);self.assertEqual(len(first['items']),25);self.assertEqual(len(second['items']),6)
  self.assertFalse({r['id'] for r in first['items']}&{r['id'] for r in second['items']});self.assertEqual(len(first['gaps']),2)
  self.assertEqual(first['manufacturing']['units'],0)
 def test_duplicate_or_missing_number_never_merges(self):
  self.db.add(ProductionOrder(生产订单号='SYN-ORDER'));self.db.commit()
  with self.assertRaises(HTTPException):read(self.db,1)
  self.db.get(ProductionOrder,1).生产订单号=None;self.db.commit()
  with self.assertRaises(HTTPException):read(self.db,1)
 def test_manufacturing_failure_does_not_claim_zero_units(self):
  from unittest.mock import patch
  from app.manufacturing.order_journey import quality
  with patch.object(quality,'connection',side_effect=quality.Unreadable()):v=read(self.db,1)
  self.assertFalse(v['manufacturing']['readable']);self.assertIsNone(v['manufacturing']['units'])
