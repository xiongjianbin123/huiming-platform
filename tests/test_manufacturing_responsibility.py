import json
import unittest
from unittest.mock import patch
from uuid import uuid4
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
import test_manufacturing_tasks as fixture
from app.manufacturing import responsibility as m
from app.manufacturing.routes import fingerprint
from app.manufacturing.store import connection
from app.database_wms import get_wms_db


class ResponsibilityTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.TaskTests();self.f.setUp();self.c=self.f.c
        self.engine=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
        self.wms=Session(self.engine)
        self.wms.execute(text('CREATE TABLE wms_users(id INTEGER PRIMARY KEY,username TEXT,display_name TEXT,is_active INTEGER,password_hash TEXT,is_admin INTEGER)'))
        for ident,name,active in [(1,self.f.f.user.username,1),(2,'worker-b',1),(3,'disabled-worker',0)]:
            self.wms.execute(text('INSERT INTO wms_users VALUES (:id,:name,:display,:active,:secret,0)'),{'id':ident,'name':name,'display':'合成人员 '+name,'active':active,'secret':'PRIVATE-PASSWORD-HASH'})
        self.wms.commit();self.f.f.app.dependency_overrides[get_wms_db]=lambda:self.wms
        self.clock=patch('app.manufacturing.responsibility.now',return_value='2025-01-03T00:00:00+08:00');self.clock.start()
        self.att_clock=patch('app.manufacturing.attention.now',return_value='2025-01-03T00:00:00+08:00');self.att_clock.start()
    def tearDown(self):self.clock.stop();self.att_clock.stop();self.wms.close();self.engine.dispose();self.f.tearDown()
    def target(self,ident,kind='care',**params):
        r=self.c.get('/m/responsibility/target',params={'kind':kind,'object_id':ident,**params});self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.headers['Cache-Control'],'no-store');return r.json()
    def body(self,t,action='assign',**changes):
        a=m.account(self.wms,2)
        b={'request_id':str(uuid4()),'kind':t['kind'],'object_id':int(t['id']),'revision':t['assignment']['revision'],'source_sha256':t['source_sha256'],'action':action,'reference':'SYNTHETIC-REFERENCE','reason':'隔离测试任务责任分派'}
        if action=='assign':b.update(assignee_id=2,assignee_sha256=fingerprint(a))
        return b|changes
    def save(self,t,action='assign',**changes):
        r=self.c.post('/m/responsibility/actions',json=self.body(t,action,**changes));self.assertEqual(r.status_code,200,r.text);return r.json()
    def original(self,table='care_tasks'):
        with connection() as db:return [dict(r) for r in db.execute('SELECT * FROM '+table)]
    def change_account(self,sql):self.wms.execute(text(sql));self.wms.commit()
    def test_assign_preserves_original_and_account_permissions_current_owner_exact(self):
        ident=self.f.care(owner='原登记人员');before=self.original();users=list(self.wms.execute(text('SELECT * FROM wms_users')))
        t=self.save(self.target(ident));self.assertEqual(t['assignment']['state'],'assigned');self.assertEqual(t['assignment']['owner'],'worker-b');self.assertEqual(t['assignment']['original_owner'],'原登记人员')
        self.assertEqual(before,self.original());self.assertEqual(users,list(self.wms.execute(text('SELECT * FROM wms_users'))))
        self.assertEqual(self.f.read(mode='assigned')['total'],0);self.f.f.user.username='worker-b';q=self.f.read(mode='assigned');self.assertEqual(q['total'],1);self.assertEqual(q['items'][0]['owner'],'worker-b')
        self.assertEqual(self.f.read(q='worker-b')['total'],1);self.assertFalse(q['items'][0]['review']);self.assertEqual(t['assignment']['history_total'],1)
    def test_unassign_is_explicit_and_does_not_restore_original_owner(self):
        ident=self.f.care();t=self.save(self.target(ident));t=self.save(t,'unassign');self.assertEqual(t['assignment']['state'],'unassigned');self.assertEqual(t['assignment']['owner'],'')
        q=self.f.read(mode='unassigned');self.assertEqual(q['total'],1);self.assertEqual(q['items'][0]['owner'],'');self.assertEqual(self.original()[0]['owner'],self.f.f.user.username)
        self.assertEqual([a['fields']['command']['action'] for a in t['history']],['unassign','assign'])
    def test_admin_boundary_anonymous_staff_and_no_credentials_in_directory(self):
        ident=self.f.care();t=self.target(ident);directory=self.c.get('/m/responsibility/accounts');self.assertEqual(directory.status_code,200);self.assertEqual(directory.json()['total'],2);self.assertNotIn('PRIVATE',directory.text);self.assertNotIn('is_admin',directory.text)
        self.f.f.user.is_admin=False;self.assertEqual(self.c.get('/m/responsibility/accounts').status_code,403);self.assertEqual(self.c.post('/m/responsibility/actions',json=self.body(t)).status_code,403);self.target(ident)
        self.f.f.app.dependency_overrides.clear()
        for path in ('/m/responsibility/accounts','/m/responsibility/target?kind=care&object_id=1'):
            r=self.c.get(path);self.assertEqual(r.status_code,401);self.assertEqual(r.headers['Cache-Control'],'no-store')
    def test_account_changed_disabled_missing_renamed_no_fallback(self):
        ident=self.f.care();t=self.save(self.target(ident))
        for sql in ("UPDATE wms_users SET is_active=0 WHERE id=2","UPDATE wms_users SET is_active=1,username='renamed' WHERE id=2","DELETE FROM wms_users WHERE id=2"):
            self.change_account(sql);t=self.target(ident);self.assertEqual(t['assignment']['state'],'account_changed');self.assertEqual(t['assignment']['owner'],'');self.assertEqual(t['assignment']['history_total'],1)
            q=self.f.read();self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['responsibility'],'unknown');self.assertEqual(self.f.read(mode='assigned')['total'],0)
    def test_display_change_updates_current_display_without_changing_identity(self):
        ident=self.f.care();self.save(self.target(ident));self.change_account("UPDATE wms_users SET display_name='合成更名' WHERE id=2")
        t=self.target(ident);self.assertEqual(t['assignment']['state'],'assigned');self.assertEqual(t['assignment']['account']['display_name'],'合成更名');self.assertNotEqual(t['history'][0]['fields']['assignee']['display_name'],'合成更名')
    def test_account_snapshot_and_disabled_selection_conflict(self):
        ident=self.f.care();t=self.target(ident);body=self.body(t);self.change_account("UPDATE wms_users SET display_name='发生变化' WHERE id=2")
        self.assertEqual(self.c.post('/m/responsibility/actions',json=body).status_code,409)
        body=self.body(t,assignee_id=3,assignee_sha256=fingerprint(m.account(self.wms,3)));self.assertEqual(self.c.post('/m/responsibility/actions',json=body).status_code,409)
        self.assertEqual(self.target(ident)['assignment']['revision'],0)
    def test_original_owner_change_needs_new_explicit_assignment(self):
        ident=self.f.care();t=self.save(self.target(ident));old=self.body(t)
        with connection() as d:d.execute("UPDATE care_tasks SET owner='新原负责人',revision=revision+1 WHERE id=?",(ident,))
        t=self.target(ident);self.assertEqual(t['assignment']['state'],'source_changed');self.assertEqual(t['assignment']['owner'],'');self.assertEqual(self.c.post('/m/responsibility/actions',json=old).status_code,409)
        t=self.save(t);self.assertEqual(t['assignment']['state'],'assigned');self.assertEqual(t['assignment']['original_owner'],'新原负责人');self.assertEqual(t['assignment']['history_total'],2)
    def test_original_related_changes_conflict_and_uuid_retry_actor_separation(self):
        ident=self.f.care();t=self.target(ident);b=self.body(t);r=self.c.post('/m/responsibility/actions',json=b);self.assertEqual(r.status_code,200)
        self.assertEqual(self.c.post('/m/responsibility/actions',json=b).json()['assignment']['history_total'],1)
        self.assertEqual(self.c.post('/m/responsibility/actions',json=b|{'reason':'另一提交理由'}).status_code,409)
        self.f.f.user.username='other-admin';self.assertEqual(self.c.post('/m/responsibility/actions',json=b).status_code,409)
        t=self.target(ident);b=self.body(t)
        with connection() as d:d.execute('UPDATE care_tasks SET evidence=? WHERE id=?',('原依据变化',ident))
        self.assertEqual(self.c.post('/m/responsibility/actions',json=b).status_code,409)
    def test_personal_seen_resurfaces_on_assignment_current_assignee_gets_task(self):
        ident=self.f.care();a=self.c.get('/m/attention/target',params={'kind':'care','object_id':ident}).json()
        r=self.c.post('/m/attention/actions',json={'request_id':str(uuid4()),'kind':'care','object_id':ident,'revision':0,'source_sha256':a['source_sha256'],'action':'ack'});self.assertEqual(r.status_code,200)
        self.assertEqual(self.c.get('/m/attention').json()['total'],0);self.save(self.target(ident))
        q=self.c.get('/m/attention').json();self.assertEqual(q['total'],1);self.assertTrue(q['items'][0]['source_changed']);self.assertFalse(q['items'][0]['task']['assigned_to_me'])
        self.f.f.user.username='worker-b';self.f.f.user.is_admin=False;q=self.c.get('/m/attention').json();self.assertEqual(q['total'],1);self.assertTrue(q['items'][0]['task']['assigned_to_me']);self.assertEqual(q['items'][0]['personal']['history_total'],0)
    def test_corrupt_deleted_history_and_identity_are_unknown_not_legacy_fallback(self):
        ident=self.f.care();self.save(self.target(ident))
        with connection() as d:d.execute("UPDATE responsibility_actions SET payload='PRIVATE-CORRUPTION'")
        t=self.target(ident);self.assertEqual(t['assignment']['state'],'unreadable');self.assertIsNone(t['assignment']['revision']);self.assertEqual(t['history'],[]);self.assertFalse(t['can_assign']);self.assertNotIn('PRIVATE',json.dumps(t));self.assertEqual(self.f.read()['items'][0]['owner'],'')
    def test_account_source_unavailable_preserves_valid_history_and_no_old_owner(self):
        ident=self.f.care();self.save(self.target(ident));self.f.f.app.dependency_overrides[get_wms_db]=lambda:None
        t=self.target(ident);self.assertEqual(t['assignment']['state'],'account_unavailable');self.assertEqual(t['assignment']['history_total'],1);self.assertFalse(t['can_assign']);self.assertEqual(t['assignment']['owner'],'');self.assertTrue(self.f.read()['partial'])
    def test_missing_tables_and_original_terminal_not_fake_completed(self):
        ident=self.f.care();self.save(self.target(ident))
        with connection() as d:d.execute("UPDATE care_tasks SET status='closed' WHERE id=?",(ident,))
        t=self.target(ident);self.assertIsNone(t['task']);self.assertEqual(t['assignment']['state'],'source_unknown');self.assertFalse(t['can_assign']);self.assertEqual(t['assignment']['history_total'],1);self.assertEqual(t['href'],f'/manufacturing?section=care&task={ident}')
        with connection() as d:d.execute('DROP TABLE responsibility_actions');d.execute('DROP TABLE responsibility_records');d.execute("UPDATE care_tasks SET status='planned' WHERE id=?",(ident,))
        self.assertEqual(self.c.get('/m/responsibility/target',params={'kind':'care','object_id':ident}).status_code,503);self.assertEqual(self.f.read()['items'][0]['responsibility'],'unknown')
    def test_missing_action_table_is_unknown_even_before_first_assignment(self):
        ident=self.f.care()
        with connection() as db:db.execute('DROP TABLE responsibility_actions')
        q=self.f.read();self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['owner'],'');self.assertEqual(q['items'][0]['responsibility'],'unknown')
        self.assertEqual(self.f.read(mode='assigned')['total'],0);self.assertEqual(self.f.read(mode='unassigned')['total'],0)
        self.assertEqual(self.c.get('/m/responsibility/target',params={'kind':'care','object_id':ident}).status_code,503)
    def test_orphan_history_is_not_treated_as_never_assigned_and_no_read_repair(self):
        ident=self.f.care();self.save(self.target(ident))
        with connection() as db:
            db.execute('PRAGMA foreign_keys=OFF');db.execute('DELETE FROM responsibility_records')
            before=list(db.iterdump());self.assertEqual(db.execute('SELECT count(*) FROM responsibility_actions').fetchone()[0],1)
        q=self.f.read();self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['responsibility'],'unknown');self.assertEqual(q['items'][0]['owner'],'')
        self.assertEqual(self.c.get('/m/responsibility/target',params={'kind':'care','object_id':ident}).status_code,503)
        self.assertEqual(self.c.get('/m/responsibility/accounts').status_code,200)
        self.assertNotIn('SYNTHETIC-REFERENCE',json.dumps(q));self.assertNotIn('SELECT',json.dumps(q))
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
    def test_reinitialization_after_both_tables_lost_does_not_erase_assignment_meaning(self):
        from app.manufacturing import store
        ident=self.f.care();self.save(self.target(ident))
        with connection() as db:db.execute('DROP TABLE responsibility_actions');db.execute('DROP TABLE responsibility_records')
        # A new API process initializes missing tables; retained audit still proves prior assignment.
        store._initialized_files.clear()
        with connection() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM responsibility_actions').fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM audit WHERE object_type='responsibility'").fetchone()[0],1)
            before=list(db.iterdump())
        q=self.f.read();self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['owner'],'');self.assertEqual(q['items'][0]['responsibility'],'unknown')
        response=self.c.get('/m/responsibility/target',params={'kind':'care','object_id':ident});self.assertEqual(response.status_code,503);self.assertEqual(response.headers['Cache-Control'],'no-store')
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
    def test_all_named_kinds_frozen_plans_unchanged_and_bad_plan_not_assignable(self):
        issue=self.f.issue(owner='原异常负责人');lab=self.f.lab(owner='原试验负责人')
        with connection() as d:
            p=json.loads(d.execute('SELECT plan FROM lab_tasks WHERE id=?',(lab,)).fetchone()[0]);p['owner']='原试验负责人';d.execute('UPDATE lab_tasks SET plan=?,plan_sha256=? WHERE id=?',(json.dumps(p),fingerprint(p),lab))
        lot=self.f.insert('material_lots',request_id=str(uuid4()),source='test',source_id=1,source_snapshot='{}',supplier='合成',supplier_lot='TEST',unit='个',evidence='软件验收',actor='test',created_at='2025-01-01T00:00:00+00:00')
        hold=self.f.insert('material_holds',request_id=str(uuid4()),lot_id=lot,title='合成隔离',owner='原隔离负责人',initial_owner='原隔离负责人',detected_at='2025-01-01',evidence='软件验收',actor='test',created_at='2025-01-01T00:00:00+00:00')
        p={'owner':'原返工负责人','steps':[{'equipment_ids':['SZ-PROD-001']}]};rework=self.f.insert('rework_cases',request_id=str(uuid4()),unit_id='TASK-UNIT',issue_id=issue,owner=p['owner'],request_payload='{}',plan=json.dumps(p),plan_sha256=fingerprint(p),created_by='test',created_at='2025-01-01T00:00:00+00:00')
        p={'owner':'原首件负责人','equipment_id':'SZ-PROD-001','route_snapshot':{'product_id':'XQ-FHZD-01'}};first=self.f.insert('first_article_gates',request_id=str(uuid4()),title='合成首件',owner=p['owner'],lab_task_id=lab,request_payload='{}',plan=json.dumps(p),plan_sha256=fingerprint(p),created_by='test',created_at='2025-01-01T00:00:00+00:00')
        for kind,ident in [('care',self.f.care()),('issue',issue),('lab',lab),('hold',hold),('rework',rework),('first_article',first)]:
            table=m.TABLES[kind];before=self.original(table);self.save(self.target(ident,kind));self.assertEqual(before,self.original(table));self.assertEqual(self.target(ident,kind)['assignment']['owner'],'worker-b')
        with connection() as d:d.execute("UPDATE lab_tasks SET plan_sha256='INVALID' WHERE id=?",(lab,))
        self.assertFalse(self.target(lab,'lab')['can_assign'])
    def test_full_queue_paged_directory_history_literal_query_and_readonly(self):
        for i in range(211):self.f.care(title=f'RESP_{i+1}%')
        t=self.target(211)
        for _ in range(27):t=self.save(t)
        self.assertEqual(t['assignment']['history_total'],27);self.assertEqual(len(t['history']),25);self.assertEqual(len(self.target(211,history_offset=25)['history']),2)
        self.assertEqual(self.f.read(q='RESP_211%')['total'],1);self.assertEqual(self.f.read(offset=200)['total'],211)
        for i in range(4,32):self.wms.execute(text('INSERT INTO wms_users VALUES (:id,:name,:display,1,:hash,0)'),{'id':i,'name':f'worker_{i}%','display':'合成人员','hash':'PRIVATE'})
        self.wms.commit();r=self.c.get('/m/responsibility/accounts',params={'offset':25});self.assertEqual(r.json()['total'],30);self.assertEqual(len(r.json()['items']),5)
        self.assertEqual(self.c.get('/m/responsibility/accounts',params={'q':'worker_31%'}).json()['total'],1)
        self.assertEqual(self.c.get('/m/responsibility/accounts',params={'q':"' OR 1=1 --"}).json()['total'],0)
        with connection() as d:before=list(d.iterdump())
        self.target(211);self.f.read();self.c.get('/m/attention')
        with connection() as d:self.assertEqual(before,list(d.iterdump()))
    def test_strict_fields_limits_and_invalid_original(self):
        ident=self.f.care();t=self.target(ident)
        for changes in ({'object_id':True},{'object_id':'1'},{'revision':True},{'assignee_id':False},{'action':'approve'},{'username':'grant'},{'reason':'   '},{'reference':'   '},{'assignee_sha256':'bad'}):
            r=self.c.post('/m/responsibility/actions',json=self.body(t,**changes));self.assertEqual(r.status_code,422,r.text);self.assertEqual(r.headers['Cache-Control'],'no-store')
        for params in ({'offset':5001},{'q':' '.join(['x']*17)}):self.assertEqual(self.c.get('/m/responsibility/accounts',params=params).status_code,422)
        with connection() as d:d.execute("UPDATE care_tasks SET evidence='' WHERE id=?",(ident,))
        self.assertFalse(self.target(ident)['can_assign'])

    def test_management_assignment_never_changes_independent_review_actor(self):
        ident=self.f.care();t=self.c.get('/m/care/'+str(ident)).json()
        for action in ('start','submit'):
            r=self.c.post('/m/care/'+str(ident)+'/actions',json={'request_id':str(uuid4()),'revision':t['revision'],'action':action,'evidence':'隔离合成原作业记录'});self.assertEqual(r.status_code,200,r.text);t=r.json()
        before=self.f.read(kind='care')['items'][0]['review_entry'];self.assertEqual(before['state'],'other_reviewer')
        self.save(self.target(ident));self.assertEqual(before,self.f.read(kind='care')['items'][0]['review_entry'])
        self.assertEqual(self.c.get('/m/care/'+str(ident)).json()['latest_submission_actor'],self.f.f.user.username)

    def test_management_queue_full_counts_modes_bounds_and_unavailable_scope(self):
        for i in range(211):self.f.care(title=f'MGMT_{i+1}%')
        self.save(self.target(211));q=self.c.get('/m/responsibility',params={'offset':200}).json()
        self.assertEqual(q['total'],211);self.assertEqual(q['counts']['assigned'],1);self.assertEqual(q['counts']['registered'],210);self.assertEqual(len(q['items']),11)
        q=self.c.get('/m/responsibility',params={'q':'MGMT_211%','mode':'assigned'}).json();self.assertEqual(q['total'],1);self.assertEqual(q['counts']['all'],1)
        self.change_account('UPDATE wms_users SET is_active=0 WHERE id=2');q=self.c.get('/m/responsibility',params={'mode':'unknown'}).json();self.assertEqual(q['total'],1);self.assertEqual(q['counts']['registered'],210)
        for params in ({'kind':'route'},{'mode':'grant'},{'offset':5001},{'q':' '.join(['x']*17)}):self.assertEqual(self.c.get('/m/responsibility',params=params).status_code,422)
        with connection() as d:d.execute('DROP TABLE care_tasks')
        q=self.c.get('/m/responsibility').json();self.assertTrue(q['partial']);self.assertEqual(q['total'],0)


