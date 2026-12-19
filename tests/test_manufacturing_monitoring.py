import json,unittest
from unittest.mock import patch
from uuid import uuid4
import test_manufacturing as fixture
from app.manufacturing import monitoring as m
from app.manufacturing.store import connection

class MonitoringTests(unittest.TestCase):
    setUp=fixture.ManufacturingTests.setUp
    tearDown=fixture.ManufacturingTests.tearDown
    def body(self,**changes):
        return {'request_id':str(uuid4()),'source_sha256':m.scope()['source_sha256'],'name':'合成监控平台','kind':'platform','url':'https://monitor.example.test/view?channel=1','login_url':'https://monitor.example.test/login','embed_enabled':False,'equipment_ids':['SZ-PROD-007'],'zone_ids':[m.EQUIPMENT['SZ-PROD-007']['zoneId']],'reference':'SYNTHETIC-CONNECTION','evidence':'隔离合成网站入口，未连接真实摄像头'}|changes
    def record(self,**changes):
        r=self.client.post('/m/monitoring',json=self.body(**changes));self.assertEqual(r.status_code,201,r.text);return r.json()
    def act(self,item,action='approve',**changes):
        b={'request_id':str(uuid4()),'revision':item['revision'],'content_sha256':item['content_sha256'],'action':action,'reference':'SYNTHETIC-REVIEW','evidence':'合成独立核对网页范围与原系统登录方式'}|changes
        return self.client.post(f"/m/monitoring/{item['id']}/actions",json=b),b
    def test_empty_and_authentication_no_implicit_monitoring(self):
        q=self.client.get('/m/monitoring');self.assertEqual(q.status_code,200);self.assertEqual(q.json()['counts']['all'],0);self.assertEqual(q.headers['Cache-Control'],'no-store')
        self.app.dependency_overrides.clear()
        for method,path,body in [('get','/m/monitoring',None),('get','/m/monitoring/1',None),('post','/m/monitoring',self.body())]:
            r=getattr(self.client,method)(path,**({'json':body} if body else {}));self.assertEqual(r.status_code,401);self.assertEqual(r.headers['Cache-Control'],'no-store')
    def test_draft_approved_retired_and_original_payload_preserved(self):
        item=self.record();self.assertFalse(item['ready']);self.assertEqual(item['remote_connection'],'unverified')
        with connection() as db:original=db.execute('SELECT payload,catalog_snapshot,content_sha256 FROM monitoring_connections').fetchone()
        self.assertEqual(self.act(item)[0].status_code,409);self.user.username='independent-admin';r,_=self.act(item);self.assertEqual(r.status_code,200,r.text);item=r.json();self.assertTrue(item['ready'])
        r,_=self.act(item,'retire');self.assertEqual(r.status_code,200);item=r.json();self.assertFalse(item['ready']);self.assertEqual([a['action'] for a in item['actions']],['retire','approve'])
        with connection() as db:self.assertEqual(tuple(original),tuple(db.execute('SELECT payload,catalog_snapshot,content_sha256 FROM monitoring_connections').fetchone()))
        self.assertEqual(self.act(item)[0].status_code,409)
    def test_ordinary_staff_cannot_read_drafts_write_or_count_private_metadata(self):
        draft=self.record(name='PRIVATE-DRAFT-ENTRY');approved=self.record(name='合成已核对入口');self.user.username='independent-admin';approved=self.act(approved)[0].json()
        self.user.is_admin=False;q=self.client.get('/m/monitoring').json();self.assertEqual(q['total'],1);self.assertNotIn('PRIVATE',json.dumps(q));self.assertEqual(q['counts']['draft'],0)
        self.assertEqual(self.client.get(f"/m/monitoring/{draft['id']}").status_code,404);self.assertEqual(self.client.post('/m/monitoring',json=self.body()).status_code,403);self.assertEqual(self.act(approved,'retire')[0].status_code,403)
        self.assertTrue(self.client.get(f"/m/monitoring/{approved['id']}").json()['ready'])
    def test_url_credentials_scripts_control_characters_and_encoded_tokens_rejected(self):
        for url in ['javascript:alert(1)','rtsp://monitor.example.test/live','https://admin:PRIVATE-PASSWORD@monitor.example.test','https://monitor.example.test/?token=PRIVATE-TOKEN','https://monitor.example.test/#/login?password=PRIVATE-PASSWORD','https://monitor.example.test/?access%5Ftoken=PRIVATE-TOKEN','https://monitor.example.test/?redirect=https%3A%2F%2Fadmin%3APRIVATE%40example.test','https://monitor.example.test/%250d%250aHost:evil','http://127.0.0.1:5173/','https://monitor.example.test:99999/','https://monitor.example.test:0/']:
            r=self.client.post('/m/monitoring',json=self.body(url=url));self.assertEqual(r.status_code,422,(url,r.text));self.assertNotIn('PRIVATE',r.text);self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertEqual(self.client.get('/m/monitoring').json()['total'],0)
    def test_http_nvr_ipv6_and_spa_urls_valid_without_network_probe(self):
        for url in ('http://172.16.7.220/index.html#/login','http://[::1]:8015/view?channel=1','https://monitor.example.test/#/view?camera=2'):
            self.assertEqual(self.record(url=url,login_url=url)['fields']['url'],url)
    def test_catalog_scope_strict_types_and_no_credentials_fields(self):
        for changes in ({'equipment_ids':['NOT-A-DEVICE']},{'zone_ids':['NOT-A-ZONE']},{'equipment_ids':['SZ-PROD-001']*2},{'embed_enabled':'true'},{'password':'PRIVATE'},{'reference':'   '},{'name':'x'}):
            self.assertEqual(self.client.post('/m/monitoring',json=self.body(**changes)).status_code,422)
        for params in ({'offset':5001},{'q':' '.join(['x']*17)},{'state':'online'}):self.assertEqual(self.client.get('/m/monitoring',params=params).status_code,422)
    def test_idempotent_commands_reject_conflicting_payload_actor_and_old_revision(self):
        b=self.body();r=self.client.post('/m/monitoring',json=b);self.assertEqual(r.status_code,201,r.text);item=r.json();self.assertEqual(self.client.post('/m/monitoring',json=b).json()['id'],item['id'])
        self.assertEqual(self.client.post('/m/monitoring',json=b|{'name':'另一个入口'}).status_code,409);self.user.username='other-admin';self.assertEqual(self.client.post('/m/monitoring',json=b).status_code,409)
        r,a=self.act(item);self.assertEqual(r.status_code,200);self.assertEqual(self.client.post(f"/m/monitoring/{item['id']}/actions",json=a).json()['revision'],1)
        self.assertEqual(self.act(item,'retire')[0].status_code,409);self.assertEqual(self.client.post(f"/m/monitoring/{item['id']}/actions",json=a|{'revision':True}).status_code,422)
        self.user.username='third-admin';self.assertEqual(self.client.post(f"/m/monitoring/{item['id']}/actions",json=a).status_code,409)
    def test_catalog_changed_pauses_links_and_hides_original_urls_for_staff(self):
        item=self.record();self.user.username='other-admin';item=self.act(item)[0].json()
        with patch.dict(m.EQUIPMENT['SZ-PROD-007'],name='变更后的目录名称'):
            r=self.client.get(f"/m/monitoring/{item['id']}").json();self.assertFalse(r['ready']);self.assertFalse(r['source_current']);self.user.is_admin=False
            r=self.client.get(f"/m/monitoring/{item['id']}").json();self.assertIsNone(r['fields']);self.assertNotIn('example.test',json.dumps(r))
        self.user.is_admin=True;self.assertTrue(self.client.get(f"/m/monitoring/{item['id']}").json()['ready'])
    def test_corrupt_chain_clears_target_and_preserves_controlled_list_problem(self):
        item=self.record();self.user.username='other-admin';item=self.act(item)[0].json()
        with connection() as db:db.execute("UPDATE monitoring_actions SET payload='PRIVATE-CORRUPTION'")
        r=self.client.get(f"/m/monitoring/{item['id']}");self.assertEqual(r.status_code,503);self.assertNotIn('PRIVATE',r.text)
        q=self.client.get('/m/monitoring').json();self.assertTrue(q['partial']);self.assertEqual(q['items'],[]);self.assertEqual(q['problems_total'],1)
    def test_full_counts_literal_query_and_read_only_history(self):
        for i in range(27):self.record(name=f'SYNTHETIC-ENTRY_{i}%')
        q=self.client.get('/m/monitoring',params={'offset':25}).json();self.assertEqual(q['total'],27);self.assertEqual(len(q['items']),2)
        self.assertEqual(self.client.get('/m/monitoring',params={'q':'ENTRY_26%'}).json()['total'],1)
        with connection() as db:before=list(db.iterdump())
        self.client.get('/m/monitoring');self.client.get('/m/monitoring/27')
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
    def test_exact_equipment_filter_does_not_infer_from_name_or_zone(self):
        one=self.record(name='明确关联回流焊');self.record(name='同名SZ-PROD-007回流焊',equipment_ids=['SZ-PROD-008'])
        r=self.client.get('/m/monitoring?equipment=SZ-PROD-007').json();self.assertEqual(r['total'],1);self.assertEqual(r['items'][0]['id'],one['id'])
        self.assertEqual(self.client.get('/m/monitoring?equipment=FAKE').status_code,422)
        self.user.is_admin=False;self.assertEqual(self.client.get('/m/monitoring?equipment=SZ-PROD-007').json()['total'],0)
    def test_changed_hidden_equipment_scope_is_partial_not_inferred(self):
        item=self.record();self.user.username='other-admin';self.act(item);self.user.is_admin=False
        with patch.dict(m.EQUIPMENT['SZ-PROD-007'],name='变更后的设备'):
            r=self.client.get('/m/monitoring?equipment=SZ-PROD-007').json();self.assertTrue(r['partial']);self.assertEqual(r['items'],[]);self.assertNotIn('example.test',json.dumps(r))
    def test_frozen_catalog_conflict_and_orphan_sources_controlled(self):
        b=self.body()
        with patch.dict(m.EQUIPMENT['SZ-PROD-007'],name='变化后的设备名称'):
            self.assertEqual(self.client.post('/m/monitoring',json=b).status_code,409)
        item=self.record();self.user.username='other-admin';self.act(item)
        with connection() as db:db.execute('PRAGMA foreign_keys=OFF');db.execute('DELETE FROM monitoring_connections')
        self.assertEqual(self.client.get('/m/monitoring').status_code,503)

    def test_missing_action_table_is_unavailable_even_without_records(self):
        with connection() as db:db.execute('DROP TABLE monitoring_actions')
        r=self.client.get('/m/monitoring');self.assertEqual(r.status_code,503)
        self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertNotIn('SELECT',r.text)

    def test_reinitialization_does_not_hide_lost_records_with_retained_audit(self):
        from app.manufacturing import store
        self.record()
        with connection() as db:
            audit_before=[tuple(r) for r in db.execute('SELECT * FROM audit')]
            db.execute('DROP TABLE monitoring_actions');db.execute('DROP TABLE monitoring_connections')
        store._initialized_files.clear()
        with connection() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM monitoring_connections').fetchone()[0],0)
            self.assertEqual(audit_before,[tuple(r) for r in db.execute('SELECT * FROM audit')])
            before=list(db.iterdump())
        r=self.client.get('/m/monitoring');self.assertEqual(r.status_code,503)
        r=self.client.post('/m/monitoring',json=self.body());self.assertEqual(r.status_code,503)
        with connection() as db:self.assertEqual(before,list(db.iterdump()))

    def test_original_metadata_corruption_cannot_become_actionable(self):
        item=self.record();self.user.username='other-admin';item=self.act(item)[0].json()
        with connection() as db:original=dict(db.execute('SELECT * FROM monitoring_connections').fetchone())
        for column,value in [('created_by','PRIVATE-OTHER'),('catalog_source_sha256','bad'),('revision',0),('status','draft')]:
            with self.subTest(column=column):
                with connection() as db:db.execute('UPDATE monitoring_connections SET '+column+'=?',(value,))
                r=self.client.get('/m/monitoring/1');self.assertEqual(r.status_code,503);self.assertNotIn('PRIVATE',r.text)
                with connection() as db:db.execute('UPDATE monitoring_connections SET '+column+'=?',(original[column],))
        self.assertTrue(self.client.get('/m/monitoring/1').json()['ready'])
