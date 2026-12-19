import json
import unittest
from unittest.mock import patch
from uuid import uuid4
import test_manufacturing_lab as fixture
import test_manufacturing_release as releases
from app.manufacturing.store import connection
from app.deps_wms_auth import get_current_wms_user
from app.routers import manufacturing_tasks,manufacturing_care


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.LaboratoryTests();self.f.setUp();self.c=self.f.client
        self.f.app.include_router(manufacturing_tasks.router,prefix='/m')
        self.f.unit('TASK-UNIT')
        self.clock=patch('app.manufacturing.tasks.now',return_value='2025-01-03T00:00:00+08:00');self.clock.start()
    def tearDown(self):self.clock.stop();self.f.tearDown()
    def read(self,**p):
        r=self.c.get('/m/tasks',params=p);self.assertEqual(r.status_code,200,r.text);return r.json()
    def insert(self,table,**fields):
        with connection() as db:
            keys=','.join(fields);params=','.join('?' for _ in fields)
            return db.execute(f'INSERT INTO {table} ({keys}) VALUES ({params})',list(fields.values())).lastrowid
    def care(self,status='planned',owner=None,due='2025-01-02',title='合成设备维护',**changes):
        return self.insert('care_tasks',request_id=str(uuid4()),equipment_id='SZ-PROD-001',kind='check',title=title,
                           owner=self.f.user.username if owner is None else owner,due_date=due,evidence='隔离合成维护依据',status=status,
                           created_at='2025-01-01T00:00:00+00:00',created_by=self.f.user.username,**changes)
    def lab(self,status='planned',owner='人员甲',end='2025-01-03T01:00:00+08:00'):
        plan=self.f.plan
        return self.insert('lab_tasks',request_id=str(uuid4()),title='合成试验待办',owner=owner,scope='research',product_id='XQ-FHZD-01',
                           reservation_start='2025-01-02T08:00:00+08:00',reservation_end=end,request_payload='{}',plan=json.dumps(plan),
                           plan_sha256='TEST',status=status,created_at='2025-01-01T00:00:00+00:00',created_by=self.f.user.username)
    def issue(self,owner='',status='open'):
        u=self.c.get('/m/units/TASK-UNIT').json()
        b={'request_id':str(uuid4()),'revision':u['revision'],'kind':'inspection','title':'合成原失败',
           'equipment_id':'SZ-INSP-046','inspection_scope':'individual','result':'fail','evidence':'隔离合成原记录'}
        r=self.c.post('/m/units/TASK-UNIT/events',json=b);self.assertEqual(r.status_code,201,r.text)
        with connection() as db:
            row=db.execute('SELECT id FROM issues ORDER BY id DESC LIMIT 1').fetchone();ident=row[0]
            db.execute('UPDATE issues SET owner=?,status=? WHERE id=?',(owner,status,ident))
        return ident
    def route(self,status='draft',label='SENSITIVE-ROUTE'):
        return self.insert('route_versions',request_id=str(uuid4()),product_id='XQ-FHZD-01',version_label=label,status=status,
                           created_by=self.f.user.username,created_at='2025-01-01T00:00:00+00:00')
    def test_empty_no_implicit_tasks_or_deadlines(self):
        r=self.read();self.assertEqual(r['total'],0);self.assertFalse(r['partial']);self.assertEqual(len(r['scopes']),16)
    def test_authentication_and_bounds(self):
        self.f.app.dependency_overrides.clear();self.assertEqual(self.c.get('/m/tasks').status_code,401)
        self.assertEqual(self.c.get('/m/issues/1').status_code,401)
        self.f.app.dependency_overrides[get_current_wms_user]=lambda:self.f.user
        self.assertEqual(self.c.get('/m/tasks').headers['Cache-Control'],'no-store')
        for p in ({'mode':'admin'},{'kind':'account'},{'offset':-1},{'offset':5001},{'limit':51},{'q':'x'*121},{'q':' '.join(['x']*17)}):
            self.assertEqual(self.c.get('/m/tasks',params=p).status_code,422)
    def test_nonadmin_route_draft_has_no_ids_titles_counts_or_links(self):
        self.route();self.care();self.f.user.is_admin=False
        r=self.read();self.assertEqual(r['total'],1);self.assertFalse(any(x['kind']=='route' for x in r['items']))
        self.assertEqual(next(s for s in r['scopes'] if s['kind']=='route'),{'kind':'route','label':'工艺版本','state':'restricted','records':None,'active':None})
        self.assertNotIn('SENSITIVE',json.dumps(r));self.assertEqual(self.read(kind='route')['total'],0)
    def test_exact_owner_not_creator_display_name_or_casefold(self):
        self.care(owner='合成试验员');self.care(owner=self.f.user.username.upper());self.care(owner=' '+self.f.user.username+' ')
        r=self.read(mode='assigned');self.assertEqual(r['total'],1);self.assertTrue(r['items'][0]['assigned_to_me'])
        self.assertEqual(self.read(mode='created')['total'],3)
    def test_beijing_date_boundary_maintenance_day_inclusive(self):
        self.care(due='2025-01-02');self.care(due='2025-01-03');self.care(due='2025-01-04')
        r=self.read();self.assertEqual(r['as_of_day'],'2025-01-03');self.assertEqual(r['summary']['overdue'],1)
        with patch('app.manufacturing.tasks.now',return_value='2025-01-02T15:59:59+00:00'):
            r=self.read();self.assertEqual(r['summary']['overdue'],0);self.assertEqual(r['as_of_day'],'2025-01-02')
    def test_lab_plan_end_not_guessed_from_registration(self):
        self.lab(end='2025-01-02T23:59:59+08:00');self.lab(end='2025-01-03T00:00:00+08:00');self.lab(end='2025-01-03T01:00:00+08:00')
        r=self.read(mode='overdue');self.assertEqual(r['total'],1);self.assertEqual(r['items'][0]['deadline_label'],'计划结束')
        self.assertEqual(r['summary']['all'],3)
    def test_unknown_deadline_is_not_overdue_and_unassigned_is_separate(self):
        self.issue();r=self.read();self.assertEqual(r['summary']['unassigned'],1);self.assertEqual(r['summary']['overdue'],0)
        self.assertIsNone(r['items'][0]['deadline']);self.assertIn('event=1',r['items'][0]['original_href'])
        self.assertEqual(r['items'][0]['href'],'/manufacturing?section=issues&issue=1')
    def test_closed_canceled_reviewed_superseded_not_pending(self):
        self.care(status='closed');self.lab(status='closed');self.lab(status='canceled');self.route(status='reviewed');self.route(status='retired',label='SECOND')
        self.issue(status='resolved');r=self.read();self.assertEqual(r['total'],0)
        self.assertEqual(next(s for s in r['scopes'] if s['kind']=='lab')['records'],2)
    def test_review_queue_and_admin_hint_use_original_status(self):
        self.care(status='pending_review',due='2025-01-04');self.care(status='in_progress');self.lab(status='pending_review')
        self.f.user.is_admin=False;r=self.read(mode='review');self.assertEqual(r['total'],2)
        self.assertEqual({x['permission'] for x in r['items']},{'administrator','other_administrator'})
        self.assertEqual(self.read(mode='review',kind='care')['total'],1)
    def test_all_eight_providers_and_canonical_links(self):
        issue=self.issue(owner='人员乙');care=self.care();lab=self.lab();self.route()
        lot=self.insert('material_lots',request_id=str(uuid4()),source='test',source_id=1,source_snapshot='{}',supplier='合成供应商',supplier_lot='TASK-BATCH',unit='个',evidence='软件测试',actor='test',created_at='2025-01-01T00:00:00+00:00')
        self.insert('material_holds',request_id=str(uuid4()),lot_id=lot,title='合成隔离待办',owner='人员甲',initial_owner='人员甲',detected_at='2025-01-01',evidence='软件测试',actor='test',created_at='2025-01-01T00:00:00+00:00')
        self.insert('rework_cases',request_id=str(uuid4()),unit_id='TASK-UNIT',issue_id=issue,owner='人员乙',request_payload='{}',plan=json.dumps({'steps':[{'equipment_ids':['SZ-PROD-001']}]}),plan_sha256='TEST',status='ready',created_by='test',created_at='2025-01-01T00:00:00+00:00')
        self.insert('first_article_gates',request_id=str(uuid4()),title='合成撤回首件',owner='人员乙',lab_task_id=lab,request_payload='{}',plan=json.dumps({'equipment_id':'SZ-PROD-001','route_snapshot':{'product_id':'XQ-FHZD-01'}}),plan_sha256='TEST',status='revoked',created_by='test',created_at='2025-01-01T00:00:00+00:00')
        self.insert('release_dossiers',request_id=str(uuid4()),unit_id='TASK-UNIT',request_payload='{}',snapshot='{}',snapshot_sha256='TEST',declarations='{}',authorization_reference='软件验收',authorized_on='2025-01-01',evidence='软件测试',created_by=self.f.user.username,created_at='2025-01-01T00:00:00+00:00')
        with patch('app.manufacturing.tasks.dossier',return_value={'evidence_current':True}):r=self.read()
        self.assertEqual(r['total'],8);self.assertEqual({x['kind'] for x in r['items']},{'issue','care','hold','lab','rework','first_article','release','route'})
        self.assertTrue(all(x['href'].startswith('/manufacturing?section=') for x in r['items']))
        self.assertEqual(next(x for x in r['items'] if x['kind']=='release')['permission'],'other_administrator')
        first=next(x for x in r['items'] if x['kind']=='first_article');self.assertEqual(first['effective_status'],'revoked');self.assertEqual(first['equipment_ids'],['SZ-PROD-001'])
    def test_priority_due_then_review_then_unassigned_and_stable_paging(self):
        self.care(title='合成将来执行',due='2025-01-04');self.care(title='合成将来核验',due='2025-01-04',status='pending_review');self.issue();self.care(title='合成超期任务')
        r=self.read(limit=2);self.assertEqual(r['items'][0]['title'],'合成超期任务');self.assertEqual(r['items'][1]['title'],'合成将来核验')
        r2=self.read(offset=2,limit=2);self.assertEqual(r2['items'][0]['kind'],'issue');self.assertFalse(r2['has_more'])
    def test_search_literal_wildcards_tokens_and_summary_without_page_or_mode_change(self):
        self.care(title='合成_任务 100%');self.care(title='合成任务',owner='其他人员')
        r=self.read(q='_ %');self.assertEqual(r['total'],1)
        self.assertEqual(self.read(q="' OR 1=1 --")['total'],0)
        r=self.read(mode='assigned',limit=1);self.assertEqual(r['summary']['all'],2);self.assertEqual(r['summary']['assigned'],1)
    def test_more_than_200_records_full_counts_and_last_page(self):
        for i in range(240):self.care(title=f'合成分页-{i:03}')
        r=self.read(offset=225);self.assertEqual(r['total'],240);self.assertEqual(len(r['items']),15);self.assertFalse(r['has_more'])
        self.assertEqual(r['summary']['all'],240)
    def test_bad_record_and_unavailable_source_do_not_become_clean_zero(self):
        self.care(due='INVALID-SECRET');self.lab()
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(r['problems_total'],1);self.assertEqual(r['total'],1);self.assertNotIn('INVALID-SECRET',json.dumps(r))
        self.assertFalse(self.read(kind='lab')['partial'])
        with connection() as db:db.execute('DROP TABLE care_tasks')
        r=self.read();self.assertTrue(r['partial']);self.assertEqual(next(s for s in r['scopes'] if s['kind']=='care')['state'],'unavailable')
    def test_finished_action_disappears_without_duplicate_task_write(self):
        ident=self.care();self.assertEqual(self.read()['total'],1)
        t=self.c.get('/m/care/'+str(ident)).json()
        for action in ('start','submit','approve'):
            if action=='approve':self.f.user.username='independent-care-reviewer'
            r=self.c.post('/m/care/'+str(ident)+'/actions',json={'request_id':str(uuid4()),'revision':t['revision'],'action':action,'evidence':'隔离合成原工作流动作'})
            self.assertEqual(r.status_code,200,r.text);t=r.json()
        self.assertEqual(self.read()['total'],0)
        with connection() as db:self.assertEqual(db.execute('SELECT count(*) FROM care_tasks').fetchone()[0],1)
    def test_exact_issue_beyond_200_and_readonly(self):
        first=self.issue()
        for _ in range(201):self.issue()
        self.assertFalse(any(x['id']==first for x in self.c.get('/m/issues').json()))
        r=self.c.get('/m/issues/'+str(first));self.assertEqual(r.status_code,200);self.assertEqual(r.json()['id'],first)
        self.assertEqual(self.c.get('/m/issues/999999').status_code,404)
        with connection() as db:before=list(db.iterdump())
        self.read();self.read(mode='assigned');self.c.get('/m/issues/'+str(first))
        with connection() as db:self.assertEqual(before,list(db.iterdump()))