class ResponsibilitySpareTests(unittest.TestCase):
    def fixture(self):
        import test_manufacturing_spare_tasks as spare_fixture
        from app.models.wms import WmsUser
        f=spare_fixture.SpareTaskTests();f.setUp();self.addCleanup(f.tearDown)
        p,_=f.f.plan()
        with f.f.sessions() as db:db.add(WmsUser(id=1,username='assigned-maintainer',display_name='合成维护人员',password_hash='SYNTHETIC-UNUSABLE',is_active=True,is_admin=False));db.commit()
        t=f.c.get('/m/responsibility/target',params={'kind':'care','object_id':p['task_id']}).json();a=f.c.get('/m/responsibility/accounts').json()['items'][0]
        body={'request_id':str(uuid4()),'kind':'care','object_id':p['task_id'],'revision':t['assignment']['revision'],'source_sha256':t['source_sha256'],'action':'assign','assignee_id':a['id'],'assignee_sha256':a['source_sha256'],'reference':'SYNTHETIC-ASSIGNMENT','reason':'隔离软件维护责任分派'}
        response=f.c.post('/m/responsibility/actions',json=body);self.assertEqual(response.status_code,200,response.text)
        return f,p
    def test_missing_assignment_source_clears_inherited_spare_owner(self):
        f,p=self.fixture();f.f.user.username='test-maintainer'
        with connection() as db:
            original=dict(db.execute('SELECT * FROM spare_plans WHERE id=?',(p['id'],)).fetchone())
            db.execute('DROP TABLE responsibility_actions');db.execute('DROP TABLE responsibility_records');before=list(db.iterdump())
        q=f.read(kind='spare_plan');self.assertTrue(q['partial']);self.assertEqual(q['total'],1)
        task=q['items'][0];self.assertEqual(task['owner'],'');self.assertEqual(task['responsibility'],'unknown');self.assertFalse(task['assigned_to_me']);self.assertEqual(task['assignment']['inherited_from'],{'kind':'care','id':str(p['task_id'])})
        self.assertEqual(q['summary']['assigned'],0);self.assertEqual(q['summary']['unassigned'],0)
        with connection() as db:self.assertEqual(original,dict(db.execute('SELECT * FROM spare_plans WHERE id=?',(p['id'],)).fetchone()));self.assertEqual(before,list(db.iterdump()))
    def test_orphan_management_history_clears_spare_and_keeps_private_scope(self):
        f,p=self.fixture()
        with connection() as db:db.execute('PRAGMA foreign_keys=OFF');db.execute('DELETE FROM responsibility_records')
        q=f.read(kind='spare_plan');self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['responsibility'],'unknown');self.assertEqual(q['items'][0]['owner'],'')
        f.f.user.is_admin=False;q=f.read(kind='spare_plan');self.assertEqual(q['items'],[]);self.assertIsNone(next(s for s in q['scopes'] if s['kind']=='spare_plan')['records'])
        self.assertNotIn('SYNTHETIC-ASSIGNMENT',json.dumps(q));self.assertNotIn('合成回流焊备件',json.dumps(q,ensure_ascii=False))
    def test_parent_closed_does_not_restore_spare_snapshot_owner(self):
        f,p=self.fixture()
        with connection() as db:db.execute("UPDATE care_tasks SET status='closed' WHERE id=?",(p['task_id'],))
        q=f.read(kind='spare_plan');self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['responsibility'],'unknown');self.assertEqual(q['items'][0]['owner'],'');self.assertEqual(q['items'][0]['assignment']['state'],'source_unknown')
    def test_account_failure_resurfaces_personal_spare_attention(self):
        f,p=self.fixture();f.f.user.username='assigned-maintainer'
        target=f.c.get('/m/attention/target',params={'kind':'spare_plan','object_id':p['id']}).json()
        response=f.c.post('/m/attention/actions',json={'request_id':str(uuid4()),'kind':'spare_plan','object_id':p['id'],'revision':target['personal']['revision'],'source_sha256':target['source_sha256'],'action':'ack'});self.assertEqual(response.status_code,200,response.text)
        with f.f.sessions() as db:db.execute(text('UPDATE wms_users SET is_active=0 WHERE id=1'));db.commit()
        target=f.c.get('/m/attention/target',params={'kind':'spare_plan','object_id':p['id']}).json();self.assertEqual(target['status'],'new');self.assertTrue(target['source_changed']);self.assertEqual(target['task']['owner'],'');self.assertEqual(target['task']['responsibility'],'unknown');self.assertEqual(target['personal']['history_total'],1)

    def test_spare_plan_inherits_care_owner_without_original_snapshot_change(self):
        import test_manufacturing_spare_tasks as spare_fixture
        from app.models.wms import WmsUser
        f=spare_fixture.SpareTaskTests();f.setUp()
        try:
            p,_=f.f.plan()
            with f.f.sessions() as d:d.add(WmsUser(id=1,username='assigned-maintainer',display_name='合成维护人员',password_hash='SYNTHETIC-UNUSABLE',is_active=True,is_admin=False));d.commit()
            t=f.c.get('/m/responsibility/target',params={'kind':'care','object_id':p['task_id']}).json()
            a=f.c.get('/m/responsibility/accounts').json()['items'][0]
            with connection() as d:before=dict(d.execute('SELECT * FROM spare_plans WHERE id=?',(p['id'],)).fetchone())
            r=f.c.post('/m/responsibility/actions',json={'request_id':str(uuid4()),'kind':'care','object_id':p['task_id'],'revision':t['assignment']['revision'],'source_sha256':t['source_sha256'],'action':'assign','assignee_id':a['id'],'assignee_sha256':a['source_sha256'],'reference':'SYNTHETIC-ASSIGNMENT','reason':'隔离软件维护责任分派'});self.assertEqual(r.status_code,200,r.text)
            f.f.user.username='assigned-maintainer';q=f.read(kind='spare_plan',mode='assigned');self.assertEqual(q['total'],1);self.assertEqual(q['items'][0]['owner'],'assigned-maintainer');self.assertEqual(q['items'][0]['assignment']['inherited_from'],{'kind':'care','id':str(p['task_id'])})
            with connection() as d:self.assertEqual(before,dict(d.execute('SELECT * FROM spare_plans WHERE id=?',(p['id'],)).fetchone()))
            f.f.user.is_admin=False;q=f.read(kind='spare_plan');self.assertEqual(q['total'],0);self.assertEqual(q['items'],[]);self.assertNotIn('合成回流焊备件',json.dumps(q,ensure_ascii=False));self.assertIsNone(next(s for s in q['scopes'] if s['kind']=='spare_plan')['records'])
        finally:f.tearDown()
