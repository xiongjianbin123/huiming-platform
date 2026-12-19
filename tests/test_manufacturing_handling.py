import json
import sqlite3
from pathlib import Path
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import test_manufacturing_trace as fixture
from app.manufacturing.store import connection
from app.deps_wms_auth import get_current_wms_user


class HandlingTests(unittest.TestCase):
    setUp=fixture.TraceTests.setUp
    tearDown=fixture.TraceTests.tearDown
    batch=fixture.TraceTests.batch

    def package(self,code='SYNTHETIC-JAR-01',quantity='4'):
        if not self.client.get('/m/materials/lots').json():self.batch()
        basis=self.client.get('/m/handling/lot/1').json()
        body={'request_id':str(uuid4()),'code':code,'lot_id':1,'lot_sha256':basis['sha256'],
              'kind':'solder_paste','label':'合成锡膏包装','quantity':quantity,'reference':'SYNTHETIC-LABEL',
              'evidence':'隔离原标签示例，不是实际材料或批准规范'}
        r=self.client.post('/m/handling/packages',json=body)
        self.assertEqual(r.status_code,201,r.text);self.assertEqual(r.headers['cache-control'],'no-store')
        return r.json(),body

    def log(self,p,operation='thaw',origin='manual',at='2025-01-01T01:00:00+00:00',end='2025-01-01T02:30:00+00:00'):
        body={'request_id':str(uuid4()),'package_revision':p['revision'],'package_sha256':p['content_sha256'],
              'operation':operation,'origin':origin,'started_at':at,'ended_at':end,'location':'合成回温位置',
              'equipment_id':'SZ-PROD-029','process_id':'H-SOP-01','temperature_c':'23.125','humidity_rh':'45',
              'reference':'SYNTHETIC-RECORD','evidence':'隔离处理示例，不作为真实作业或放行依据'}
        if origin=='import':body['external_reference']='SYNTHETIC-ORIGIN-001'
        r=self.client.post(f"/m/handling/packages/{p['id']}/records",json=body)
        self.assertEqual(r.status_code,201,r.text);return r.json(),body

    def action(self,p,record,kind='review'):
        body={'request_id':str(uuid4()),'package_revision':p['revision'],'revision':record['revision'],
              'content_sha256':record['content_sha256'],'action':kind,'reference':'SYNTHETIC-REVIEW',
              'evidence':'隔离独立核对或作废示例，不作为真实生产证明'}
        return self.client.post(f"/m/handling/records/{record['id']}/actions",json=body),body

    def test_physical_identity_normalized_unique_and_known_quantities_not_overallocated(self):
        p,body=self.package('synthetic-jar-01')
        self.assertEqual(p['code'],'SYNTHETIC-JAR-01')
        self.assertEqual(self.client.post('/m/handling/packages',json=body).json()['id'],p['id'])
        self.assertEqual(self.client.post('/m/handling/packages',json=body|{'request_id':str(uuid4())}).status_code,409)
        self.package('SYNTHETIC-JAR-02','6')
        r=self.client.post('/m/handling/packages',json=body|{'request_id':str(uuid4()),'code':'OVER-03','quantity':'0.000001'})
        self.assertEqual(r.status_code,409)
        self.package('UNKNOWN-04',None)
        self.assertEqual(self.client.get('/m/handling/packages').json()['total'],3)

    def test_actual_times_duration_and_separate_platform_date_and_catalog_snapshot(self):
        p,_=self.package();p,_=self.log(p)
        r=p['records'][0]
        self.assertEqual(r['duration_minutes'],'90.000000')
        self.assertEqual(r['fields']['started_at'],'2025-01-01T01:00:00Z')
        self.assertNotEqual(r['fields']['started_at'],r['created_at'])
        self.assertEqual(r['catalog']['equipment']['id'],'SZ-PROD-029')
        self.assertEqual(p['last_record']['status'],'pending')
        self.assertNotIn('safe',p);self.assertNotIn('remaining_minutes',p)

    def test_package_author_and_record_author_cannot_self_review_but_third_admin_can(self):
        p,_=self.package();self.user.username='record-author';p,_=self.log(p);r=p['records'][0]
        for name in ('test-engineer','record-author'):
            self.user.username=name;self.assertEqual(self.action(p,r)[0].status_code,409)
        self.user.username='independent-reviewer';response,body=self.action(p,r)
        self.assertEqual(response.status_code,200,response.text);updated=response.json()
        self.assertEqual(updated['records'][0]['status'],'reviewed')
        self.assertEqual(updated['records'][0]['actions'][0]['actor'],'independent-reviewer')
        self.assertEqual(self.client.post(f"/m/handling/records/{r['id']}/actions",json=body).status_code,200)
        self.user.username='another-admin'
        self.assertEqual(self.client.post(f"/m/handling/records/{r['id']}/actions",json=body).status_code,409)

    def test_void_keeps_original_and_last_record_does_not_fall_back(self):
        p,_=self.package();p,_=self.log(p);self.user.username='reviewer';r=p['records'][0]
        reviewed,_=self.action(p,r);p=reviewed.json();r=p['records'][0]
        response,_=self.action(p,r,'void');self.assertEqual(response.status_code,200,response.text)
        p=response.json();self.assertEqual(p['last_record']['status'],'voided')
        self.assertEqual(len(p['records'][0]['actions']),2)
        self.assertEqual(p['records'][0]['fields']['reference'],'SYNTHETIC-RECORD')

    def test_simulation_not_production_summary_and_never_reviewable(self):
        p,_=self.package();p,_=self.log(p,origin='simulation');self.user.username='reviewer'
        self.assertIsNone(p['last_record']);self.assertEqual(p['actual_records'],0)
        self.assertEqual(self.action(p,p['records'][0])[0].status_code,409)
        actual=self.client.get(f"/m/handling/packages/{p['id']}").json()
        self.assertEqual(actual['records'],[]);self.assertEqual(actual['simulation_records'],1)

    def test_current_batch_change_keeps_snapshot_but_denies_new_records_and_review(self):
        p,_=self.package();p,body=self.log(p);self.user.username='reviewer'
        with connection() as db:db.execute("UPDATE material_lots SET evidence='changed actual label basis'")
        read=self.client.get(f"/m/handling/packages/{p['id']}").json()
        self.assertFalse(read['basis_current']);self.assertFalse(read['records'][0]['basis_current'])
        self.assertEqual(self.action(read,read['records'][0])[0].status_code,409)
        self.assertEqual(self.client.post(f"/m/handling/packages/{p['id']}/records",json=body|{'request_id':str(uuid4()),'package_revision':read['revision']}).status_code,409)

    def test_old_bad_record_or_missing_action_never_yields_previous_success(self):
        p,_=self.package();p,_=self.log(p);self.user.username='reviewer';p=self.action(p,p['records'][0])[0].json()
        with connection() as db:
            db.execute("UPDATE handling_records SET payload='[]'");before=list(db.iterdump())
        r=self.client.get(f"/m/handling/packages/{p['id']}");self.assertEqual(r.status_code,503)
        self.assertEqual(r.headers['cache-control'],'no-store')
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
        self.assertFalse(self.client.get('/m/handling/packages').json()['items'][0]['readable'])

    def test_missing_review_history_is_unknown_not_reviewed(self):
        p,_=self.package();p,_=self.log(p);self.user.username='reviewer';p=self.action(p,p['records'][0])[0].json()
        with connection() as db:db.execute('DELETE FROM handling_actions')
        self.assertEqual(self.client.get(f"/m/handling/packages/{p['id']}").status_code,503)

    def test_stale_revision_replay_payload_and_duplicate_origin_protected(self):
        p,_=self.package();p,body=self.log(p,origin='import')
        self.assertEqual(self.client.post(f"/m/handling/packages/{p['id']}/records",json=body).status_code,201)
        self.assertEqual(self.client.post(f"/m/handling/packages/{p['id']}/records",json=body|{'evidence':'different evidence'}).status_code,409)
        self.assertEqual(self.client.post(f"/m/handling/packages/{p['id']}/records",json=body|{'request_id':str(uuid4())}).status_code,409)
        self.assertEqual(self.client.post(f"/m/handling/packages/{p['id']}/records",json=body|{'request_id':str(uuid4()),'package_revision':p['revision'],'started_at':'2025-01-02T01:00:00Z','ended_at':None}).status_code,409)

    def test_time_physical_values_catalog_and_private_scope_validation(self):
        p,_=self.package();p,body=self.log(p)
        for change in ({'started_at':'2025-01-01T01:00:00'},{'ended_at':'2024-01-01T01:00:00Z'},{'humidity_rh':'101'},{'temperature_c':'-274'},{'started_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()}):
            r=self.client.post(f"/m/handling/packages/{p['id']}/records",json=body|change|{'request_id':str(uuid4()),'package_revision':p['revision']})
            self.assertEqual(r.status_code,422,r.text);self.assertEqual(r.headers['cache-control'],'no-store')
        bad=self.client.post(f"/m/handling/packages/{p['id']}/records",json=body|{'request_id':str(uuid4()),'package_revision':p['revision'],'equipment_id':'NOT-IN-FACTORY'})
        self.assertEqual(bad.status_code,422)
        self.user.is_admin=False
        for path in ('/m/handling/packages','/m/handling/packages/1','/m/handling/lot/1'):
            r=self.client.get(path);self.assertEqual(r.status_code,403);self.assertEqual(r.headers['cache-control'],'no-store')
        self.app.dependency_overrides.pop(get_current_wms_user)
        self.assertEqual(self.client.get('/m/handling/packages').status_code,401)

    def test_complete_directory_and_history_paging_with_literal_search(self):
        p,body=self.package()
        for n in range(2,28):self.package(f'PKG-{n:03}',None)
        page=self.client.get('/m/handling/packages?offset=25').json()
        self.assertEqual(page['total'],27);self.assertEqual(len(page['items']),2);self.assertFalse(page['has_more'])
        self.assertEqual(self.client.get('/m/handling/packages?q=_%').json()['total'],0)
        for n in range(27):
            p,_=self.log(p,at=f'2025-01-01T01:{n:02}:00Z',end=None)
        detail=self.client.get('/m/handling/packages/1?offset=25').json()
        self.assertEqual(detail['records_total'],27);self.assertEqual(len(detail['records']),2)
        self.assertEqual(detail['records'][0]['id'],2)

    def test_same_actual_time_ambiguous_and_history_inputs_never_infer_floor_life_reset(self):
        p,_=self.package();p,_=self.log(p,operation='open',end=None)
        p,_=self.log(p,operation='reseal',end=None)
        self.assertEqual(p['last_record']['status'],'unknown');self.assertTrue(p['last_record']['same_time_records'])
        self.assertTrue(all(r['duration_minutes'] is None for r in p['records']))

    def damage(self, script):
        # Only this test's isolated SQLite file; bypass FK to simulate damaged restoration.
        with sqlite3.connect(Path(self.temp.name)/'records.db') as db:db.executescript(script)

    def test_subsecond_ordering_uses_instants_not_iso_text(self):
        p,_=self.package();p,_=self.log(p,at='2025-01-01T01:00:00Z',end=None)
        first=p['records'][0]['id']
        p,_=self.log(p,at='2025-01-01T01:00:00.500000Z',end=None)
        self.assertNotEqual(p['last_record']['id'],first)
        self.assertEqual(p['records'][0]['id'],p['last_record']['id'])

    def test_missing_lot_stays_visible_as_unreadable_package(self):
        p,_=self.package();self.damage('DELETE FROM material_lots;')
        response=self.client.get('/m/handling/packages')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['total'],1)
        self.assertFalse(response.json()['items'][0]['readable'])
        self.assertEqual(self.client.get(f"/m/handling/packages/{p['id']}").status_code,503)

    def test_lost_all_handling_tables_with_retained_audit_cannot_be_empty_or_accept_new_package(self):
        p,body=self.package();p,_=self.log(p)
        self.damage('DROP TABLE handling_actions; DROP TABLE handling_records; DROP TABLE handling_packages;')
        from app.manufacturing.store import _initialized_files
        _initialized_files.pop(str(Path(self.temp.name)/'records.db'),None)
        for path in ('/m/handling/packages','/m/handling/packages/1','/m/handling/lot/1'):
            response=self.client.get(path);self.assertEqual(response.status_code,503,response.text)
            self.assertEqual(response.headers['cache-control'],'no-store')
        self.assertEqual(self.client.post('/m/handling/packages',json=body|{'request_id':str(uuid4())}).status_code,503)

    def test_orphan_record_prevents_false_empty_directory(self):
        p,_=self.package();p,_=self.log(p)
        self.damage("DELETE FROM audit WHERE object_type='handling_package'; DELETE FROM handling_packages;")
        self.assertEqual(self.client.get('/m/handling/packages').status_code,503)

    def test_lost_record_and_reset_revision_still_conflicts_with_retained_audit(self):
        p,_=self.package();p,_=self.log(p)
        self.damage('DELETE FROM handling_records; UPDATE handling_packages SET revision=0;')
        self.assertEqual(self.client.get('/m/handling/packages/1').status_code,503)


if __name__=='__main__':unittest.main()
