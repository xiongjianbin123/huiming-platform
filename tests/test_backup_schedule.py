import json
import os
import sys
from pathlib import Path
from threading import Event, Thread
import unittest
from unittest.mock import patch
from datetime import timedelta
from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.manufacturing.backup_schedule import BackupSchedule,configured,clock,stamp
from app.manufacturing import recovery
import test_data_recovery as fixtures

class BackupScheduleTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.RecoveryTests();self.f.setUp();self.worker=self.new()
    def tearDown(self):self.worker.stop();self.f.tearDown()
    def new(self,**changes):return BackupSchedule(self.f.sources,self.f.backups,grace=0,identity=lambda:{'git_revision':'synthetic'},**changes)
    def bundles(self):return list(self.f.backups.glob('[0-9]*'))
    def test_actual_coordinated_backup_and_clone_preserve_all_three_databases(self):
        before={n:recovery.inventory(p) for n,p in self.f.sources.items()};self.worker.tick()
        self.assertEqual(self.worker.view['phase'],'waiting');self.assertEqual(len(self.bundles()),1)
        bundle=self.bundles()[0];manifest=recovery.verify_bundle(bundle)
        self.assertEqual(manifest['identity']['trigger'],'automatic_local_schedule')
        target=self.f.root/'scheduled-clone';recovery.restore_clone(bundle,target)
        for n,p in self.f.sources.items():self.assertEqual(before[n],recovery.inventory(p));self.assertEqual(before[n],recovery.inventory(target/(n+'.db')))
        self.assertEqual((self.f.backups/'.schedule-state.json').stat().st_mode&0o777,0o600)
        self.assertEqual(len(list((self.f.backups/'.scheduled-runs').glob('*.json'))),1)
        self.assertNotIn(str(self.f.root),json.dumps(self.worker.status()))
    def test_restart_uses_verified_bundle_and_does_not_duplicate_fresh_backup(self):
        self.worker.tick();other=self.new();other.tick();self.assertEqual(len(self.bundles()),1)
        self.assertEqual(other.view['last_bundle_id'],self.worker.view['last_bundle_id']);self.assertGreater(stamp(other.view['next_due_at']),clock())
    def test_next_cycle_retains_every_original_bundle(self):
        self.worker.tick();first=self.bundles()[0];other=self.new(interval=0);other.tick()
        self.assertEqual(len(self.bundles()),2);self.assertTrue(first.exists());recovery.verify_bundle(first)
    def test_lock_failure_is_recorded_and_retried_without_claiming_success(self):
        self.f.connections[1].execute('BEGIN IMMEDIATE');original=recovery.make_backup
        with patch.object(recovery,'make_backup',side_effect=lambda a,b,c:original(a,b,c,timeout=.02)):
            self.worker.tick()
        self.f.connections[1].rollback();self.assertEqual(self.worker.view['phase'],'failed');self.assertIsNone(self.worker.view['last_success_at']);self.assertEqual(self.bundles(),[])
        self.worker.tick();self.assertEqual(self.bundles(),[])
        other=self.new(retry=0);other.tick();self.assertEqual(len(self.bundles()),1)
        self.assertEqual(len(list((self.f.backups/'.scheduled-runs').glob('*.json'))),2)
    def test_failure_retry_anchor_survives_restart(self):
        with patch.object(recovery,'make_backup',side_effect=RuntimeError('PRIVATE-PATH-SECRET')):self.worker.tick()
        other=self.new();other.tick();self.assertEqual(other.view['phase'],'failed');self.assertEqual(self.bundles(),[])
        self.assertNotIn('PRIVATE-PATH',json.dumps(other.status()))
        self.assertNotIn('PRIVATE-PATH',''.join(p.read_text() for p in (self.f.backups/'.scheduled-runs').glob('*.json')))
    def test_concurrent_workers_share_lock_and_do_not_copy_twice(self):
        entered=Event();release=Event();original=recovery.make_backup;other=self.new();calls=[]
        def held(*args):calls.append(1);entered.set();release.wait(2);return original(*args)
        with patch.object(recovery,'make_backup',side_effect=held):
            thread=Thread(target=self.worker.tick);thread.start();self.assertTrue(entered.wait(1));other.tick();self.assertEqual(len(calls),1);release.set();thread.join(3);self.assertFalse(thread.is_alive())
        self.assertEqual(len(self.bundles()),1);other.publish(next_due_at=clock().isoformat());other.tick();self.assertEqual(len(self.bundles()),1)
    def test_corrupted_success_bundle_cannot_delay_new_good_backup(self):
        self.worker.tick();first=self.bundles()[0];(first/'erp.db').write_bytes(b'PRIVATE-BROKEN')
        self.worker.tick();self.assertEqual(len(self.bundles()),2)
        self.assertNotEqual(self.worker.view['last_bundle_id'],first.name);self.assertTrue(first.exists());recovery.verify_bundle(self.f.backups/self.worker.view['last_bundle_id'])
    def test_symbolic_scheduler_record_or_root_never_touches_link_target(self):
        self.f.backups.mkdir();target=self.f.root/'human.txt';target.write_text('human');(self.f.backups/'.schedule-state.json').symlink_to(target)
        self.worker.tick();self.assertEqual(target.read_text(),'human');self.assertEqual(self.bundles(),[]);self.assertEqual(self.worker.view['phase'],'failed')
        alias=self.f.root/'alias';alias.symlink_to(self.f.backups,target_is_directory=True);other=BackupSchedule(self.f.sources,alias,grace=0);other.tick();self.assertEqual(target.read_text(),'human');self.assertEqual(other.view['phase'],'failed')
    def test_invalid_or_other_scope_success_state_cannot_hide_need_for_backup(self):
        recovery.private_directory(self.f.backups);(self.f.backups/'.schedule-state.json').write_text(json.dumps({'schema_version':1,'source_key':'other','phase':'succeeded','last_bundle_id':'../../PRIVATE'}))
        self.worker.tick();self.assertEqual(len(self.bundles()),1)
        (self.f.backups/'.schedule-state.json').write_text(json.dumps({'schema_version':1,'source_key':'other'}));self.worker.tick();self.assertEqual(len(self.bundles()),2)
    def test_disabled_and_custom_range_without_separate_root_never_write(self):
        disabled=self.new(enabled=False);disabled.tick();self.assertFalse(self.f.backups.exists())
        with patch.dict(os.environ,{},clear=True):
            worker=configured();self.assertFalse(worker.enabled);self.assertIn('独立数据范围',worker.reason)
        with patch.dict(os.environ,{'HM_BACKUP_ROOT':str(self.f.backups),'HM_AUTO_BACKUP_INTERVAL_SECONDS':'1'},clear=True):
            worker=configured();self.assertFalse(worker.enabled);self.assertIn('间隔',worker.reason)
    def test_stopping_during_startup_grace_interrupts_wait_and_creates_no_bundle(self):
        worker=BackupSchedule(self.f.sources,self.f.backups,grace=100);worker.start();self.assertTrue(worker.status()['running']);worker.stop();self.assertFalse(worker.status()['running']);self.assertFalse(self.f.backups.exists())
    def test_router_lifespan_runs_worker_and_api_is_admin_only_no_store(self):
        from app.deps_wms_auth import get_current_wms_user
        from app.routers import manufacturing_recovery as router
        worker=BackupSchedule(self.f.sources,self.f.backups,grace=100)
        app=FastAPI();app.include_router(router.router,prefix='/m');user=SimpleNamespace(is_admin=True);app.dependency_overrides[get_current_wms_user]=lambda:user
        with patch('app.manufacturing.backup_schedule.configured',return_value=worker):
            with TestClient(app) as client:
                live=client.get('/m/recovery/schedule');self.assertEqual(live.status_code,200);self.assertTrue(live.json()['running']);self.assertEqual(live.headers['Cache-Control'],'no-store')
                r=client.get('/m/recovery');self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()['scheduled']);self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertNotIn(str(self.f.root),r.text)
                user.is_admin=False;self.assertEqual(client.get('/m/recovery').status_code,403);self.assertEqual(client.get('/m/recovery/schedule').status_code,403)
                app.dependency_overrides.clear();self.assertEqual(client.get('/m/recovery').status_code,401);self.assertEqual(client.get('/m/recovery/schedule').status_code,401)
            self.assertFalse(worker.status()['running']);self.assertFalse(self.f.backups.exists())

    def test_cached_bundle_cannot_be_replaced_by_a_symlink_with_same_inode(self):
        self.worker.tick();first=self.bundles()[0];path=first/'erp.db';original=self.f.root/'preserved-original-copy.db';path.rename(original);path.symlink_to(original)
        self.worker.tick();self.assertEqual(len(self.bundles()),2);self.assertTrue(path.is_symlink());self.assertTrue(original.exists());self.assertNotEqual(self.worker.view['last_bundle_id'],first.name)