class TaskReleaseTests(unittest.TestCase):
    def setUp(self):
        self.f=releases.ReleaseTests();self.f.setUp();self.c=self.f.c
        self.f.f.app.include_router(manufacturing_tasks.router,prefix='/m')
    def tearDown(self):self.f.tearDown()
    def test_real_release_requires_other_reviewer_and_valid_release_leaves_queue(self):
        self.f.complete();r,_=self.f.submit();self.assertEqual(r.status_code,201,r.text);d=r.json()
        queue=self.c.get('/m/tasks',params={'kind':'release'}).json();self.assertEqual(queue['total'],1)
        self.assertEqual(queue['items'][0]['permission'],'other_administrator');self.assertFalse(queue['items'][0]['evidence_changed'])
        self.f.reviewer();r,_=self.f.act(d,'approve');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.c.get('/m/tasks',params={'kind':'release'}).json()['total'],0)
    def test_real_released_evidence_change_returns_to_queue_preserving_release(self):
        self.f.complete();r,_=self.f.submit();d=r.json();self.f.reviewer();r,_=self.f.act(d,'approve');self.assertEqual(r.status_code,200)
        with connection() as db:
            payload={'kind':'note','title':'合成追加证据','evidence':'隔离软件验证'}
            db.execute('INSERT INTO events(unit_id,request_id,payload,actor,created_at) VALUES (?,?,?,?,?)',('RELEASE-TEST',str(uuid4()),json.dumps(payload),'test','2025-01-03T00:00:00+00:00'))
        queue=self.c.get('/m/tasks',params={'kind':'release'}).json();self.assertEqual(queue['total'],1)
        self.assertEqual(queue['items'][0]['effective_status'],'evidence_changed');self.assertEqual(queue['items'][0]['status'],'released')
        with connection() as db:self.assertEqual(db.execute('SELECT status FROM release_dossiers').fetchone()[0],'released')
