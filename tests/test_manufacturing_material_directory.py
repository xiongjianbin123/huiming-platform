import unittest,json
from uuid import uuid4
import test_manufacturing_trace as fixture
from app.manufacturing.store import connection

class MaterialDirectoryTests(unittest.TestCase):
 setUp=fixture.TraceTests.setUp
 tearDown=fixture.TraceTests.tearDown
 batch=fixture.TraceTests.batch
 def seed(self):
  self.batch()
  with connection() as db:
   r=dict(db.execute('SELECT * FROM material_lots LIMIT 1').fetchone());keys=[k for k in r if k!='id']
   for n in range(2,223):
    v=r|{'request_id':str(uuid4()),'supplier_lot':f'LOT-{n:03}'}
    db.execute('INSERT INTO material_lots('+','.join(keys)+') VALUES ('+','.join('?' for k in keys)+')',[v[k] for k in keys])
 def read(self,**params):
  r=self.client.get('/m/materials/directory',params=params);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.headers['cache-control'],'no-store');return r.json()
 def test_all_records_reachable_stable_order_and_full_total(self):
  self.seed();ids=[]
  for offset in range(0,222,25):
   b=self.read(offset=offset);self.assertEqual(b['total'],222);ids.extend(r['id'] for r in b['items'])
  self.assertEqual(ids,list(range(222,0,-1)))
 def test_filter_before_paging_and_literal_wildcards(self):
  self.seed();b=self.read(q='LOT-00');self.assertEqual(b['total'],9)
  self.assertEqual(self.read(q='_%')['total'],0)
  self.assertEqual(self.read(q='测试供应商',offset=200)['total'],222)
  self.assertEqual(self.read(q='测试物料')['total'],222)
 def test_corrupt_snapshot_kept_visible_but_not_selectable(self):
  self.batch()
  with connection() as db:db.execute("UPDATE material_lots SET source_snapshot='PRIVATE-CORRUPT'")
  b=self.read();self.assertEqual(b['total'],1);self.assertFalse(b['items'][0]['source_readable']);self.assertNotIn('PRIVATE-CORRUPT',json.dumps(b))
 def test_valid_json_with_wrong_shape_is_unreadable(self):
  self.batch()
  with connection() as db:db.execute("UPDATE material_lots SET source_snapshot='[]'")
  self.assertFalse(self.read()['items'][0]['source_readable'])
 def test_detail_wrong_source_returns_controlled_error_and_preserves_record(self):
  self.batch()
  for raw in ('PRIVATE-CORRUPT','null','[]','{"code":{},"name":"bad","unit":"个"}'):
   with connection() as db:
    db.execute('UPDATE material_lots SET source_snapshot=?',(raw,));before=list(db.iterdump())
   r=self.client.get('/m/materials/lots/1');self.assertEqual(r.status_code,503,r.text)
   self.assertEqual(r.headers['cache-control'],'no-store');self.assertNotIn(raw,r.text)
   with connection() as db:self.assertEqual(before,list(db.iterdump()))
 def test_read_only_permissions_bounds_and_no_store(self):
  self.batch();self.user.is_admin=False
  with connection() as db:before=list(db.iterdump())
  self.read()
  with connection() as db:self.assertEqual(before,list(db.iterdump()))
  for query in ('offset=-1','q='+'x'*101):self.assertEqual(self.client.get('/m/materials/directory?'+query).status_code,422)
  self.app.dependency_overrides.clear();self.assertEqual(self.client.get('/m/materials/directory').status_code,401)
