import json
import sqlite3
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from uuid import uuid4
import test_manufacturing as fixture
import test_manufacturing_signals as signal_fixture
import test_manufacturing_tooling as tool_fixture
import test_manufacturing_monitoring as monitor_fixture
import test_manufacturing_care as care_fixture
from app.database_wms import get_wms_db
from app.manufacturing import equipment_board as m
from app.manufacturing.store import connection
from app.routers import manufacturing_signals, manufacturing_tooling, manufacturing_care


class EquipmentBoardTests(unittest.TestCase):
    tearDown = fixture.ManufacturingTests.tearDown
    def setUp(self):
        fixture.ManufacturingTests.setUp(self)
        self.app.dependency_overrides[get_wms_db] = lambda: None
        for router in (manufacturing_signals.router, manufacturing_tooling.router, manufacturing_care.router):
            self.app.include_router(router, prefix='/m')
        self.at = datetime.now(timezone.utc)
        self.actual = (self.at-timedelta(seconds=10)).isoformat()
        self.baseline = (self.at-timedelta(days=3)).isoformat()
        self.when = (self.at-timedelta(days=2)).isoformat()
    payload = signal_fixture.SignalTests.payload
    record = signal_fixture.SignalTests.record
    action = signal_fixture.SignalTests.action
    verified = signal_fixture.SignalTests.verified
    body = monitor_fixture.MonitoringTests.body
    act = monitor_fixture.MonitoringTests.act
    def board(self, **params):
        r = self.client.get('/m/equipment-board', params={'equipment':'SZ-PROD-007'} | params)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers['cache-control'], 'no-store')
        return r.json()
    def row(self, value, eid='SZ-PROD-007'):
        return next(r for r in value['items'] if r['equipment']['id']==eid)
    def monitor(self, **changes):
        self.user.username = 'synthetic-registrar'
        item = monitor_fixture.MonitoringTests.record(self, **changes)
        self.user.username = 'synthetic-reviewer'
        r, _ = self.act(item)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()
    def test_empty_canonical_scope_and_no_inferred_operational_connection(self):
        r = self.board()
        self.assertEqual(len(r['items']),76)
        self.assertEqual(len(r['work_scopes']),16)
        self.assertEqual(self.row(r)['equipment']['name'],'回流焊')
        self.assertTrue(all(i['assessment']['state']=='missing' and i['work_count']==0 and not i['assessment']['operational_connection'] for i in r['items']))
        self.assertIsNone(r['selected']['calibration'])
    def test_authentication_validation_and_errors_are_private(self):
        for p, code in [({'origin':'simulation'},422),({'category':'FAKE'},422),({'zone':'FAKE'},422),({'equipment':'FAKE'},404),({'offset':-1},422),({'offset':5001},422),({'q':'x '*17},422)]:
            r=self.client.get('/m/equipment-board',params=p)
            self.assertEqual(r.status_code,code);self.assertEqual(r.headers['cache-control'],'no-store')
        self.app.dependency_overrides.clear()
        r=self.client.get('/m/equipment-board');self.assertEqual(r.status_code,401);self.assertEqual(r.headers['cache-control'],'no-store')
    def test_source_separation_and_latest_pending_never_falls_back(self):
        self.verified()
        self.verified(origin='manual',quality='reported',external_device_id='',state='fault')
        self.verified(origin='simulation',quality='reported',external_device_id='',state='offline')
        self.assertEqual(self.row(self.board())['assessment']['effective_state'],'running')
        self.assertEqual(self.row(self.board(origin='manual'))['assessment']['effective_state'],'fault')
        self.record(observed_at=(self.at-timedelta(seconds=1)).isoformat())
        r=self.board();self.assertEqual(self.row(r)['assessment']['state'],'unreviewed');self.assertEqual(self.row(r)['assessment']['effective_state'],'unknown')
        self.assertTrue(all(t['context'][0]!='simulation' for t in r['selected']['work']))
    def test_expiry_boundary_uses_original_capture_time(self):
        signal=self.verified(max_age_seconds=60)
        with patch.object(m.signals,'clock',return_value=datetime.fromisoformat(signal['expires_at'])):
            r=self.board();self.assertEqual(self.row(r)['assessment']['state'],'expired');self.assertEqual(r['selected']['current']['assessment']['effective_state'],'unknown')
    def test_corrupt_history_blocks_current_without_raw_payload_disclosure(self):
        old=self.verified(observed_at=(self.at-timedelta(days=1)).isoformat());self.verified()
        with connection() as db:db.execute("UPDATE equipment_signals SET payload='PRIVATE-CORRUPTION' WHERE id=?",(old['id'],))
        r=self.board();self.assertEqual(self.row(r)['assessment']['state'],'unreadable');self.assertIsNone(self.row(r)['work_count']);self.assertNotIn('PRIVATE-CORRUPTION',json.dumps(r))
    def test_exact_task_identity_excludes_keywords_and_same_zone(self):
        for eid in ('SZ-PROD-007','SZ-PROD-008'):
            r=self.client.post('/m/care',json={'request_id':str(uuid4()),'equipment_id':eid,'kind':'maintenance','title':'SZ-PROD-007 回流焊相关字样','owner':'合成负责人','due_date':(self.at-timedelta(days=1)).date().isoformat(),'evidence':'隔离验收任务，不是现场维护'})
            self.assertEqual(r.status_code,201,r.text)
        b=self.board();self.assertEqual(self.row(b)['work_count'],1);self.assertEqual(self.row(b)['overdue_work'],1);self.assertEqual(len(b['selected']['work']),1)
        self.assertEqual(b['selected']['work'][0]['equipment_ids'],['SZ-PROD-007'])
    def test_full_task_count_beyond_recent_limits_and_independent_target(self):
        for i in range(241):
            r=self.client.post('/m/care',json={'request_id':str(uuid4()),'equipment_id':'SZ-PROD-007','kind':'maintenance','title':f'合成完整任务 {i}','owner':'测试负责人','due_date':self.at.date().isoformat(),'evidence':'隔离数据库完整关联验证'})
            self.assertEqual(r.status_code,201,r.text)
        b=self.board(q='NOT-MATCHED',category='inspection',offset=225)
        self.assertEqual(b['items'],[]);self.assertEqual(b['selected']['work_total'],241);self.assertEqual(len(b['selected']['work']),16);self.assertFalse(b['selected']['has_more'])
    def test_applicable_tooling_and_retirement_keep_original_workflow_rules(self):
        self.user.username='synthetic-registrar'
        r=self.client.post('/m/tooling',json=tool_fixture.ToolingTests.payload(self,equipment_ids=['SZ-PROD-007','SZ-PROD-008'],initial_count=95));self.assertEqual(r.status_code,201,r.text);t=r.json()
        self.user.username='synthetic-reviewer';t=tool_fixture.ToolingTests.action(self,t).json()
        r=self.board();self.assertEqual(self.row(r)['tooling_count'],1);self.assertEqual(self.row(r)['tooling_attention'],1)
        self.assertEqual(r['selected']['tooling'][0]['analysis']['remaining'],'5')
        t=tool_fixture.ToolingTests.action(self,t,'retire',occurred_at=self.at.isoformat()).json()
        self.assertEqual(self.row(self.board())['tooling_count'],0)
        self.assertEqual(self.client.get(f"/m/tooling/{t['id']}").json()['status'],'retired')
    def test_complete_monitor_counts_and_bounded_detail_without_target_urls(self):
        for i in range(27):self.monitor(name=f'合成已核对入口 {i}')
        self.monitor(name='同名SZ-PROD-007另一设备',equipment_ids=['SZ-PROD-008'])
        r=self.board();self.assertEqual(self.row(r)['monitoring_count'],27);self.assertEqual(r['selected']['readable_monitoring_total'],27);self.assertEqual(len(r['selected']['monitoring']),10)
        self.assertNotIn('example.test',json.dumps(r));self.assertEqual(len(self.client.get('/m/monitoring').json()['items']),25)
    def test_private_drafts_and_retired_monitors_do_not_leak_to_staff(self):
        self.user.username='synthetic-registrar';monitor_fixture.MonitoringTests.record(self,name='PRIVATE-DRAFT-ENTRY')
        item=self.monitor(name='已核对入口');self.act(item,'retire')
        self.user.is_admin=False;r=self.board();self.assertEqual(self.row(r)['monitoring_count'],0);self.assertNotIn('PRIVATE-DRAFT',json.dumps(r))
        self.assertTrue(any(s['state']=='restricted' for s in r['work_scopes']))
    def test_changed_monitor_catalog_pauses_counts_for_staff(self):
        self.monitor();self.user.is_admin=False
        with patch.dict(m.monitoring.EQUIPMENT['SZ-PROD-007'],name='变化后的名称'):
            r=self.board();self.assertIsNone(self.row(r)['monitoring_count']);self.assertEqual(r['selected']['monitoring'],[])
    def test_calibration_evidence_and_bad_latest_never_falls_back(self):
        task,_=care_fixture.EquipmentCareTests.task(self)
        task=care_fixture.EquipmentCareTests.action(self,task,'start').json()
        task=care_fixture.EquipmentCareTests.action(self,task,'submit',**care_fixture.EquipmentCareTests.certificate(self)).json()
        self.user.username='independent-reviewer';task=care_fixture.EquipmentCareTests.action(self,task,'approve').json()
        r=self.board(equipment='SZ-INSP-046');self.assertTrue(r['selected']['calibration']['independent_review'])
        with connection() as db:db.execute("UPDATE care_events SET payload='PRIVATE-CERT' WHERE action='approve'")
        r=self.board(equipment='SZ-INSP-046');self.assertIsNone(r['selected']['calibration']);self.assertEqual(r['sources']['calibration']['state'],'partial');self.assertNotIn('PRIVATE-CERT',json.dumps(r))
    def test_each_unavailable_source_keeps_readable_others_unknown_not_zero(self):
        for module,method,source,count in [(m.signals,'matrix','signals',None),(m.tasks,'queue','work','work_count'),(m.tooling,'list_assets','tooling','tooling_count'),(m.monitoring,'listing','monitoring','monitoring_count'),(m.care,'certificates','calibration',None)]:
            with patch.object(module,method,side_effect=sqlite3.OperationalError('PRIVATE-SQL-PATH')):
                r=self.board();self.assertEqual(r['sources'][source]['state'],'unavailable');self.assertNotIn('PRIVATE-SQL-PATH',json.dumps(r))
                if count:self.assertIsNone(self.row(r)[count])
                if source=='signals':self.assertEqual(self.row(r)['assessment']['state'],'unavailable')
                self.assertEqual(sum(s['state']=='unavailable' for s in r['sources'].values()),1)
    def test_reads_do_not_change_database_rows_or_audit(self):
        self.verified();self.monitor()
        with connection() as db:before=list(db.iterdump())
        self.board();self.board(origin='manual',q='回流焊');self.board(equipment='SZ-INSP-046')
        with connection() as db:self.assertEqual(before,list(db.iterdump()))

if __name__=='__main__':unittest.main()
