import unittest,json
from uuid import uuid4
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
import test_inventory_disposition as fixture
from app.manufacturing import stock_bridge as b
from app.schemas.stock_bridge import BridgeCreate,BridgeAction
from app.models.wms import WmsProduct,WmsWarehouse,WmsInventory
from app.models.stock_bridge import BridgePosition,BridgeEvent,BridgeRequest
from app.models.inventory import Inventory
from app.schemas.inventory_disposition import DispositionCreate
from app.manufacturing import inventory_disposition as d
OWNER,REVIEWER=fixture.OWNER,fixture.REVIEWER
class StockBridgeTests(unittest.TestCase):
 def setUp(self):
  self.f=fixture.DispositionTests();self.f.setUp();self.erp=self.f.db;self.wms=self.f.wms
  self.wms.add_all([WmsProduct(id=1,sku='M',name='合成物料',unit='个',enable_serial=False),WmsWarehouse(id=1,name='合成仓',code='W2',is_active=True),WmsInventory(id=1,product_id=1,warehouse_id=1,quantity=10)]);self.wms.commit();b.install_guards(self.wms.get_bind())
 def tearDown(self):self.f.tearDown()
 def proposal(self,kind='mapping',mapping=None,ids=None):
  p=b.preview(self.erp,self.wms,ids or [2],1);body=BridgeCreate(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],kind=kind,erp_ids=ids or [2],wms_id=1,mapping_id=mapping,evidence='合成原物料仓库和实盘依据核对',confirmed=True)
  r=b.create(self.erp,self.wms,body,OWNER);return r['id'],body
 def approve(self,ident,user=REVIEWER,action='approve'):
  v=b.view(self.erp,self.wms,ident,user);body=BridgeAction(request_key=uuid4(),expected_fingerprint=v['expected_fingerprint'],action=action,evidence='合成独立核对原位置和原数量')
  return b.approve(self.erp,self.wms,ident,body,user),body
 def enable(self):
  ident,_=self.proposal();self.approve(ident);return ident
 def quantity(self):self.wms.expire_all();return self.wms.get(WmsInventory,1).quantity
 def disposition(self,op,qty,origin=None,hold=None):
  p=d.current_source(self.erp,2);fields={'operation':op,'quantity':qty,'origin_id':origin,'hold_id':hold or self.f.hold,'counterparty':'合成供应商','logistics_reference':str(uuid4())};after=d.movement(p['inventory'],fields)
  body=DispositionCreate(request_key=uuid4(),expected_fingerprint=p['source_fingerprint'],document_number=str(uuid4()),on_hand=after['现有数量'],available=after['可用库存'],frozen=after['冻结数量'],reason='合成物流联动原因',evidence='合成独立检验及物流依据',unit_confirmed=True,**fields)
  ident=d.create(self.erp,self.wms,2,body,OWNER)['request']['id'];self.f.apply(ident);return ident
 def test_mapping_independent_review_replay_and_duplicate_guard(self):
  ident,body=self.proposal()
  self.assertEqual(b.create(self.erp,self.wms,body,OWNER)['id'],ident)
  with self.assertRaises(HTTPException):self.approve(ident,OWNER)
  _,act=self.approve(ident);self.assertTrue(b.approve(self.erp,self.wms,ident,act,REVIEWER)['replayed'])
  with self.assertRaises(HTTPException):b.guard(self.wms,1,1)
  self.wms.get(WmsInventory,1).quantity=9
  with self.assertRaises(IntegrityError):self.wms.commit()
  self.wms.rollback();self.assertEqual(self.quantity(),10)
  another,_=self.proposal()
  with self.assertRaises(HTTPException):self.approve(another)
 def test_freeze_release_scrap_mirrors_all_three_balances_once(self):
  mapping=self.enable();freeze=self.disposition('freeze','3');self.assertEqual(b.status(self.erp,self.wms,mapping)['pending'],1)
  self.assertEqual(b.sync(self.erp,self.wms,mapping)['applied'],1);self.assertEqual(self.quantity(),10)
  self.assertEqual(b.status(self.erp,self.wms,mapping)['frozen'],5)
  self.f.close();self.disposition('release','1',freeze);self.disposition('scrap','2',freeze)
  self.assertEqual(b.sync(self.erp,self.wms,mapping)['applied'],2);self.assertEqual(self.quantity(),8);self.assertEqual(b.sync(self.erp,self.wms,mapping)['applied'],0)
  self.assertEqual(b.status(self.erp,self.wms,mapping)['available'],6)
 def test_supplier_rework_and_return_frozen_only(self):
  import test_reverse_logistics as logistics
  mapping=self.enable();freeze=self.disposition('freeze','5');self.f.close();sent=self.disposition('rework_send','3',freeze);self.disposition('supplier_return','2',freeze)
  v=d.detail(self.erp,self.wms,sent,REVIEWER)
  from app.schemas.inventory_disposition import DispositionAction
  d.action(self.erp,self.wms,sent,DispositionAction(request_key=uuid4(),expected_fingerprint=v['expected_fingerprint'],action='acknowledge',received_quantity='3',received_by='合成维修员',receipt_reference='SYN-ACK',evidence='合成维修签收原始凭据',unit_confirmed=True),REVIEWER)
  hold=self.f.q.hold(self.f.q.lot(2));self.disposition('rework_receive','2',sent,hold)
  self.assertEqual(b.sync(self.erp,self.wms,mapping)['applied'],4);self.assertEqual(self.quantity(),7)
  state=b.status(self.erp,self.wms,mapping);self.assertEqual((state['available'],state['frozen']),(3,4))
 def test_commit_failure_keeps_receiver_and_receipts_unchanged(self):
  mapping=self.enable();self.disposition('freeze','1');before=self.wms.query(BridgeEvent).count();self.wms.rollback()
  with patch.object(self.wms,'commit',side_effect=RuntimeError('synthetic crash')):
   with self.assertRaises(RuntimeError):b.sync(self.erp,self.wms,mapping)
  self.assertEqual(self.quantity(),10);self.assertEqual(self.wms.query(BridgeEvent).count(),before)
  self.assertEqual(b.sync(self.erp,self.wms,mapping)['applied'],1)
 def test_concurrent_receiver_applies_once(self):
  mapping=self.enable();self.disposition('freeze','1');self.erp.rollback();self.wms.rollback();ee=self.erp.get_bind();we=self.wms.get_bind()
  def work():
   with Session(ee) as e,Session(we) as w:return b.sync(e,w,mapping)['applied']
  with ThreadPoolExecutor(2) as pool:self.assertEqual(sorted(pool.map(lambda _:work(),range(2))),[0,1])
 def test_mismatch_and_missing_receipt_block_then_independent_rebaseline(self):
  mapping=self.enable();self.erp.get(Inventory,2).现有数量=11;self.erp.commit()
  self.assertEqual(b.status(self.erp,self.wms,mapping)['state'],'blocked')
  with self.assertRaises(HTTPException):b.sync(self.erp,self.wms,mapping)
  self.assertEqual(self.quantity(),10)
  ident,_=self.proposal('reconcile',mapping);self.approve(ident)
  self.assertEqual(self.quantity(),11);self.assertEqual(b.status(self.erp,self.wms,mapping)['state'],'consistent')
  self.assertEqual(b.sync(self.erp,self.wms,mapping)['applied'],0)
 def test_unit_fraction_serial_stale_and_unknown_balance_refused(self):
  for change in [('unit','箱'),('enable_serial',True)]:
   p=self.wms.get(WmsProduct,1);old=getattr(p,change[0]);setattr(p,change[0],change[1]);self.wms.commit()
   with self.assertRaises(HTTPException):self.proposal()
   setattr(p,change[0],old);self.wms.commit()
  self.erp.get(Inventory,2).现有数量=10.1;self.erp.commit()
  with self.assertRaises(HTTPException):self.proposal()
  self.erp.get(Inventory,2).现有数量=10;self.erp.commit();ident,_=self.proposal()
  self.wms.get(WmsInventory,1).quantity=11;self.wms.commit()
  with self.assertRaises(HTTPException):self.approve(ident)
 def test_many_erp_bins_one_wms_position_and_original_stock_preserved(self):
  self.erp.add(Inventory(id=3,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='C',现有数量=2,可用库存=2,冻结数量=0));self.erp.commit();self.wms.get(WmsInventory,1).quantity=12;self.wms.commit()
  ident,_=self.proposal(ids=[2,3]);self.approve(ident);self.disposition('freeze','1');b.sync(self.erp,self.wms,ident)
  self.assertEqual(self.quantity(),12);self.assertEqual(self.wms.query(BridgePosition).count(),2)

 def test_cache_tamper_and_orphan_failure_refused(self):
  b.record_failure(self.wms,999,'合成不存在的联动');self.assertEqual(self.wms.query(BridgeEvent).count(),0)
  mapping=self.enable();p=self.wms.query(BridgePosition).one();p.available=1;self.wms.commit()
  self.assertEqual(b.status(self.erp,self.wms,mapping)['state'],'blocked')
  with self.assertRaises(HTTPException):b.sync(self.erp,self.wms,mapping)
  self.assertEqual(self.quantity(),10)
 def test_reconcile_history_keeps_original_mapping_and_pending_proposal_stales(self):
  mapping=self.enable();a,_=self.proposal('reconcile',mapping);other,_=self.proposal('reconcile',mapping)
  self.erp.get(Inventory,2).现有数量=11;self.erp.commit()
  with self.assertRaises(HTTPException):self.approve(a)
  with self.assertRaises(HTTPException):self.approve(other)
  self.assertEqual(self.quantity(),10)
  fresh,_=self.proposal('reconcile',mapping);self.approve(fresh)
  v=b.view(self.erp,self.wms,fresh,REVIEWER);self.assertEqual(v['event_total'],2)
  self.assertEqual(v['events'][0]['kind'],'reconcile')
