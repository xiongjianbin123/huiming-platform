import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

class StockDocumentApiTests(unittest.TestCase):
    def test_actual_registered_three_kinds_and_three_database_restore(self):
        script=Path(__file__).parent/'fixtures/stock_document_app.py'
        with tempfile.TemporaryDirectory(prefix='huiming-stock-documents-api-') as folder:
            r=subprocess.run([sys.executable,str(script.resolve())],cwd=folder,capture_output=True,text=True,timeout=45)
        self.assertEqual(r.returncode,0,r.stderr[-4000:])
        self.assertTrue(all(json.loads(r.stdout.splitlines()[-1]).values()))
