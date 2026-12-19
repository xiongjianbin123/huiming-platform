import copy
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('factory_catalog_check', Path(__file__).resolve().parents[1]/'scripts/check_factory_catalog.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class FactoryCatalogConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.directory = {'equipment': [{'id': 'E1', 'name': '上板机', 'sopId': 'S1', 'zoneId': 'Z1', 'position': [1, 0, 2]}], 'processes': [{'id': 'S1', 'order': 1, 'name': '上板操作'}], 'zones': [{'id': 'Z1', 'name': '上板区'}]}
        self.platform = copy.deepcopy(self.directory)
        self.directory['products'] = [{'id': 'P1', 'name': '合成产品', 'model': 'MODEL-1', 'tables': [{'title': '参数', 'rows': [[{'text': '测试值', 'colSpan': 1, 'rowSpan': 1}]]}]}]
        self.platform['products'] = copy.deepcopy(self.directory['products'])

    def test_public_projection_ignores_nonpublic_and_visual_fields(self):
        self.directory['equipment'][0].update(vendor='private', sizeM=[1, 2, 3])
        self.assertEqual(module.compare(self.platform, self.directory), [])

    def test_identity_position_and_process_drift_are_detected(self):
        self.platform['equipment'][0].update(name='wrong', position=[2, 0, 1], sopId='missing')
        differences = module.compare(self.platform, self.directory)
        self.assertEqual({d['field'] for d in differences}, {'name', 'position', 'sopId'})
        self.assertTrue(any(d['reason']=='unknown-reference' for d in differences))

    def test_missing_objects_and_duplicate_ids_are_detected(self):
        self.platform['equipment'].append(copy.deepcopy(self.platform['equipment'][0]))
        self.platform['zones'] = []
        reasons = {d['reason'] for d in module.compare(self.platform, self.directory)}
        self.assertTrue({'duplicate-platform', 'missing-platform', 'unknown-reference'}.issubset(reasons))

    def test_product_model_and_technical_table_drift_are_detected(self):
        self.platform['products'][0]['model'] = 'OTHER-MODEL'
        self.platform['products'][0]['tables'][0]['rows'][0][0]['text'] = '另一个值'
        self.assertEqual({d['field'] for d in module.compare(self.platform, self.directory)}, {'model', 'tables'})
