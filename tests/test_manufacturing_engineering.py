import copy
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'backend'))
from app.deps_wms_auth import get_current_wms_user
from app.routers import manufacturing_engineering as module

class ManufacturingEngineeringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.content = b'isolated synthetic engineering evidence'
        (self.root/'source.xlsx').write_bytes(self.content)
        (self.root/'tour.ts').write_bytes(b'test-tour')
        self.original = module.EVIDENCE
        self.evidence = copy.deepcopy(self.original)
        self.evidence['documents'] = [{
            'id': 'DOC-TEST', 'title': '测试冲突文件', 'filename': '测试.xlsx', 'relative_path': 'source.xlsx',
            'sha256': hashlib.sha256(self.content).hexdigest(), 'kind': 'sop', 'state': 'conflict',
            'process_ids': ['H-SOP-01'], 'equipment_ids': [], 'version': 'test', 'notes': ['测试差异'],
        }]
        self.evidence['factory_source'] = {'file': 'tour.ts', 'sha256': hashlib.sha256(b'test-tour').hexdigest()}
        self.patch = patch.object(module, 'EVIDENCE', self.evidence); self.patch.start()
        self.env = patch.dict(os.environ, HM_ENGINEERING_ROOT=str(self.root), HM_FACTORY_ROOT=str(self.root)); self.env.start()
        self.app = FastAPI(); self.app.include_router(module.router, prefix='/m')
        self.user = SimpleNamespace(username='test', is_admin=True)
        self.app.dependency_overrides[get_current_wms_user] = lambda: self.user
        self.client = TestClient(self.app)

    def tearDown(self):
        self.patch.stop(); self.env.stop(); self.temp.cleanup(); module._hash_cache.clear()

    def test_all_evidence_and_files_require_authentication(self):
        self.user.is_admin = False
        for path in ['/m/engineering', '/m/engineering/documents/DOC-TEST/file']:
            self.assertEqual(self.client.get(path).status_code, 403)
        self.app.dependency_overrides.clear()
        for path in ['/m/engineering', '/m/engineering/documents/DOC-TEST/file']:
            self.assertEqual(self.client.get(path).status_code, 401)

    def test_conflict_and_provenance_survive_filters_without_private_paths(self):
        response = self.client.get('/m/engineering?equipment_id=SZ-PROD-001').json()
        document = response['documents'][0]
        self.assertEqual(document['state'], 'conflict')
        self.assertEqual(document['source_state'], 'available')
        self.assertEqual(response['approval_status'], 'not_reviewed')
        self.assertNotIn('source_root', response); self.assertNotIn('relative_path', document)
        self.assertEqual(self.client.get('/m/engineering?process_id=H-SOP-01').json()['documents'][0]['id'], 'DOC-TEST')
        self.assertEqual(self.client.get('/m/engineering?process_id=H-SOP-02').json()['documents'], [])
        self.assertEqual(self.client.get('/m/engineering?equipment_id=UNKNOWN').status_code, 422)

    def test_download_returns_exact_snapshot_bytes_and_no_cache(self):
        response = self.client.get('/m/engineering/documents/DOC-TEST/file')
        self.assertEqual(response.status_code, 200); self.assertEqual(response.content, self.content)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertIn('filename*=UTF-8', response.headers['content-disposition'])
        self.assertEqual(self.client.get('/m/engineering/documents/UNKNOWN/file').status_code, 404)

    def test_changed_original_is_flagged_and_cannot_be_downloaded_as_old_version(self):
        self.client.get('/m/engineering')
        (self.root/'source.xlsx').write_bytes(b'changed original evidence')
        self.assertEqual(self.client.get('/m/engineering').json()['documents'][0]['source_state'], 'changed')
        self.assertEqual(self.client.get('/m/engineering/documents/DOC-TEST/file').status_code, 409)
        (self.root/'source.xlsx').unlink()
        self.assertEqual(self.client.get('/m/engineering').json()['documents'][0]['source_state'], 'unavailable')
        self.assertEqual(self.client.get('/m/engineering/documents/DOC-TEST/file').status_code, 404)

    def test_path_escape_and_symlink_escape_are_rejected(self):
        outside = self.root.parent/(self.root.name+'-outside.xlsx')
        outside.write_bytes(self.content)
        try:
            for relative in ['../'+outside.name, str(outside)]:
                self.evidence['documents'][0]['relative_path'] = relative
                self.assertEqual(self.client.get('/m/engineering/documents/DOC-TEST/file').status_code, 403)
            (self.root/'escape.xlsx').symlink_to(outside)
            self.evidence['documents'][0]['relative_path'] = 'escape.xlsx'
            self.assertEqual(self.client.get('/m/engineering/documents/DOC-TEST/file').status_code, 403)
        finally:
            outside.unlink()

    def test_tour_changes_are_not_silently_claimed_consistent(self):
        self.assertEqual(self.client.get('/m/engineering').json()['factory_source_state'], 'available')
        (self.root/'tour.ts').write_bytes(b'updated-tour')
        self.assertEqual(self.client.get('/m/engineering').json()['factory_source_state'], 'changed')
        (self.root/'tour.ts').unlink()
        self.assertEqual(self.client.get('/m/engineering').json()['factory_source_state'], 'unavailable')

    def test_real_manifest_ids_and_relations_reference_existing_factory_objects(self):
        original = self.original
        documents = original['documents']; nodes = original['tour_nodes']
        self.assertEqual(len(documents), 18); self.assertEqual(len({d['id'] for d in documents}), 18)
        for doc in documents:
            self.assertTrue(set(doc['equipment_ids']).issubset(module.EQUIPMENT))
            self.assertTrue(set(doc['process_ids']).issubset(module.PROCESSES))
        for node in nodes:
            self.assertIn(node['equipment_id'], module.EQUIPMENT)
            self.assertTrue(set(node['process_ids']).issubset(module.PROCESSES))
        self.assertEqual({n['name'] for n in nodes if n['state']=='review'}, {'装配', '包装'})
        self.assertEqual(set(original['processes_without_tour']), {'H-SOP-08', 'H-SOP-11'})
