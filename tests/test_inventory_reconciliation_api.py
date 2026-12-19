import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

class ReconciliationApiTests(unittest.TestCase):
    def test_registered_read_only_workbench_and_restored_sources(self):
        fixture=Path(__file__).parent/'fixtures/inventory_reconciliation_app.py'
        with tempfile.TemporaryDirectory(prefix='huiming-reconciliation-api-') as folder:
            result=subprocess.run([sys.executable,str(fixture.resolve())],cwd=folder,capture_output=True,text=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stderr[-4000:])
        self.assertTrue(all(json.loads(result.stdout.splitlines()[-1]).values()))
