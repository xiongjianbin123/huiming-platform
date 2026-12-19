import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('source_export', Path(__file__).resolve().parents[1] / 'cloud/export_source.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ExportTests(unittest.TestCase):
    def test_exports_code_but_not_data_secrets_or_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ['backend/app/main.py', 'backend/data/wms.db', '.runtime/backup.db',
                         'frontend/.env', 'backend/app/.env.py', 'backend/backend.log',
                         'frontend/src/.credentials.ts', 'frontend/src/App.tsx',
                         'frontend/public/platform-links.json', 'frontend/node_modules/index.js']:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('test')
            (root / 'backend/app/escape.py').symlink_to(root / 'backend/data/wms.db')
            self.assertEqual({str(p) for p in module.source_files(root)}, {
                'backend/app/main.py', 'frontend/src/App.tsx', 'frontend/public/platform-links.json'})


if __name__ == '__main__':
    unittest.main()
