import csv
import importlib.util
import json
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('maintenance_eval',ROOT/'scripts/evaluate_public_maintenance.py')
eval_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(eval_module)
ARCHIVE=ROOT/'frontend/public/knowledge/ai4i.zip'

class PublicMaintenanceTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.report,cls.predictions=eval_module.evaluate(ARCHIVE)
 def test_exact_archive_and_disjoint_file_order_ranges(self):
  r=self.report
  self.assertEqual(r['source']['sha256'],eval_module.EXPECTED_ARCHIVE)
  groups=[set(range(v['start_udi'],v['end_udi']+1)) for v in r['partitions'].values()]
  self.assertEqual(set.union(*groups),set(range(1,10001)))
  for i in range(3):
   for j in range(i+1,3):self.assertFalse(groups[i]&groups[j])
  self.assertEqual(sum(v['positives'] for v in r['partitions'].values()),339)
 def test_original_label_and_identifier_columns_never_enter_model_inputs(self):
  self.assertFalse(set(self.report['model']['features'])&set(self.report['model']['excluded']))
  rows,x,y,_=eval_module.load_data(ARCHIVE)
  self.assertEqual(x.shape,(10000,8));self.assertEqual(set(y),{0,1})
  self.assertEqual(x[0].tolist(),[int(rows[0]['Type']==t) for t in ('H','L','M')]+[float(rows[0][f]) for f in eval_module.NUMERIC])
 def test_test_labels_cannot_affect_model_scores_or_threshold_choice(self):
  rows,x,y,sha=eval_module.load_data(ARCHIVE);changed=y.copy();changed[8000:]=1-changed[8000:]
  with patch.object(eval_module,'load_data',return_value=(rows,x,changed,sha)):
   report,predictions=eval_module.evaluate(ARCHIVE)
  self.assertEqual(report['threshold'],self.report['threshold'])
  self.assertEqual(report['validation_curve'],self.report['validation_curve'])
  self.assertEqual([p['score'] for p in predictions],[p['score'] for p in self.predictions])
  self.assertNotEqual(report['test'],self.report['test'])
 def test_test_feature_distribution_cannot_affect_validation_selection(self):
  rows,x,y,sha=eval_module.load_data(ARCHIVE);changed=x.copy();changed[8000:,3:]*=10
  with patch.object(eval_module,'load_data',return_value=(rows,changed,y,sha)):
   report,_=eval_module.evaluate(ARCHIVE)
  self.assertEqual(report['threshold'],self.report['threshold']);self.assertEqual(report['validation_curve'],self.report['validation_curve'])
 def test_metrics_reconcile_all_downloaded_predictions_and_baseline(self):
  rows=list(csv.DictReader(io.StringIO((ROOT/'frontend/public/knowledge/maintenance-predictions.csv').read_text())))
  self.assertEqual(len(rows),4000)
  test=[p for p in rows if p['partition']=='test']
  result=eval_module.metrics([int(p['actual']) for p in test],[float(p['score']) for p in test],self.report['threshold'])
  self.assertEqual(result,self.report['test']);self.assertEqual(self.report['baseline']['fn'],result['positives'])
  self.assertIsNone(self.report['baseline']['precision'])
  self.assertEqual(self.report['baseline']['recall'],0)
 def test_threshold_uses_validation_f2_and_deterministic_ties(self):
  r=self.report;selected=max(r['validation_curve'],key=lambda v:(v['f2'] or 0,-v['fp'],v['threshold']))
  self.assertEqual(r['threshold'],selected['threshold'])
  threshold,_=eval_module.select_threshold(np.array([0,1]),np.array([0.,1.]));self.assertEqual(threshold,.95)
 def test_report_reproduces_and_error_examples_are_original_test_rows(self):
  saved=json.loads((ROOT/'frontend/public/knowledge/maintenance-benchmark.json').read_text());self.assertEqual(saved,self.report)
  rows,_,_,_=eval_module.load_data(ARCHIVE)
  predictions={p['udi']:p for p in self.predictions if p['partition']=='test'}
  for e in saved['error_examples']:
   self.assertEqual(e['result'],predictions[e['udi']]['result'])
   self.assertEqual(e['values'],[rows[e['udi']-1]['Type']]+[rows[e['udi']-1][f] for f in eval_module.NUMERIC])
 def test_changed_archive_fails_before_training(self):
  with tempfile.TemporaryDirectory() as directory:
   p=Path(directory)/'altered.zip';p.write_bytes(b'not the licensed pinned archive')
   with self.assertRaisesRegex(ValueError,'archive changed'):eval_module.evaluate(p)

if __name__=='__main__':unittest.main()
