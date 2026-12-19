import json
import unittest
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import test_manufacturing as unit_fixture
import test_manufacturing_care as care_fixture
from app.manufacturing.store import connection


class InspectionCalibrationTests(unittest.TestCase):
    setUp = care_fixture.EquipmentCareTests.setUp
    tearDown = care_fixture.EquipmentCareTests.tearDown
    task = care_fixture.EquipmentCareTests.task
    action = care_fixture.EquipmentCareTests.action
    certificate = care_fixture.EquipmentCareTests.certificate
    create = unit_fixture.ManufacturingTests.create

    def approved(self, certificate='TEST-CERT-001', expired=False):
        task, _ = self.task()
        task = self.action(task, 'start').json()
        task = self.action(task, 'submit', **(self.certificate(expired=expired) | {'certificate': certificate})).json()
        pending = task
        original = self.user.username
        self.user.username = 'independent-calibration-reviewer' if original != 'independent-calibration-reviewer' else 'second-calibration-reviewer'
        task = self.action(task, 'approve').json()
        self.user.username = original
        return task['events'][-1]['id'], pending

    def event(self, approval, revision=0, **fields):
        return {'request_id': str(uuid4()), 'revision': revision, 'kind': 'inspection', 'title': '测试仪器检验', 'equipment_id': 'SZ-INSP-046', 'evidence': '隔离测试仪器及证书关联依据', 'result': 'pass', 'inspection_scope': 'individual', 'occurred_at': (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(), 'calibration_approval_id': approval} | fields

    def test_auth_unreviewed_wrong_instrument_and_dates(self):
        self.create()
        task, _ = self.task(); task = self.action(task, 'start').json(); task = self.action(task, 'submit', **self.certificate()).json()
        self.assertEqual(self.client.get('/m/calibrations').json(), [])
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(task['events'][-1]['id'])).status_code, 409)
        approval, _ = self.approved()
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(approval, equipment_id='SZ-INSP-047')).status_code, 409)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(approval, occurred_at=None)).status_code, 422)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(approval, occurred_at=(datetime.now(timezone.utc)-timedelta(days=31)).isoformat())).status_code, 409)
        self.app.dependency_overrides.clear()
        self.assertEqual(self.client.get('/m/calibrations').status_code, 401)

    def test_certificate_snapshot_retained_and_retry_does_not_follow_latest(self):
        self.create(); approval, _ = self.approved()
        body = self.event(approval)
        response = self.client.post('/m/units/TEST-001/events', json=body)
        self.assertEqual(response.status_code, 201, response.text)
        original = response.json()['events'][0]['payload']['calibration_reference']
        self.assertEqual(original['certificate'], 'TEST-CERT-001')
        self.assertEqual(response.json()['events'][0]['payload']['calibration_reference_status'], 'reviewed_after_inspection')
        self.approved('TEST-CERT-002')
        retry = self.client.post('/m/units/TEST-001/events', json=body)
        self.assertEqual(retry.status_code, 201, retry.text)
        self.assertEqual(len(retry.json()['events']), 1)
        self.assertEqual(retry.json()['events'][0]['payload']['calibration_reference'], original)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=body | {'calibration_approval_id': None}).status_code, 409)

    def test_expired_today_certificate_can_cover_historical_inspection_and_local_date(self):
        self.create(); approval, _ = self.approved(expired=True)
        self.assertEqual(self.client.post('/m/units/TEST-001/events', json=self.event(approval)).status_code, 409)
        happened = (datetime.now(timezone.utc)-timedelta(days=2)).isoformat()
        response = self.client.post('/m/units/TEST-001/events', json=self.event(approval, occurred_at=happened))
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()['events'][0]['payload']['calibration_reference']['date_timezone'], 'Asia/Shanghai')
        approval, _ = self.approved('TODAY-BOUNDARY')
        today = date.today().isoformat()
        with connection() as db:
            submitted = db.execute("SELECT * FROM care_events WHERE id=?", (approval-1,)).fetchone()
            payload = json.loads(submitted['payload']); payload['valid_from'] = today
            db.execute('UPDATE care_events SET payload=? WHERE id=?', (json.dumps(payload), approval-1))
            db.execute('UPDATE care_events SET created_at=? WHERE id=?', ((datetime.now(timezone.utc)-timedelta(days=1)).isoformat(), approval))
        body = self.event(approval, revision=1, occurred_at=today+'T00:00:00+08:00')
        response = self.client.post('/m/units/TEST-001/events', json=body)
        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()['events'][-1]['payload']
        self.assertEqual(payload['calibration_reference']['inspected_on'], today)
        self.assertEqual(payload['calibration_reference_status'], 'linked')
