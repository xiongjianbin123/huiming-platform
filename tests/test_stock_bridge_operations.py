import unittest,sys
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path('backend').resolve()))
from app.manufacturing.stock_bridge_runtime import BridgeMonitor,runtime_report
from app.manufacturing.stock_bridge_operations import report
import test_stock_bridge as fixture
from app.models.stock_bridge import BridgeRequest,BridgePosition
from app.models.inventory import Inventory
from app.manufacturing import stock_bridge as b

class MonitorTests(unittest.TestCase):
 def test_not_started_disabled_stopped_delayed_are_not_running(self):
  clock=[0];monitor=BridgeMonitor(True,lambda:clock[0]);live=SimpleNamespace(done=lambda:False)
  self.assertEqual(runtime_report(SimpleNamespace())['state'],'unknown')
  self.assertEqual(monitor.report(None)['state'],'unknown')
  self.assertEqual(BridgeMonitor(False).report(None)['state'],'disabled')
  self.assertEqual(monitor.report(live)['state'],'starting')
  monitor.begin();monitor.finish(groups=0,applied=0,blocked=0)
  self.assertEqual(monitor.report(live)['state'],'running')
  clock[0]=46;self.assertEqual(monitor.report(live)['state'],'delayed')
  self.assertEqual(monitor.report(SimpleNamespace(done=lambda:True))['state'],'stopped')
 def test_failed_cycle_never_reuses_previous_success_counts(self):
  m=BridgeMonitor(True);live=SimpleNamespace(done=lambda:False)
  m.begin();m.finish(groups=3,applied=4,blocked=1);self.assertEqual(m.report(live)['applied'],4)
  m.begin();m.finish(error='合成库读取失败');s=m.report(live)
  self.assertEqual(s['state'],'retrying');self.assertIsNone(s['groups']);self.assertIsNone(s['applied'])
  m.begin();m.finish(groups=2,applied=0,blocked=0);self.assertEqual(m.report(live)['state'],'running')
 def test_restart_resets_instance_and_completion_not_persistent_evidence(self):
  a=BridgeMonitor(True);a.finish(groups=1,applied=1,blocked=0);z=BridgeMonitor(True)
  self.assertNotEqual(a.data['instance'],z.data['instance']);self.assertIsNone(z.data['cycle_finished_at']);self.assertEqual(z.data['cycles'],0)

class OperationsTests(unittest.TestCase):
 def setUp(self):
  self.f=fixture.StockBridgeTests();self.f.setUp();self.erp=self.f.erp;self.wms=self.f.wms
 def tearDown(self):self.f.tearDown()
 def get(self,**kw):return report(self.erp,self.wms,fixture.REVIEWER,**kw)
 def test_pending_received_mismatch_and_independent_review_return_to_original(self):
  ident=self.f.enable();self.f.disposition('freeze','1')
  r=self.get();self.assertEqual((r['counts']['pending'],r['items'][0]['balances']['pending']),(1,1))
  b.sync(self.erp,self.wms,ident);self.assertEqual(self.get()['counts']['consistent'],1)
  self.erp.get(Inventory,2).现有数量=11;self.erp.commit()
  x,_=self.f.proposal('reconcile',ident);r=self.get();self.assertEqual((r['counts']['blocked'],r['counts']['review']),(1,1));self.assertTrue(next(v for v in r['items'] if v['id']==x)['can_review'])
  self.f.approve(x);r=self.get();self.assertEqual((r['counts']['consistent'],r['counts']['resolved']),(1,1))
  self.assertEqual(self.get(state='resolved')['items'][0]['mapping_id'],ident)
 def test_full_count_filter_last_page_and_roles_not_first_25(self):
  self.f.enable()
  for _ in range(28):self.f.proposal()
  r=self.get();self.assertEqual(r['scope_total'],29);self.assertEqual(r['counts']['review'],28);self.assertEqual(len(r['items']),25)
  last=self.get(state='review',page=2);self.assertEqual(last['total'],28);self.assertEqual(len(last['items']),3)
  q=self.get(q='合成');self.assertEqual(q['scope_total'],29)
  owner=report(self.erp,self.wms,fixture.OWNER,state='review');self.assertFalse(any(v['can_review'] for v in owner['items']))
  self.erp.get(Inventory,2).现有数量=11;self.erp.commit();r=self.get();self.assertEqual(r['counts']['stale'],28)
 def test_bad_request_and_missing_approval_positions_are_not_empty_or_consistent(self):
  ident=self.f.enable();bad,_=self.f.proposal();self.wms.get(BridgeRequest,bad).payload='{}';self.wms.commit()
  r=self.get();v=next(v for v in r['items'] if v['id']==bad);self.assertEqual(v['state'],'unknown');self.assertIsNone(v['balances'])
  p=self.wms.query(BridgePosition).filter_by(mapping_id=ident).one();self.wms.delete(p);self.wms.commit()
  r=self.get();self.assertEqual(r['counts']['unknown'],2);self.assertEqual(r['counts']['consistent'],0)
 def test_caches_receipt_parse_for_active_groups_and_never_changes_stock(self):
  self.f.enable();before=self.f.quantity()
  with patch.object(b,'sources',wraps=b.sources) as source:self.get();self.assertEqual(source.call_count,1)
  self.assertEqual(self.f.quantity(),before)
