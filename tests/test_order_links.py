import unittest
from uuid import uuid4
from fastapi import HTTPException
import test_inventory_correction as fixture
from app.manufacturing import order_links as m
from app.schemas.order_link import LinkCreate,LinkAction
from app.models.production_order import ProductionOrder
from app.models.forecast import Forecast
from app.models.purchase_request import PurchaseRequest
from app.models.purchase_receipt import PurchaseReceipt
from app.models.dispatch import Dispatch
OWNER,REVIEWER=fixture.OWNER,fixture.REVIEWER
class OrderLinksTests(unittest.TestCase):
 def setUp(self):
  self.f=fixture.CorrectionTests();self.f.setUp();self.db=self.f.db;self.wms=self.f.wms
  self.db.add_all([ProductionOrder(id=1,生产订单号='SYN-1',产品编码='M',订单数量=5),ProductionOrder(id=2,生产订单号='SYN-2',产品编码='M',订单数量=5),Forecast(id=1,单据编号='SYN-SALES',物料编码='M',数量=5,单位='个'),PurchaseRequest(id=1,采购申请单号='SYN-PR',物料编码='C',申请数量=10),PurchaseReceipt(id=1,采购入库单号='SYN-PO',物料编码='C',收货数量=10),Dispatch(id=1,出库单号='SYN-D',物料编码='M',出库数量=5)]);self.db.commit()
 def tearDown(self):self.f.tearDown()
 def create(self,kind='forecast',qty='3',parent=None,order=1):
  p=m.preview(self.db,order,kind,1);b=LinkCreate(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],kind=kind,source_id=1,parent_id=parent,quantity=qty,unit='个',reference='SYN-REF',evidence='合成测试原单关联依据',counterparty='合成收货人',unit_confirmed=True)
  return m.create(self.db,self.wms,order,b,OWNER)['request']['id'],b
 def act(self,ident,action='approve',user=REVIEWER):
  v=m.detail(self.db,self.wms,ident,user);b=LinkAction(request_key=uuid4(),expected_fingerprint=v['expected_fingerprint'],action=action,evidence='合成独立核对原行及分配数量')
  return m.act(self.db,self.wms,ident,b,user),b
 def test_sales_procurement_dispatch_chain_and_idempotent_no_stock_mutations(self):
  before=self.f.state();sales,b=self.create();self.assertTrue(m.create(self.db,self.wms,1,b,OWNER)['replayed']);self.act(sales)
  purchase,_=self.create('purchase_request','6');self.act(purchase);receipt,_=self.create('purchase_receipt','4',purchase);self.act(receipt)
  dispatch,_=self.create('dispatch','2',sales);r,a=self.act(dispatch);self.assertTrue(m.act(self.db,self.wms,dispatch,a,REVIEWER)['replayed'])
  self.assertEqual(before,self.f.state());self.assertEqual(m.directory(self.db,self.wms,1,OWNER)['total'],4)
 def test_same_source_allocation_across_orders_never_exceeds_original_quantity(self):
  a,_=self.create(qty='4');self.act(a)
  with self.assertRaises(HTTPException):self.create(qty='2',order=2)
  b,_=self.create(qty='1',order=2);self.act(b)
 def test_two_drafts_cannot_overallocate_when_second_approved(self):
  a,_=self.create(qty='4');b,_=self.create(qty='4');self.act(a)
  with self.assertRaises(HTTPException):self.act(b)
 def test_parent_required_and_downstream_blocks_revoke(self):
  with self.assertRaises(HTTPException):self.create('dispatch')
  a,_=self.create();self.act(a);b,_=self.create('dispatch','1',a)
  with self.assertRaises(HTTPException):self.act(a,'revoke')
  self.act(b,'void',OWNER);self.act(a,'revoke')
 def test_self_review_rejected_and_source_changes_invalidate(self):
  a,_=self.create()
  with self.assertRaises(HTTPException):self.act(a,user=OWNER)
  self.db.get(Forecast,1).客户名称='来源变动';self.db.commit()
  with self.assertRaises(HTTPException):self.act(a)
  self.act(a,'void',OWNER)
 def test_customer_signed_receipt_requires_real_stock_booking(self):
  a,_=self.create();self.act(a);b,_=self.create('dispatch','2',a);self.act(b)
  with self.assertRaises(HTTPException):self.create('customer_receipt','1',b)
 def test_stale_parent_reviewer_cannot_authorize_new_child(self):
  a,_=self.create();self.act(a)
  self.wms.get(fixture.WmsUser,REVIEWER.id).is_admin=False;self.wms.commit()
  with self.assertRaises(HTTPException):self.create('dispatch','1',a)
 def test_source_directory_pagination_and_literal_search(self):
  self.db.add_all([Forecast(单据编号=f'SYN-MORE-{i}',物料编码='M',数量=1) for i in range(30)]);self.db.commit()
  self.assertEqual(len(m.candidates(self.db,'forecast')['items']),25);self.assertEqual(len(m.candidates(self.db,'forecast',page=2)['items']),6)
  self.assertEqual(m.candidates(self.db,'forecast',q='%')['total'],0)

 def test_customer_receipt_after_stock_confirmation_unit_and_tampered_history(self):
  from app.manufacturing import stock_documents as stock
  from app.schemas.stock_document import StockDocumentConfirm
  from app.models.order_link import OrderLinkEvent
  import json
  self.db.get(Dispatch,1).单据状态='已审核';self.db.get(Dispatch,1).仓库编码='W2';self.db.get(Dispatch,1).仓库名称='正确仓';self.db.get(Dispatch,1).库位='B';self.db.commit()
  p=stock.preview(self.db,'dispatch',1)
  stock.confirm(self.db,'dispatch',1,StockDocumentConfirm(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],allocations=[{'inventory_id':2,'quantity':'5'}],unit_confirmed=True,evidence='合成出库凭证原数量'),OWNER)
  sales,_=self.create(qty='5');self.act(sales);sent,_=self.create('dispatch','5',sales);self.act(sent)
  signed,b=self.create('customer_receipt','2',sent);self.act(signed)
  fields=b.model_dump(mode='json');fields['unit']='箱'
  with self.assertRaises(HTTPException):m.validate(self.db,self.wms,1,fields,exclude=signed)
  row=self.db.query(OrderLinkEvent).filter_by(link_id=signed).first();v=json.loads(row.payload);v['fields']['action']='reject';row.payload=json.dumps(v);row.fingerprint=m.fingerprint(v);self.db.commit()
  with self.assertRaises(HTTPException):m.detail(self.db,self.wms,signed,OWNER)
