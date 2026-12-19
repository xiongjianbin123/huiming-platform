import json
import unittest
from uuid import uuid4
from app.manufacturing.store import connection
import test_manufacturing_release as fixtures


class ReleaseDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.ReleaseTests();self.f.setUp();self.f.complete();self.c=self.f.c
        response,_=self.f.submit();self.assertEqual(response.status_code,201,response.text);self.first=response.json()
    def tearDown(self):self.f.tearDown()
    def seed(self):
        with connection() as db:
            original=dict(db.execute('SELECT * FROM release_dossiers').fetchone())
            for n in range(1,243):
                item=original|{'id':n+1,'request_id':str(uuid4()),'authorization_reference':f'SYNTHETIC-REF-{n:03}', 'status':['rejected','revoked'][n%2]}
                db.execute('INSERT INTO release_dossiers('+','.join(item)+') VALUES ('+','.join('?' for _ in item)+')',list(item.values()))
    def read(self,**params):
        r=self.c.get('/m/releases/directory',params=params);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.headers['Cache-Control'],'no-store');return r.json()
    def test_all_243_originals_reachable_and_stable(self):
        self.seed();ids=[]
        for offset in range(0,243,25):
            p=self.read(offset=offset);self.assertEqual(p['total'],243);ids.extend(r['id'] for r in p['items']);self.assertEqual(p['has_more'],offset+25<243)
        self.assertEqual(ids,list(range(243,0,-1)))
        self.assertEqual(len(self.read(offset=225)['items']),18)
        self.assertEqual(self.read(offset=999)['items'],[])
    def test_literal_search_precedes_count_and_page(self):
        self.seed();self.assertEqual(self.read(q='synthetic-ref-00')['total'],9)
        self.assertEqual(self.read(q='_%')['total'],0)
        self.assertEqual(self.read(q='RELEASE-TEST')['total'],243)
        self.assertEqual(self.read(q='synthetic-reviewer')['total'],243)
        item=self.read(q='SYNTHETIC-REF-001')['items'][0];self.assertEqual(item['id'],2)
    def test_invalid_bounds_and_unsigned_private_read(self):
        for params in ({'offset':-1},{'offset':2147483648},{'q':'a'*101}):
            r=self.c.get('/m/releases/directory',params=params);self.assertEqual(r.status_code,422);self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.f.f.app.dependency_overrides.clear();r=self.c.get('/m/releases/directory');self.assertEqual(r.status_code,401);self.assertEqual(r.headers['Cache-Control'],'no-store')
    def test_ordinary_read_does_not_mutate_original_tables(self):
        self.seed();self.f.f.user.is_admin=False
        with connection() as db:before=list(db.iterdump())
        self.assertEqual(self.read()['total'],243)
        with connection() as db:self.assertEqual(before,list(db.iterdump()))
    def test_current_status_recalculated_without_overwriting_frozen_history(self):
        self.seed()
        with connection() as db:db.execute("UPDATE units SET revision=revision+1,order_ref='CHANGED' WHERE id='RELEASE-TEST'")
        items=self.read(offset=225)['items'];self.assertTrue(all(i['effective_status']=='evidence_changed' for i in items if i['status'] in ('pending_review','released')))
        self.assertTrue(all(i['effective_status']==i['status'] for i in items if i['status'] in ('rejected','revoked')))
        original=self.c.get('/m/releases/'+str(self.first['id'])).json();self.assertEqual(original['snapshot'],self.first['snapshot'])
    def test_unreadable_original_has_controlled_error_without_partial_items(self):
        self.seed()
        with connection() as db:db.execute("UPDATE release_dossiers SET snapshot='PRIVATE-BROKEN-PAYLOAD' WHERE id=240")
        r=self.c.get('/m/releases/directory');self.assertEqual(r.status_code,503);self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertNotIn('PRIVATE-BROKEN',r.text);self.assertNotIn('items',json.loads(r.text))
    def test_missing_product_is_source_failure_and_page_cost_is_bounded(self):
        from unittest.mock import patch
        import app.routers.manufacturing_release as module
        self.seed()
        with patch.object(module,'evidence',wraps=module.evidence) as mock:
            self.assertEqual(self.read()['total'],243);self.assertEqual(mock.call_count,1)
        from fastapi import HTTPException
        with patch.object(module,'evidence',side_effect=HTTPException(404,'missing source')):r=self.c.get('/m/releases/directory');self.assertEqual(r.status_code,503);self.assertEqual(r.headers['Cache-Control'],'no-store')

    def test_unreadable_selected_dossier_has_private_controlled_error(self):
        with connection() as db:db.execute("UPDATE release_dossiers SET snapshot='PRIVATE-BROKEN' WHERE id=?",(self.first['id'],))
        r=self.c.get('/m/releases/'+str(self.first['id']));self.assertEqual(r.status_code,503);self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertNotIn('PRIVATE-BROKEN',r.text)
    def test_unreadable_current_process_evidence_has_private_controlled_error(self):
        with connection() as db:db.execute("UPDATE events SET payload='PRIVATE-BROKEN' WHERE unit_id='RELEASE-TEST'")
        r=self.c.get('/m/releases/check/RELEASE-TEST');self.assertEqual(r.status_code,503);self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertNotIn('PRIVATE-BROKEN',r.text)
