import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class QualityApiTests(unittest.TestCase):
    def test_registered_erp_quality_workflow_and_restored_apis(self):
        fixture = Path(__file__).resolve().parent / 'fixtures/material_issue_quality_app.py'
        with tempfile.TemporaryDirectory(prefix='huiming-issue-quality-api-') as directory:
            result = subprocess.run([sys.executable, str(fixture)], cwd=directory, capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr[-4000:])
        self.assertTrue(all(json.loads(result.stdout.splitlines()[-1]).values()))
