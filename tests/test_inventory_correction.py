import json
import sqlite3
from decimal import Decimal
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import unittest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import test_erp_material_issue as fixture
from app.database_wms import WmsBase
from app.models.wms import WmsUser
from app.models.inventory import Inventory
from app.models.inventory_correction import InventoryCorrection,InventoryCorrectionEvent
from app.schemas.inventory_correction import CorrectionCreate,CorrectionAction
from app.manufacturing import inventory_correction as m
from app.manufacturing.sources import fingerprint
import test_erp_issue_quality as qfixture

OWNER=SimpleNamespace(id=1,username='synthetic-issuer',display_name='隔离发料员',is_admin=False,is_active=True)
REVIEWER=SimpleNamespace(id=2,username='synthetic-reviewer',display_name='隔离核对员',is_admin=True,is_active=True)
OTHER=SimpleNamespace(id=3,username='synthetic-other',display_name='其他隔离员工',is_admin=False,is_active=True)

class CorrectionTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.IssueTests();self.f.setUp();self.db=self.f.db
        self.db.get(Inventory,2).冻结数量=2;self.db.commit()
        self.we=create_engine('sqlite:///'+str(Path(self.f.temp.name)/'wms.db'),connect_args={'check_same_thread':False,'timeout':2});WmsBase.metadata.create_all(self.we);self.wms=Session(self.we)
        for user in (OWNER,REVIEWER,OTHER):self.wms.add(WmsUser(id=user.id,username=user.username,display_name=user.display_name,password_hash='fictional-not-login',is_admin=user.is_admin,is_active=True))
        self.wms.commit()
    def tearDown(self):self.wms.close();self.we.dispose();self.f.tearDown()
    def request(self,hand='9.0001',avail='7.0001',key=None,number='SYN-CORR-1'):
        p=m.current_source(self.db,2)
        return CorrectionCreate(request_key=key or uuid4(),expected_fingerprint=p['source_fingerprint'],document_number=number,on_hand=hand,available=avail,reason='隔离盘点账面差异调查',evidence='隔离原盘点记录与原账面核对，不代表真实业务',unit_confirmed=True)
    def create(self,**kw):return m.create(self.db,self.wms,2,self.request(**kw),OWNER)['request']['id']
    def action(self,ident,action,user=OWNER,key=None,expected=None):
        view=m.detail(self.db,self.wms,ident,user)
        body=CorrectionAction(request_key=key or uuid4(),expected_fingerprint=expected or view['expected_fingerprint'],action=action,evidence='隔离实际核对原盘点依据，非正式批准',unit_confirmed=True)
        return m.action(self.db,self.wms,ident,body,user),body
    def state(self):
        self.db.expire_all();return [m.m.snapshot(s) for s in self.db.query(Inventory).order_by(Inventory.id)],self.db.query(InventoryCorrection).count(),self.db.query(InventoryCorrectionEvent).count()
    def test_independent_review_explicit_apply_receipt_and_preserved_identity_frozen_pending(self):
        before=self.state()[0];ident=self.create();self.assertEqual(self.state()[0],before)
        self.action(ident,'approve',REVIEWER);self.assertEqual(self.state()[0],before)
        result,body=self.action(ident,'apply');after=self.state()[0]
        self.assertEqual(after[0],before[0]);self.assertEqual(after[1]['现有数量'],'9.0001');self.assertEqual(after[1]['可用库存'],'7.0001')
        for key in before[1]:
            if key not in ('现有数量','可用库存','修改人','修改日期'):self.assertEqual(before[1][key],after[1][key])
        self.assertEqual(result['history']['state'],'applied');self.assertEqual(result['history']['receipt']['inventory_after'],after[1])
        state=self.state();replay=m.action(self.db,self.wms,ident,body,OWNER);self.assertTrue(replay['replayed']);self.assertEqual(state,self.state())
        self.assertEqual(m.lookup(self.db,'action',body.request_key,OWNER)['history']['receipt'],result['history']['receipt'])
    def test_self_review_or_ordinary_review_and_unapproved_apply_refused(self):
        ident=self.create();before=self.state()
        for action,user in [('approve',OWNER),('approve',OTHER),('apply',OWNER),('void',REVIEWER)]:
            with self.assertRaises(HTTPException):self.action(ident,action,user)
            self.assertEqual(self.state(),before)
        view=m.detail(self.db,self.wms,ident,REVIEWER)
        body=CorrectionAction(action='approve',request_key=uuid4(),expected_fingerprint=view['expected_fingerprint'],evidence='隔离核对依据',unit_confirmed=False)
        with self.assertRaises(HTTPException) as error:m.action(self.db,self.wms,ident,body,REVIEWER)
        self.assertEqual(error.exception.status_code,422);self.assertEqual(before,self.state())
        self.assertEqual(m.directory(self.db,self.wms,OTHER)['total'],0)
        with self.assertRaises(HTTPException) as e:m.detail(self.db,self.wms,ident,OTHER)
        self.assertEqual(e.exception.status_code,404)
    def test_administrator_creator_also_cannot_review_own_request(self):
        self.wms.get(WmsUser,1).is_admin=True;self.wms.commit()
        owner_admin=SimpleNamespace(**{**vars(OWNER),'is_admin':True})
        ident=self.create();before=self.state()
        with self.assertRaises(HTTPException) as error:self.action(ident,'approve',owner_admin)
        self.assertEqual(error.exception.status_code,403);self.assertEqual(self.state(),before)
        self.action(ident,'approve',REVIEWER);self.action(ident,'apply',owner_admin)
        self.assertEqual(self.db.get(Inventory,2).现有数量,Decimal('9.0001'))

    def test_approval_withdraw_reject_and_void_preserve_immutable_original(self):
        ident=self.create();original=m.original(self.db,ident,OWNER);self.action(ident,'approve',REVIEWER);self.action(ident,'withdraw',REVIEWER);self.action(ident,'reject',REVIEWER)
        self.assertEqual(m.detail(self.db,self.wms,ident,OWNER)['history']['state'],'rejected');self.assertEqual(m.original(self.db,ident,OWNER),original)
        with self.assertRaises(HTTPException):self.action(ident,'apply')
        second=self.create(number='SYN-CORR-2');self.action(second,'approve',REVIEWER);self.action(second,'void');self.assertEqual(m.detail(self.db,self.wms,second,OWNER)['history']['state'],'void')
    def test_source_change_blocks_review_and_apply_but_owner_can_void_without_rebasing(self):
        ident=self.create();self.db.get(Inventory,2).现有数量=11;self.db.commit();before=self.state()
        with self.assertRaises(HTTPException):self.action(ident,'approve',REVIEWER)
        self.assertEqual(self.state(),before);self.action(ident,'void');self.assertEqual(self.db.get(Inventory,2).现有数量,11)
    def test_role_demotion_stale_version_and_disabled_creator_block_apply(self):
        ident=self.create();self.action(ident,'approve',REVIEWER);v=m.detail(self.db,self.wms,ident,OWNER)['expected_fingerprint'];review=self.wms.get(WmsUser,2);review.is_admin=False;self.wms.commit()
        with self.assertRaises(HTTPException):self.action(ident,'apply',expected=v)
        with self.assertRaises(HTTPException):self.action(ident,'apply')
        review.is_admin=True;self.wms.commit();creator=self.wms.get(WmsUser,1);creator.is_active=False;self.wms.commit()
        with self.assertRaises(HTTPException):self.action(ident,'apply')
    def test_reused_creator_account_cannot_apply_or_void_original_identity(self):
        ident=self.create();self.action(ident,'approve',REVIEWER);person=self.wms.get(WmsUser,1);person.created_at=datetime(2000,1,1);self.wms.commit()
        view=m.detail(self.db,self.wms,ident,OWNER);self.assertFalse(view['can_apply'])
        for action in ('apply','void'):
            with self.assertRaises(HTTPException):self.action(ident,action)

    def test_zero_unknown_original_no_zero_substitution_and_frozen_bound(self):
        self.db.get(Inventory,2).现有数量=None;self.db.get(Inventory,2).可用库存=None;self.db.commit();ident=self.create()
        self.assertIsNone(m.original(self.db,ident,OWNER)['inventory_before']['现有数量']);self.action(ident,'approve',REVIEWER);self.action(ident,'apply');self.assertEqual(self.db.get(Inventory,2).现有数量,Decimal('9.0001'))
        for hand,avail in [('1','0'),('9','8'),('9.0001','7.0001')]:
            with self.assertRaises(HTTPException):self.create(hand=hand,avail=avail,number=str(uuid4()))
    def test_active_or_uncertain_quality_hold_blocks_creation_and_new_hold_blocks_apply(self):
        helper=qfixture.QualityTests();helper.db=self.db
        ident=self.create();self.action(ident,'approve',REVIEWER);helper.hold(helper.lot(2));before=self.state()
        with self.assertRaises(HTTPException):self.action(ident,'apply')
        with self.assertRaises(HTTPException):self.create(number='SYN-HELD')
        self.assertEqual(self.state(),before)
    def test_exact_hold_at_other_position_does_not_block_selected_inventory(self):
        helper=qfixture.QualityTests();helper.db=self.db;helper.hold(helper.lot(1))
        preview=m.current_source(self.db,2);self.assertTrue(preview['eligible'])
        self.assertEqual({p['inventory_id']:p['status'] for p in preview['quality']['positions']}[1],'blocked')
        ident=self.create();self.action(ident,'approve',REVIEWER);self.action(ident,'apply')
        self.assertEqual(self.db.get(Inventory,1).现有数量,100);self.assertEqual(self.db.get(Inventory,2).现有数量,Decimal('9.0001'))

    def test_duplicate_identity_and_unknown_frozen_refuse_creation(self):
        self.db.get(Inventory,2).冻结数量=None;self.db.commit()
        with self.assertRaises(HTTPException):self.create()
        self.db.get(Inventory,2).冻结数量=2;self.db.add(Inventory(id=3,物料编码='M',单位='个',仓库编码='W2',仓库名称='正确仓',库位='B',现有数量=1,可用库存=1,冻结数量=0));self.db.commit()
        with self.assertRaises(HTTPException):self.create()
    def test_nonce_document_number_and_actor_content_are_once_only(self):
        body=self.request();result=m.create(self.db,self.wms,2,body,OWNER);before=self.state();self.assertTrue(m.create(self.db,self.wms,2,body,OWNER)['replayed']);self.assertEqual(before,self.state())
        body.evidence='改变原依据';
        with self.assertRaises(HTTPException):m.create(self.db,self.wms,2,body,OWNER)
        with self.assertRaises(HTTPException):self.create()
        with self.assertRaises(HTTPException):m.lookup(self.db,'create',body.request_key,OTHER)
        self.assertEqual(before,self.state())
    def test_concurrent_apply_changes_once_and_old_snapshot_returns_original_receipt(self):
        ident=self.create();self.action(ident,'approve',REVIEWER);v=m.detail(self.db,self.wms,ident,OWNER);body=CorrectionAction(request_key=uuid4(),expected_fingerprint=v['expected_fingerprint'],action='apply',evidence='隔离并发核对原数量',unit_confirmed=True);self.db.rollback();self.wms.rollback()
        def run():
            with Session(self.f.engine) as db,Session(self.we) as wms:return m.action(db,wms,ident,body,OWNER)
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda _:run(),range(2)))
        self.assertEqual(results[0]['event'],results[1]['event']);self.assertEqual(self.db.query(InventoryCorrectionEvent).count(),2)
    def test_bad_request_event_or_receipt_never_falls_back_to_old_approval(self):
        ident=self.create();self.action(ident,'approve',REVIEWER);self.action(ident,'apply');row=self.db.query(InventoryCorrectionEvent).order_by(InventoryCorrectionEvent.id.desc()).first();value=json.loads(row.payload);value['inventory_after']['冻结数量']='0';row.payload=json.dumps(value);row.fingerprint=fingerprint(value);self.db.commit();before=self.state()
        with self.assertRaises(HTTPException):m.detail(self.db,self.wms,ident,OWNER)
        self.assertEqual(before,self.state())
    def test_role_and_quality_writer_reservations_last_until_erp_commit(self):
        ident=self.create();self.action(ident,'approve',REVIEWER);commit=self.db.commit
        def inspect_commit():
            for path,table in [(Path(self.f.temp.name)/'wms.db','wms_users'),(Path(self.f.temp.name)/'manufacturing.db','material_holds')]:
                with sqlite3.connect(path,timeout=.02) as other:
                    with self.assertRaises(sqlite3.OperationalError):other.execute('BEGIN IMMEDIATE')
            return commit()
        with patch.object(self.db,'commit',side_effect=inspect_commit):self.action(ident,'apply')
    def test_unrepresentable_sqlite_quantity_rolls_back_all_changes(self):
        ident=self.create(hand='99999999999999.0001',avail='0')
        self.action(ident,'approve',REVIEWER);before=self.state()
        with self.assertRaises(HTTPException) as error:self.action(ident,'apply')
        self.assertIn('无法精确保存',error.exception.detail);self.assertEqual(before,self.state())
        self.assertEqual(m.detail(self.db,self.wms,ident,OWNER)['history']['state'],'approved')

    def test_failed_erp_commit_rolls_back_quantities_event_and_request_key(self):
        ident=self.create();self.action(ident,'approve',REVIEWER);before=self.state()
        with patch.object(self.db,'commit',side_effect=RuntimeError('synthetic commit failure')):
            with self.assertRaises(RuntimeError):self.action(ident,'apply')
        self.assertEqual(before,self.state());self.action(ident,'apply')
    def test_directory_pages_complete_and_scope_current(self):
        for n in range(31):self.create(number=f'SYN-PAGE-{n}')
        first=m.directory(self.db,self.wms,OWNER,1,25);last=m.directory(self.db,self.wms,OWNER,2,25)
        self.assertEqual(first['total'],31);self.assertEqual(len(last['items']),6);self.assertEqual(len({r['id'] for r in first['items']+last['items']}),31)
        self.assertEqual(m.directory(self.db,self.wms,OTHER)['total'],0)
