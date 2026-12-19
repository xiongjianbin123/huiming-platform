import json
import unittest
from uuid import uuid4
import test_manufacturing_genealogy as fixture
from app.manufacturing.store import connection


class ObjectDirectoryTests(unittest.TestCase):
    setUp = fixture.GenealogyTests.setUp
    setUpBase = fixture.GenealogyTests.setUpBase
    tearDown = fixture.GenealogyTests.tearDown
    create = fixture.GenealogyTests.create
    object = fixture.GenealogyTests.object

    def seed(self):
        self.create('U-000'); self.object('B-000')
        with connection() as db:
            unit = dict(db.execute('SELECT * FROM units').fetchone())
            board = dict(db.execute('SELECT * FROM trace_objects').fetchone())
            for n in range(1, 230):
                value = unit | {'id': f'U-{n:03}', 'created_at': '2025-01-01T00:00:00Z', 'order_ref': 'ORDER-OLD'}
                db.execute('INSERT INTO units('+','.join(value)+') VALUES ('+','.join('?' for _ in value)+')', list(value.values()))
            for n in range(1, 230):
                value = board | {'id': f'B-{n:03}', 'request_id': str(uuid4()), 'created_at': '2025-01-01T00:00:00Z'}
                db.execute('INSERT INTO trace_objects('+','.join(value)+') VALUES ('+','.join('?' for _ in value)+')', list(value.values()))
            for n in range(32):
                value = board | {'id': f'P-{n:03}', 'request_id': str(uuid4()), 'kind': 'package', 'created_at': '2025-01-01T00:00:00Z'}
                db.execute('INSERT INTO trace_objects('+','.join(value)+') VALUES ('+','.join('?' for _ in value)+')', list(value.values()))

    def read(self, **params):
        response = self.client.get('/m/genealogy/directory', params=params)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        return response.json()

    def test_full_mixed_directory_and_tie_break_order(self):
        self.seed(); keys = []
        for offset in range(0, 492, 25):
            page = self.read(offset=offset); self.assertEqual(page['total'], 492)
            keys.extend((r['kind'], r['id']) for r in page['items'])
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), 492)
        with connection() as db:
            expected = [(r['kind'], r['id']) for r in db.execute("SELECT 'unit' kind,id,created_at FROM units UNION ALL SELECT kind,id,created_at FROM trace_objects ORDER BY created_at DESC,kind,id")]
        self.assertEqual(keys, expected)

    def test_kind_filter_count_before_paging_and_unit_order_search(self):
        self.seed(); last = self.read(kind='unit', offset=225)
        self.assertEqual(last['total'], 230); self.assertEqual(len(last['items']), 5)
        self.assertFalse(last['has_more']); self.assertTrue(all(r['kind']=='unit' for r in last['items']))
        self.assertEqual(self.read(q='ORDER-OLD', kind='unit')['total'], 229)
        self.assertEqual(self.read(q='R1', kind='board')['total'], 230)

    def test_parent_layer_filter_applied_before_paging(self):
        self.seed()
        page = self.read(parent_kind='unit', parent_id='U-000', offset=225)
        self.assertEqual(page['total'], 230); self.assertEqual(len(page['items']), 5)
        self.assertTrue(all(r['kind']=='board' for r in page['items']))
        package = self.read(parent_kind='package', parent_id='P-000')
        self.assertEqual(package['total'], 261)
        self.assertTrue(all(r['kind'] in ('unit','package') and r['id']!='P-000' for r in package['items']))
        self.assertEqual(self.read(parent_kind='board', parent_id='B-000')['total'], 0)

    def test_literal_wildcards_and_scope_validation(self):
        self.seed(); self.assertEqual(self.read(q='_%')['total'], 0)
        for params in ({'offset':-1},{'offset':2147483648},{'q':'x'*101},{'kind':'invalid'}, {'parent_kind':'unit'}, {'parent_id':'U-000'}):
            self.assertEqual(self.client.get('/m/genealogy/directory', params=params).status_code, 422)
        self.assertEqual(self.client.get('/m/genealogy/directory', params={'parent_kind':'unit','parent_id':'MISSING'}).status_code, 404)

    def test_ordinary_authenticated_read_only_and_no_store(self):
        self.seed(); self.user.is_admin=False
        with connection() as db: before=list(db.iterdump())
        self.assertEqual(self.read()['total'], 492)
        with connection() as db: self.assertEqual(before,list(db.iterdump()))
        self.app.dependency_overrides.clear()
        self.assertEqual(self.client.get('/m/genealogy/directory').status_code, 401)

    def test_same_id_in_unit_and_board_remain_distinct(self):
        self.create('SAME-ID'); self.object('SAME-ID')
        self.assertEqual({r['kind'] for r in self.read(q='SAME-ID')['items']}, {'unit','board'})
        self.assertEqual(self.read(parent_kind='unit',parent_id='SAME-ID')['total'], 1)

    def test_failed_directory_clears_result_instead_of_partial_data(self):
        self.create()
        with connection() as db: db.execute('DROP TABLE trace_objects')
        response=self.client.get('/m/genealogy/directory')
        self.assertEqual(response.status_code,503)
        self.assertEqual(response.headers['cache-control'],'no-store')
        self.assertNotIn('items',json.loads(response.text))

    def test_unit_material_isolation_references_preserved(self):
        from app.routers import manufacturing_quarantine
        self.app.include_router(manufacturing_quarantine.router,prefix='/m')
        self.create('HOLD-UNIT'); lot,_=fixture.GenealogyTests.batch(self)
        response=self.client.post('/m/units/HOLD-UNIT/materials',json={'request_id':str(uuid4()),'revision':0,'lot_id':lot['id'],'quantity':'1','occurred_on':self.clock.date().isoformat(),'evidence':'隔离测试批次装配记录'})
        self.assertEqual(response.status_code,201,response.text)
        from app.manufacturing.store import now
        response=self.client.post('/m/material-holds',json={'request_id':str(uuid4()),'lot_id':lot['id'],'title':'来料待核查','owner':'测试质量员','detected_at':now(),'evidence':'隔离测试实际批次异常'})
        self.assertEqual(response.status_code,201,response.text)
        hold=response.json()
        item=self.read(kind='unit',q='HOLD-UNIT')['items'][0]
        self.assertEqual([h['id'] for h in item['material_holds']],[hold['id']])
