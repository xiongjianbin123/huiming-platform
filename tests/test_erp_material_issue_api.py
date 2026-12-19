import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

class MaterialIssueApiTests(unittest.TestCase):
    def test_actual_registered_workflow_and_three_database_restore(self):
        fixture=Path(__file__).resolve().parent/'fixtures/material_issue_app.py'
        with tempfile.TemporaryDirectory(prefix='huiming-issue-api-') as directory:
            result=subprocess.run([sys.executable,str(fixture)],cwd=directory,capture_output=True,text=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stderr[-4000:])
        report=json.loads(result.stdout.splitlines()[-1])
        self.assertTrue(all(report.values()))
