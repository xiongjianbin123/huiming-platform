import json,subprocess,sys,tempfile,unittest
from pathlib import Path
class DispositionApiTests(unittest.TestCase):
    def test_registered_independent_workflow_and_restored_original_receipt(self):
        with tempfile.TemporaryDirectory(prefix='huiming-disposition-api-') as folder:
            r=subprocess.run([sys.executable,str((Path(__file__).parent/'fixtures/inventory_disposition_app.py').resolve())],cwd=folder,text=True,capture_output=True,timeout=45)
        self.assertEqual(r.returncode,0,r.stderr[-4000:]);self.assertTrue(all(json.loads(r.stdout.splitlines()[-1]).values()))
