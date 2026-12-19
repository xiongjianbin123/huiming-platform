import sys
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.database import Base
from app.models.inventory import Inventory
from app.models.material_requisition import MaterialRequisition
from app.models.material_issue import MaterialIssueReceipt, MaterialRequisitionEvent
from app.schemas.material_requisition import MaterialIssueRequest, MaterialRequisitionCreate
from app.manufacturing import material_issue as m


USER=SimpleNamespace(id=1,username='synthetic-issuer',display_name='隔离发料员')


class IssueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='huiming-issue-')
        self.environment=patch.dict(os.environ,{'HM_MANUFACTURING_DB':str(Path(self.temp.name)/'manufacturing.db')})
        self.environment.start()
        from app.manufacturing.store import connection
        with connection():
            pass
        self.engine=create_engine('sqlite:///'+str(Path(self.temp.name)/'erp.db'),connect_args={'check_same_thread':False,'timeout':2})
        Base.metadata.create_all(self.engine)
        self.db=Session(self.engine)
        self.db.add(MaterialRequisition(id=1,领料单号='SYN-R1',物料编码='M',领料数量=5,单据状态='已审核',仓库='正确仓'))
        self.db.add_all([Inventory(id=1,物料编码='M',单位='个',仓库编码='W1',仓库名称='其他仓',库位='A',现有数量=100,可用库存=100),Inventory(id=2,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='B',现有数量=10,可用库存=8)])
        self.db.commit()
    def tearDown(self):
        self.db.close();self.engine.dispose();self.environment.stop();self.temp.cleanup()
    def request(self, req_id=1, allocations=None, key=None):
        p=m.preview(self.db,req_id)
        return MaterialIssueRequest(request_key=key or uuid4(),expected_fingerprint=p['expected_fingerprint'],allocations=allocations or [{'inventory_id':2,'quantity':'5'}],unit_confirmed=True)
    def change(self, db, req_id, action, user, fields=None):
        expected=m.preview(db,req_id)['requisition_fingerprint']
        return m.mutate(db,req_id,action,user,fields,expected)
    def state(self):
        self.db.expire_all()
        return [(r.id,r.现有数量,r.可用库存) for r in self.db.query(Inventory).order_by(Inventory.id)]
    def fails(self, request, req_id=1):
        before=self.state()
        with self.assertRaises(HTTPException):m.issue(self.db,req_id,request,USER)
        self.assertEqual(self.state(),before)
        self.assertEqual(self.db.query(MaterialIssueReceipt).count(),0)

    def test_explicit_warehouse_avoids_first_stock_and_preserves_receipt(self):
        result=m.issue(self.db,1,self.request(),USER)
        self.assertFalse(result['replayed'])
        self.assertEqual(self.state(),[(1,100,100),(2,5,3)])
        self.assertEqual(self.db.get(MaterialRequisition,1).单据状态,'已领料')
        self.assertEqual(result['receipt']['unit'],'个')
        self.assertEqual(result['receipt']['allocations'][0]['before']['仓库名称'],'正确仓')
        self.assertEqual(m.get_receipt(self.db,1)['id'],result['receipt']['id'])

    def test_wrong_warehouse_id_and_changed_snapshot_do_not_deduct(self):
        self.fails(self.request(allocations=[{'inventory_id':1,'quantity':'5'}]))
        request=self.request();self.db.get(Inventory,2).可用库存=7;self.db.commit()
        self.fails(request)

    def test_zero_negative_missing_and_nonfinite_actual_never_fall_back(self):
        for value in (0,-1,Decimal('Infinity')):
            self.db.get(MaterialRequisition,1).实领数量=value;self.db.commit()
            p=m.preview(self.db,1);self.assertFalse(p['eligible']);self.assertIsNone(p['quantity'])
        row=self.db.get(MaterialRequisition,1);row.实领数量=None;row.领料数量=None;self.db.commit()
        self.assertFalse(m.preview(self.db,1)['eligible'])

    def test_quantity_precision_input_and_draft_status_constraints(self):
        for quantity in ('-1','0.00001','Infinity'):
            with self.assertRaises(ValidationError):MaterialRequisitionCreate(领料数量=quantity)
        row=self.db.get(MaterialRequisition,1);row.单据状态='草稿';self.db.commit()
        self.fails(self.request())
        with self.assertRaises(HTTPException):m.create(self.db,{'单据状态':'已领料'},USER)

    def test_partial_actual_must_not_exceed_plan(self):
        row=self.db.get(MaterialRequisition,1);row.实领数量=6;self.db.commit()
        self.assertFalse(m.preview(self.db,1)['eligible'])

    def test_sum_confirmation_duplicates_and_onhand_shortage_are_rejected(self):
        self.fails(self.request(allocations=[{'inventory_id':2,'quantity':'4'}]))
        self.fails(self.request(allocations=[{'inventory_id':2,'quantity':'2'},{'inventory_id':2,'quantity':'3'}]))
        request=self.request();request.unit_confirmed=False;self.fails(request)
        self.db.get(Inventory,2).现有数量=4;self.db.commit();self.fails(self.request())

    def test_duplicate_location_and_missing_unit_are_not_available(self):
        self.db.add(Inventory(id=3,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='B',现有数量=9,可用库存=9));self.db.commit()
        self.fails(self.request())
        self.db.delete(self.db.get(Inventory,3));self.db.get(Inventory,2).单位=None;self.db.commit()
        self.fails(self.request())

    def test_split_bins_exact_decimal_and_foreign_unit_rejected(self):
        row=self.db.get(MaterialRequisition,1);row.领料数量=Decimal('0.0003')
        self.db.add(Inventory(id=3,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='C',现有数量=1,可用库存=1));self.db.commit()
        req=self.request(allocations=[{'inventory_id':2,'quantity':'0.0001'},{'inventory_id':3,'quantity':'0.0002'}])
        r=m.issue(self.db,1,req,USER)
        self.assertEqual(Decimal(r['receipt']['quantity']),Decimal('0.0003'))
        self.assertEqual(self.db.get(Inventory,2).可用库存,Decimal('7.9999'))
        self.assertEqual(self.db.get(Inventory,3).可用库存,Decimal('0.9998'))

    def test_same_key_returns_original_receipt_other_key_or_actor_cannot_reissue(self):
        req=self.request();first=m.issue(self.db,1,req,USER);after=self.state()
        req.allocations[0].quantity=Decimal('5.0000')
        second=m.issue(self.db,1,req,USER)
        self.assertTrue(second['replayed']);self.assertEqual(second['receipt']['id'],first['receipt']['id'])
        with self.assertRaises(HTTPException):m.issue(self.db,1,req,SimpleNamespace(id=2,username='other',display_name='其他隔离账号'))
        req.request_key=uuid4()
        with self.assertRaises(HTTPException):m.issue(self.db,1,req,USER)
        self.assertEqual(self.state(),after);self.assertEqual(self.db.query(MaterialIssueReceipt).count(),1)

    def test_mid_transaction_fault_rolls_back_stock_status_and_events(self):
        req=self.request();before=self.state()
        with patch.object(m,'event',side_effect=RuntimeError('isolated injected fault')):
            with self.assertRaises(RuntimeError):m.issue(self.db,1,req,USER)
        self.assertEqual(self.state(),before)
        self.assertEqual(self.db.get(MaterialRequisition,1).单据状态,'已审核')
        self.assertEqual(self.db.query(MaterialRequisitionEvent).count(),0)

    def test_concurrent_same_request_has_one_deduction_and_one_receipt(self):
        req=self.request();self.db.rollback();barrier=threading.Barrier(2)
        def run():
            with Session(self.engine) as db:
                barrier.wait();return m.issue(db,1,req,USER)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(run) for _ in range(2)];results=[f.result() for f in futures]
        self.assertEqual(sorted(r['replayed'] for r in results),[False,True]);self.assertEqual(self.state(),[(1,100,100),(2,5,3)])

    def test_concurrent_different_requisitions_cannot_overspend_shared_stock(self):
        self.db.add(MaterialRequisition(id=2,领料单号='SYN-R2',物料编码='M',领料数量=5,单据状态='已审核',仓库='正确仓'));self.db.commit()
        requests=[self.request(i) for i in (1,2)];self.db.rollback();barrier=threading.Barrier(2)
        def run(req_id,request):
            with Session(self.engine) as db:
                barrier.wait()
                try:m.issue(db,req_id,request,USER);return 200
                except HTTPException as error:return error.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures=[pool.submit(run,i,r) for i,r in zip((1,2),requests)];codes=[f.result() for f in futures]
        self.assertEqual(sorted(codes),[200,409]);self.assertEqual(self.db.query(MaterialIssueReceipt).count(),1);self.assertEqual(self.state()[1],(2,5,3))

    def test_edit_review_rollback_void_history_and_issued_immutability(self):
        self.change(self.db,1,'un_audit',USER)
        self.change(self.db,1,'edit',USER,{'领料数量':Decimal('4')})
        self.change(self.db,1,'audit',USER)
        stale=self.request(allocations=[{'inventory_id':2,'quantity':'4'}])
        self.change(self.db,1,'un_audit',USER);self.change(self.db,1,'audit',USER)
        self.fails(stale)
        m.issue(self.db,1,self.request(allocations=[{'inventory_id':2,'quantity':'4'}]),USER)
        for action in ('un_audit','void','edit'):
            with self.assertRaises(HTTPException):self.change(self.db,1,action,USER,{})
        self.assertEqual(m.history(self.db,1)['items'][-1]['action'],'issue')

    def test_void_retains_human_data(self):
        self.change(self.db,1,'un_audit',USER);self.change(self.db,1,'void',USER)
        self.assertEqual(self.db.get(MaterialRequisition,1).领料单号,'SYN-R1')
        self.assertEqual(self.db.get(MaterialRequisition,1).单据状态,'已作废')
        self.assertFalse(m.preview(self.db,1)['eligible'])

    def test_bad_receipt_and_history_block_actions_without_rebuilding(self):
        req=self.request();m.issue(self.db,1,req,USER)
        record=self.db.query(MaterialIssueReceipt).one();record.payload='{}';self.db.commit()
        before=self.state()
        with self.assertRaises(HTTPException):m.issue(self.db,1,req,USER)
        self.assertEqual(self.state(),before);self.assertEqual(record.payload,'{}')
        with self.assertRaises(HTTPException):m.get_receipt(self.db,1)

    def test_ambiguous_warehouse_and_mixed_units_never_select_arbitrarily(self):
        self.db.get(Inventory,1).仓库名称='正确仓';self.db.commit()
        self.assertFalse(m.preview(self.db,1)['eligible'])
        self.db.get(Inventory,1).仓库名称='其他仓'
        self.db.add(Inventory(id=3,物料编码='M',单位='台',仓库编码='W2',仓库名称='正确仓',库位='C',现有数量=10,可用库存=10));self.db.commit()
        self.fails(self.request(allocations=[{'inventory_id':2,'quantity':'2'},{'inventory_id':3,'quantity':'3'}]))

    def test_stale_draft_edit_cannot_overwrite_newer_human_fields(self):
        self.change(self.db,1,'un_audit',USER)
        expected=m.preview(self.db,1)['requisition_fingerprint']
        self.change(self.db,1,'edit',USER,{'备注':'新的人工备注'})
        with self.assertRaises(HTTPException):m.mutate(self.db,1,'edit',USER,{'备注':'旧窗口备注'},expected)
        self.assertEqual(self.db.get(MaterialRequisition,1).备注,'新的人工备注')

    def test_precision_loss_rolls_back_new_draft(self):
        before=self.db.query(MaterialRequisition).count()
        with self.assertRaises(HTTPException):m.create(self.db,{'领料单号':'SYN-LOSS','领料数量':Decimal('99999999999999.9999')},USER)
        self.assertEqual(self.db.query(MaterialRequisition).count(),before)

    def test_draft_number_changes_cannot_create_duplicate_or_blank_identity(self):
        self.change(self.db,1,'un_audit',USER)
        self.db.add(MaterialRequisition(id=2,领料单号='SYN-R2',单据状态='草稿'))
        self.db.commit()
        for number in ('SYN-R2', '', None):
            with self.assertRaises(HTTPException):
                self.change(self.db,1,'edit',USER,{'领料单号':number})
            self.assertEqual(self.db.get(MaterialRequisition,1).领料单号,'SYN-R1')

    def test_whitespace_warehouse_codes_cannot_merge_different_named_warehouses(self):
        for row in self.db.query(Inventory):row.仓库编码=' '
        self.db.get(MaterialRequisition,1).仓库=None;self.db.commit()
        positions=m.preview(self.db,1)['positions']
        self.assertNotEqual(positions[0]['warehouse_key'],positions[1]['warehouse_key'])
        self.fails(self.request(allocations=[{'inventory_id':1,'quantity':'2'},{'inventory_id':2,'quantity':'3'}]))


if __name__=='__main__':unittest.main()
