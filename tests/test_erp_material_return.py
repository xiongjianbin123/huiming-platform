import json
import unittest
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session
import test_erp_material_issue as fixtures
from app.manufacturing import material_return as m, material_issue as issue
from app.manufacturing.sources import fingerprint
from app.models.inventory import Inventory
from app.models.material_requisition import MaterialRequisition
from app.models.material_issue import MaterialIssueReceipt, MaterialReturnReceipt, MaterialRequisitionEvent
from app.schemas.material_requisition import MaterialReturnRequest

USER=fixtures.USER


class ReturnTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.IssueTests();self.f.setUp();self.db=self.f.db
        issue.issue(self.db,1,self.f.request(),USER)

    def tearDown(self):self.f.tearDown()

    def request(self, quantity='2', number=None, key=None, allocations=None):
        p=m.preview(self.db,1)
        return MaterialReturnRequest(request_key=key or uuid4(),expected_fingerprint=p['expected_fingerprint'],document_number=number or 'SYN-RETURN-'+uuid4().hex[:8],evidence='隔离合成收料依据，不是正式生产',allocations=allocations or [{'inventory_id':2,'quantity':quantity}],frozen_confirmed=True)

    def state(self):
        self.db.expire_all()
        return ([(s.id,s.现有数量,s.可用库存,s.冻结数量) for s in self.db.query(Inventory).order_by(Inventory.id)],issue.snapshot(self.db.get(MaterialRequisition,1)),self.db.query(MaterialReturnReceipt).count(),self.db.query(MaterialRequisitionEvent).count())

    def reject(self,request):
        before=self.state()
        with self.assertRaises(HTTPException):m.receive(self.db,1,request,USER)
        self.assertEqual(before,self.state())

    def test_partial_return_is_frozen_and_original_issue_and_requisition_are_immutable(self):
        original=issue.get_receipt(self.db,1);row=issue.snapshot(self.db.get(MaterialRequisition,1))
        result=m.receive(self.db,1,self.request(),USER)
        self.assertFalse(result['replayed']);self.assertEqual(result['receipt']['disposition'],'frozen')
        self.assertEqual(self.state()[0],[(1,100,100,0),(2,7,3,2)])
        self.assertEqual(issue.get_receipt(self.db,1),original);self.assertEqual(issue.snapshot(self.db.get(MaterialRequisition,1)),row)
        p=m.preview(self.db,1);self.assertEqual((p['gross_issued'],p['returned'],p['net_issued']),('5.0000','2.0000','3.0000'))
        self.assertEqual(p['positions'][0]['returnable_quantity'],'3.0000')
        self.assertEqual(p['return_history']['total'],1)

    def test_all_returned_cannot_be_returned_again_or_reopen_issued_requisition(self):
        m.receive(self.db,1,self.request('2'),USER);m.receive(self.db,1,self.request('3'),USER)
        p=m.preview(self.db,1);self.assertFalse(p['eligible']);self.assertEqual(p['net_issued'],'0.0000')
        self.assertEqual(self.db.get(MaterialRequisition,1).单据状态,'已领料')
        self.reject(self.request('0.0001'))

    def test_nonce_replay_and_duplicate_document_number_never_add_twice(self):
        request=self.request();first=m.receive(self.db,1,request,USER);after=self.state()
        replay=m.receive(self.db,1,request,USER);self.assertTrue(replay['replayed']);self.assertEqual(first['receipt'],replay['receipt']);self.assertEqual(self.state(),after)
        self.reject(self.request('1',number=request.document_number))
        for change in ({'evidence':'不同合成依据'},{'document_number':'OTHER'},{'allocations':[{'inventory_id':2,'quantity':'1'}]}):
            body=MaterialReturnRequest.model_validate(request.model_dump()|change);self.reject(body)
        other=SimpleNamespace(id=2,username='other',display_name='其他合成员工')
        with self.assertRaises(HTTPException):m.receive(self.db,1,request,other)
        self.assertEqual(self.state(),after)

    def test_over_return_wrong_position_duplicate_allocation_and_missing_confirmation_roll_back(self):
        self.reject(self.request('5.0001'))
        self.reject(self.request(allocations=[{'inventory_id':1,'quantity':'1'}]))
        self.reject(self.request(allocations=[{'inventory_id':2,'quantity':'1'},{'inventory_id':2,'quantity':'1'}]))
        request=self.request();request.frozen_confirmed=False;self.reject(request)

    def test_changed_inventory_history_or_requisition_requires_new_version(self):
        old=self.request();self.db.get(Inventory,2).现有数量=6;self.db.commit();self.reject(old)
        fresh=self.request();m.receive(self.db,1,self.request('1'),USER);self.reject(fresh)
        self.db.get(MaterialRequisition,1).备注='人工变化';self.db.commit();self.assertFalse(m.preview(self.db,1)['eligible']);self.reject(self.request())

    def test_missing_changed_or_duplicate_original_position_is_not_recreated(self):
        self.db.get(Inventory,2).单位='台';self.db.commit();self.reject(self.request())
        self.db.get(Inventory,2).单位='个';self.db.commit()
        self.db.add(Inventory(id=3,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='B',现有数量=1,可用库存=1));self.db.commit();self.reject(self.request())
        self.db.delete(self.db.get(Inventory,3));self.db.delete(self.db.get(Inventory,2));self.db.commit();self.reject(self.request())
        self.assertEqual(self.db.query(Inventory).count(),1)

    def test_unknown_or_inconsistent_frozen_balance_is_never_filled_with_zero(self):
        for frozen in (None,Decimal('-1'),Decimal('6')):
            self.db.get(Inventory,2).冻结数量=frozen;self.db.commit();self.reject(self.request())

    def test_corrupt_return_payload_or_semantically_wrong_frozen_delta_blocks_all_remainder(self):
        m.receive(self.db,1,self.request(),USER);record=self.db.query(MaterialReturnReceipt).one();raw=record.payload;original_fingerprint=record.fingerprint
        record.payload='{}';self.db.commit()
        with self.assertRaises(HTTPException):m.preview(self.db,1)
        value=json.loads(raw);value['allocations'][0]['after']['冻结数量']='0';record.payload=json.dumps(value);record.fingerprint=fingerprint(value);self.db.commit()
        with self.assertRaises(HTTPException):m.preview(self.db,1)
        record.payload=raw;record.fingerprint=original_fingerprint;self.db.commit();self.assertEqual(m.preview(self.db,1)['returned'],'2.0000')

    def test_legacy_issued_record_without_original_receipt_never_guesses_stock_origin(self):
        self.db.delete(self.db.query(MaterialIssueReceipt).one());self.db.commit()
        with self.assertRaises(HTTPException):m.preview(self.db,1)
        self.assertEqual(self.db.query(MaterialReturnReceipt).count(),0)

    def test_missing_receipt_or_missing_action_cannot_reset_remaining_returnable(self):
        m.receive(self.db,1,self.request(),USER)
        self.db.delete(self.db.query(MaterialReturnReceipt).one());self.db.commit()
        with self.assertRaises(HTTPException):m.preview(self.db,1)
        self.db.query(MaterialRequisitionEvent).filter_by(action='return_frozen').delete();self.db.commit()
        self.db.query(MaterialRequisitionEvent).filter_by(action='issue').delete();self.db.commit()
        with self.assertRaises(HTTPException):m.preview(self.db,1)

    def test_exact_fractional_return_and_old_receipt_reads_after_current_balances_change(self):
        result=m.receive(self.db,1,self.request('0.0001'),USER)
        self.assertEqual(self.db.get(Inventory,2).冻结数量,Decimal('0.0001'))
        self.db.get(Inventory,2).现有数量=9;self.db.commit()
        original,origins=m.origin(self.db,1);record=self.db.query(MaterialReturnReceipt).one()
        self.assertEqual(m.decode(record,original,origins),result['receipt'])

    def test_atomic_multi_position_reject_does_not_leave_first_position_incremented(self):
        # Another isolated source starts with two allocations under one warehouse.
        self.f.tearDown();self.f=fixtures.IssueTests();self.f.setUp();self.db=self.f.db
        self.db.add(Inventory(id=3,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='C',现有数量=10,可用库存=8));self.db.commit()
        request=self.f.request(allocations=[{'inventory_id':2,'quantity':'2'},{'inventory_id':3,'quantity':'3'}]);issue.issue(self.db,1,request,USER)
        self.reject(self.request(allocations=[{'inventory_id':2,'quantity':'1'},{'inventory_id':3,'quantity':'4'}]))

    def test_concurrent_requests_with_same_version_only_one_succeeds(self):
        requests=[self.request('4'),self.request('4')]
        def run(request):
            with Session(self.f.engine) as db:
                try:m.receive(db,1,request,USER);return 200
                except HTTPException as error:return error.status_code
        self.db.rollback()
        with ThreadPoolExecutor(max_workers=2) as pool:codes=list(pool.map(run,requests))
        self.assertEqual(sorted(codes),[200,409]);self.assertEqual(self.state()[0][1],(2,9,3,4));self.assertEqual(self.state()[2],1)

    def test_returned_frozen_quantity_cannot_be_reissued_even_when_raw_available_is_higher(self):
        m.receive(self.db,1,self.request('2'),USER)
        self.db.get(Inventory,2).可用库存=100;self.db.add(MaterialRequisition(id=2,领料单号='SYN-R2',物料编码='M',领料数量=6,单据状态='已审核',仓库='正确仓'));self.db.commit()
        p=issue.preview(self.db,2);pos=next(p for p in p['positions'] if p['source']['id']==2);self.assertEqual(pos['issue_capacity'],'5.0000')
        req=self.f.request(req_id=2,allocations=[{'inventory_id':2,'quantity':'6'}]);before=self.state()
        with self.assertRaises(HTTPException):issue.issue(self.db,2,req,USER)
        self.assertEqual(self.state(),before)

    def test_strict_request_shape_and_document_evidence_validation(self):
        base=self.request().model_dump()
        for change in ({'frozen_confirmed':'true'},{'allocations':[{'inventory_id':2,'quantity':'0.00001'}]},{'allocations':[{'inventory_id':2,'quantity':0}]}):
            with self.assertRaises(ValidationError):MaterialReturnRequest.model_validate(base|change)
        for change in ({'document_number':' '},{'evidence':'    '}):
            self.reject(MaterialReturnRequest.model_validate(base|change))


if __name__=='__main__':unittest.main()
