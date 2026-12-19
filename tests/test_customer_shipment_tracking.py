import json
import unittest
from uuid import uuid4
from datetime import datetime,timedelta,timezone
from fastapi.testclient import TestClient
import test_shipments as fixture
from app.routers import manufacturing_customers,customer_portal
from app.manufacturing.store import connection
from app.manufacturing import customer_access as access


class CustomerShipmentTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.ShipmentTests();self.f.setUp();self.c=self.f.c;self.user=self.f.f.f.user
        app=self.f.f.f.app;app.include_router(manufacturing_customers.router,prefix='/m');app.include_router(customer_portal.router,prefix='/api/customer');self.pc=TestClient(app)
        self.password='synthetic initial customer pass';self.changed='synthetic changed customer pass'
        self.customer=self.identity()
    def tearDown(self):self.pc.close();self.f.tearDown()
    def until(self,days=10):return (datetime.now(timezone.utc)+timedelta(days=days)).isoformat()
    def identity(self,username='shipment-customer'):
        self.user.username='customer-author'
        r=self.c.post('/m/customer-identities',json={'request_id':str(uuid4()),'username':username,'display_name':'隔离客户联系人','company':'隔离客户','valid_until':self.until(30),'authorization_reference':'SYN-CUSTOMER','evidence':'隔离身份授权，不是真实客户','initial_password':self.password});self.assertEqual(r.status_code,201,r.text);ident=r.json()
        self.user.username='customer-peer'
        r=self.c.post(f"/m/customer-identities/{ident['id']}/actions",json={'request_id':str(uuid4()),'revision':ident['revision'],'action':'activate','content_sha256':ident['content_sha256'],'authorization_reference':'SYN-REVIEW','evidence':'隔离独立核对客户身份'});self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def grant(self,tracking=False,publish=True):
        self.user.username='grant-author';p=self.f.packet
        fields={'request_id':str(uuid4()),'customer_id':self.customer['id'],'package_id':p['id'],'valid_until':self.until(),'authorization_reference':'SYN-GRANT','evidence':'隔离客户资料与物流范围'}
        if tracking:fields['shipment_tracking']=True
        r=self.c.post('/m/customer-publications',json=fields);self.assertEqual(r.status_code,201,r.text);grant=r.json()
        if publish:grant=self.publish(grant)
        return grant
    def publish(self,grant):
        self.user.username='grant-reviewer'
        r=self.c.post(f"/m/customer-publications/{grant['id']}/actions",json={'request_id':str(uuid4()),'revision':grant['revision'],'action':'publish','content_sha256':grant['content_sha256'],'authorization_reference':'SYN-SCOPE-REVIEW','evidence':'隔离独立核对本次客户范围'});self.assertEqual(r.status_code,200,r.text);return r.json()
    def login(self,customer=None):
        customer=customer or self.customer
        r=self.pc.post('/api/customer/login',json={'username':customer['username'],'password':self.password});self.assertEqual(r.status_code,200,r.text)
        csrf=self.pc.get('/api/customer/me').json()['csrf']
        r=self.pc.post('/api/customer/password',headers={'X-Customer-CSRF':csrf},json={'old_password':self.password,'new_password':self.changed});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.pc.post('/api/customer/login',json={'username':customer['username'],'password':self.changed}).status_code,200)
    def test_default_and_legacy_publications_do_not_expand_tracking_scope(self):
        grant=self.grant(publish=False)
        # Preserve a pre-feature frozen payload, then perform a real independent publication.
        with connection() as db:
            r=dict(db.execute('SELECT * FROM customer_publications WHERE id=?',(grant['id'],)).fetchone());fields=json.loads(r['request_payload']);fields.pop('shipment_tracking')
            sha=access.fingerprint({'id':r['id'],'public_id':r['public_id'],'fields':fields,'identity_sha256':r['identity_sha256'],'package_sha256':r['package_sha256'],'preview':json.loads(r['preview']),'created_by':r['created_by'],'created_at':r['created_at']})
            db.execute('UPDATE customer_publications SET request_payload=?,content_sha256=? WHERE id=?',(json.dumps(fields),sha,r['id']))
        grant=self.c.get('/m/customer-publications/'+str(grant['id'])).json();grant=self.publish(grant);self.login()
        d=self.pc.get('/api/customer/documents/'+grant['public_id']);self.assertEqual(d.status_code,200);self.assertNotIn('shipment_tracking',d.json())
        self.assertEqual(self.pc.get('/api/customer/documents/'+grant['public_id']+'/shipments').status_code,404)
    def test_explicit_scope_returns_only_allowlisted_original_units_and_no_private_evidence(self):
        grant=self.grant(True);self.f.user(1);b,_=self.f.create(self.f.plan(('EXEC-001',)));self.f.ship(b['id']);self.login()
        r=self.pc.get('/api/customer/documents/'+grant['public_id']+'/shipments');self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.headers['cache-control'],'no-store')
        item=r.json()['items'][0];self.assertEqual(item['serial'],'EXEC-001');self.assertEqual(item['state'],'in_transit')
        self.assertEqual(set(item),{'serial','box_number','state','carrier','tracking_number','shipped_at','received_at','replacement_arranged','replacement_shipped'})
        for secret in ('ship-review','test-engineer','SYN-REFERENCE','authorization_id','evidence','source','received_by'):
            self.assertNotIn(secret,r.text)
    def test_cross_customer_revocation_and_damaged_scope_are_denied(self):
        grant=self.grant(True);other=self.identity('shipment-other');self.login(other)
        self.assertEqual(self.pc.get('/api/customer/documents/'+grant['public_id']+'/shipments').status_code,404)
        self.pc.close();self.pc=TestClient(self.f.f.f.app);self.login()
        self.user.username='grant-revoker'
        r=self.c.post(f"/m/customer-publications/{grant['id']}/actions",json={'request_id':str(uuid4()),'revision':grant['revision'],'action':'revoke','content_sha256':grant['content_sha256'],'authorization_reference':'SYN-REVOKE','evidence':'隔离核对撤回物流访问范围'});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.pc.get('/api/customer/documents/'+grant['public_id']+'/shipments').status_code,404)
    def test_unreviewed_scope_or_payload_tampering_never_grants_tracking(self):
        grant=self.grant(True,publish=False);self.login()
        self.assertEqual(self.pc.get('/api/customer/documents/'+grant['public_id']+'/shipments').status_code,404)
        grant=self.publish(grant)
        with connection() as db:
            raw=json.loads(db.execute('SELECT request_payload FROM customer_publications WHERE id=?',(grant['id'],)).fetchone()[0]);raw['shipment_tracking']=False
            db.execute('UPDATE customer_publications SET request_payload=? WHERE id=?',(json.dumps(raw),grant['id']))
        self.assertEqual(self.pc.get('/api/customer/documents/'+grant['public_id']+'/shipments').status_code,404)
