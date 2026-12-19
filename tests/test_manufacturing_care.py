import unittest
from datetime import date, timedelta
from uuid import uuid4

import test_manufacturing as manufacturing_fixture
from app.routers import manufacturing_care


class EquipmentCareTests(unittest.TestCase):
    tearDown = manufacturing_fixture.ManufacturingTests.tearDown
    def setUp(self):
        manufacturing_fixture.ManufacturingTests.setUp(self)
        self.app.include_router(manufacturing_care.router, prefix='/m')

    def task(self, kind='calibration'):
        payload = {'request_id': str(uuid4()), 'equipment_id': 'SZ-INSP-046', 'kind': kind, 'title': '校准验收测试', 'owner': '测试负责人', 'due_date': date.today().isoformat(), 'evidence': '测试数据库中的任务依据'}
        response = self.client.post('/m/care', json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json(), payload

    def action(self, task, action, **fields):
        payload = {'request_id': str(uuid4()), 'revision': task['revision'], 'action': action, 'evidence': '测试数据库中的操作证据'} | fields
        return self.client.post(f"/m/care/{task['id']}/actions", json=payload)

    def certificate(self, expired=False):
        return {'certificate': 'TEST-CERT-001', 'valid_from': (date.today()-timedelta(days=30)).isoformat(), 'valid_until': (date.today()+timedelta(days=-1 if expired else 30)).isoformat()}

    def test_calibration_requires_certificate_and_review(self):
        task, _ = self.task()
        self.assertEqual(self.action(task, 'approve').status_code, 409)
        task = self.action(task, 'start').json()
        self.assertEqual(self.action(task, 'submit').status_code, 422)
        task = self.action(task, 'submit', **self.certificate()).json()
        self.assertEqual(self.client.get('/m/care').json()['calibration'], {})
        self.user.is_admin = False
        self.assertEqual(self.action(task, 'approve').status_code, 403)
        self.user.is_admin = True
        self.user.username = 'independent-reviewer'
        reviewed = self.action(task, 'approve').json()
        self.assertEqual(reviewed['status'], 'closed')
        self.assertEqual(len(reviewed['events']), 3)
        approved = self.client.get('/m/care').json()['calibration']['SZ-INSP-046']
        self.assertEqual(approved['status'], 'valid')
        self.assertEqual(approved['certificate'], 'TEST-CERT-001')

    def test_rejection_retains_certificate_and_expired_is_visible(self):
        task, _ = self.task()
        task = self.action(task, 'start').json()
        task = self.action(task, 'submit', **self.certificate(expired=True)).json()
        task = self.action(task, 'reject').json()
        self.assertEqual(task['status'], 'in_progress')
        self.assertEqual(self.client.get('/m/care').json()['calibration'], {})
        task = self.action(task, 'submit', **self.certificate(expired=True)).json()
        self.user.username = 'independent-reviewer'
        task = self.action(task, 'approve').json()
        self.assertEqual(len(task['events']), 5)
        self.assertEqual(self.client.get('/m/care').json()['calibration']['SZ-INSP-046']['status'], 'expired')

    def test_care_idempotency_reference_and_concurrency(self):
        task, payload = self.task()
        self.assertEqual(self.client.post('/m/care', json=payload).json()['id'], task['id'])
        self.assertEqual(self.client.post('/m/care', json=payload | {'owner': '其他人'}).status_code, 409)
        self.assertEqual(self.client.post('/m/care', json=payload | {'request_id': str(uuid4()), 'equipment_id': 'UNKNOWN'}).status_code, 422)
        event = {'request_id': str(uuid4()), 'revision': 0, 'action': 'start', 'evidence': '测试开始执行记录'}
        url = f"/m/care/{task['id']}/actions"
        self.assertEqual(self.client.post(url, json=event).status_code, 200)
        self.assertEqual(self.client.post(url, json=event).status_code, 200)
        self.assertEqual(len(self.client.get(f"/m/care/{task['id']}").json()['events']), 1)
        self.assertEqual(self.client.post(url, json=event | {'request_id': str(uuid4())}).status_code, 409)

    def test_care_private_endpoints_and_invalid_dates(self):
        task, _ = self.task()
        task = self.action(task, 'start').json()
        cert = self.certificate() | {'valid_from': (date.today()+timedelta(days=2)).isoformat()}
        self.assertEqual(self.action(task, 'submit', **cert).status_code, 422)
        self.app.dependency_overrides.clear()
        self.assertEqual(self.client.get('/m/care').status_code, 401)
        self.assertEqual(self.client.get(f"/m/care/{task['id']}").status_code, 401)
