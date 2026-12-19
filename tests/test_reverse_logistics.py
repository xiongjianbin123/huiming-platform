import unittest
from uuid import uuid4
from fastapi import HTTPException
import test_inventory_disposition as fixture
from app.manufacturing import inventory_disposition as m
from app.schemas.inventory_disposition import DispositionCreate,DispositionAction
OWNER,REVIEWER=fixture.OWNER,fixture.REVIEWER
class LogisticsTests(unittest.TestCase):
 def setUp(self):
  self.f=fixture.DispositionTests();self.f.setUp();self.db=self.f.db;self.wms=self.f.wms
  self.freeze,_=self.f.create(qty='5');self.f.apply(self.freeze);self.f.close()
 def tearDown(self):self.f.tearDown()
 def create(self,op,qty,origin,hold=None):
  p=m.current_source(self.db,2);f={'operation':op,'quantity':qty,'origin_id':origin,'hold_id':hold or self.f.hold,'counterparty':'合成维修供应商','logistics_reference':str(uuid4())};after=m.movement(p['inventory'],f)
  b=DispositionCreate(request_key=uuid4(),expected_fingerprint=p['source_fingerprint'],document_number=str(uuid4()),on_hand=after['现有数量'],available=after['可用库存'],frozen=after['冻结数量'],reason='测试物流原因',evidence='测试批准处置及原单依据',unit_confirmed=True,**f)
  return m.create(self.db,self.wms,2,b,OWNER)['request']['id']
 def ack(self,ident,qty='2',user=REVIEWER):
  v=m.detail(self.db,self.wms,ident,user);b=DispositionAction(request_key=uuid4(),expected_fingerprint=v['expected_fingerprint'],action='acknowledge',received_quantity=qty,received_by='合成供应商签收人',receipt_reference=str(uuid4()),evidence='测试真实签收凭证核对',unit_confirmed=True)
  return m.action(self.db,self.wms,ident,b,user),b
 def test_supplier_return_partial_receipts_and_no_second_inventory_write(self):
  ret=self.create('supplier_return','3',self.freeze);self.f.apply(ret);before=self.f.stock();self.assertEqual(before,(7,3,4))
  result,b=self.ack(ret,'1');self.assertEqual(m.detail(self.db,self.wms,ret,OWNER)['in_transit'],'2.0000')
  self.assertTrue(m.action(self.db,self.wms,ret,b,REVIEWER)['replayed']);self.assertEqual(self.f.stock(),before)
  self.ack(ret,'2');self.assertEqual(m.detail(self.db,self.wms,ret,OWNER)['in_transit'],'0.0000')
  with self.assertRaises(HTTPException):self.ack(ret,'1')
 def test_rework_send_receive_reinspect_release_full_loop(self):
  send=self.create('rework_send','3',self.freeze);self.f.apply(send);self.assertEqual(self.f.stock(),(7,3,4))
  newhold=self.f.q.hold(self.f.q.lot(2))
  with self.assertRaises(HTTPException):self.create('rework_receive','1',send,newhold)
  self.ack(send,'3');receive=self.create('rework_receive','2',send,newhold);self.f.apply(receive);self.assertEqual(self.f.stock(),(9,3,6))
  self.assertEqual(m.detail(self.db,self.wms,send,OWNER)['rework_outstanding'],'1.0000')
  with self.assertRaises(HTTPException):self.create('release','1',receive,newhold)
  self.f.hold=newhold;self.f.close();release=self.create('release','2',receive,newhold);self.f.apply(release);self.assertEqual(self.f.stock(),(9,5,4))
  self.assertEqual(m.detail(self.db,self.wms,receive,OWNER)['frozen_remaining'],'0.0000')
 def test_self_signoff_and_old_hold_receive_refused(self):
  send=self.create('rework_send','2',self.freeze);self.f.apply(send)
  with self.assertRaises(HTTPException):self.ack(send,'2',OWNER)
  self.ack(send,'2')
  with self.assertRaises(HTTPException):self.create('rework_receive','1',send)
 def test_cannot_signoff_freeze_or_receive_more_than_sent(self):
  with self.assertRaises(HTTPException):self.ack(self.freeze,'1')
  send=self.create('rework_send','2',self.freeze);self.f.apply(send);self.ack(send,'2');hold=self.f.q.hold(self.f.q.lot(2))
  with self.assertRaises(HTTPException):self.create('rework_receive','3',send,hold)
