import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.manufacturing import recovery

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name)
        self.sources={n:self.root/(n+'.db') for n in recovery.NAMES}; self.backups=self.root/'backups'
        self.connections=[]
        for name,path in self.sources.items():
            c=sqlite3.connect(path); self.connections.append(c)
            c.execute('PRAGMA journal_mode=WAL'); c.execute('PRAGMA wal_autocheckpoint=0')
            c.executescript('CREATE TABLE records(id INTEGER PRIMARY KEY AUTOINCREMENT,value TEXT,payload BLOB); CREATE TABLE parents(id INTEGER PRIMARY KEY); CREATE TABLE children(id INTEGER PRIMARY KEY,parent_id INTEGER REFERENCES parents(id));')
            c.execute('INSERT INTO records(value,payload) VALUES(?,?)',('合成-'+name,b'\x00\xff')); c.execute('INSERT INTO parents VALUES(1)'); c.execute('INSERT INTO children VALUES(1,1)'); c.commit()
    def tearDown(self):
        for c in self.connections: c.close()
        self.temp.cleanup()
    def backup(self):return recovery.make_backup(self.sources,self.backups,{'git_revision':'synthetic'},timeout=2)
    def write_manifest(self,bundle,change):
        p=bundle/'manifest.json';m=json.loads(p.read_text());change(m);p.write_text(json.dumps(m));return m
    def test_wal_snapshot_complete_and_clone_every_row_schema_sequence(self):
        self.assertGreater(Path(str(self.sources['erp'])+'-wal').stat().st_size,0)
        bundle=self.backup();m=recovery.verify_bundle(bundle)
        self.assertEqual(m['warnings'],0);self.assertEqual(m['consistency'],'coordinated_write_reservations')
        target=self.root/'clones'/'one';r=recovery.restore_clone(bundle,target)
        self.assertEqual(r['status'],'verified');self.assertEqual(len(recovery.summaries(self.backups)[0]['drills']),1)
        for n in recovery.NAMES:
            self.assertEqual(recovery.inventory(self.sources[n]),recovery.inventory(target/(n+'.db')))
            self.assertEqual((bundle/(n+'.db')).stat().st_mode&0o777,0o600)
            self.assertEqual((target/(n+'.db')).stat().st_mode&0o777,0o600)
        self.assertEqual(bundle.stat().st_mode&0o777,0o700)
        self.assertEqual((bundle/'manifest.json').stat().st_mode&0o777,0o600)
        self.assertEqual((target/'recovery-receipt.json').stat().st_mode&0o777,0o600)
    def test_existing_foreign_key_anomaly_preserved_not_silently_repaired(self):
        self.connections[1].execute('INSERT INTO children VALUES(2,999)');self.connections[1].commit()
        bundle=self.backup();m=recovery.verify_bundle(bundle);self.assertEqual(m['warnings'],1)
        finding=recovery.summaries(self.backups)[0]['databases'][1]['foreign_key_findings'][0]
        self.assertEqual(finding,{'table':'children','record_id':2,'referenced_table':'parents','columns':['parent_id']})
        r=recovery.restore_clone(bundle,self.root/'warn-clone');self.assertEqual(r['status'],'verified_with_warnings')
        self.assertEqual(recovery.inventory(self.root/'warn-clone/wms.db')['foreign_key_violations'],[['children',2,'parents',0]])
        self.write_manifest(bundle,lambda m:m.update(warnings=0))
        with self.assertRaises(recovery.RecoveryError):recovery.verify_bundle(bundle)
    def test_all_sources_required_no_duplicate_or_symbolic_source(self):
        for sources in [dict(erp=self.sources['erp']),self.sources|{'wms':self.sources['erp']}]:
            with self.assertRaises(recovery.RecoveryError):recovery.make_backup(sources,self.backups)
        link=self.root/'linked.db';link.symlink_to(self.sources['wms'])
        with self.assertRaises(recovery.RecoveryError):recovery.make_backup(self.sources|{'wms':link},self.backups)
        self.assertFalse(self.backups.exists())
    def test_corruption_and_path_traversal_cannot_restore(self):
        bundle=self.backup();p=bundle/'erp.db';data=p.read_bytes();p.write_bytes(data+b'changed')
        with self.assertRaises(recovery.RecoveryError):recovery.restore_clone(bundle,self.root/'bad-clone')
        self.assertFalse((self.root/'bad-clone').exists());self.assertEqual(recovery.summaries(self.backups)[0]['status'],'invalid')
        p.write_bytes(data)
        self.write_manifest(bundle,lambda m:m['databases'][0].update(filename='../erp.db'))
        with self.assertRaises(recovery.RecoveryError):recovery.verify_bundle(bundle)
    def test_manifest_logical_counts_and_complete_set_verified(self):
        bundle=self.backup();original=(bundle/'manifest.json').read_text()
        self.write_manifest(bundle,lambda m:m['databases'][0]['snapshot']['tables']['records'].update(rows=999))
        with self.assertRaises(recovery.RecoveryError):recovery.verify_bundle(bundle)
        (bundle/'manifest.json').write_text(original)
        self.write_manifest(bundle,lambda m:m['databases'].pop())
        with self.assertRaises(recovery.RecoveryError):recovery.verify_bundle(bundle)
    def test_restore_never_overwrites_existing_or_changes_parent_permissions(self):
        bundle=self.backup();target=self.root/'existing';target.mkdir();p=target/'erp.db';p.write_bytes(b'human-entered')
        with self.assertRaises(recovery.RecoveryError):recovery.restore_clone(bundle,target)
        self.assertEqual(p.read_bytes(),b'human-entered')
        empty=self.root/'empty';empty.mkdir()
        with self.assertRaises(recovery.RecoveryError):recovery.restore_clone(bundle,empty)
        link=self.root/'link';link.symlink_to(target,target_is_directory=True)
        with self.assertRaises(recovery.RecoveryError):recovery.restore_clone(bundle,link)
        os.chmod(self.root,0o755);recovery.restore_clone(bundle,self.root/'new-clone');self.assertEqual(self.root.stat().st_mode&0o777,0o755)
        with self.assertRaises(recovery.RecoveryError):recovery.restore_clone(bundle,bundle/'nested')
    def test_all_three_sources_locked_before_copy_then_unlocked(self):
        original=recovery.inventory;checked=[]
        def inspect(path,*args):
            if not checked:
                for source in self.sources.values():
                    c=sqlite3.connect(source,timeout=.01)
                    try:
                        with self.assertRaises(sqlite3.OperationalError):c.execute("INSERT INTO records(value) VALUES('concurrent')")
                    finally:c.close()
                checked.append(True)
            return original(path,*args)
        with patch.object(recovery,'inventory',side_effect=inspect):bundle=self.backup()
        for c in self.connections:
            c.execute("INSERT INTO records(value) VALUES('after-backup')");c.commit()
        m=recovery.verify_bundle(bundle)
        self.assertTrue(checked);self.assertTrue(all(d['snapshot']['tables']['records']['rows']==1 for d in m['databases']))

    def test_reversed_source_mapping_reserves_in_erp_wms_manufacturing_order(self):
        connect = sqlite3.connect
        reserved = []
        def observe(path, *args, **kwargs):
            if str(path).endswith('?mode=rw'):
                reserved.append(str(path))
            return connect(path, *args, **kwargs)
        with patch.object(recovery.sqlite3, 'connect', side_effect=observe):
            bundle = recovery.make_backup(dict(reversed(list(self.sources.items()))), self.backups, timeout=2)
        self.assertEqual(reserved, [self.sources[n].resolve().as_uri()+'?mode=rw' for n in recovery.NAMES])
        self.assertEqual(recovery.verify_bundle(bundle)['warnings'], 0)
    def test_lock_failure_or_timeout_cleans_staging_and_releases_earlier_locks(self):
        self.connections[1].execute('BEGIN IMMEDIATE')
        with self.assertRaises(sqlite3.OperationalError):recovery.make_backup(self.sources,self.backups,timeout=.01)
        self.connections[1].rollback()
        self.assertEqual(list(self.backups.iterdir()),[])
        self.connections[0].execute("INSERT INTO records(value) VALUES('unlocked')");self.connections[0].commit()
        with self.assertRaises(recovery.RecoveryError):recovery.make_backup(self.sources,self.backups,timeout=0)
        self.assertEqual(list(self.backups.iterdir()),[])
    def test_symbolic_backup_file_or_root_rejected(self):
        bundle=self.backup();p=bundle/'wms.db';p.unlink();p.symlink_to(self.sources['wms'])
        with self.assertRaises(recovery.RecoveryError):recovery.verify_bundle(bundle)
        linked=self.root/'linked-backups';linked.symlink_to(self.backups,target_is_directory=True)
        with self.assertRaises(recovery.RecoveryError):recovery.summaries(linked)
    def test_manufacturing_route_and_event_snapshots_survive_restore(self):
        c=self.connections[2]
        c.executescript('CREATE TABLE units(id TEXT PRIMARY KEY,revision INTEGER); CREATE TABLE events(id INTEGER PRIMARY KEY,unit_id TEXT,payload TEXT); CREATE TABLE unit_routes(id INTEGER PRIMARY KEY,unit_id TEXT,snapshot TEXT);')
        route={'version_label':'SYNTHETIC-A','content_sha256':'test','content':{'bom_version':'TEST-A','steps':[{'id':'step1','equipment_ids':['SZ-PROD-001'],'process_id':'H-SOP-01'}]}}
        c.execute('INSERT INTO units VALUES(?,?)',('TEST-RECOVERY-1',3));c.execute('INSERT INTO unit_routes VALUES(?,?,?)',(1,'TEST-RECOVERY-1',json.dumps(route)))
        c.execute('INSERT INTO events VALUES(?,?,?)',(1,'TEST-RECOVERY-1',json.dumps({'result':'fail','route_reference':{'step_id':'step1'}})));c.commit()
        bundle=self.backup();target=self.root/'route-clone';recovery.restore_clone(bundle,target)
        with sqlite3.connect(target/'manufacturing.db') as restored:
            self.assertEqual(json.loads(restored.execute('select snapshot from unit_routes').fetchone()[0]),route)
            self.assertEqual(json.loads(restored.execute('select payload from events').fetchone()[0])['result'],'fail')
    def test_actual_manufacturing_api_reads_identical_restored_route_and_failure(self):
        from test_manufacturing_routes import ProductRouteTests
        fixture=ProductRouteTests();fixture.setUp()
        try:
            version=fixture.approved();response,_=fixture.bind(fixture.unit('TEST-RESTORED-UNIT'),version)
            response,_=fixture.event(response.json());response,_=fixture.event(response.json(),index=1,result='fail',measured=20)
            before=fixture.client.get('/m/units/TEST-RESTORED-UNIT').json()
            source=Path(os.environ['HM_MANUFACTURING_DB'])
            bundle=recovery.make_backup(self.sources|{'manufacturing':source},self.backups)
            target=self.root/'actual-api-clone';recovery.restore_clone(bundle,target)
            with patch.dict(os.environ,HM_MANUFACTURING_DB=str(target/'manufacturing.db')):
                response=fixture.client.get('/m/units/TEST-RESTORED-UNIT')
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.json(),before)
                self.assertEqual(response.json()['status'],'held')
                self.assertFalse(response.json()['route']['completed'])
        finally:fixture.tearDown()
    def test_admin_summary_authentication_allowlist_and_no_raw_record_or_paths(self):
        from app.deps_wms_auth import get_current_wms_user
        from app.routers.manufacturing_recovery import router
        bundle=self.backup();recovery.restore_clone(bundle,self.root/'api-clone')
        app=FastAPI();app.include_router(router,prefix='/m');client=TestClient(app)
        self.assertEqual(client.get('/m/recovery').status_code,401)
        user=SimpleNamespace(is_admin=False)
        app.dependency_overrides[get_current_wms_user]=lambda:user
        self.assertEqual(client.get('/m/recovery').status_code,403)
        user.is_admin=True
        with patch.dict(os.environ,HM_BACKUP_ROOT=str(self.backups)):
            response=client.get('/m/recovery');self.assertEqual(response.status_code,200,response.text)
            body=response.json();self.assertEqual(body['backups'][0]['status'],'verified')
            self.assertEqual(len(body['backups'][0]['drills']),1)
            self.assertNotIn(str(self.root),response.text);self.assertNotIn('payload',response.text);self.assertNotIn('snapshot',response.text)
            self.assertFalse(body['production_restore_supported']);self.assertFalse(body['scheduled'])
        self.assertEqual(client.post('/m/recovery').status_code,405)
        self.assertEqual(client.get('/m/recovery/download').status_code,404)
    def test_bad_drill_receipt_cannot_claim_restore_or_invalidate_good_data_backup(self):
        bundle=self.backup();recovery.restore_clone(bundle,self.root/'receipt-clone')
        record=next((bundle/'drills').glob('*.json'));r=json.loads(record.read_text());r['database_sha256']['wms']='wrong';record.write_text(json.dumps(r))
        result=recovery.summaries(self.backups)[0]
        self.assertEqual(result['status'],'verified');self.assertEqual(result['drills'],[]);self.assertEqual(result['drill_errors'],1)
        record.write_text('[]');self.assertEqual(recovery.summaries(self.backups)[0]['drill_errors'],1)

if __name__=='__main__':unittest.main()
