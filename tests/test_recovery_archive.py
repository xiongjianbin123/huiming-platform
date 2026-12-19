"""Full archive traversal on isolated real three-database bundles."""
import unittest
import json
from unittest.mock import patch
from types import SimpleNamespace
from fastapi import FastAPI
from fastapi.testclient import TestClient
import test_data_recovery as fixtures
from app.manufacturing import recovery
from app.manufacturing.backup_schedule import BackupSchedule


class RecoveryArchiveTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.RecoveryTests()
        self.f.setUp()

    def tearDown(self):
        self.f.tearDown()

    def create_archive(self, count=13):
        self.created = []
        for _ in range(count):
            self.created.append(self.f.backup())
        return recovery.backup_paths(self.f.backups)

    def test_all_bundles_reachable_without_checking_whole_archive_each_page(self):
        before = {n:recovery.inventory(p) for n,p in self.f.sources.items()}
        paths = self.create_archive()
        original = recovery.verify_bundle
        with patch.object(recovery, 'verify_bundle', wraps=original) as verify:
            first = recovery.summary_page(self.f.backups)
            self.assertEqual(verify.call_count, 10)
            verify.reset_mock()
            tail = recovery.summary_page(self.f.backups, page=2)
            self.assertEqual(verify.call_count, 4)  # three visible plus the global latest
        self.assertEqual(first['total'], 13)
        self.assertEqual(first['latest_backup']['id'], self.created[-1].name)
        self.assertEqual([b['id'] for b in first['backups']+tail['backups']], [p.name for p in paths])
        self.assertTrue(all(b['status']=='verified' for b in first['backups']+tail['backups']))
        self.assertEqual(tail['latest_backup']['id'], first['latest_backup']['id'])
        self.assertNotEqual(tail['backups'][0]['id'], tail['latest_backup']['id'])
        outside = recovery.summary_page(self.f.backups, page=3)
        self.assertEqual(outside['backups'], [])
        self.assertEqual(outside['total'], 13)
        self.assertEqual(outside['latest_backup']['id'], paths[0].name)
        self.assertEqual({n:recovery.inventory(p) for n,p in self.f.sources.items()}, before)
        self.assertEqual(recovery.backup_paths(self.f.backups), paths)

    def test_old_invalid_bundle_is_retained_visible_and_cannot_claim_success(self):
        paths = self.create_archive()
        old = paths[-1]
        (old/'erp.db').write_bytes(b'fixture-only broken old copy')
        tail = recovery.summary_page(self.f.backups, page=2)
        self.assertEqual(tail['total'], 13)
        invalid = next(b for b in tail['backups'] if b['id']==old.name)
        self.assertEqual(invalid['status'], 'invalid')
        self.assertNotIn('databases', invalid)
        self.assertNotIn(str(self.f.root), str(invalid))
        self.assertTrue(old.exists())
        self.assertEqual(tail['latest_backup']['status'], 'verified')
        self.assertEqual(len(recovery.backup_paths(self.f.backups)), 13)

    def test_unreadable_creation_timestamp_does_not_hide_the_archive(self):
        self.f.backups.mkdir()
        path = self.f.backups/'20261012T000000Z-123456abcdef'
        path.mkdir()
        for value in ('9999-12-31T23:59:59-23:59', [], None, 'not-a-time'):
            (path/'manifest.json').write_text(json.dumps({'id':path.name,'created_at':value}))
            report = recovery.summary_page(self.f.backups)
            self.assertEqual(report['total'],1)
            self.assertEqual(report['backups'][0]['status'],'invalid')
            self.assertEqual(report['latest_backup']['status'],'invalid')
            self.assertTrue(path.exists())

    def test_empty_invalid_scope_and_registered_api_pagination_authorization(self):
        self.assertEqual(recovery.summary_page(self.f.backups)['total'], 0)
        self.assertIsNone(recovery.summary_page(self.f.backups)['latest_backup'])
        for page, size in ((0,10),(True,10),(1,26),(1,0),(1,True)):
            with self.assertRaises(recovery.RecoveryError):
                recovery.summary_page(self.f.backups,page,size)
        paths = self.create_archive(12)
        recovery.restore_clone(paths[-1], self.f.root/'oldest-clone')
        from app.routers import manufacturing_recovery
        from app.deps_wms_auth import get_current_wms_user
        worker = BackupSchedule(self.f.sources,self.f.backups,enabled=False)
        app = FastAPI()
        app.include_router(manufacturing_recovery.router,prefix='/m')
        user = SimpleNamespace(is_admin=True)
        app.dependency_overrides[get_current_wms_user] = lambda:user
        with patch('app.manufacturing.backup_schedule.configured',return_value=worker), patch.object(recovery,'backup_root',return_value=self.f.backups):
            with TestClient(app) as client:
                result = client.get('/m/recovery?page=2&page_size=10')
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.headers['Cache-Control'],'no-store')
                report=result.json()
                self.assertEqual((report['page'],report['page_size'],report['total']),(2,10,12))
                self.assertEqual([b['id'] for b in report['backups']],[p.name for p in paths[10:]])
                self.assertEqual(len(report['backups'][-1]['drills']),1)
                self.assertEqual(report['latest_backup']['id'],paths[0].name)
                self.assertNotIn(str(self.f.root), result.text)
                for query in ('page=0','page_size=26','page=x'):
                    r=client.get('/m/recovery?'+query)
                    self.assertEqual(r.status_code,422)
                    self.assertEqual(r.headers['Cache-Control'],'no-store')
                user.is_admin=False
                self.assertEqual(client.get('/m/recovery?page=2').status_code,403)
                app.dependency_overrides.clear()
                self.assertEqual(client.get('/m/recovery?page=2').status_code,401)


if __name__=='__main__':
    unittest.main()
