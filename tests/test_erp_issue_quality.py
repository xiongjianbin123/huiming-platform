import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
import unittest
from fastapi import HTTPException
import test_erp_material_issue as issue_fixture
from app.manufacturing import material_issue as m
from app.manufacturing import material_issue_quality as q
from app.manufacturing.sources import erp_material, fingerprint
from app.manufacturing.store import connection
from app.models.inventory import Inventory
USER = issue_fixture.USER


class QualityTests(unittest.TestCase):
    setUp = issue_fixture.IssueTests.setUp
    tearDown = issue_fixture.IssueTests.tearDown
    request = issue_fixture.IssueTests.request
    state = issue_fixture.IssueTests.state
    fails = issue_fixture.IssueTests.fails

    def lot(self, ident=2, source='erp', code=None):
        value = erp_material(self.db.get(Inventory, ident))
        if source == 'wms':
            value = {'source': 'wms', 'id': 7, 'code': code or value['code'], 'name': '测试WMS候选', 'unit': value['unit'], 'location': '', 'quantity': None, 'model': ''}
        elif code:
            value['code'] = code
        value['fingerprint'] = fingerprint(value)
        with connection() as db:
            db.execute('BEGIN IMMEDIATE')
            return db.execute('INSERT INTO material_lots(request_id,source,source_id,source_snapshot,supplier,supplier_lot,unit,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                (str(uuid4()), source, value['id'], json.dumps(value), '隔离测试供应商', str(uuid4()), value['unit'], '隔离测试来料标签', USER.username, datetime.now(timezone.utc).isoformat())).lastrowid

    def hold(self, lot):
        stamp = datetime.now(timezone.utc).isoformat()
        with connection() as db:
            db.execute('BEGIN IMMEDIATE')
            return db.execute('INSERT INTO material_holds(request_id,lot_id,title,owner,initial_owner,detected_at,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                (str(uuid4()), lot, '隔离测试异常', '测试负责人', '测试负责人', stamp, '隔离测试原始异常报告', USER.username, stamp)).lastrowid

    def close(self, hold):
        with connection() as db:
            db.execute('BEGIN IMMEDIATE')
            for action in ('start', 'submit', 'approve'):
                db.execute('INSERT INTO material_hold_events(request_id,hold_id,action,evidence,report_number,owner,actor,created_at) VALUES (?,?,?,?,?,?,?,?)',
                    (str(uuid4()), hold, action, '隔离测试实际处置依据', 'TEST-REPORT-001' if action == 'submit' else '', '测试负责人', USER.username, datetime.now(timezone.utc).isoformat()))
            db.execute("UPDATE material_holds SET status='closed',revision=3 WHERE id=?", (hold,))
            db.execute('INSERT INTO material_hold_closures VALUES (?,?,?)', (hold, '[]', datetime.now(timezone.utc).isoformat()))

    def quality(self):
        return m.preview(self.db, 1)['quality']

    def test_no_registration_is_explicit_and_does_not_claim_quality_release(self):
        result = self.quality()
        self.assertTrue(result['readable'])
        self.assertEqual(result['positions'][1]['status'], 'not_registered')
        receipt = m.issue(self.db, 1, self.request(), USER)['receipt']
        self.assertEqual(receipt['quality']['fingerprint'], result['fingerprint'])
        self.assertIn('不代表现场质量放行', receipt['quality']['basis'])

    def test_exact_open_hold_blocks_entire_inventory_position_without_adjusting_quantity(self):
        lot = self.lot(); hold = self.hold(lot)
        p = m.preview(self.db, 1)
        self.assertFalse(p['eligible'])
        self.assertEqual(p['positions'][1]['quality']['status'], 'blocked')
        self.assertEqual(p['positions'][1]['quality']['holds'][0]['id'], hold)
        self.fails(self.request())

    def test_other_position_same_code_does_not_inherit_exact_erp_hold(self):
        self.hold(self.lot(1))
        self.assertTrue(m.preview(self.db, 1)['eligible'])
        result = m.issue(self.db, 1, self.request(), USER)
        self.assertEqual(result['receipt']['allocations'][0]['before']['id'], 2)
        self.assertEqual(self.state()[0], (1, 100, 100))

    def test_wms_same_code_hold_is_candidate_and_requires_scope_confirmation(self):
        self.hold(self.lot(source='wms'))
        self.assertEqual(self.quality()['positions'][1]['status'], 'scope_unconfirmed')
        self.fails(self.request())

    def test_unrelated_wms_hold_does_not_block_known_different_code(self):
        self.hold(self.lot(source='wms', code='UNRELATED'))
        self.assertTrue(m.preview(self.db, 1)['eligible'])

    def test_registered_identity_change_blocks_until_origin_can_be_verified(self):
        self.lot()
        self.db.get(Inventory, 2).库位 = 'CHANGED'
        self.db.commit()
        self.assertEqual(self.quality()['positions'][1]['status'], 'scope_unconfirmed')
        self.fails(self.request())

    def test_balance_change_does_not_change_frozen_source_identity(self):
        self.lot()
        self.db.get(Inventory, 2).现有数量 = 9
        self.db.commit()
        self.assertEqual(self.quality()['positions'][1]['status'], 'no_open_hold')
        m.issue(self.db, 1, self.request(), USER)

    def test_new_hold_after_preview_rejects_old_request_without_deduction(self):
        request = self.request()
        self.hold(self.lot())
        self.fails(request)

    def test_closed_hold_requires_complete_history_and_stale_request_cannot_bypass_refresh(self):
        hold = self.hold(self.lot())
        request = self.request()
        self.close(hold)
        self.assertTrue(m.preview(self.db, 1)['eligible'])
        self.fails(request)
        result = m.issue(self.db, 1, self.request(), USER)
        self.assertEqual(result['receipt']['quality']['positions'][1]['holds'][0]['status'], 'closed')

    def test_fake_closed_status_and_missing_closure_or_history_fail_closed(self):
        hold = self.hold(self.lot())
        with connection() as db:
            db.execute("UPDATE material_holds SET status='closed' WHERE id=?", (hold,))
        self.fails(self.request())
        self.close(hold)
        with connection() as db:
            db.execute('DELETE FROM material_hold_closures WHERE hold_id=?', (hold,))
        self.fails(self.request())

    def test_bad_source_and_orphan_history_are_not_treated_as_empty_registry(self):
        lot = self.lot(); self.hold(lot)
        with connection() as db:
            db.execute("UPDATE material_lots SET source_snapshot='{}' WHERE id=?", (lot,))
        self.assertFalse(self.quality()['readable'])
        self.fails(self.request())

    def test_orphan_action_and_locked_registry_are_not_treated_as_no_hold(self):
        with sqlite3.connect(q.path()) as db:
            db.execute('INSERT INTO material_hold_events(request_id,hold_id,action,evidence,report_number,owner,actor,created_at) VALUES (?,?,?,?,?,?,?,?)',
                (str(uuid4()), 999, 'approve', '隔离测试孤立依据', '', '测试负责人', USER.username, datetime.now(timezone.utc).isoformat()))
        self.assertFalse(self.quality()['readable'])
        self.fails(self.request())

    def test_quality_reservation_failure_rolls_back_and_does_not_create_receipt(self):
        request = self.request()
        with patch.object(q, 'reservation', side_effect=HTTPException(503, '隔离来源暂不可核对')):
            self.fails(request)

    def test_issue_reads_manufacturing_without_mutating_its_rows_or_schema(self):
        from app.manufacturing.recovery import inventory
        self.lot()
        before = inventory(q.path())
        m.issue(self.db, 1, self.request(), USER)
        self.assertEqual(inventory(q.path()), before)

    def test_missing_database_and_table_are_unknown_and_never_initialized_by_issue(self):
        original = Path(q.path()); missing = original.with_name('missing.db')
        with patch.dict('os.environ', {'HM_MANUFACTURING_DB': str(missing)}):
            self.assertFalse(self.quality()['readable'])
            self.fails(self.request())
            self.assertFalse(missing.exists())
        with connection() as db:
            db.execute('DROP TABLE material_hold_closures')
        self.assertFalse(self.quality()['readable'])
        self.fails(self.request())

    def test_more_than_200_registered_lots_and_holds_are_checked(self):
        for _ in range(201):
            lot = self.lot(1)
            self.hold(lot)
        self.hold(self.lot(2))
        self.fails(self.request())
        self.assertEqual(self.quality()['positions'][0]['lot_count'], 201)
        self.assertEqual(len(self.quality()['positions'][0]['holds']), 201)

    def test_replay_preserves_original_quality_snapshot_even_after_new_hold(self):
        request = self.request()
        first = m.issue(self.db, 1, request, USER)
        self.hold(self.lot())
        current = self.state()
        replay = m.issue(self.db, 1, request, USER)
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['receipt'], first['receipt'])
        self.assertEqual(self.state(), current)

    def test_quality_writer_waits_until_erp_receipt_commits(self):
        lot = self.lot()
        original = m.event
        attempted = threading.Event()
        observed, failures = [], []
        def waiting_writer():
            try:
                with sqlite3.connect(q.path(), timeout=3) as manufacturing:
                    attempted.set()
                    manufacturing.execute('BEGIN IMMEDIATE')
                    with sqlite3.connect(Path(self.temp.name) / 'erp.db') as erp:
                        observed.append(erp.execute('SELECT COUNT(*) FROM material_issue_receipt').fetchone()[0])
            except Exception as error:
                failures.append(error)
        thread = threading.Thread(target=waiting_writer)
        def while_reserved(*args, **kwargs):
            thread.start(); self.assertTrue(attempted.wait(1))
            with sqlite3.connect(q.path(), timeout=.05) as probe:
                with self.assertRaises(sqlite3.OperationalError):
                    probe.execute('BEGIN IMMEDIATE')
            return original(*args, **kwargs)
        with patch.object(m, 'event', side_effect=while_reserved):
            m.issue(self.db, 1, self.request(), USER)
        thread.join(4)
        self.assertFalse(thread.is_alive())
        self.assertFalse(failures)
        self.assertEqual(observed, [1])
        with connection() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM material_holds WHERE lot_id=?', (lot,)).fetchone()[0], 0)
