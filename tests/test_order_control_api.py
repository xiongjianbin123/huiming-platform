import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class RegisteredOrderControlTests(unittest.TestCase):
    def test_registered_order_quality_delivery_and_restored_api_are_read_only(self):
        with tempfile.TemporaryDirectory(prefix='huiming-control-registered-') as folder:
            r = subprocess.run([sys.executable,str(Path(__file__).resolve().parent/'fixtures/order_control_app.py')],cwd=folder,text=True,capture_output=True,timeout=45)
        self.assertEqual(r.returncode,0,r.stderr[-3500:])
        proof = json.loads(r.stdout.splitlines()[-1])
        self.assertTrue(proof['registered_api'] and proof['restored_api'] and proof['restored_read_immutable'])
        self.assertEqual((proof['units'],proof['released'],proof['in_process'],proof['attention']),(29,1,1,1))
