import os, sqlite3, hashlib, json
import unittest
from uuid import uuid4
from pathlib import Path
from unittest.mock import patch
import test_manufacturing as fixture
from app.manufacturing.store import connection
from app.routers import manufacturing_energy as router


class EnergyTests(unittest.TestCase):
    tearDown=fixture.ManufacturingTests.tearDown
    def setUp(self):
        fixture.ManufacturingTests.setUp(self)
        self.app.include_router(router.router,prefix='/m')

    def meter(self,**changes):
        body={'request_id':str(uuid4()),'code':'TEST-METER-01','title':'合成车间电表','physical_serial':'TEST-SERIAL-01','zone_id':'Z1-LOAD','equipment_id':'','register_label':'合成正向有功总电量','multiplier':'2','max_interval_minutes':60,'evidence':'合成表计及计量范围依据'}|changes
        r=self.client.post('/m/energy/meters',json=body);self.assertEqual(r.status_code,201,r.text)
        return r.json(),body

    def action(self,m,action='verify',**changes):
        body={'request_id':str(uuid4()),'revision':m['revision'],'action':action,'reference':'TEST-MAP-REF','evidence':'合成仪表范围寄存器倍率核对依据'}|changes
        return self.client.post(f"/m/energy/meters/{m['id']}/actions",json=body)

    def verified(self,**changes):
        m,_=self.meter(**changes);self.user.username='other-reviewer';r=self.action(m);self.assertEqual(r.status_code,200,r.text);return r.json()

    def reading(self,m,counter,hour=8,**changes):
        body={'request_id':str(uuid4()),'revision':m['revision'],'counter':counter,'occurred_at':f'2025-01-02T{hour:02}:00:00+08:00','segment_start':False,'segment_reason':'','evidence':'隔离数据库合成原始读数'}|changes
        return self.client.post(f"/m/energy/meters/{m['id']}/readings",json=body)

    def add(self,m,counter,hour=8,**changes):
        r=self.reading(m,counter,hour,**changes);self.assertEqual(r.status_code,201,r.text);return r.json()

    def void(self,m,rid,**changes):
        return self.client.post(f'/m/energy/readings/{rid}/void',json={'request_id':str(uuid4()),'revision':m['revision'],'evidence':'合成误抄读数作废核验依据'}|changes)

    def test_empty_and_anonymous_are_not_energy_zero(self):
        r=self.client.get('/m/energy/meters');self.assertEqual(r.json()['summary']['points'],0);self.assertEqual(r.headers['cache-control'],'no-store')
        m,_=self.meter();self.assertIsNone(m['analysis']['kwh'])
        self.app.dependency_overrides.clear()
        for path in ('/m/energy/meters',f"/m/energy/meters/{m['id']}",'/m/energy/design-reference','/m/energy/design-reference/file'):
            self.assertEqual(self.client.get(path).status_code,401)
        self.assertEqual(self.action(m).status_code,401)

    def test_mapping_uses_canonical_zone_and_equipment(self):
        _,body=self.meter()
        for changes in ({'zone_id':'UNKNOWN'},{'equipment_id':'UNKNOWN'},{'zone_id':'LAB-BENCH','equipment_id':'SZ-PROD-001'}):
            r=self.client.post('/m/energy/meters',json=body|changes|{'request_id':str(uuid4()),'code':str(uuid4())});self.assertEqual(r.status_code,422)
        m,_=self.meter(code='TEST-SPECIFIC',equipment_id='SZ-PROD-001');self.assertEqual(m['equipment_name'],'上板机')

    def test_meter_idempotency_unique_code_and_no_overwrite(self):
        m,body=self.meter();self.assertEqual(self.client.post('/m/energy/meters',json=body).json()['id'],m['id'])
        for changed in ({'title':'另一计量点'},{'request_id':str(uuid4())}):self.assertEqual(self.client.post('/m/energy/meters',json=body|changed).status_code,409)
        self.user.username='other';self.assertEqual(self.client.post('/m/energy/meters',json=body).status_code,409)

    def test_mapping_independent_admin_concurrency_and_retirement(self):
        m,_=self.meter();self.assertEqual(self.action(m).status_code,409)
        self.user.username='other';self.user.is_admin=False;self.assertEqual(self.action(m).status_code,403)
        self.user.is_admin=True;self.assertEqual(self.action(m,revision=99).status_code,409)
        request=str(uuid4());m=self.action(m,request_id=request).json();self.assertEqual(m['status'],'verified')
        self.assertEqual(self.action(m,request_id=request,revision=0).status_code,200)
        self.assertEqual(self.action(m,request_id=request,evidence='其他依据不可重用编号').status_code,409)
        m=self.action(m,'retire').json();self.assertEqual(self.reading(m,'10').status_code,409)

    def test_unverified_and_retired_draft_do_not_calculate(self):
        m,_=self.meter();m=self.add(m,'100');m=self.add(m,'110',9);self.assertIsNone(m['analysis']['kwh'])
        m=self.action(m,'retire').json();self.assertFalse(m['mapping_verified']);self.assertIsNone(m['analysis']['kwh'])

    def test_exact_decimal_zero_and_average_not_instantaneous(self):
        m=self.verified();m=self.add(m,'100.000001');m=self.add(m,'100.000002',9)
        self.assertEqual(m['analysis']['kwh'],'0.000002');self.assertEqual(m['readings'][0]['interval']['average_kw'],'0.000002')
        m=self.add(m,'100.000002',10);self.assertEqual(m['readings'][0]['interval']['kwh'],'0');self.assertEqual(m['analysis']['intervals'],2)
        self.assertTrue(m['readings'][0]['mapping_review_after_reading'])

    def test_backdated_reading_recomputes_adjacent_intervals_in_actual_time(self):
        m=self.verified(max_interval_minutes=180);m=self.add(m,'100',8);m=self.add(m,'120',10);m=self.add(m,'105',9)
        self.assertEqual(m['analysis']['kwh'],'40');self.assertEqual(m['readings'][0]['interval']['kwh'],'30')
        self.assertEqual([r['counter'] for r in m['readings']],['120','105','100'])

    def test_counter_drop_and_reset_preserve_original_without_invented_delta(self):
        m=self.verified();m=self.add(m,'100');m=self.add(m,'10',9)
        self.assertIsNone(m['analysis']['kwh']);self.assertEqual(m['readings'][0]['interval_state'],'counter_decreased')
        m=self.add(m,'0',10,segment_start=True,segment_reason='合成仪表回零登记依据');self.assertEqual(m['analysis']['breaks'],2)
        m=self.add(m,'5',11);self.assertEqual(m['analysis']['kwh'],'10');self.assertEqual(m['total_readings'],4)

    def test_long_gap_not_extrapolated_and_threshold_inclusive(self):
        m=self.verified();m=self.add(m,'100');m=self.add(m,'120',10);self.assertEqual(m['readings'][0]['interval_state'],'gap');self.assertIsNone(m['analysis']['kwh'])
        m=self.add(m,'130',11);self.assertEqual(m['analysis']['kwh'],'20');self.assertEqual(m['analysis']['covered_hours'],'1')

    def test_date_window_uses_whole_intervals_without_prorating(self):
        m=self.verified(max_interval_minutes=1440);m=self.add(m,'10',occurred_at='2025-01-01T23:30:00+08:00');m=self.add(m,'20',occurred_at='2025-01-02T00:30:00+08:00');m=self.add(m,'30',occurred_at='2025-01-03T00:00:00+08:00')
        result=self.client.get(f"/m/energy/meters/{m['id']}?start=2025-01-02&end=2025-01-02").json()
        self.assertEqual(result['analysis']['kwh'],'20');self.assertEqual(result['analysis']['boundary_excluded'],1)
        self.assertEqual(result['readings'][0]['counter'],'30');self.assertEqual(result['analysis']['coverage_start'],'2025-01-01T16:30:00+00:00')
        self.assertEqual(self.client.get(f"/m/energy/meters/{m['id']}?start=2025-01-03&end=2025-01-02").status_code,422)
        self.assertEqual(self.client.get(f"/m/energy/meters/{m['id']}?end=9999-12-31").status_code,422)

    def test_filtered_outside_intervals_are_not_counted_as_boundary_crossings(self):
        m=self.verified(max_interval_minutes=1440)
        for day,counter in [('2025-01-01T01:00:00+08:00','0'),('2025-01-01T23:00:00+08:00','1'),('2025-01-02T01:00:00+08:00','2'),('2025-01-02T23:00:00+08:00','3'),('2025-01-03T01:00:00+08:00','4'),('2025-01-03T23:00:00+08:00','5')]:
            m=self.add(m,counter,occurred_at=day)
        result=self.client.get(f"/m/energy/meters/{m['id']}?start=2025-01-02&end=2025-01-02").json()
        self.assertEqual(result['analysis']['boundary_excluded'],2)
        self.assertEqual(result['analysis']['kwh'],'2')
        self.assertEqual(result['filtered_readings'],2)

    def test_duplicate_same_instant_in_different_timezones_rejected(self):
        m=self.verified();m=self.add(m,'10')
        self.assertEqual(self.reading(m,'20',occurred_at='2025-01-02T00:00:00Z').status_code,409)
        self.assertEqual(m['total_readings'],1)

    def test_reading_bounds_actual_time_and_segment_evidence(self):
        m=self.verified()
        for changes in ({'counter':'NaN'},{'counter':'1e3'},{'counter':'-1'},{'counter':'0.0000001'},{'counter':'1000000000000000'},{'occurred_at':'2025-01-02T08:00:00'},{'occurred_at':'2999-01-01T00:00:00Z'},{'segment_start':True},{'segment_reason':'未开新段却填写依据'}):
            self.assertEqual(self.reading(m,changes.get('counter','10'),**{k:v for k,v in changes.items() if k!='counter'}).status_code,422)

    def test_reading_idempotency_and_stale_revision(self):
        m=self.verified();request=str(uuid4());updated=self.add(m,'10',request_id=request)
        self.assertEqual(self.reading(m,'10',request_id=request).status_code,201)
        self.assertEqual(self.reading(m,'11',request_id=request).status_code,409)
        self.assertEqual(self.reading(m,'20',9).status_code,409);self.assertEqual(updated['total_readings'],1)

    def test_void_preserves_original_and_same_time_correction(self):
        m=self.verified();m=self.add(m,'100');m=self.add(m,'999',9);rid=m['readings'][0]['id'];m=self.add(m,'110',10)
        self.user.is_admin=False;self.assertEqual(self.void(m,rid).status_code,403);self.user.is_admin=True
        self.assertEqual(self.void(m,rid,revision=0).status_code,409)
        request=str(uuid4());m=self.void(m,rid,request_id=request).json();self.assertEqual(m['total_readings'],3)
        self.assertEqual(m['readings'][1]['state'],'void');self.assertEqual(m['readings'][1]['counter'],'999')
        self.assertEqual(self.void(m,rid,request_id=request).status_code,200)
        self.assertIsNone(m['analysis']['kwh']) # Bridged 2-hour gap exceeds registered 1-hour limit.
        m=self.add(m,'105',9);self.assertEqual(m['analysis']['kwh'],'20');self.assertEqual(m['total_readings'],4)

    def test_retired_verified_history_still_recomputes(self):
        m=self.verified();m=self.add(m,'100');m=self.add(m,'110',9);m=self.action(m,'retire').json()
        self.assertTrue(m['mapping_verified']);self.assertEqual(m['analysis']['kwh'],'20')

    def test_corrupted_history_and_duplicate_time_withhold_totals(self):
        m=self.verified();m=self.add(m,'100');m=self.add(m,'110',9)
        with connection() as db:db.execute("UPDATE energy_readings SET counter='NaN' WHERE id=?",(m['readings'][0]['id'],))
        r=self.client.get(f"/m/energy/meters/{m['id']}").json();self.assertTrue(r['analysis']['partial']);self.assertIsNone(r['analysis']['kwh'])
        with connection() as db:db.execute('UPDATE energy_readings SET counter=?,occurred_at=? WHERE id=?',('105',r['readings'][1]['occurred_at'],r['readings'][0]['id']))
        r=self.client.get(f"/m/energy/meters/{m['id']}").json();self.assertTrue(r['analysis']['partial']);self.assertIsNone(r['analysis']['intervals'])

    def test_paging_counts_and_bad_configuration(self):
        m=self.verified();m=self.add(m,'100');m=self.add(m,'110',9);m=self.add(m,'120',10)
        r=self.client.get(f"/m/energy/meters/{m['id']}?offset=2&limit=1").json();self.assertEqual(r['filtered_readings'],3);self.assertEqual(len(r['readings']),1);self.assertEqual(r['analysis']['kwh'],'40')
        self.assertFalse(r['has_more']);self.assertEqual(self.client.get('/m/energy/meters?offset=5001').status_code,422)
        with connection() as db:db.execute("UPDATE energy_meters SET multiplier='NaN' WHERE id=?",(m['id'],))
        self.assertEqual(self.client.get(f"/m/energy/meters/{m['id']}").status_code,409)

    def test_restored_energy_mapping_raw_void_and_analysis_match_original(self):
        from app.manufacturing.recovery import make_backup,restore_clone
        m=self.verified();m=self.add(m,'100');m=self.add(m,'999',9)
        m=self.void(m,m['readings'][0]['id']).json();m=self.add(m,'105',9)
        sources={'manufacturing':Path(os.environ['HM_MANUFACTURING_DB'])}
        for name in ('erp','wms'):
            path=Path(self.temp.name)/(name+'.db')
            with sqlite3.connect(path) as db:db.execute('CREATE TABLE synthetic(id INTEGER PRIMARY KEY)')
            sources[name]=path
        bundle=make_backup(sources,Path(self.temp.name)/'backups')
        target=Path(self.temp.name)/'restored';restore_clone(bundle,target)
        with patch.dict(os.environ,HM_MANUFACTURING_DB=str(target/'manufacturing.db')):
            response=self.client.get(f"/m/energy/meters/{m['id']}");self.assertEqual(response.status_code,200)
            restored=response.json();restored.pop('checked_at');m.pop('checked_at');self.assertEqual(restored,m)
            self.assertEqual(restored['analysis']['kwh'],'10');self.assertEqual(restored['total_readings'],3)
            self.assertEqual(next(r for r in restored['readings'] if r['state']=='void')['counter'],'999')

    def test_design_reference_original_private_and_changed_source_withheld(self):
        self.user.is_admin=False;self.assertEqual(self.client.get('/m/energy/design-reference').status_code,403);self.assertEqual(self.client.get('/m/energy/design-reference/file').status_code,403)
        self.user.is_admin=True
        r=self.client.get('/m/energy/design-reference').json();self.assertEqual(len(r['rows']),91);self.assertEqual(len(r['findings']),8);self.assertNotIn('relative_path',r['document'])
        sample=Path(self.temp.name)/'synthetic-reference.xlsx';sample.write_bytes(b'SYNTHETIC-REFERENCE-ONLY')
        doc=router.REFERENCE['document']|{'sha256':hashlib.sha256(sample.read_bytes()).hexdigest()}
        with patch.object(router,'source_path',return_value=sample),patch.dict(router.REFERENCE,document=doc):
            f=self.client.get('/m/energy/design-reference/file');self.assertEqual(f.status_code,200);self.assertEqual(f.content,sample.read_bytes());self.assertEqual(f.headers['cache-control'],'no-store')
            sample.write_bytes(b'CHANGED-SYNTHETIC-REFERENCE')
            self.assertEqual(self.client.get('/m/energy/design-reference/file').status_code,409)
        with patch.object(router,'source_state',return_value='changed'):
            r=self.client.get('/m/energy/design-reference').json();self.assertNotIn('rows',r);self.assertEqual(r['source_state'],'changed')
        with patch.object(router,'source_path',return_value=Path(self.temp.name)/'missing.xlsx'):
            self.assertEqual(self.client.get('/m/energy/design-reference/file').status_code,404)


if __name__=='__main__':unittest.main()
