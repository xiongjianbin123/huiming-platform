import json
import unittest
from decimal import Decimal
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from sqlalchemy.orm import Session
from fastapi import HTTPException
import test_stock_documents as fixtures
from app.manufacturing import stock_documents as m
from app.manufacturing.sources import fingerprint
from app.models.stock_document import StockDocumentCreation,StockDocumentEvent

class CreationTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.DocumentTests();self.f.setUp();self.db=self.f.db
    def tearDown(self):self.f.tearDown()
    def fields(self,kind):
        return {m.KINDS[kind][1]:'SYN-SAME-NUMBER',m.KINDS[kind][2]:'M',m.KINDS[kind][3]:Decimal('2.0001')}
    def counts(self):
        self.db.expire_all()
        return [self.db.query(v[0]).count() for v in m.KINDS.values()]+[self.db.query(StockDocumentCreation).count(),self.db.query(StockDocumentEvent).count()]
    def test_all_three_replay_original_snapshot_after_edit_or_void_without_stock_write(self):
        before=self.f.state()[0]
        for kind in m.KINDS:
            key=uuid4();fields=self.fields(kind);created=m.create(self.db,kind,fields,fixtures.USER,key);ident=created['id']
            p=m.preview(self.db,kind,ident);m.mutate(self.db,kind,ident,'edit',p['document_fingerprint'],fixtures.USER,{m.KINDS[kind][1]:'SYN-MODIFIED'})
            p=m.preview(self.db,kind,ident);m.mutate(self.db,kind,ident,'void',p['document_fingerprint'],fixtures.USER)
            counts=self.counts();self.assertEqual(m.create(self.db,kind,fields,fixtures.USER,key),created);self.assertEqual(self.counts(),counts)
            result=m.creation_result(self.db,kind,key,fixtures.USER);self.assertEqual(result['creation']['document_created'],created);self.assertEqual(result['document_current']['单据状态'],'已作废');self.assertEqual(result['history']['total'],3)
        self.assertEqual(self.f.state()[0],before)
    def test_nonce_global_actor_and_kind_identity_without_leaking_other_result(self):
        key=uuid4();m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,key);before=self.counts()
        other=SimpleNamespace(id=2,username='other',display_name='其他隔离员工')
        for operation in [lambda:m.creation_result(self.db,'purchase',key,other),lambda:m.create(self.db,'purchase',self.fields('purchase'),other,key),lambda:m.creation_result(self.db,'finished',key,fixtures.USER),lambda:m.create(self.db,'finished',self.fields('finished'),fixtures.USER,key)]:
            with self.assertRaises(HTTPException) as error:operation()
            self.assertEqual(error.exception.status_code,404);self.assertEqual(self.counts(),before)
        with self.assertRaises(HTTPException) as error:m.create(self.db,'purchase',{**self.fields('purchase'),'物料名称':'changed'},fixtures.USER,key)
        self.assertEqual(error.exception.status_code,409);self.assertEqual(self.counts(),before)
    def test_no_nonce_no_new_record_and_missing_lookup_never_creates(self):
        before=self.counts()
        with self.assertRaises(HTTPException) as error:m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER)
        self.assertEqual(error.exception.status_code,428)
        with self.assertRaises(HTTPException) as error:m.creation_result(self.db,'purchase',uuid4(),fixtures.USER)
        self.assertEqual(error.exception.status_code,404);self.assertEqual(self.counts(),before)
    def test_same_business_number_new_nonce_keeps_legitimate_separate_lines(self):
        first=m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,uuid4());second=m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,uuid4())
        self.assertNotEqual(first['id'],second['id']);self.assertEqual(first['采购入库单号'],second['采购入库单号'])
    def test_creation_failure_rolls_back_original_event_and_nonce_then_same_nonce_succeeds(self):
        key=uuid4();before=self.counts()
        with patch.object(m,'event',side_effect=RuntimeError('synthetic commit failure')):
            with self.assertRaises(RuntimeError):m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,key)
        self.assertEqual(self.counts(),before)
        self.assertEqual(m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,key)['单据状态'],'草稿')
    def test_concurrent_identical_nonce_commits_one_row_and_one_creation_event(self):
        key=uuid4();before=self.counts();self.db.rollback()
        def run():
            with Session(self.f.f.engine) as db:return m.create(db,'purchase',self.fields('purchase'),fixtures.USER,key)
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:run(),range(2)))
        self.assertEqual(results[0],results[1]);self.assertEqual(self.counts(),[before[0]+1,*before[1:3],before[3]+1,before[4]+1])
    def test_corrupt_nonce_or_original_event_cannot_reconstruct_or_add_row(self):
        key=uuid4();m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,key);record=self.db.query(StockDocumentCreation).first();original=record.payload;before=self.counts()
        for field,value in [('document_id',999),('event_id',999),('document_created',{'id':record.document_id,'单据状态':'已确认'}),('request_hash','0'*64)]:
            payload=json.loads(original);payload[field]=value;record.payload=json.dumps(payload);record.fingerprint=fingerprint(payload);self.db.commit()
            with self.assertRaises(HTTPException):m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,key)
            self.assertEqual(self.counts(),before)
        record.payload=original;record.fingerprint=fingerprint(json.loads(original));self.db.commit()
        event=self.db.get(StockDocumentEvent,json.loads(original)['event_id']);event.payload='{}';self.db.commit()
        with self.assertRaises(HTTPException):m.creation_result(self.db,'purchase',key,fixtures.USER)
        self.assertEqual(self.counts(),before)
    def test_invalid_quantity_reports_definitive_validation_without_creation(self):
        before=self.counts()
        for qty in [Decimal('0.00001'),Decimal('-1'),Decimal('NaN')]:
            with self.assertRaises(HTTPException) as error:m.create(self.db,'purchase',{**self.fields('purchase'),'合格数量':qty},fixtures.USER,uuid4())
            self.assertEqual(error.exception.status_code,422);self.assertEqual(self.counts(),before)
        m.create(self.db,'purchase',{**self.fields('purchase'),'合格数量':Decimal('0')},fixtures.USER,uuid4())

    def test_creation_event_older_than_visible_thirty_still_verifiable(self):
        key=uuid4();created=m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,key)
        for n in range(31):
            p=m.preview(self.db,'purchase',created['id']);m.mutate(self.db,'purchase',created['id'],'edit',p['document_fingerprint'],fixtures.USER,{'物料名称':str(n)})
        result=m.creation_result(self.db,'purchase',key,fixtures.USER);self.assertEqual(result['history']['total'],32);self.assertTrue(result['history']['has_earlier']);self.assertEqual(m.create(self.db,'purchase',self.fields('purchase'),fixtures.USER,key),created)
