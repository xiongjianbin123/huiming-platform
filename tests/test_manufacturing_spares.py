import json, unittest
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import test_manufacturing as fixture
from app.database_wms import WmsBase, get_wms_db
from app.models.wms import WmsProduct, WmsWarehouse, WmsInventory, WmsOutboundOrder, WmsOutboundItem, WmsStockTransaction
from app.manufacturing.store import connection
from app.routers import manufacturing_spares, manufacturing_care

class SpareTests(unittest.TestCase):
    def setUp(self):
        fixture.ManufacturingTests.setUp(self);self.app.include_router(manufacturing_spares.router,prefix='/m');self.app.include_router(manufacturing_care.router,prefix='/m')
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);WmsBase.metadata.create_all(self.engine);self.sessions=sessionmaker(bind=self.engine)
        def wms():
            with self.sessions() as db:yield db
        self.app.dependency_overrides[get_wms_db]=wms
        with self.sessions() as db:
            db.add_all([WmsProduct(id=1,sku='TEST-SPARE-01',name='合成回流焊备件',unit='个'),WmsProduct(id=2,sku='TEST-SPARE-02',name='其他合成物料',unit='个'),WmsWarehouse(id=1,code='TEST-W01',name='合成仓库'),WmsWarehouse(id=2,code='TEST-W02',name='其他合成仓库')]);db.flush();db.add(WmsInventory(product_id=1,warehouse_id=1,quantity=10));db.commit()
    def tearDown(self):
        self.engine.dispose();fixture.ManufacturingTests.tearDown(self)
    def source(self,p=1,w=1):
        r=self.client.get(f'/m/spares/source?product_id={p}&warehouse_id={w}');self.assertEqual(r.status_code,200,r.text);return r.json()
    def mapping(self,approve=True,**changes):
        self.user.username='mapping-author';s=self.source();b={'request_id':str(uuid4()),'equipment_id':'SZ-PROD-007','product_id':1,'warehouse_id':1,'warning_stock':5,'reference':'TEST-COMPATIBILITY','evidence':'临时合成适用关系与限值依据','source_sha256':s['source_sha256']}|changes
        r=self.client.post('/m/spares/mappings',json=b);self.assertEqual(r.status_code,201,r.text);m=r.json()
        if approve:
            self.user.username='mapping-reviewer';r,_=self.act(m,'approve','mappings');self.assertEqual(r.status_code,200,r.text);m=r.json()
        return m,b
    def task(self,equipment='SZ-PROD-007'):
        r=self.client.post('/m/care',json={'request_id':str(uuid4()),'equipment_id':equipment,'kind':'maintenance','title':'合成维护任务','owner':'test-maintainer','due_date':'2026-10-11','evidence':'隔离合成维护依据'});self.assertEqual(r.status_code,201,r.text);return r.json()
    def plan(self,m=None,qty=3):
        if m is None:m=self.mapping()[0]
        task=self.task();self.user.username='plan-author';b={'request_id':str(uuid4()),'mapping_id':m['id'],'task_id':task['id'],'quantity':qty,'needed_on':'2026-10-11','reference':'TEST-PLAN','evidence':'实际维护需求的合成测试'}
        r=self.client.post('/m/spares/plans',json=b);self.assertEqual(r.status_code,201,r.text);return r.json(),b
    def act(self,item,action,kind='plans',**changes):
        b={'request_id':str(uuid4()),'revision':item['revision'],'content_sha256':item['content_sha256'],'action':action,'reference':'TEST-ACTION','evidence':'合成操作核查依据'}|changes
        return self.client.post(f"/m/spares/{kind}/{item['id']}/actions",json=b),b
    def issued(self,qty=5,product=1,warehouse=1,confirmed=True,transactions=True):
        with self.sessions() as db:
            o=WmsOutboundOrder(order_no='TEST-OUT-'+str(uuid4()),status='confirmed' if confirmed else 'draft',status_changed_at=datetime(2025,1,1));db.add(o);db.flush()
            i=WmsOutboundItem(order_id=o.id,product_id=product,warehouse_id=warehouse,quantity=qty,outbound_at=datetime(2025,1,1));db.add(i);db.flush();ident=i.id
            if transactions:db.add(WmsStockTransaction(product_id=product,warehouse_id=warehouse,type='out',quantity=-qty,balance=5,reference_id=o.id,created_at=datetime(2025,1,1)))
            db.commit();return ident
    def issue(self,p):
        r=self.client.get(f"/m/spares/plans/{p['id']}/issues");self.assertEqual(r.status_code,200,r.text);return r.json()
    def link(self,p,ident=None):
        if ident is None:ident=self.issued()
        row=next(x for x in self.issue(p)['items'] if x['id']==ident);self.user.username='issue-author'
        r,b=self.act(p,'link',outbound_item_id=ident,source_sha256=row['source_sha256']);return r,b
    def test_mapping_independence_idempotency_and_source_changes(self):
        m,b=self.mapping(False);self.assertEqual(self.client.post('/m/spares/mappings',json=b).json()['id'],m['id']);self.assertEqual(self.act(m,'approve','mappings')[0].status_code,403)
        self.user.username='reviewer';r,a=self.act(m,'approve','mappings');self.assertEqual(r.status_code,200,r.text);m=r.json();self.assertEqual(self.client.post(f"/m/spares/mappings/{m['id']}/actions",json=a).json()['revision'],1)
        with self.sessions() as db:db.get(WmsProduct,1).name='原名称已变化';db.commit()
        d=self.client.get(f"/m/spares/mappings/{m['id']}").json();self.assertFalse(d['source_current']);self.assertIsNone(d['stock']['quantity']);self.assertEqual(d['source']['product']['name'],'合成回流焊备件')
        r=self.client.post('/m/spares/plans',json={'request_id':str(uuid4()),'mapping_id':m['id'],'task_id':self.task()['id'],'quantity':1,'needed_on':'2026-10-11','reference':'TEST','evidence':'源变化拒绝'});self.assertEqual(r.status_code,409)
    def test_stock_changes_remain_live_not_frozen_or_reserved(self):
        m,_=self.mapping();p,_=self.plan(m,12);d=self.client.get('/m/spares/mappings').json()['items'][0];self.assertEqual(d['stock']['quantity'],'10');self.assertEqual(d['planned_quantity'],'12');self.assertEqual(d['ledger_after_plans'],'-2')
        with self.sessions() as db:r=db.query(WmsInventory).one();self.assertEqual(r.quantity,10);r.quantity=4;db.commit()
        d=self.client.get('/m/spares/mappings').json()['items'][0];self.assertTrue(d['source_current']);self.assertTrue(d['below_warning']);self.assertEqual(d['ledger_after_plans'],'-8');self.assertEqual(self.client.get(f"/m/spares/plans/{p['id']}").json()['status'],'planned')
    def test_missing_negative_future_inventory_is_unknown_not_zero(self):
        m,_=self.mapping()
        for value in (-1,None):
            with self.sessions() as db:db.query(WmsInventory).one().quantity=value;db.commit()
            d=self.client.get(f"/m/spares/mappings/{m['id']}").json();self.assertIsNone(d['stock']['quantity'])
        with self.sessions() as db:db.query(WmsInventory).delete();db.commit()
        self.assertIsNone(self.source()['stock']['quantity'])
        with self.sessions() as db:db.add(WmsInventory(product_id=1,warehouse_id=1,quantity=10,updated_at=datetime(2099,1,1)));db.commit()
        self.assertIsNone(self.source()['stock']['quantity'])
    def test_plan_requires_matching_open_task_and_current_approved_mapping(self):
        m,_=self.mapping(False);t=self.task();b={'request_id':str(uuid4()),'mapping_id':m['id'],'task_id':t['id'],'quantity':1,'needed_on':'2026-10-11','reference':'TEST','evidence':'未核对禁止'}
        self.assertEqual(self.client.post('/m/spares/plans',json=b).status_code,409)
        self.user.username='reviewer';m=self.act(m,'approve','mappings')[0].json();b['task_id']=self.task('SZ-INSP-046')['id'];self.assertEqual(self.client.post('/m/spares/plans',json=b).status_code,409)
        b['task_id']=t['id'];self.assertEqual(self.client.post('/m/spares/plans',json=b).status_code,201)
    def test_confirmed_issue_requires_deduction_and_candidates_exclude_drafts(self):
        p,_=self.plan();self.issued(confirmed=False);self.issued(transactions=False);self.assertEqual(self.issue(p)['total'],0);self.assertEqual(self.issue(p)['problems_total'],1)
        ident=self.issued();self.assertEqual(self.issue(p)['total'],1);r,_=self.link(p,ident);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['status'],'linked');self.assertEqual(r.json()['issued']['item']['id'],ident)
    def test_independent_issue_verification_and_void_retains_history(self):
        p,_=self.plan();r,_=self.link(p);self.assertEqual(r.status_code,200,r.text);p=r.json()
        for actor in ('plan-author','issue-author'):
            self.user.username=actor;self.assertEqual(self.act(p,'verify')[0].status_code,403)
        self.user.username='independent-reviewer';r,b=self.act(p,'verify');self.assertEqual(r.status_code,200,r.text);p=r.json();self.assertEqual(p['status'],'verified');r,b=self.act(p,'void');self.assertEqual(r.status_code,200,r.text);p=r.json();self.assertEqual(p['status'],'voided');self.assertEqual(len(p['actions']),3);self.assertIsNotNone(p['issued'])
    def test_outbound_allocation_cannot_be_reused_or_overallocated(self):
        m,_=self.mapping();a,_=self.plan(m,3);b,_=self.plan(m,3);ident=self.issued(5);self.assertEqual(self.link(a,ident)[0].status_code,200)
        row=self.issue(b)['items'][0];self.assertEqual(row['remaining'],'2');r,_=self.act(b,'link',outbound_item_id=ident,source_sha256=row['source_sha256']);self.assertEqual(r.status_code,409)
        with self.sessions() as db:self.assertEqual(db.query(WmsInventory).one().quantity,10)
    def test_stale_outbound_fingerprint_and_changed_issued_source_blocks_verification(self):
        p,_=self.plan();ident=self.issued();row=self.issue(p)['items'][0]
        with self.sessions() as db:db.get(WmsOutboundItem,ident).serial_no='NEW-SERIAL';db.commit()
        self.assertEqual(self.act(p,'link',outbound_item_id=ident,source_sha256=row['source_sha256'])[0].status_code,409)
        with self.sessions() as db:db.get(WmsOutboundItem,ident).serial_no=None;db.commit()
        p=self.link(p,ident)[0].json()
        with self.sessions() as db:db.query(WmsStockTransaction).one().quantity=-4;db.commit()
        d=self.client.get(f"/m/spares/plans/{p['id']}").json();self.assertFalse(d['source_current']);self.user.username='reviewer';self.assertEqual(self.act(p,'verify')[0].status_code,409);self.assertEqual(len(d['actions']),1)
    def test_duplicate_active_mapping_and_retirement_gate(self):
        m,_=self.mapping();other,_=self.mapping(False);self.user.username='another-reviewer';self.assertEqual(self.act(other,'approve','mappings')[0].status_code,409)
        m=self.act(m,'retire','mappings')[0].json();self.assertEqual(m['status'],'retired');self.assertEqual(self.act(other,'approve','mappings')[0].status_code,200)
    def test_cancel_plan_is_not_wms_stock_return(self):
        p,b=self.plan();self.assertEqual(self.client.post('/m/spares/plans',json=b).json()['id'],p['id']);r,a=self.act(p,'cancel');self.assertEqual(r.status_code,200,r.text);self.assertEqual(self.client.post(f"/m/spares/plans/{p['id']}/actions",json=a).json()['revision'],1)
        self.assertEqual(self.act(p,'cancel')[0].status_code,409)
        with self.sessions() as db:self.assertEqual(db.query(WmsInventory).one().quantity,10)
    def test_private_endpoints_and_strict_body_ids_and_quantities(self):
        m,b=self.mapping(False)
        for field,value in [('product_id',True),('warehouse_id','1'),('warning_stock',1.5),('product_id',2**63)]:self.assertEqual(self.client.post('/m/spares/mappings',json=b|{'request_id':str(uuid4()),field:value}).status_code,422)
        self.user.is_admin=False
        for path in ('/m/spares/mappings','/m/spares/plans','/m/spares/candidates','/m/spares/source?product_id=1&warehouse_id=1'):self.assertEqual(self.client.get(path).status_code,403)
        self.app.dependency_overrides.clear();self.assertEqual(self.client.get('/m/spares/mappings').status_code,401)
    def test_corrupt_record_is_controlled_and_full_history_pagination(self):
        m,_=self.mapping();p,b=self.plan(m)
        with connection() as db:
            base=dict(db.execute('SELECT * FROM spare_plans WHERE id=?',(p['id'],)).fetchone())
            from app.manufacturing.routes import encoded,fingerprint
            for i in range(209):
                ident=i+2;f=json.loads(base['payload']);f['reference']='TEST-PLAN-'+str(ident);sha=fingerprint({'id':ident,'fields':f,'mapping_sha256':base['mapping_sha256'],'task':json.loads(base['task_snapshot']),'created_by':base['created_by'],'created_at':base['created_at']})
                db.execute('INSERT INTO spare_plans(id,request_id,mapping_id,task_id,payload,mapping_sha256,task_snapshot,content_sha256,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',(ident,str(uuid4()),m['id'],p['task_id'],encoded(f),base['mapping_sha256'],base['task_snapshot'],sha,base['created_by'],base['created_at']))
        r=self.client.get('/m/spares/plans?offset=200&limit=25').json();self.assertEqual(r['total'],210);self.assertEqual(len(r['items']),10);self.assertFalse(r['has_more']);self.assertEqual(self.client.get('/m/spares/plans?q=TEST-PLAN-210').json()['total'],1)
        with connection() as db:db.execute("UPDATE spare_plans SET payload='PRIVATE-BAD-VALUES' WHERE id=1")
        r=self.client.get('/m/spares/plans');self.assertTrue(r.json()['partial']);self.assertNotIn('PRIVATE',r.text);self.assertEqual(self.client.get('/m/spares/plans/1').status_code,409)
    def test_reading_does_not_write_wms_or_manufacturing_business(self):
        m,_=self.mapping();self.plan(m)
        with connection() as db:before='\n'.join(db.iterdump())
        for path in ('/m/spares/mappings','/m/spares/plans','/m/spares/candidates','/m/spares/source?product_id=1&warehouse_id=1'):self.assertEqual(self.client.get(path).status_code,200)
        with connection() as db:self.assertEqual(before,'\n'.join(db.iterdump()))
        with self.sessions() as db:self.assertEqual(db.query(WmsInventory).one().quantity,10);self.assertEqual(db.query(WmsStockTransaction).count(),0)
    def test_corrupt_current_status_cannot_hide_prior_issue_allocation(self):
        m,_=self.mapping();a,_=self.plan(m);b,_=self.plan(m);ident=self.issued();a=self.link(a,ident)[0].json()
        with connection() as db:db.execute("UPDATE spare_plans SET status='cancelled' WHERE id=?",(a['id'],))
        r=self.client.get(f"/m/spares/plans/{b['id']}/issues");self.assertEqual(r.status_code,409)
        row=self.client.get('/m/spares/mappings').json()['items'][0];self.assertIsNone(row['planned_quantity']);self.assertIsNone(row['ledger_after_plans'])
    def test_wms_source_snapshot_is_read_transaction_and_schema_failure_is_controlled(self):
        with self.sessions() as db:db.connection().exec_driver_sql('DROP TABLE wms_inventory');db.commit()
        r=self.client.get('/m/spares/source?product_id=1&warehouse_id=1');self.assertEqual(r.status_code,503);self.assertNotIn('SELECT',r.text)
