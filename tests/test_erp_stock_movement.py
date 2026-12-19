import unittest
from decimal import Decimal
from fastapi import HTTPException
import test_erp_material_issue as fixtures
from app.models.inventory import Inventory
from app.manufacturing import stock_documents
from app.schemas.stock_document import StockDocumentConfirm
from uuid import uuid4
from app.models.dispatch import Dispatch
from app.models.purchase_receipt import PurchaseReceipt
from app.models.finished_goods_receipt import FinishedGoodsReceipt
from app.routers.dispatch import confirm_dispatch
from app.routers.purchase_receipt import confirm_purchase_receipt
from app.routers.finished_goods_receipt import confirm_finished_receipt


class StockMovementTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.IssueTests();self.f.setUp();self.db=self.f.db
        self.db.get(Inventory,2).冻结数量=4;self.db.get(Inventory,2).可用库存=100
        self.db.add(Dispatch(id=1,出库单号='SYN-D1',物料编码='M',出库数量=7,仓库编码='W2',仓库名称='正确仓',库位='B',单据状态='已审核'))
        self.db.commit()

    def tearDown(self):self.f.tearDown()

    def confirm(self,kind,ident,fn):
        p=stock_documents.preview(self.db,kind,ident)
        body=StockDocumentConfirm(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],allocations=[{'inventory_id':2,'quantity':p['quantity'] if p['quantity'] is not None else '0.0001'}],unit_confirmed=True,evidence='隔离原单核对依据')
        return fn(ident,self.db,body=body,user=fixtures.USER)

    def state(self):
        self.db.expire_all()
        return [(s.id,s.现有数量,s.可用库存,s.冻结数量) for s in self.db.query(Inventory).order_by(Inventory.id)]

    def test_dispatch_cannot_consume_frozen_or_negative_quantities(self):
        before=self.state()
        for value in (7,-1,0,None):
            self.db.get(Dispatch,1).出库数量=value;self.db.commit()
            with self.assertRaises(HTTPException):self.confirm('dispatch',1,confirm_dispatch)
            self.assertEqual(before,self.state());self.assertEqual(self.db.get(Dispatch,1).单据状态,'已审核')

    def test_dispatch_uses_explicit_position_and_preserves_freeze_with_exact_amount(self):
        self.db.get(Dispatch,1).出库数量=Decimal('0.0001');self.db.commit()
        self.confirm('dispatch',1,confirm_dispatch)
        self.assertEqual(self.state(),[(1,100,100,0),(2,Decimal('9.9999'),Decimal('99.9999'),4)])
        with self.assertRaises(HTTPException):self.confirm('dispatch',1,confirm_dispatch)

    def test_unknown_freeze_and_ambiguous_position_never_choose_first(self):
        self.db.get(Dispatch,1).仓库编码=None;self.db.get(Dispatch,1).仓库名称=None;self.db.get(Dispatch,1).库位=None;self.db.commit()
        with self.assertRaises(HTTPException):confirm_dispatch(1,self.db)
        self.db.get(Dispatch,1).仓库编码='W2';self.db.get(Inventory,2).冻结数量=None;self.db.commit()
        with self.assertRaises(HTTPException):self.confirm('dispatch',1,confirm_dispatch)

    def test_incoming_stock_preserves_frozen_and_existing_single_location(self):
        self.db.delete(self.db.get(Inventory,1));self.db.commit()
        self.db.add(PurchaseReceipt(id=1,物料编码='M',合格数量=Decimal('0.0001'),单据状态='已审核'))
        self.db.add(FinishedGoodsReceipt(id=1,产品编码='M',合格数量=Decimal('0.0002'),入库数量=1,仓库编码='W2',仓库名称='正确仓',库位='B',单据状态='已审核'));self.db.commit()
        self.confirm('purchase',1,confirm_purchase_receipt);self.confirm('finished',1,confirm_finished_receipt)
        self.assertEqual(self.state(),[(2,Decimal('10.0003'),Decimal('100.0003'),4)])

    def test_zero_qualified_quantity_does_not_fall_back_and_unknown_unit_not_created(self):
        self.db.add(FinishedGoodsReceipt(id=1,产品编码='M',合格数量=0,入库数量=9,仓库编码='W2',单据状态='已审核'))
        self.db.add(PurchaseReceipt(id=1,物料编码='UNREGISTERED',合格数量=2,单据状态='已审核'));self.db.commit();before=self.state()
        with self.assertRaises(HTTPException):self.confirm('finished',1,confirm_finished_receipt)
        with self.assertRaises(HTTPException):self.confirm('purchase',1,confirm_purchase_receipt)
        self.assertEqual(before,self.state());self.assertEqual(self.db.query(Inventory).count(),2)


if __name__=='__main__':unittest.main()
