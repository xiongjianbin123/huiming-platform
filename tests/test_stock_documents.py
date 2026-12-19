import json
import sqlite3
import unittest
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException
from sqlalchemy.orm import Session
import test_erp_material_issue as fixtures
from app.manufacturing import stock_documents as m
from app.manufacturing.sources import fingerprint
from app.models.inventory import Inventory
from app.models.purchase_receipt import PurchaseReceipt
from app.models.finished_goods_receipt import FinishedGoodsReceipt
from app.models.dispatch import Dispatch
from app.models.stock_document import StockDocumentEvent,StockDocumentReceipt
from app.schemas.stock_document import StockDocumentConfirm

USER=fixtures.USER


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.IssueTests();self.f.setUp();self.db=self.f.db
        self.db.add_all([PurchaseReceipt(id=1,采购入库单号='SYN-P1',物料编码='M',收货数量=8,合格数量=5,不合格数量=1,单据状态='已审核'),FinishedGoodsReceipt(id=1,成品入库单号='SYN-F1',产品编码='M',入库数量=8,合格数量=5,仓库编码='W2',仓库名称='正确仓',库位='B',单据状态='已审核'),Dispatch(id=1,出库单号='SYN-D1',物料编码='M',出库数量=5,仓库编码='W2',仓库名称='正确仓',库位='B',单据状态='已审核')]);self.db.commit()

    def tearDown(self):self.f.tearDown()

    def request(self,kind,quantity='5',allocations=None,key=None):
        p=m.preview(self.db,kind,1)
        return StockDocumentConfirm(request_key=key or uuid4(),expected_fingerprint=p['expected_fingerprint'],allocations=allocations or [{'inventory_id':2,'quantity':quantity}],unit_confirmed=True,evidence='隔离原单与本行实物凭据核对')

    def state(self):
        self.db.expire_all()
        return [(r.id,r.现有数量,r.可用库存,r.冻结数量) for r in self.db.query(Inventory).order_by(Inventory.id)],self.db.query(StockDocumentReceipt).count(),self.db.query(StockDocumentEvent).count()

    def change(self,kind,action,fields=None):
        p=m.preview(self.db,kind,1)
        return m.mutate(self.db,kind,1,action,p['document_fingerprint'],USER,fields)

    def test_all_three_kinds_explicit_change_preserves_other_warehouse_and_freeze(self):
        self.db.get(Inventory,2).冻结数量=1;self.db.commit()
        for kind in ('purchase','finished','dispatch'):
            before=self.state()[0];result=m.confirm(self.db,kind,1,self.request(kind),USER)
            delta=m.KINDS[kind][4]*5
            self.assertEqual(self.state()[0][0],before[0]);self.assertEqual(self.state()[0][1],(2,before[1][1]+delta,before[1][2]+delta,1))
            self.assertEqual(result['receipt']['unit'],'个');self.assertEqual(m.receipt(self.db,kind,1),result['receipt'])

    def test_once_only_replay_and_changed_nonce_content_or_actor_do_not_rebook(self):
        request=self.request('purchase');result=m.confirm(self.db,'purchase',1,request,USER);after=self.state()
        replay=m.confirm(self.db,'purchase',1,request,USER);self.assertTrue(replay['replayed']);self.assertEqual(result['receipt'],replay['receipt']);self.assertEqual(after,self.state())
        other=SimpleNamespace(id=2,username='other',display_name='其他合成员工')
        with self.assertRaises(HTTPException):m.confirm(self.db,'purchase',1,request,other)
        request.evidence='不同的隔离凭据'
        with self.assertRaises(HTTPException):m.confirm(self.db,'purchase',1,request,USER)
        self.assertEqual(after,self.state())

    def test_confirmed_with_receipt_and_legacy_without_receipt_cannot_reset_or_delete(self):
        m.confirm(self.db,'purchase',1,self.request('purchase'),USER)
        self.db.get(FinishedGoodsReceipt,1).单据状态='已确认';self.db.commit()
        for kind in ('purchase','finished'):
            for action in ('edit','un_audit','void','audit'):
                before=self.state()
                with self.assertRaises(HTTPException):self.change(kind,action,{'单据状态':'草稿'})
                self.assertEqual(before,self.state());self.assertEqual(m.row(self.db,kind,1).单据状态,'已确认')

    def test_create_cannot_forge_confirmation_or_silently_round_quantity(self):
        for fields in ({'出库单号':'SYN-X','物料编码':'M','出库数量':1,'单据状态':'已确认'},{'出库单号':'SYN-X','出库数量':Decimal('0.00001')},{'出库单号':'','出库数量':1}):
            with self.assertRaises(HTTPException):m.create(self.db,'dispatch',fields,USER,uuid4())
        self.assertEqual(self.db.query(Dispatch).count(),1);self.assertEqual(self.state()[2],0)

    def test_draft_edit_audit_withdraw_and_soft_void_preserve_full_history(self):
        self.db.get(Dispatch,1).单据状态='草稿';self.db.commit()
        before=self.state()
        with self.assertRaises(HTTPException):self.change('dispatch','edit',{})
        self.assertEqual(before,self.state())
        self.change('dispatch','edit',{'出库数量':Decimal('2.0001')});self.change('dispatch','audit')
        with self.assertRaises(HTTPException):self.change('dispatch','edit',{'出库数量':3})
        self.change('dispatch','un_audit');self.change('dispatch','void')
        self.assertEqual(self.db.query(Dispatch).count(),1);self.assertEqual(m.row(self.db,'dispatch',1).单据状态,'已作废')
        self.assertEqual([e['action'] for e in m.history(self.db,'dispatch',1)['items']],['edit','audit','un_audit','void'])

    def test_stale_draft_or_stock_version_is_rejected(self):
        p=m.preview(self.db,'dispatch',1);self.db.get(Dispatch,1).单据状态='草稿';self.db.commit()
        with self.assertRaises(HTTPException):m.mutate(self.db,'dispatch',1,'edit',p['document_fingerprint'],USER,{'出库数量':1})
        self.db.get(Dispatch,1).单据状态='已审核';self.db.commit();request=self.request('dispatch');self.db.get(Inventory,2).可用库存=7;self.db.commit();before=self.state()
        with self.assertRaises(HTTPException):m.confirm(self.db,'dispatch',1,request,USER)
        self.assertEqual(before,self.state())

    def test_zero_qualified_never_falls_back_and_totals_or_draft_block_confirmation(self):
        for value in (0,9,None):
            self.db.get(FinishedGoodsReceipt,1).合格数量=value;self.db.commit();self.assertFalse(m.preview(self.db,'finished',1)['eligible'])
        self.db.get(PurchaseReceipt,1).不合格数量=4;self.db.commit();self.assertFalse(m.preview(self.db,'purchase',1)['eligible'])
        self.db.get(Dispatch,1).单据状态='草稿';self.db.commit()
        with self.assertRaises(HTTPException):m.confirm(self.db,'dispatch',1,self.request('dispatch'),USER)

    def test_frozen_capacity_and_unknown_freeze_are_not_bypassed(self):
        self.db.get(Inventory,2).冻结数量=8;self.db.get(Inventory,2).可用库存=100;self.db.commit();before=self.state()
        with self.assertRaises(HTTPException):m.confirm(self.db,'dispatch',1,self.request('dispatch'),USER)
        self.assertEqual(before,self.state())
        self.db.get(Inventory,2).冻结数量=None;self.db.commit();self.assertFalse(m.preview(self.db,'dispatch',1)['eligible'])

    def test_warehouse_unit_duplicate_position_and_confirmation_checks(self):
        for allocations in ([{'inventory_id':1,'quantity':'5'}],[{'inventory_id':2,'quantity':'1'},{'inventory_id':2,'quantity':'4'}],[{'inventory_id':2,'quantity':'4'}]):
            before=self.state()
            with self.assertRaises(HTTPException):m.confirm(self.db,'dispatch',1,self.request('dispatch',allocations=allocations),USER)
            self.assertEqual(before,self.state())
        request=self.request('dispatch');request.unit_confirmed=False
        with self.assertRaises(HTTPException):m.confirm(self.db,'dispatch',1,request,USER)
        self.db.add(Inventory(id=3,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='B',现有数量=3,可用库存=3));self.db.commit();self.assertFalse(m.preview(self.db,'dispatch',1)['eligible'])

    def test_multi_position_failure_rolls_back_every_change_and_event(self):
        self.db.get(Dispatch,1).库位=None;self.db.get(Inventory,2).现有数量=3;self.db.get(Inventory,2).可用库存=3
        self.db.add(Inventory(id=3,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='C',现有数量=2,可用库存=2));self.db.commit();before=self.state()
        request=self.request('dispatch',allocations=[{'inventory_id':2,'quantity':'2'},{'inventory_id':3,'quantity':'3'}])
        with self.assertRaises(HTTPException):m.confirm(self.db,'dispatch',1,request,USER)
        self.assertEqual(before,self.state());self.assertEqual(self.db.get(Dispatch,1).单据状态,'已审核')

    def test_corrupt_or_semantically_false_receipt_and_event_remain_unknown(self):
        m.confirm(self.db,'purchase',1,self.request('purchase'),USER);record=self.db.query(StockDocumentReceipt).one();raw=record.payload;old=record.fingerprint
        value=json.loads(raw);value['allocations'][0]['after']['冻结数量']='5';record.payload=json.dumps(value);record.fingerprint=fingerprint(value);self.db.commit()
        with self.assertRaises(HTTPException):m.preview(self.db,'purchase',1)
        record.payload=raw;record.fingerprint=old;self.db.commit();event=self.db.query(StockDocumentEvent).one();event.payload='{}';self.db.commit()
        with self.assertRaises(HTTPException):m.preview(self.db,'purchase',1)

    def test_concurrent_confirmations_same_snapshot_only_one_commits(self):
        requests=[self.request('dispatch'),self.request('dispatch')];self.db.rollback()
        def run(request):
            with Session(self.f.engine) as db:
                try:m.confirm(db,'dispatch',1,request,USER);return 200
                except HTTPException as error:return error.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:codes=list(pool.map(run,requests))
        self.assertEqual(sorted(codes),[200,409]);self.assertEqual(self.state()[0][1],(2,5,3,0));self.assertEqual(self.state()[1:],(1,1))

    def test_dispatch_rechecks_new_hold_and_keeps_frozen_quality_on_receipt(self):
        from test_erp_issue_quality import QualityTests
        q=QualityTests();q.db=self.db
        old=self.request('dispatch');hold=q.hold(q.lot());before=self.state()
        with self.assertRaises(HTTPException):m.confirm(self.db,'dispatch',1,old,USER)
        self.assertEqual(before,self.state());q.close(hold)
        with self.assertRaises(HTTPException):m.confirm(self.db,'dispatch',1,old,USER)
        result=m.confirm(self.db,'dispatch',1,self.request('dispatch'),USER)
        self.assertEqual(result['receipt']['quality']['positions'][1]['holds'][0]['status'],'closed')

    def test_dispatch_holds_manufacturing_reservation_until_erp_commit(self):
        request=self.request('dispatch');original=self.db.commit;seen=[]
        def commit():
            with sqlite3.connect(Path(self.f.temp.name)/'manufacturing.db',timeout=.01) as other:
                try:other.execute('BEGIN IMMEDIATE');seen.append('unexpected_write')
                except sqlite3.OperationalError:seen.append('reserved')
            original()
        with patch.object(self.db,'commit',side_effect=commit):m.confirm(self.db,'dispatch',1,request,USER)
        self.assertEqual(seen,['reserved'])


if __name__=='__main__':unittest.main()
