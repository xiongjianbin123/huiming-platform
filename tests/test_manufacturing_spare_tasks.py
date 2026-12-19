import json
import unittest
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4
from sqlalchemy import text
import test_manufacturing_spares as fixture
from app.manufacturing.store import connection
from app.manufacturing.routes import encoded,fingerprint
from app.models.wms import WmsInventory,WmsProduct,WmsStockTransaction
from app.routers import manufacturing_tasks


class SpareTaskTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.SpareTests();self.f.setUp();self.c=self.f.client
        self.f.app.include_router(manufacturing_tasks.router,prefix='/m')
    def tearDown(self):self.f.tearDown()
    def read(self,**params):
        r=self.c.get('/m/tasks',params=params);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.headers['Cache-Control'],'no-store');return r.json()
    def test_draft_mapping_independence_and_original_links(self):
        m,_=self.f.mapping(False);q=self.read(kind='spare_mapping');self.assertEqual(q['total'],1)
        x=q['items'][0];self.assertEqual(x['href'],f"/manufacturing?section=spares&sp_kind=mappings&sp_id={m['id']}")
        self.assertEqual(x['review_entry']['state'],'other_reviewer');self.assertIsNone(x['deadline']);self.assertEqual(q['summary']['unassigned'],0)
        self.f.user.username='independent';self.assertEqual(self.read(kind='spare_mapping',mode='eligible_review')['total'],1)
        self.assertEqual(self.f.act(m,'approve','mappings')[0].status_code,200)
        self.assertEqual(self.read(kind='spare_mapping')['total'],0);self.assertEqual(self.read(kind='spare_stock')['total'],0)
    def test_ordinary_no_ids_fields_counts_or_wms_query(self):
        self.f.mapping(False,evidence='PRIVATE-SPARE-EVIDENCE');self.f.user.is_admin=False
        with patch('app.manufacturing.spare_tasks.spares.mapping',side_effect=AssertionError('must not read private record')):
            q=self.read();self.assertNotIn('PRIVATE',json.dumps(q));self.assertNotIn('合成回流焊备件',json.dumps(q))
            for k in ('spare_mapping','spare_plan','spare_stock'):
                r=self.read(kind=k);self.assertEqual(r['total'],0);self.assertFalse(r['partial'])
                scope=next(s for s in r['scopes'] if s['kind']==k);self.assertEqual(scope['state'],'restricted');self.assertIsNone(scope['records']);self.assertIsNone(scope['active'])
    def test_live_inventory_low_and_restoration_without_implicit_task(self):
        m,_=self.f.mapping();self.assertEqual(self.read(kind='spare_stock')['total'],0)
        with self.f.sessions() as d:d.query(WmsInventory).one().quantity=4;d.commit()
        r=self.read(kind='spare_stock');self.assertFalse(r['partial']);x=r['items'][0]
        self.assertEqual(x['effective_status'],'stock_low');self.assertFalse(x['review']);self.assertFalse(x['past_due']);self.assertIsNone(x['deadline'])
        self.assertIn('原账面数量 4',x['context']);self.assertIn('登记预警数量 5',x['context'])
        with self.f.sessions() as d:d.query(WmsInventory).one().quantity=5;d.commit()
        self.assertEqual(self.read(kind='spare_stock')['total'],0)
        with connection() as d:self.assertEqual(d.execute('SELECT count(*) FROM spare_mappings').fetchone()[0],1)
    def test_unknown_inventory_not_clean_zero_or_eligible_review(self):
        self.f.mapping()
        for value in (-1,None):
            with self.f.sessions() as d:d.query(WmsInventory).one().quantity=value;d.commit()
            r=self.read(kind='spare_stock');self.assertTrue(r['partial']);self.assertEqual(r['total'],1);self.assertEqual(r['items'][0]['effective_status'],'stock_unknown');self.assertIn('账面数量待核查',r['items'][0]['context']);self.assertEqual(r['summary']['eligible_review'],0)
        with self.f.sessions() as d:d.query(WmsInventory).one().quantity=10;d.query(WmsInventory).one().updated_at=datetime(2099,1,1);d.commit()
        self.assertEqual(self.read(kind='spare_stock')['items'][0]['effective_status'],'stock_unknown')
    def test_plan_owner_original_task_and_beijing_needed_day(self):
        m,_=self.f.mapping();p,_=self.f.plan(m);self.f.user.username='test-maintainer'
        with patch('app.manufacturing.tasks.now',return_value='2099-10-12T00:00:00+08:00'):
            q=self.read(kind='spare_plan',mode='assigned');self.assertEqual(q['total'],1);x=q['items'][0];self.assertTrue(x['past_due']);self.assertEqual(x['deadline_label'],'备件需求日期');self.assertEqual(x['original_href'],f"/manufacturing?section=care&task={p['task_id']}")
        # Keep the clock later than fixture creation so future-evidence protection does not mask the date-boundary assertion.
        with connection() as d:
            row=d.execute('SELECT * FROM spare_plans WHERE id=?',(p['id'],)).fetchone();f=json.loads(row['payload']);f['needed_on']='2099-10-13';sha=fingerprint({'id':p['id'],'fields':f,'mapping_sha256':row['mapping_sha256'],'task':json.loads(row['task_snapshot']),'created_by':row['created_by'],'created_at':row['created_at']});d.execute('UPDATE spare_plans SET payload=?,content_sha256=? WHERE id=?',(encoded(f),sha,p['id']))
        with patch('app.manufacturing.tasks.now',return_value='2099-10-12T15:59:59+00:00'):
            x=self.read(kind='spare_plan')['items'][0];self.assertFalse(x['past_due']);self.assertFalse(x['due_today'])
        with patch('app.manufacturing.tasks.now',return_value='2099-10-12T16:00:00+00:00'):
            x=self.read(kind='spare_plan')['items'][0];self.assertFalse(x['past_due']);self.assertTrue(x['due_today'])
    def test_link_independence_verification_exit_and_changed_source_returns(self):
        p,_=self.f.plan();p=self.f.link(p)[0].json()
        for actor in ('plan-author','issue-author'):
            self.f.user.username=actor;self.assertEqual(self.read(kind='spare_plan',mode='eligible_review')['total'],0)
        self.f.user.username='independent';self.assertEqual(self.read(kind='spare_plan',mode='eligible_review')['total'],1)
        p=self.f.act(p,'verify')[0].json();self.assertEqual(self.read(kind='spare_plan')['total'],0)
        with self.f.sessions() as d:d.query(WmsStockTransaction).one().quantity=-4;d.commit()
        r=self.read(kind='spare_plan');self.assertTrue(r['partial']);self.assertEqual(r['total'],1);self.assertEqual(r['items'][0]['effective_status'],'evidence_changed');self.assertEqual(r['summary']['eligible_review'],0)
        original=self.c.get(f"/m/spares/plans/{p['id']}").json();self.assertEqual(original['status'],'verified');self.assertEqual(len(original['actions']),2)
    def test_cancel_void_and_retired_mapping_exit(self):
        m,_=self.f.mapping();p,_=self.f.plan(m);self.assertEqual(self.f.act(p,'cancel')[0].status_code,200);self.assertEqual(self.read(kind='spare_plan')['total'],0)
        p,_=self.f.plan(m);p=self.f.link(p)[0].json();self.f.user.username='independent';self.assertEqual(self.f.act(p,'void')[0].status_code,200);self.assertEqual(self.read(kind='spare_plan')['total'],0)
        with self.f.sessions() as d:d.query(WmsInventory).one().quantity=0;d.commit()
        self.assertEqual(self.read(kind='spare_stock')['total'],1);self.f.act(m,'retire','mappings');self.assertEqual(self.read(kind='spare_stock')['total'],0)
    def test_changed_mapping_blocks_review_retains_original_pointer(self):
        m,_=self.f.mapping(False);self.f.user.username='independent'
        with self.f.sessions() as d:d.get(WmsProduct,1).name='MODIFIED-WMS-NAME';d.commit()
        q=self.read(kind='spare_mapping');self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['review_entry']['state'],'source_unreadable');self.assertEqual(q['summary']['eligible_review'],0)
        self.assertNotIn('MODIFIED-WMS-NAME',json.dumps(q));self.assertIn('sp_id='+str(m['id']),q['problems'][0]['href'])
    def test_corrupt_payload_has_controlled_pointer_not_private_values(self):
        p,_=self.f.plan()
        with connection() as d:d.execute("UPDATE spare_plans SET payload='PRIVATE-BAD-VALUES' WHERE id=?",(p['id'],))
        q=self.read(kind='spare_plan');self.assertTrue(q['partial']);self.assertEqual(q['total'],0);self.assertEqual(q['problems_total'],1);self.assertNotIn('PRIVATE',json.dumps(q));self.assertIn('sp_id='+str(p['id']),q['problems'][0]['href'])
    def test_missing_wms_table_preserves_other_workflow_and_unknown_scope(self):
        self.f.plan()
        with self.f.sessions() as d:d.execute(text('DROP TABLE wms_inventory'));d.commit()
        q=self.read();self.assertTrue(q['partial']);self.assertEqual(q['total'],1);self.assertEqual(q['items'][0]['kind'],'care')
        self.assertTrue(all(s['state']=='unavailable' and s['active'] is None for s in q['scopes'] if s['kind'].startswith('spare_')))
        self.assertFalse(self.read(kind='care')['partial']);self.assertTrue(self.read(kind='spare_plan')['partial']);self.assertNotIn('SELECT',json.dumps(q))
    def test_full_history_paging_and_literal_search(self):
        m,_=self.f.mapping();p,_=self.f.plan(m)
        with connection() as d:
            base=dict(d.execute('SELECT * FROM spare_plans WHERE id=?',(p['id'],)).fetchone())
            for ident in range(2,211):
                f=json.loads(base['payload']);f['reference']='SPARE-QUEUE_'+str(ident)+'%';sha=fingerprint({'id':ident,'fields':f,'mapping_sha256':base['mapping_sha256'],'task':json.loads(base['task_snapshot']),'created_by':base['created_by'],'created_at':base['created_at']})
                d.execute('INSERT INTO spare_plans(id,request_id,mapping_id,task_id,payload,mapping_sha256,task_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',(ident,str(uuid4()),m['id'],p['task_id'],encoded(f),base['mapping_sha256'],base['task_snapshot'],sha,base['created_by'],base['created_at']))
        q=self.read(kind='spare_plan',offset=200);self.assertEqual(q['total'],210);self.assertEqual(len(q['items']),10);self.assertFalse(q['has_more']);self.assertEqual(q['summary']['all'],210)
        q=self.read(kind='spare_plan',q='SPARE-QUEUE_210%');self.assertEqual(q['total'],1);self.assertEqual(q['items'][0]['id'],'210')
        self.assertEqual(self.read(kind='spare_plan',q="' OR 1=1 --")['total'],0)
    def test_queue_reads_leave_both_databases_unchanged(self):
        self.f.plan()
        with connection() as d:before='\n'.join(d.iterdump())
        with self.f.engine.connect() as d:wms_before=list(d.connection.driver_connection.iterdump())
        self.read();self.read(kind='spare_plan',mode='created');self.read(kind='spare_stock')
        with connection() as d:self.assertEqual(before,'\n'.join(d.iterdump()))
        with self.f.engine.connect() as d:self.assertEqual(wms_before,list(d.connection.driver_connection.iterdump()))
    def test_registered_demand_reference_shortage_and_corrupt_history_unknown(self):
        m,_=self.f.mapping();p,_=self.f.plan(m,12)
        q=self.read(kind='spare_stock');x=q['items'][0];self.assertFalse(q['partial']);self.assertEqual(x['effective_status'],'stock_below_demand');self.assertIn('原账面数量 10',x['context']);self.assertIn('登记未发料需求 12',x['context']);self.assertFalse(x['past_due'])
        with self.f.sessions() as d:self.assertEqual(d.query(WmsInventory).one().quantity,10)
        with connection() as d:d.execute("UPDATE spare_plans SET status='cancelled' WHERE id=?",(p['id'],))
        q=self.read(kind='spare_stock');self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['effective_status'],'stock_unknown');self.assertIn('登记未发料需求待核查',q['items'][0]['context']);self.assertNotIn('登记未发料需求 0',q['items'][0]['context'])
    def test_changed_task_owner_does_not_claim_frozen_owner_is_current(self):
        p,_=self.f.plan();self.f.user.username='test-maintainer'
        with connection() as d:d.execute("UPDATE care_tasks SET owner='new-maintainer' WHERE id=?",(p['task_id'],))
        q=self.read(kind='spare_plan');self.assertTrue(q['partial']);self.assertEqual(q['items'][0]['owner'],'');self.assertEqual(q['summary']['assigned'],0);self.assertEqual(q['summary']['unassigned'],0);self.assertIn('原冻结维护负责人 test-maintainer',q['items'][0]['context'])
