"""Synthetic, isolated databases only; no formal stock or accounts are touched."""
import unittest
from uuid import uuid4
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy.orm import Session
from fastapi import HTTPException
import test_inventory_correction as fixture
import test_erp_issue_quality as quality_fixture
from app.manufacturing import inventory_disposition as m
from app.schemas.inventory_disposition import DispositionCreate,DispositionAction
from app.models.inventory import Inventory
from app.models.inventory_disposition import InventoryDisposition,InventoryDispositionEvent
from app.manufacturing.store import connection
from app.routers.manufacturing_quarantine import act_hold,ActionBody
OWNER,REVIEWER=fixture.OWNER,fixture.REVIEWER

class DispositionTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.CorrectionTests();self.f.setUp();self.db=self.f.db;self.wms=self.f.wms
        self.q=quality_fixture.QualityTests();self.q.db=self.db
        self.hold=self.q.hold(self.q.lot(2))
    def tearDown(self):self.f.tearDown()
    def create(self,op='freeze',qty='3',origin=None):
        source=m.current_source(self.db,2);fields={'operation':op,'quantity':qty,'hold_id':self.hold,'origin_id':origin}
        after=m.movement(source['inventory'],fields)
        body=DispositionCreate(request_key=uuid4(),expected_fingerprint=source['source_fingerprint'],document_number=str(uuid4()),on_hand=after['现有数量'],available=after['可用库存'],frozen=after['冻结数量'],reason='测试质量处置原因',evidence='隔离合成数据处置依据',unit_confirmed=True,**fields)
        return m.create(self.db,self.wms,2,body,OWNER)['request']['id'],body
    def action(self,ident,action,user=OWNER):
        d=m.detail(self.db,self.wms,ident,user)
        b=DispositionAction(request_key=uuid4(),expected_fingerprint=d['expected_fingerprint'],action=action,evidence='测试独立处置核对依据',unit_confirmed=True)
        return m.action(self.db,self.wms,ident,b,user),b
    def apply(self,ident):self.action(ident,'approve',REVIEWER);return self.action(ident,'apply')
    def close(self):
        self.q.close(self.hold)
        with connection() as db:db.execute("UPDATE material_hold_events SET actor=? WHERE hold_id=? AND action='approve'",(REVIEWER.username,self.hold))
    def stock(self):
        self.db.expire_all();s=self.db.get(Inventory,2);return tuple(Decimal(str(getattr(s,k))) for k in ('现有数量','可用库存','冻结数量'))
    def test_freeze_partial_release_scrap_complete_with_original_frozen_preserved(self):
        ident,_=self.create();self.assertEqual(self.stock(),(10,8,2));self.apply(ident);self.assertEqual(self.stock(),(10,5,5))
        with self.assertRaises(HTTPException):self.create('release','1',ident)
        self.close();release,_=self.create('release','1',ident);self.apply(release);self.assertEqual(self.stock(),(10,6,4))
        scrap,_=self.create('scrap','2',ident);result,body=self.apply(scrap);self.assertEqual(self.stock(),(8,6,2))
        self.assertTrue(m.action(self.db,self.wms,scrap,body,OWNER)['replayed']);self.assertEqual(self.stock(),(8,6,2))
        self.assertEqual(result['history']['receipt']['inventory_after']['冻结数量'],'2.0000')
        with self.assertRaises(HTTPException):self.create('release','1',ident)
    def test_cannot_consume_legacy_frozen_or_use_wrong_source(self):
        self.close()
        for origin in (None,999):
            with self.assertRaises(HTTPException):self.create('release','1',origin)
        self.assertEqual(self.stock(),(10,8,2))
    def test_self_review_and_apply_without_review_denied(self):
        ident,_=self.create()
        for action in ('approve','apply'):
            with self.assertRaises(HTTPException):self.action(ident,action)
        self.assertEqual(self.stock(),(10,8,2))
    def test_new_hold_blocks_release_and_changed_stock_invalidates_approval(self):
        ident,_=self.create();self.apply(ident);self.close();release,_=self.create('release','1',ident);self.action(release,'approve',REVIEWER)
        self.q.hold(self.q.lot(2))
        with self.assertRaises(HTTPException):self.action(release,'apply')
        self.assertEqual(self.stock(),(10,5,5))
    def test_quantity_tamper_nonce_and_overallocation_refused(self):
        ident,b=self.create();replay=m.create(self.db,self.wms,2,b,OWNER);self.assertTrue(replay['replayed'])
        with self.assertRaises(HTTPException):m.create(self.db,self.wms,2,b.model_copy(update={'frozen':Decimal('8')}),OWNER)
        with self.assertRaises(HTTPException):self.create(qty='9')
        self.apply(ident);self.close()
        with self.assertRaises(HTTPException):self.create('release','4',ident)
    def test_legacy_self_closed_case_cannot_authorize_new_release(self):
        ident,_=self.create();self.apply(ident);self.q.close(self.hold)
        with self.assertRaises(HTTPException):self.create('release','1',ident)
    def test_quality_close_requires_independent_investigator(self):
        for rev,act in enumerate(('start','submit')):act_hold(self.hold,ActionBody(request_id=uuid4(),revision=rev,action=act,owner='测试责任人',evidence='合成测试处置依据',report_number='TEST-REPORT'),OWNER)
        from types import SimpleNamespace
        admin_owner=SimpleNamespace(**{**vars(OWNER),'is_admin':True})
        b=ActionBody(request_id=uuid4(),revision=2,action='approve',owner='测试责任人',evidence='合成测试独立核验')
        with self.assertRaises(HTTPException) as e:act_hold(self.hold,b,admin_owner)
        self.assertEqual(e.exception.status_code,403)
        self.assertEqual(act_hold(self.hold,b,REVIEWER)['status'],'closed')
    def test_two_pending_releases_cannot_double_consume(self):
        ident,_=self.create();self.apply(ident);self.close();a,_=self.create('release','2',ident);b,_=self.create('scrap','2',ident)
        self.action(a,'approve',REVIEWER);self.action(b,'approve',REVIEWER);self.action(a,'apply')
        with self.assertRaises(HTTPException):self.action(b,'apply')
        self.assertEqual(self.stock(),(10,7,3))
    def test_bad_receipt_rejected_and_read_scoped(self):
        ident,_=self.create();self.apply(ident)
        with self.assertRaises(HTTPException):m.detail(self.db,self.wms,ident,fixture.OTHER)
        row=self.db.query(InventoryDispositionEvent).filter_by(action='apply').one();row.payload=row.payload.replace('5.0000','4.0000');self.db.commit()
        with self.assertRaises(HTTPException):m.detail(self.db,self.wms,ident,OWNER)

if __name__=='__main__':unittest.main()
