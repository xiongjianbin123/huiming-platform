import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.deps_wms_auth import get_current_wms_user
from app.routers import manufacturing


class ManufacturingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous = os.environ.get('HM_MANUFACTURING_DB')
        os.environ['HM_MANUFACTURING_DB'] = str(Path(self.temp.name) / 'records.db')
        self.app = FastAPI()
        self.app.include_router(manufacturing.router, prefix='/m')
        self.user = SimpleNamespace(username='test-engineer', is_admin=True)
        self.app.dependency_overrides[get_current_wms_user] = lambda: self.user
        self.client = TestClient(self.app)

    def tearDown(self):
        if self.previous is None:
            os.environ.pop('HM_MANUFACTURING_DB', None)
        else:
            os.environ['HM_MANUFACTURING_DB'] = self.previous
        self.temp.cleanup()

    def create(self, serial='TEST-001'):
        r = self.client.post('/m/units', json={'serial': serial, 'product_id': 'XQ-FHZD-01', 'lot': 'TEST-LOT', 'order_ref': 'TEST-ORDER'})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def event(self, revision, result, **changes):
        data = {'request_id': str(uuid4()), 'revision': revision, 'kind': 'inspection', 'title': '耐压检验', 'equipment_id': 'SZ-INSP-046', 'process_id': '', 'evidence': '独立验收数据库中的测试记录', 'result': result, 'inspection_scope': 'individual'}
        data.update(changes)
        return data

    def test_private_endpoints_need_login_and_public_catalog_has_no_commercial_fields(self):
        self.app.dependency_overrides.clear()
        for path in ['/m/overview', '/m/units', '/m/issues', '/m/audit']:
            self.assertEqual(self.client.get(path).status_code, 401)
        r = self.client.get('/m/catalog')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()['equipment']), 76)
        for e in r.json()['equipment']:
            self.assertFalse({'vendor', 'purchaseTime', 'ownership', 'batch', 'note'} & set(e))

    def test_product_identity_and_reference_integrity(self):
        self.create()
        self.assertEqual(self.client.post('/m/units', json={'serial': 'TEST-001', 'product_id': 'XQ-FHZD-01', 'lot': 'x'}).status_code, 409)
        self.assertEqual(self.client.post('/m/units', json={'serial': 'TEST-002', 'product_id': 'UNKNOWN', 'lot': 'x'}).status_code, 422)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(0, 'pass', equipment_id='NOT-REGISTERED')).status_code, 422)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(0, 'pass', process_id='NOT-REGISTERED')).status_code, 422)

    def test_measurements_cannot_report_pass_outside_limits(self):
        self.create()
        for fields in [dict(measured=20, lower=0, upper=10, unit='V'), dict(measured=3, lower=10, upper=0, unit='V'), dict(measured=3), dict(occurred_at='2999-01-01T00:00:00Z')]:
            r = self.client.post('/m/units/TEST-001/events', json=self.event(0, 'pass', **fields))
            self.assertEqual(r.status_code, 422, r.text)
        self.assertEqual(self.client.get('/m/units/TEST-001').json()['events'], [])

    def test_idempotency_and_optimistic_concurrency_preserve_history(self):
        self.create()
        payload = self.event(0, 'fail')
        first = self.client.post('/m/units/TEST-001/events', json=payload)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=payload).status_code, 201)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(0, 'pass')).status_code, 409)
        changed = payload | {'evidence': '不同内容不得重用同一提交编号'}
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=changed).status_code, 409)
        self.assertEqual(len(self.client.get('/m/units/TEST-001').json()['events']), 1)

    def test_failure_retest_and_review_are_separate_and_audited(self):
        self.create()
        failed = self.client.post('/m/units/TEST-001/events', json=self.event(0, 'fail')).json()
        issue = failed['issues'][0]
        action = {'revision': 0, 'action': 'resolve', 'owner': '测试负责人', 'evidence': '已完成复检与记录核验'}
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions", json=action).status_code, 409)
        action['action'] = 'start'
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions", json=action).status_code, 200)
        wrong = self.client.post('/m/units/TEST-001/events', json=self.event(1, 'pass', title='另一检验项目')).json()
        action.update(action='resolve', revision=1)
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions", json=action).status_code, 409)
        retest = self.client.post('/m/units/TEST-001/events', json=self.event(wrong['revision'], 'pass')).json()
        self.assertEqual(retest['status'], 'held')
        self.user.is_admin = False
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions", json=action).status_code, 403)
        self.user.is_admin = True
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions", json=action).status_code, 200)
        detail = self.client.get('/m/units/TEST-001').json()
        self.assertEqual(detail['status'], 'reviewed')
        self.assertEqual(detail['events'][0]['payload']['result'], 'fail')
        self.assertEqual(len(detail['events']), 3)
        self.assertEqual(len(self.client.get('/m/audit').json()), 6)
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions", json=action | {'revision': 2}).status_code, 409)

    def test_old_pass_and_different_inspection_scope_cannot_close_new_failure(self):
        self.create()
        failed = self.client.post('/m/units/TEST-001/events', json=self.event(0, 'fail')).json()
        issue = failed['issues'][0]
        action = {'revision': 0, 'action': 'start', 'owner': '审核员', 'evidence': '调查并核验发生时间'}
        self.client.post(f"/m/issues/{issue['id']}/actions", json=action)
        old = self.client.post('/m/units/TEST-001/events', json=self.event(1, 'pass', occurred_at='2020-01-01T00:00:00Z'))
        self.assertEqual(old.status_code, 201)
        action.update(action='resolve', revision=1)
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions", json=action).status_code, 409)
        different = self.client.post('/m/units/TEST-001/events', json=self.event(2, 'pass', inspection_scope='type'))
        self.assertEqual(different.status_code, 201)
        self.assertEqual(self.client.post(f"/m/issues/{issue['id']}/actions", json=action).status_code, 409)
        self.assertEqual(self.client.get('/m/units/TEST-001').json()['status'], 'held')

    def test_inspection_scope_is_required_and_cannot_be_added_to_process(self):
        self.create()
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(0, 'pass', inspection_scope=None)).status_code, 422)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(0, None, kind='process')).status_code, 422)


if __name__ == '__main__':
    unittest.main()
