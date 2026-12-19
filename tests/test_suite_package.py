import importlib.util
import tempfile
import unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('suite_package',Path(__file__).resolve().parents[1]/'cloud/package_suite.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class SuitePackageTests(unittest.TestCase):
    def test_runtime_reference_and_public_model_assets_are_included(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            names=['backend/app/manufacturing/engineering_evidence.json','backend/app/manufacturing/catalog.json','backend/app/main.py','frontend/public/knowledge/ai4i.zip','frontend/public/knowledge/maintenance-predictions.csv','scripts/check_factory_catalog.py','backend/scripts/import_excel.py']
            for name in names:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fixture')
            self.assertEqual(set(map(str,m.collect(root,'platform'))),set(names))
    def test_databases_secrets_dependencies_and_linked_paths_are_excluded(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for name in ['backend/data/wms.db','backend/data/excel/customer.xlsx','.runtime/backup.json','frontend/.env','frontend/src/.token.ts','frontend/node_modules/private.js','backend/app/secret.pem','docs/.credentials.json']:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fixture')
            (root/'backend/app/linked.py').symlink_to(root/'frontend/src/.token.ts')
            (root/'frontend/public').mkdir();(root/'frontend/public/linked').symlink_to(root/'frontend/node_modules',target_is_directory=True)
            self.assertEqual(m.collect(root,'platform'),[])
    def test_factory_includes_all_source_and_static_3d_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            names=['src/App.tsx','public/models/example.glb','public/data/equipment.json','tests/layout.test.mjs','package.json','pnpm-lock.yaml']
            for name in names:
                p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fixture')
            self.assertEqual(set(map(str,m.collect(root,'factory'))),set(names))
if __name__=='__main__': unittest.main()
