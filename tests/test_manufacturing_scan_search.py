import unittest
import test_manufacturing_handling as handling_fixture
from app.manufacturing.store import connection
from app.routers.manufacturing_search import router

class ScanSearchTests(unittest.TestCase):
    def setUp(self):
        self.f=handling_fixture.HandlingTests();self.f.setUp();self.f.app.include_router(router,prefix='/m');self.c=self.f.client
    def tearDown(self):self.f.tearDown()
    def find(self,q='',**kwargs):
        response=self.c.get('/m/search',params={'q':q,'kind':'handling_package',**kwargs})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.headers['cache-control'],'no-store');return response.json()
    def test_exact_package_code_links_to_existing_workbench(self):
        p,_=self.f.package();self.f.log(p)
        result=self.find('SYNTHETIC-JAR-01');self.assertEqual(result['total'],1)
        item=result['items'][0];self.assertTrue(item['exact']);self.assertEqual(item['status'],'handling_indexed')
        self.assertEqual(item['href'],'/manufacturing?section=handling&handling_package=1')
    def test_private_identity_counts_and_titles_never_exposed(self):
        self.f.package();self.f.user.is_admin=False
        result=self.find('SYNTHETIC-JAR-01');self.assertEqual(result['items'],[]);self.assertEqual(result['total'],0)
        scope=next(s for s in result['scopes'] if s['kind']=='handling_package')
        self.assertEqual(scope['state'],'restricted');self.assertIsNone(scope['records']);self.assertIsNone(scope['matches'])
    def test_corrupt_package_is_unavailable_not_successful_empty_or_real_status(self):
        self.f.package()
        with connection() as db:db.execute("UPDATE handling_packages SET content_sha256='changed'")
        result=self.find('SYNTHETIC-JAR-01');self.assertTrue(result['partial']);self.assertEqual(result['items'],[])
    def test_retained_history_without_package_reports_unavailable(self):
        self.f.package()
        with connection() as db:db.execute('DELETE FROM handling_packages')
        self.assertTrue(self.find()['partial'])
    def test_literal_search_and_pagination(self):
        for n in range(4):self.f.package(f'JAR-{n}',None)
        result=self.find('JAR-',offset=2,limit=2)
        self.assertEqual(result['total'],4);self.assertEqual([v['title'] for v in result['items']],['JAR-2','JAR-3'])
        self.assertFalse(result['has_more']);self.assertEqual(self.find('%')['total'],0)

if __name__=='__main__':unittest.main()
