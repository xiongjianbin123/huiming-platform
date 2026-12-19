import copy,json,unittest
from uuid import uuid4
import test_manufacturing_release as fixture
from app.manufacturing.store import connection
from app.routers import manufacturing_delivery as delivery

class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.ReleaseTests();self.f.setUp();self.c=self.f.c;self.user=self.f.f.user
        self.f.f.app.include_router(delivery.router,prefix='/m')
        self.f.complete();r,_=self.f.submit();self.release=r.json();self.f.reviewer();r,_=self.f.act(self.release,'approve');self.assertEqual(r.status_code,200,r.text);self.release=r.json();self.user.username='packet-author'
    def tearDown(self):self.f.tearDown()
    def body(self,**fields):return {'request_id':str(uuid4()),'title':'隔离合成交付资料','recipient_label':'合成客户甲','document_reference':'TEST-DELIVERY-1','public_note':'合成客户说明，非实际交付','release_ids':[self.release['id']]}|fields
    def create(self,**fields):
        body=self.body(**fields);r=self.c.post('/m/delivery',json=body);self.assertEqual(r.status_code,201,r.text);return r.json(),body
    def read(self,p):
        r=self.c.get('/m/delivery/'+str(p['id']));self.assertEqual(r.status_code,200,r.text);return r.json()
    def act(self,p,action='submit',**fields):
        b={'request_id':str(uuid4()),'revision':p['revision'],'action':action,'content_sha256':p['content_sha256'],'reference':'TEST-REVIEW-1','evidence':'隔离合成客户内容核对'}|fields
        return self.c.post(f"/m/delivery/{p['id']}/actions",json=b),b
    def test_authentication_admin_scope_and_no_store(self):
        p,_=self.create();self.user.is_admin=False
        for url in ('/m/delivery','/m/delivery-candidates','/m/delivery/'+str(p['id'])):
            r=self.c.get(url);self.assertEqual(r.status_code,403);self.assertNotIn('合成客户',r.text)
        self.assertEqual(self.c.post('/m/delivery',json=self.body()).status_code,403)
        self.assertEqual(self.act(p)[0].status_code,403)
        self.f.f.app.dependency_overrides.clear();self.assertEqual(self.c.get('/m/delivery').status_code,401)
    def test_allowlisted_preview_excludes_private_manufacturing_evidence(self):
        p,_=self.create();public=p['public_preview'];u=public['units'][0]
        self.assertEqual(set(u),{'serial','product_id','product_name','product_family','release_date'})
        self.assertEqual(u['serial'],'RELEASE-TEST');self.assertEqual(u['product_name'],'负荷管理终端')
        self.assertNotIn('TEST-BOM-A',json.dumps(public));self.assertNotIn('synthetic-reviewer',json.dumps(public));self.assertNotIn('SYNTHETIC-RELEASE',json.dumps(public))
        self.assertFalse(p['preparation_grants_customer_access']);self.assertEqual(self.c.get('/m/delivery').headers['Cache-Control'],'no-store')
    def test_independent_creator_and_current_submitter_review_no_access_grant(self):
        p,_=self.create();self.user.username='packet-submitter';r,_=self.act(p);self.assertEqual(r.status_code,200,r.text);p=r.json()
        self.assertEqual(self.act(p,'review')[0].status_code,403)
        self.user.username='packet-author';self.assertEqual(self.act(p,'review')[0].status_code,403)
        self.user.username='packet-reviewer';r,_=self.act(p,'review');self.assertEqual(r.status_code,200,r.text);p=r.json()
        self.assertEqual(p['status'],'reviewed');self.assertFalse(p['preparation_grants_customer_access']);self.assertEqual(len(p['actions']),2)
        r,_=self.act(p,'withdraw');self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['status'],'withdrawn');self.assertEqual(len(r.json()['actions']),3)
        self.assertEqual(r.json()['public_preview'],p['public_preview'])
    def test_original_source_change_blocks_submit_and_invalidates_reviewed_packet(self):
        p,_=self.create();r,_=self.act(p);p=r.json();self.user.username='packet-reviewer';r,_=self.act(p,'review');self.assertEqual(r.status_code,200);p=r.json()
        with connection() as db:db.execute("UPDATE units SET order_ref='CHANGED-PRIVATE' WHERE id='RELEASE-TEST'")
        changed=self.read(p);self.assertEqual(changed['effective_status'],'source_changed');self.assertFalse(changed['source_current']);self.assertEqual(changed['public_preview'],p['public_preview']);self.assertNotIn('CHANGED-PRIVATE',json.dumps(changed))
        self.assertEqual(changed['status'],'reviewed');self.assertEqual(self.c.post('/m/delivery',json=self.body()).status_code,409)
    def test_idempotency_revision_and_source_fingerprint_are_enforced(self):
        p,b=self.create();self.assertEqual(self.c.post('/m/delivery',json=b).json()['id'],p['id'])
        self.assertEqual(self.c.post('/m/delivery',json=b|{'recipient_label':'其他客户'}).status_code,409)
        self.assertEqual(self.act(p,content_sha256='a'*64)[0].status_code,409)
        r,b=self.act(p);self.assertEqual(r.status_code,200);self.assertEqual(self.c.post(f"/m/delivery/{p['id']}/actions",json=b).json()['revision'],1)
        self.assertEqual(self.act(p,'reject')[0].status_code,409)
    def test_revoked_or_damaged_release_never_becomes_candidate(self):
        r=self.c.get('/m/delivery-candidates');self.assertEqual(r.status_code,200);self.assertEqual(r.json()['total'],1)
        with connection() as db:db.execute("UPDATE release_actions SET actor=(SELECT created_by FROM release_dossiers WHERE id=?) WHERE dossier_id=?",(self.release['id'],self.release['id']))
        r=self.c.get('/m/delivery-candidates').json();self.assertEqual(r['total'],0);self.assertTrue(r['partial']);self.assertEqual(r['problems'][0]['release_id'],self.release['id'])
        self.assertEqual(self.c.post('/m/delivery',json=self.body()).status_code,409)
    def test_damaged_packet_pointer_and_preview_do_not_leak(self):
        p,_=self.create()
        with connection() as db:db.execute("UPDATE delivery_packages SET preview='PRIVATE-BAD' WHERE id=?",(p['id'],))
        r=self.c.get('/m/delivery/'+str(p['id']));self.assertEqual(r.status_code,409);self.assertNotIn('PRIVATE-BAD',r.text)
        r=self.c.get('/m/delivery').json();self.assertTrue(r['partial']);self.assertEqual(r['items'],[]);self.assertEqual(r['problems'][0]['package_id'],p['id'])
    def test_no_shipping_stock_or_mutation_on_read(self):
        p,_=self.create()
        with connection() as db:before=list(db.iterdump())
        self.read(p);self.c.get('/m/delivery');self.c.get('/m/delivery-candidates')
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
    def test_invalid_inputs_duplicate_boolean_ids_and_extra_fields(self):
        for fields in ({'release_ids':[]},{'release_ids':[self.release['id']]*2},{'release_ids':[True]},{'release_ids':['1']},{'release_ids':[-1]},{'recipient_label':'  '},{'customer_grant':True}):self.assertEqual(self.c.post('/m/delivery',json=self.body(**fields)).status_code,422)
        for ident in (0,-1,2**63):self.assertEqual(self.c.get('/m/delivery/'+str(ident)).status_code,422)
        for params in ({'offset':-1},{'limit':51},{'state':'published'},{'q':'a'*121}):self.assertEqual(self.c.get('/m/delivery',params=params).status_code,422)
    def test_document_identity_is_unique_and_request_retry_keeps_original(self):
        p,b=self.create();self.assertEqual(self.c.post('/m/delivery',json=b).json()['id'],p['id'])
        self.assertEqual(self.c.post('/m/delivery',json=self.body(title='新的独立资料包')).status_code,409)
        changed,_=self.create(document_reference='TEST-DELIVERY-2');self.assertNotEqual(changed['id'],p['id'])
    def test_all_history_exact_details_and_pagination_are_readonly(self):
        first,_=self.create()
        for i in range(209):self.create(title=f'合成分页资料{i:03}',document_reference=f'TEST-PAGE-{i:03}')
        r=self.c.get('/m/delivery?offset=200').json();self.assertEqual(r['total'],210);self.assertEqual(len(r['items']),10);self.assertFalse(r['has_more'])
        self.assertEqual(self.read(first)['id'],first['id']);self.assertEqual(self.c.get('/m/delivery?q=TEST-PAGE-208').json()['total'],1)
    def test_rehashed_but_noncanonical_frozen_identity_is_never_displayed(self):
        from app.manufacturing.delivery import content_hash
        from app.manufacturing.routes import encoded
        p,_=self.create()
        for key,value in (('product_name','PRIVATE-WRONG-PRODUCT'),('release_date','2099-01-01'),('release_date','2026-1-1')):
            sources=copy.deepcopy(p['sources']);public=copy.deepcopy(p['public_preview'])
            sources[0]['unit'][key]=value;public['units'][0][key]=value
            with connection() as db:db.execute('UPDATE delivery_packages SET source_snapshot=?,preview=?,content_sha256=? WHERE id=?',(encoded(sources),encoded(public),content_hash(sources,public),p['id']))
            r=self.c.get('/m/delivery/'+str(p['id']));self.assertEqual(r.status_code,409);self.assertNotIn(value,r.text)
        sources=copy.deepcopy(p['sources']);sources[0]['revision']=True
        with connection() as db:db.execute('UPDATE delivery_packages SET source_snapshot=?,preview=?,content_sha256=? WHERE id=?',(encoded(sources),encoded(p['public_preview']),content_hash(sources,p['public_preview']),p['id']))
        self.assertEqual(self.c.get('/m/delivery/'+str(p['id'])).status_code,409)
