import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

class RegisteredShipmentTests(unittest.TestCase):
    def test_registered_delivery_replacement_customer_scope_and_restored_idempotency(self):
        with tempfile.TemporaryDirectory(prefix='huiming-shipping-api-') as folder:
            r=subprocess.run([sys.executable,str(Path(__file__).resolve().parent/'fixtures/shipment_app.py')],cwd=folder,text=True,capture_output=True,timeout=60)
        self.assertEqual(r.returncode,0,r.stderr[-4000:]);self.assertTrue(all(json.loads(r.stdout.splitlines()[-1]).values()))
