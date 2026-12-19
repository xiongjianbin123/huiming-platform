import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

class ReturnApiTests(unittest.TestCase):
    def test_registered_return_and_isolated_restore(self):
        script=Path(__file__).parent/'fixtures/material_return_app.py'
        with tempfile.TemporaryDirectory(prefix='huiming-return-api-') as folder:
            r=subprocess.run([sys.executable,str(script.resolve())],cwd=folder,capture_output=True,text=True,timeout=45)
        self.assertEqual(r.returncode,0,r.stderr[-4000:])
        self.assertTrue(all(json.loads(r.stdout.splitlines()[-1]).values()))
