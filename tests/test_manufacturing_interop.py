import copy,hashlib,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from fastapi import FastAPI
from fastapi.testclient import TestClient
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.routers import manufacturing_interop as router
from app.manufacturing import interop as m
from app.deps_wms_auth import get_current_wms_user

class InteropTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.content=b'isolated document source';(self.root/'reference.docx').write_bytes(self.content)
  data=copy.deepcopy(m.DATA)
  for d in data['documents']:d['relative_path']='reference.docx';d['sha256']=hashlib.sha256(self.content).hexdigest()
  self.patches=[patch.object(m,'DATA',data),patch.object(m,'DOCS',{d['id']:d for d in data['documents']}),patch.dict(os.environ,HM_ENGINEERING_ROOT=str(self.root))]
  for p in self.patches:p.start()
  self.app=FastAPI();self.app.include_router(router.router,prefix='/m');self.user=SimpleNamespace(username='synthetic',is_admin=True);self.app.dependency_overrides[get_current_wms_user]=lambda:self.user;self.c=TestClient(self.app)
 def tearDown(self):
  for p in reversed(self.patches):p.stop()
  self.temp.cleanup()
 def check(self,ident='common:A.12',text='{}',**changes):
  return self.c.post('/m/interop/contracts/'+ident+'/check',json={'contract_sha256':m.digest(m.contract(ident)),'payload_text':text,**changes})
 def test_all_routes_require_admin_and_auth_no_metadata_leak(self):
  paths=['/m/interop','/m/interop/contracts/common:A.12','/m/interop/production-orders/1','/m/interop/documents/common/file']
  self.user.is_admin=False
  for p in paths:self.assertEqual(self.c.get(p).status_code,403)
  self.assertEqual(self.check().status_code,403);self.app.dependency_overrides.clear()
  for p in paths:self.assertEqual(self.c.get(p).status_code,401)
  self.assertEqual(self.check().status_code,401)
 def test_original_contract_provenance_and_candidates_no_private_path(self):
  r=self.c.get('/m/interop').json();self.assertEqual(len(r['contracts']),40);self.assertNotIn('relative_path',json.dumps(r));self.assertNotIn('fields',r['contracts'][0])
  r=self.c.get('/m/interop/contracts/electric:A.8');self.assertEqual(r.headers['cache-control'],'no-store');r=r.json();self.assertEqual(r['equipment_ids'],['SZ-PROD-007']);self.assertTrue(all(f['row_index']>=2 for f in r['fields']));self.assertEqual(len(r['captions']),2);self.assertEqual(r['external_readiness'] if 'external_readiness' in r else 'not_verified','not_verified')
 def test_exact_source_files_not_changed_hidden_contract_and_rejected_old_bytes(self):
  r=self.c.get('/m/interop/documents/common/file');self.assertEqual(r.content,self.content);self.assertEqual(r.headers['cache-control'],'no-store');self.assertIn('wordprocessingml',r.headers['content-type'])
  (self.root/'reference.docx').write_bytes(b'changed');self.assertEqual(self.c.get('/m/interop').json()['contracts'],[]);self.assertEqual(self.c.get('/m/interop/contracts/common:A.12').status_code,409);self.assertEqual(self.check().status_code,409);self.assertEqual(self.c.get('/m/interop/documents/common/file').status_code,409)
  (self.root/'reference.docx').unlink();self.assertEqual(self.c.get('/m/interop/documents/common/file').status_code,404)
 def test_missing_required_without_fabricated_defaults(self):
  r=self.check().json();self.assertEqual(r['status'],'invalid');self.assertIn('poItemId',r['missing']);self.assertEqual(r['external_readiness'],'not_verified');self.assertNotIn('normalized_payload',r)
 def test_long_numbers_preserved_beyond_javascript_safe_integer(self):
  r=self.check(text='{"soItemNo":9223372036854775807}').json();self.assertIn('soItemNo',r['checked_fields']);self.assertFalse(any(e['field']=='soItemNo' for e in r['errors']))
 def test_exact_decimal_scale_and_no_rounding(self):
  for token,okay in [('123456789012.123',True),('1.23000',True),('1.0001',False),('1234567890123.1',False),('"1.23"',False),('true',False),('0',True)]:
   r=self.check(text='{"amount":'+token+'}').json();self.assertEqual(not any(e['field']=='amount' for e in r['errors']),okay,token)
 def test_invalid_json_duplicate_keys_at_any_level_nonfinite_and_depth_rejected(self):
  for text in ('[]','{"a":1,"a":2}','{"x":{"a":1,"a":2}}','{"amount":NaN}','{"amount":Infinity}','{"x":'+('['*18)+'1'+(']'*18)+'}'):
   self.assertEqual(self.check(text=text).status_code,422,text)
  self.assertEqual(self.check(text='{"x":['+','.join('1' for _ in range(1001))+']}').status_code,422)
 def test_bool_is_not_integer_and_excess_length_and_extra_field_review(self):
  r=self.check(text='{"ipoType":true,"materialsName":"'+('中'*51)+'","unknown":0}').json();self.assertTrue(any(e['field']=='ipoType' for e in r['errors']));self.assertTrue(any(e['field']=='materialsName' for e in r['errors']));self.assertTrue(any(e['field']=='unknown' for e in r['review']))
 def test_long_vs_multiple_item_id_conflict_is_review_not_inferred_conversion(self):
  r=self.check(text='{"poItemId":"123&456"}').json();self.assertFalse(any(e['field']=='poItemId' for e in r['errors']));self.assertTrue(any(e['field']=='poItemId' for e in r['review']));self.assertTrue(any(e['field']=='poItemId' for e in r['source_problems']));self.assertNotIn('poItemId',r['checked_fields'])
 def test_source_typos_and_unspecified_requirements_not_silently_fixed(self):
  c=m.contract('electric:A.16');f=next(f for f in c['fields'] if f['name']=='UNIT');self.assertEqual(f['type'],'Sting');r=self.check('electric:A.16','{"UNIT":"台"}').json();self.assertTrue(any(x['field']=='UNIT' for x in r['review']));self.assertTrue(r['source_problems']);self.assertEqual(r['external_readiness'],'not_verified')
 def test_declared_string_time_calendar_and_unconfirmed_timezone(self):
  r=self.check('electric:A.8','{"CHECK_TIME":"2025-02-30 12:00:00"}').json();self.assertTrue(any(e['field']=='CHECK_TIME' for e in r['errors']))
  r=self.check('electric:A.8','{"CHECK_TIME":"2025-02-28 12:00:00"}').json();self.assertFalse(any(e['field']=='CHECK_TIME' for e in r['errors']));self.assertTrue(any(e['field']=='CHECK_TIME' for e in r['review']))
 def test_nested_url_is_never_accessed_or_treated_as_verified_file(self):
  r=self.check('electric:A.1','{"INCOMING_INSPCTION_REPORT_ID":{"fileUrl":"http://127.0.0.1:1/private"}}').json();self.assertTrue(any(e['field']=='INCOMING_INSPCTION_REPORT_ID' for e in r['review']));self.assertEqual(r['external_readiness'],'not_verified')
 def test_stale_contract_hash_and_unknown_contract_fail(self):
  self.assertEqual(self.check(contract_sha256='0'*64).status_code,409);self.assertEqual(self.c.get('/m/interop/contracts/UNKNOWN').status_code,404);self.assertEqual(self.c.get('/m/interop/documents/UNKNOWN/file').status_code,404)
 def test_order_candidates_preserve_original_value_and_do_not_fill_external_ids(self):
  s={'id':1,'order_no':'SYNTHETIC-ORDER','product_code':'CODE','product_name':'合成产品','model':'XQ-FHZD-01','quantity':'1.0001','planned_start':None,'planned_finish':'2025-01-02','source':'erp','status':'待生产'}
  r=m.order_candidates(s);self.assertIn('1.0001',r['candidate_json']);self.assertNotIn('poItemId',r['candidate_json']);self.assertNotIn('dataSourceCreateTime',r['candidate_json']);self.assertNotIn('planStartDate',r['candidate_json']);self.assertTrue(any(e['field']=='amount' for e in m.validate(m.contract('common:A.12'),r['candidate_json'])['errors']))
 def test_no_field_source_writes_or_sample_values_after_check(self):
  before=list(self.root.iterdir());content=(self.root/'reference.docx').read_bytes();r=self.check(text='{"amount":1.23}');self.assertEqual(r.status_code,200);self.assertEqual(list(self.root.iterdir()),before);self.assertEqual((self.root/'reference.docx').read_bytes(),content)
 def test_all_candidates_belong_to_canonical_equipment(self):
  for c in m.DATA['contracts']:
   for ident in c['equipment_ids']:self.assertIn(ident,m.EQUIPMENT)
 def test_multidigit_source_section_titles_do_not_reuse_prior_section(self):
  self.assertIn('供货单',m.contract('common:A.21')['title']);self.assertIn('备品备件',m.contract('common:A.22')['title']);self.assertIn('产成品',m.contract('common:A.23')['title'])
 def test_real_extraction_matches_original_registered_source(self):
  import importlib.util
  spec=importlib.util.spec_from_file_location('extract',Path(__file__).resolve().parents[1]/'scripts/extract_interop_contracts.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);actual=module.extract()
  self.assertEqual(actual['contracts'],m.DATA['contracts']);self.assertEqual(sum(len(c['fields']) for c in actual['contracts']),583)
  for d in actual['documents']:self.assertEqual(hashlib.sha256((module.BASE/d['relative_path']).read_bytes()).hexdigest(),d['sha256'])

if __name__=='__main__':unittest.main()
