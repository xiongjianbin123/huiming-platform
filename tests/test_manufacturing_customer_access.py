import json,os,unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from uuid import uuid4
from fastapi.testclient import TestClient
import test_manufacturing_delivery as fixture
from app.manufacturing.store import connection
from app.manufacturing import customer_access as access
from app.routers import manufacturing_customers,customer_portal

class CustomerAccessTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.DeliveryTests();self.f.setUp();self.c=self.f.c;self.user=self.f.user
        self.app=self.f.f.f.app;self.app.include_router(manufacturing_customers.router,prefix='/m');self.app.include_router(customer_portal.router,prefix='/api/customer')
        self.previous=os.environ.get('HM_CUSTOMER_ORIGINS');os.environ['HM_CUSTOMER_ORIGINS']='http://testserver'
        self.pc=TestClient(self.app);self.password='  synthetic initial pass  ';self.changed='  synthetic changed pass  '
    def tearDown(self):
        self.pc.close();self.f.tearDown()
        if self.previous is None:os.environ.pop('HM_CUSTOMER_ORIGINS',None)
        else:os.environ['HM_CUSTOMER_ORIGINS']=self.previous
    def until(self,days=30):return (datetime.now(timezone.utc)+timedelta(days=days)).isoformat()
    def identity(self,username='customer-a',company='合成客户甲',active=True):
        self.user.username='identity-author';b={'request_id':str(uuid4()),'username':username,'display_name':'隔离客户联系人','company':company,'valid_until':self.until(),'authorization_reference':'TEST-AUTHORIZATION','evidence':'隔离合成身份授权，不是正式客户','initial_password':self.password}
        r=self.c.post('/m/customer-identities',json=b);self.assertEqual(r.status_code,201,r.text);c=r.json()
        if active:self.user.username='identity-reviewer';r,_=self.act(c,'activate','customer-identities');self.assertEqual(r.status_code,200,r.text);c=r.json()
        return c,b
    def act(self,item,action,kind,**fields):
        b={'request_id':str(uuid4()),'revision':item['revision'],'content_sha256':item['content_sha256'],'action':action,'authorization_reference':'TEST-ACTION','evidence':'隔离合成独立核对依据'}|fields
        return self.c.post(f"/m/{kind}/{item['id']}/actions",json=b),b
    def packet(self,company='合成客户甲',ref='TEST-CUSTOMER-PACKET'):
        self.user.username='packet-author';p,_=self.f.create(recipient_label=company,document_reference=ref)
        r,_=self.f.act(p);self.assertEqual(r.status_code,200,r.text);p=r.json();self.user.username='packet-reviewer';r,_=self.f.act(p,'review');self.assertEqual(r.status_code,200,r.text);return r.json()
    def publication(self,c,p,publish=True):
        self.user.username='grant-author';b={'request_id':str(uuid4()),'customer_id':c['id'],'package_id':p['id'],'valid_until':self.until(10),'authorization_reference':'TEST-PUBLICATION','evidence':'隔离合成明确客户资料范围'}
        r=self.c.post('/m/customer-publications',json=b);self.assertEqual(r.status_code,201,r.text);item=r.json()
        if publish:self.user.username='publication-reviewer';r,_=self.act(item,'publish','customer-publications');self.assertEqual(r.status_code,200,r.text);item=r.json()
        return item,b
    def login(self,c,ready=True,client=None):
        pc=client or self.pc;r=pc.post('/api/customer/login',json={'username':c['username'],'password':self.password});self.assertEqual(r.status_code,200,r.text)
        if ready:
            csrf=pc.get('/api/customer/me').json()['csrf'];r=pc.post('/api/customer/password',headers={'x-customer-csrf':csrf},json={'old_password':self.password,'new_password':self.changed});self.assertEqual(r.status_code,200,r.text)
            r=pc.post('/api/customer/login',json={'username':c['username'],'password':self.changed});self.assertEqual(r.status_code,200,r.text)
        return r
    def test_independent_identity_activation_idempotency_and_no_secrets(self):
        c,b=self.identity(active=False);self.assertEqual(self.c.post('/m/customer-identities',json=b).json()['id'],c['id'])
        self.assertEqual(self.act(c,'activate','customer-identities')[0].status_code,403)
        self.user.username='reviewer';r,a=self.act(c,'activate','customer-identities');self.assertEqual(r.status_code,200);self.assertEqual(self.c.post(f"/m/customer-identities/{c['id']}/actions",json=a).json()['revision'],1)
        self.assertNotIn(self.password,r.text);self.assertNotIn('password_hash',r.text);self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertEqual(self.act(c,'suspend','customer-identities')[0].status_code,409)
        self.assertEqual(self.c.post('/m/customer-identities',json=b|{'request_id':str(uuid4())}).status_code,409)
    def test_publication_independence_and_company_scope(self):
        c,_=self.identity();p=self.packet();grant,b=self.publication(c,p,False)
        for actor in ('grant-author','packet-author'):
            self.user.username=actor;self.assertEqual(self.act(grant,'publish','customer-publications')[0].status_code,403)
        self.user.username='publication-reviewer';r,a=self.act(grant,'publish','customer-publications');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.c.post(f"/m/customer-publications/{grant['id']}/actions",json=a).json()['revision'],1)
        other,_=self.identity('customer-b','其他公司');self.assertEqual(self.c.post('/m/customer-publications',json=b|{'request_id':str(uuid4()),'customer_id':other['id']}).status_code,409)
    def test_customer_scope_is_explicit_even_same_company(self):
        a,_=self.identity();b,_=self.identity('customer-b');p=self.packet();grant,_=self.publication(a,p);self.login(a)
        own=self.pc.get('/api/customer/documents');self.assertEqual(own.status_code,200);self.assertEqual(own.json()['total'],1)
        doc=self.pc.get('/api/customer/documents/'+grant['public_id']);self.assertEqual(doc.status_code,200);self.assertEqual(set(doc.json()),{'id','preview','published_at','expires_at','checked_at'})
        self.assertEqual(set(doc.json()['preview']),{'title','recipient_label','document_reference','note','units'})
        for forbidden in ('content_sha256','identity_sha256','authorization_reference','packet-author','release_id','TEST-BOM-A'):
            self.assertNotIn(forbidden,doc.text)
        other=TestClient(self.app);self.login(b,client=other)
        self.assertEqual(other.get('/api/customer/documents').json()['total'],0);r=other.get('/api/customer/documents/'+grant['public_id']);self.assertEqual(r.status_code,404);self.assertNotIn(p['title'],r.text);other.close()
    def test_cookie_attributes_csrf_origin_and_first_password_change(self):
        c,_=self.identity();r=self.login(c,False);cookie=r.headers['set-cookie'];self.assertIn('HttpOnly',cookie);self.assertIn('SameSite=strict',cookie);self.assertIn('Path=/api/customer',cookie)
        self.assertNotIn('token',r.json());self.assertEqual(self.pc.get('/api/customer/documents').status_code,403)
        b={'old_password':self.password,'new_password':self.changed}
        self.assertEqual(self.pc.post('/api/customer/password',json=b).status_code,403)
        self.assertEqual(self.pc.get('/api/customer/me',headers={'Origin':'https://malicious.invalid'}).status_code,403)
        self.assertEqual(self.pc.get('/api/customer/me',headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)
        csrf=self.pc.get('/api/customer/me').json()['csrf'];r=self.pc.post('/api/customer/password',json=b,headers={'x-customer-csrf':csrf,'Origin':'http://testserver'});self.assertEqual(r.status_code,200)
        self.assertEqual(self.pc.get('/api/customer/me').status_code,401)
        self.assertEqual(self.pc.post('/api/customer/login',json={'username':c['username'],'password':self.changed.strip()}).status_code,401)
        self.assertEqual(self.pc.post('/api/customer/login',json={'username':c['username'],'password':self.changed}).status_code,200)
    def test_rotation_revokes_other_sessions_and_never_exposes_credential_validation(self):
        c,_=self.identity();self.login(c,False);other=TestClient(self.app);self.login(c,False,other)
        csrf=self.pc.get('/api/customer/me').json()['csrf'];r=self.pc.post('/api/customer/password',json={'old_password':self.password,'new_password':self.changed},headers={'x-customer-csrf':csrf});self.assertEqual(r.status_code,200)
        self.assertEqual(other.get('/api/customer/me').status_code,401);other.close()
        for path,b in [('/api/customer/login',{'username':'customer-a','password':'VERY-PRIVATE-SECRET'*20}),('/m/customer-identities',{'initial_password':'PRIVATE-SHORT'})]:
            r=self.c.post(path,json=b);self.assertEqual(r.status_code,422);self.assertNotIn('PRIVATE',r.text);self.assertNotIn('input',r.text)
        with connection() as db:
            dump='\n'.join(db.iterdump());self.assertNotIn(self.password,dump);self.assertNotIn(self.changed,dump)
    def test_failed_login_limit_persists_and_unknown_identity_is_generic(self):
        c,_=self.identity()
        first=None
        for i in range(5):
            r=self.pc.post('/api/customer/login',json={'username':c['username'],'password':'wrong'});self.assertEqual(r.status_code,401);first=r.json()
        r=self.pc.post('/api/customer/login',json={'username':c['username'],'password':self.password});self.assertEqual(r.status_code,429);self.assertEqual(r.headers['Retry-After'],'900')
        r=self.pc.post('/api/customer/login',json={'username':'unknown-user','password':'wrong'});self.assertEqual(r.json(),first)
        with patch.object(access,'clock',return_value=datetime.now(timezone.utc)+timedelta(minutes=16)):
            self.assertEqual(self.pc.post('/api/customer/login',json={'username':c['username'],'password':self.password}).status_code,200)
    def test_revoked_expired_and_changed_sources_are_unreadable(self):
        c,_=self.identity();p=self.packet();grant,_=self.publication(c,p);self.login(c)
        url='/api/customer/documents/'+grant['public_id'];self.assertEqual(self.pc.get(url).status_code,200)
        with connection() as db:db.execute("UPDATE units SET order_ref='SECRET-CHANGED' WHERE id='RELEASE-TEST'")
        self.assertEqual(self.pc.get(url).status_code,404);self.assertEqual(self.pc.get('/api/customer/documents').json()['total'],0)
        self.user.username='publication-reviewer';r,_=self.act(grant,'revoke','customer-publications');self.assertEqual(r.status_code,200,r.text);self.assertEqual(self.pc.get(url).status_code,404)
    def test_identity_suspension_immediately_invalidates_sessions(self):
        c,_=self.identity();self.login(c);self.user.username='identity-reviewer';r,_=self.act(c,'suspend','customer-identities');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.pc.get('/api/customer/me').status_code,401);self.assertEqual(self.pc.post('/api/customer/login',json={'username':c['username'],'password':self.changed}).status_code,401)
    def test_corrupt_grants_hidden_reads_do_not_mutate_business_records(self):
        c,_=self.identity();p=self.packet();grant,_=self.publication(c,p);self.login(c)
        with connection() as db:before=list(db.iterdump())
        self.pc.get('/api/customer/me');self.pc.get('/api/customer/documents');self.pc.get('/api/customer/documents/'+grant['public_id'])
        with connection() as db:
            self.assertEqual(before,list(db.iterdump()));db.execute("UPDATE customer_publications SET preview='PRIVATE-CORRUPT' WHERE id=?",(grant['id'],))
        r=self.pc.get('/api/customer/documents');self.assertEqual(r.json()['total'],0);self.assertNotIn('PRIVATE',r.text);self.assertNotIn('problems',r.json())
        self.assertEqual(self.pc.get('/api/customer/documents/'+grant['public_id']).status_code,404)
    def test_customer_cannot_use_staff_api_or_staff_bearer_as_customer_session(self):
        c,_=self.identity();self.login(c);self.app.dependency_overrides.clear()
        for path in ('/m/customer-identities','/m/customer-publications','/m/delivery'):
            self.assertEqual(self.pc.get(path).status_code,401)
        fresh=TestClient(self.app);self.assertEqual(fresh.get('/api/customer/me',headers={'Authorization':'Bearer staff-token'}).status_code,401);fresh.close()
    def test_session_expiry_identity_expiry_and_publication_deadline(self):
        c,_=self.identity();p=self.packet();grant,_=self.publication(c,p);self.login(c)
        with patch.object(access,'clock',return_value=datetime.now(timezone.utc)+timedelta(hours=9)):
            self.assertEqual(self.pc.get('/api/customer/me').status_code,401)
        with patch.object(access,'clock',return_value=datetime.now(timezone.utc)+timedelta(days=11)):
            with connection() as db:self.assertEqual(access.publication(db,grant['id'])['effective_status'],'expired')
        self.assertEqual(self.c.post('/m/customer-publications',json={'request_id':str(uuid4()),'customer_id':c['id'],'package_id':p['id'],'valid_until':self.until(40),'authorization_reference':'TEST-LIMIT','evidence':'隔离合成期限测试'}).status_code,409)

    def test_all_history_customer_scope_search_pagination_and_logout(self):
        c,_=self.identity();other,_=self.identity('customer-b');p=self.packet()
        first=None
        for i in range(210):
            grant,_=self.publication(c,p)
            if first is None:first=grant
        self.publication(other,p);self.login(c)
        r=self.pc.get('/api/customer/documents?offset=200');self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['total'],210);self.assertEqual(len(r.json()['items']),10);self.assertFalse(r.json()['has_more'])
        self.assertEqual(self.pc.get('/api/customer/documents?q=RELEASE-TEST').json()['total'],210)
        self.assertEqual(self.pc.get('/api/customer/documents/'+first['public_id']).status_code,200)
        csrf=self.pc.get('/api/customer/me').json()['csrf'];self.assertEqual(self.pc.post('/api/customer/logout',json={}).status_code,403)
        self.assertEqual(self.pc.post('/api/customer/logout',headers={'x-customer-csrf':csrf},json={}).status_code,200);self.assertEqual(self.pc.get('/api/customer/documents').status_code,401)

    def test_prepared_unreviewed_or_draft_access_never_publishes(self):
        c,_=self.identity();p=self.packet();grant,_=self.publication(c,p,False);self.login(c)
        self.assertEqual(self.pc.get('/api/customer/documents').json()['total'],0);self.assertEqual(self.pc.get('/api/customer/documents/'+grant['public_id']).status_code,404)
        self.user.username='packet-reviewer';r,_=self.f.act(p,'withdraw');self.assertEqual(r.status_code,200)
        self.user.username='publication-reviewer';self.assertEqual(self.act(grant,'publish','customer-publications')[0].status_code,409)

    def test_admin_scope_strict_ids_and_invalid_fields(self):
        c,_=self.identity();p=self.packet();grant,b=self.publication(c,p,False)
        for bad in (True,'1',0,-1,2**63):self.assertEqual(self.c.post('/m/customer-publications',json=b|{'request_id':str(uuid4()),'customer_id':bad}).status_code,422)
        for path in ('/m/customer-identities','/m/customer-publications'):
            for bad in (0,-1,2**63):self.assertEqual(self.c.get(path+'/'+str(bad)).status_code,422)
        self.user.is_admin=False
        for path in ('/m/customer-identities','/m/customer-publications'):
            self.assertEqual(self.c.get(path).status_code,403);self.assertEqual(self.c.get(path+'/1').status_code,403)
        self.assertEqual(self.act(grant,'publish','customer-publications')[0].status_code,403)

    def test_secure_cookie_option_damaged_identity_and_session_fail_closed(self):
        c,_=self.identity()
        with patch.dict(os.environ,{'HM_CUSTOMER_SECURE_COOKIE':'1'}):
            secure=TestClient(self.app,base_url='https://testserver');r=secure.post('/api/customer/login',json={'username':c['username'],'password':self.password});self.assertEqual(r.status_code,200);self.assertIn('; Secure',r.headers['set-cookie']);secure.close()
        self.login(c)
        with connection() as db:db.execute("UPDATE customer_sessions SET expires_at='2099-01-01T00:00:00Z' WHERE revoked_at IS NULL")
        self.assertEqual(self.pc.get('/api/customer/me').status_code,401)
        with connection() as db:db.execute("UPDATE customer_identities SET request_payload='PRIVATE-DAMAGED' WHERE id=?",(c['id'],))
        r=self.pc.post('/api/customer/login',json={'username':c['username'],'password':self.changed});self.assertEqual(r.status_code,401);self.assertNotIn('PRIVATE',r.text)

if __name__=='__main__':unittest.main()
