import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
import test_manufacturing_tasks as fixture
from app.manufacturing import attention as m
from app.manufacturing.store import connection
from app.database_wms import get_wms_db


class AttentionTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.TaskTests();self.f.setUp();self.c=self.f.c
        self.f.f.app.dependency_overrides[get_wms_db]=lambda:None
        self.clock=patch('app.manufacturing.attention.now',return_value='2025-01-03T00:00:00+08:00');self.clock.start()
    def tearDown(self):self.clock.stop();self.f.tearDown()
    def listing(self,**params):
        r=self.c.get('/m/attention',params=params);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.headers['Cache-Control'],'no-store');return r.json()
    def target(self,ident,kind='care',**params):
        r=self.c.get('/m/attention/target',params={'kind':kind,'object_id':ident,**params});self.assertEqual(r.status_code,200,r.text);return r.json()
    def act(self,t,action='ack',**changes):
        body={'request_id':str(uuid4()),'kind':t['kind'],'object_id':int(t['id']),'revision':t['personal']['revision'],'source_sha256':t['source_sha256'],'action':action,**changes}
        r=self.c.post('/m/attention/actions',json=body);return r,body
    def save(self,t,action='ack',**changes):
        r,_=self.act(t,action,**changes);self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_ack_is_personal_and_never_completes_business(self):
        ident=self.f.care();before=self.f.read();t=self.save(self.target(ident));self.assertEqual(t['status'],'seen')
        self.assertEqual(before,self.f.read());self.assertEqual(self.listing()['total'],0);self.assertEqual(self.listing(mode='seen')['total'],1)
        self.f.f.user.username='other';self.assertEqual(self.target(ident)['personal']['revision'],0);self.assertEqual(self.target(ident)['history'],[])
        self.assertEqual(self.listing()['total'],0);t=self.save(self.target(ident),'watch');self.assertEqual(self.listing()['total'],1)
        self.assertEqual(t['personal']['history_total'],1)
    def test_watch_unwatch_does_not_suppress_default_responsibility(self):
        ident=self.f.care();t=self.save(self.target(ident),'watch');self.assertEqual(self.listing(mode='watched')['total'],1)
        t=self.save(t,'unwatch');self.assertEqual(self.listing(mode='watched')['total'],0);self.assertEqual(self.listing()['total'],1)
        self.assertEqual([a['action'] for a in t['history']],['unwatch','watch'])
    def test_status_owner_revision_and_beijing_deadline_resurface(self):
        ident=self.f.care(due='2025-01-03');t=self.save(self.target(ident));sha=t['source_sha256']
        with patch('app.manufacturing.attention.now',return_value='2025-01-04T00:00:00+08:00'):
            t=self.target(ident);self.assertEqual(t['status'],'new');self.assertTrue(t['source_changed']);self.assertNotEqual(sha,t['source_sha256'])
        for field,value in [('owner','other'),('revision',1),('evidence','new original basis'),('status','in_progress')]:
            t=self.save(self.target(ident))
            with connection() as d:d.execute(f'UPDATE care_tasks SET {field}=? WHERE id=?',(value,ident))
            self.assertEqual(self.target(ident)['status'],'new')
    def test_reassignment_retains_personal_confirmation_until_removed(self):
        owner=self.f.f.user.username;self.f.f.user.username='original-creator';ident=self.f.care(owner=owner)
        self.f.f.user.username=owner;t=self.save(self.target(ident));self.assertEqual(self.listing(mode='seen')['total'],1)
        with connection() as d:d.execute("UPDATE care_tasks SET owner='new-owner' WHERE id=?",(ident,))
        q=self.listing();self.assertEqual(q['total'],1);self.assertTrue(q['items'][0]['source_changed']);self.assertFalse(q['items'][0]['task']['assigned_to_me'])
        t=self.save(self.target(ident),'unwatch');self.assertEqual(self.listing(mode='all')['total'],0);self.assertFalse(t['personal']['associated']);self.assertEqual(t['personal']['history_total'],2)
    def test_polling_time_does_not_change_signature_or_write(self):
        ident=self.f.care();t=self.save(self.target(ident))
        with connection() as d:before=list(d.iterdump())
        with patch('app.manufacturing.attention.now',return_value='2025-01-03T01:00:00+08:00'):
            self.assertEqual(t['source_sha256'],self.target(ident)['source_sha256']);self.listing(mode='all')
        with connection() as d:self.assertEqual(before,list(d.iterdump()))
    def test_snooze_server_expiry_and_change_override(self):
        ident=self.f.care();t=self.save(self.target(ident),'snooze',snooze_until='2025-01-03T00:01:00+08:00')
        self.assertEqual(t['status'],'snoozed');self.assertEqual(self.listing(mode='snoozed')['total'],1)
        self.assertEqual(self.listing()['next_reminder_at'],'2025-01-03T00:01:00+08:00')
        with patch('app.manufacturing.attention.now',return_value='2025-01-03T00:01:00+08:00'):self.assertEqual(self.target(ident)['status'],'new')
        with connection() as d:d.execute('UPDATE care_tasks SET revision=1 WHERE id=?',(ident,))
        t=self.target(ident);self.assertEqual(t['status'],'new');self.assertTrue(t['source_changed']);self.assertEqual(t['history'][0]['action'],'snooze')
    def test_bounds_strict_ids_unknown_fields_and_snooze(self):
        ident=self.f.care();t=self.target(ident)
        for changes in ({'object_id':True},{'object_id':1.1},{'object_id':'1'},{'revision':True},{'action':'close'},{'username':'other'},{'source_sha256':'bad'},{'snooze_until':'2025-01-03T00:05:00+08:00'}):
            r,_=self.act(t,**changes);self.assertEqual(r.status_code,422,r.text);self.assertEqual(r.headers['Cache-Control'],'no-store')
        for until in ('2025-01-03T00:00:59+08:00','2025-01-11T00:00:00+08:00','2025-01-03T01:00:00','bad'):
            r,_=self.act(t,'snooze',snooze_until=until);self.assertEqual(r.status_code,422,r.text)
        for params in ({'offset':5001},{'limit':51},{'mode':'closed'},{'q':' '.join(['x']*17)}):self.assertEqual(self.c.get('/m/attention',params=params).status_code,422)
    def test_idempotence_conflict_and_other_actor_uuid(self):
        ident=self.f.care();t=self.target(ident);r,body=self.act(t,'watch');self.assertEqual(r.status_code,200)
        repeat=self.c.post('/m/attention/actions',json=body);self.assertEqual(repeat.status_code,200);self.assertEqual(repeat.json()['personal']['history_total'],1)
        r,_=self.act(t);self.assertEqual(r.status_code,409)
        self.assertEqual(self.c.post('/m/attention/actions',json=body|{'note':'changed'}).status_code,409)
        self.f.f.user.username='other';self.assertEqual(self.c.post('/m/attention/actions',json=body).status_code,409)
    def test_source_change_conflict_no_lost_update(self):
        ident=self.f.care();t=self.target(ident)
        with connection() as d:d.execute('UPDATE care_tasks SET revision=revision+1 WHERE id=?',(ident,))
        r,_=self.act(t);self.assertEqual(r.status_code,409);self.assertEqual(self.target(ident)['personal']['revision'],0)
    def test_original_related_action_change_resurfaces_even_without_primary_revision(self):
        ident=self.f.care();t=self.save(self.target(ident))
        with connection() as d:
            d.execute('INSERT INTO care_events(request_id,task_id,action,evidence,payload,actor,created_at) VALUES (?,?,?,?,?,?,?)',(str(uuid4()),ident,'start','SYNTHETIC related original','{}','original-actor','2025-01-02T00:00:00+00:00'))
        changed=self.target(ident);self.assertEqual(changed['status'],'new');self.assertTrue(changed['source_changed'])
        self.assertNotEqual(t['source_sha256'],changed['source_sha256']);self.assertEqual(changed['personal']['history_total'],1)
    def test_absent_or_unavailable_source_never_claims_completed(self):
        ident=self.f.care();t=self.save(self.target(ident),'watch')
        with connection() as d:d.execute("UPDATE care_tasks SET status='closed' WHERE id=?",(ident,))
        t=self.target(ident);self.assertEqual(t['status'],'source_unknown');self.assertIsNone(t['task']);self.assertIn('不能据此判断',t['reason'])
        r,_=self.act(t);self.assertEqual(r.status_code,422)
        self.assertEqual(self.save(t,'unwatch')['personal']['watched'],False)
        with connection() as d:d.execute('DROP TABLE care_tasks')
        t=self.target(ident);self.assertFalse(t['source_available']);self.assertIsNone(t['task']);self.assertFalse(any('合成设备维护' in json.dumps(x) for x in self.listing(mode='all')['items']))
    def test_demotion_hides_personal_private_metadata_before_queries(self):
        ident=self.f.route();t=self.save(self.target(ident,'route'),'watch',note='PRIVATE-NOTE')
        self.f.f.user.is_admin=False;self.assertEqual(self.listing(mode='all')['total'],0)
        r=self.c.get('/m/attention/target',params={'kind':'route','object_id':ident});self.assertEqual(r.status_code,404);self.assertNotIn('PRIVATE',r.text)
        r,_=self.act(t,'unwatch');self.assertEqual(r.status_code,404)
        with connection() as d:
            sql=[];d.set_trace_callback(sql.append);m.preferences(d,self.f.f.user.username,False)
        self.assertNotIn("'route'",sql[0]);self.assertNotIn('PRIVATE',json.dumps(self.listing(mode='all')))
    def test_corrupted_action_or_identity_does_not_hide_current_task(self):
        ident=self.f.care();self.save(self.target(ident))
        with connection() as d:d.execute("UPDATE attention_actions SET payload='PRIVATE-CORRUPT'")
        t=self.target(ident);self.assertEqual(t['status'],'preference_unknown');self.assertIsNone(t['personal']['revision']);self.assertEqual(t['history'],[])
        self.assertNotIn('PRIVATE',json.dumps(t));self.assertEqual(self.listing()['total'],1)
        r,_=self.act(t);self.assertEqual(r.status_code,422)
    def test_deleted_history_is_unknown(self):
        ident=self.f.care();self.save(self.target(ident),'watch')
        with connection() as d:d.execute('DELETE FROM attention_actions')
        self.assertEqual(self.target(ident)['status'],'preference_unknown')
    def test_all_history_counts_literal_search_and_pagination(self):
        for i in range(210):self.f.care(title=f'ATTENTION_{i+1}%')
        q=self.listing(offset=200);self.assertEqual(q['total'],210);self.assertEqual(len(q['items']),10);self.assertFalse(q['has_more'])
        q=self.listing(q='ATTENTION_210%');self.assertEqual(q['total'],1);self.assertEqual(q['counts']['all'],1)
        self.assertEqual(self.listing(q="' OR 1=1 --")['total'],0)
        t=self.target(210)
        for _ in range(27):t=self.save(t,'watch')
        self.assertEqual(len(t['history']),25);self.assertEqual(t['personal']['history_total'],27);self.assertEqual(len(self.target(210,history_offset=25)['history']),2)
    def test_anonymous_and_missing_personal_table_controlled(self):
        self.f.f.app.dependency_overrides.clear();r=self.c.get('/m/attention');self.assertEqual(r.status_code,401);self.assertEqual(r.headers['Cache-Control'],'no-store')
        from app.deps_wms_auth import get_current_wms_user
        self.f.f.app.dependency_overrides[get_current_wms_user]=lambda:self.f.f.user;self.f.f.app.dependency_overrides[get_wms_db]=lambda:None
        with connection() as d:d.execute('DROP TABLE attention_actions');d.execute('DROP TABLE attention_preferences')
        self.assertEqual(self.c.get('/m/attention').status_code,503)
