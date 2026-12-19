import unittest,sys,json,subprocess
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
sys.path[:0]=[str(Path('backend').resolve()),str(Path('scripts').resolve())]
from app.manufacturing import local_runtime as backend
from app.routers.manufacturing_recovery import local_services_status
import local_runtime_report as status
from fastapi import HTTPException

class RuntimeTests(unittest.TestCase):
 def test_non_admin_rejected_before_process_probe(self):
  with patch.object(backend,'report') as read:
   with self.assertRaises(HTTPException) as caught:local_services_status(SimpleNamespace(is_admin=False))
  self.assertEqual(caught.exception.status_code,403);read.assert_not_called()
 def test_fixed_command_and_scope_only_no_caller_input(self):
  v={'scope':'current_user_login','services':[{'name':n} for n in ('api','platform','factory')]}
  with patch.object(backend.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=json.dumps(v))) as run:self.assertEqual(backend.report(),v)
  cmd=run.call_args.args[0];self.assertEqual(len(cmd),2);self.assertTrue(cmd[1].endswith('/scripts/local_runtime_report.py'));self.assertFalse(run.call_args.kwargs.get('shell',False))
 def test_timeout_bad_report_and_failed_exit_are_unknown_not_green(self):
  for response in [SimpleNamespace(returncode=1,stdout=''),SimpleNamespace(returncode=0,stdout='bad'),SimpleNamespace(returncode=0,stdout='{}')]:
   with patch.object(backend.subprocess,'run',return_value=response):
    with self.assertRaises(HTTPException) as e:backend.report()
    self.assertEqual(e.exception.status_code,503)
  with patch.object(backend.subprocess,'run',side_effect=subprocess.TimeoutExpired('fixture',12)):
   with self.assertRaises(HTTPException):backend.report()
 def test_healthy_http_without_owned_identity_never_claims_ready(self):
  rows=[{'name':n,'port':port,'process_exists':True,'identity_verified':False,'owned_listener':False,'healthy':True} for n,port in [('api',8000),('platform',5173),('factory',5179)]]
  with patch.object(status.monitor,'status',return_value={'monitor_ready':False,'current_services':rows}),patch.object(status.agent,'status',side_effect=RuntimeError('fixture')):
   v=status.report()
  self.assertFalse(v['monitor_ready']);self.assertTrue(all(i['state']=='unknown' for i in v['services']));self.assertIsNone(v['agent']['loaded'])

class RuntimeApiTests(unittest.TestCase):
 def test_registered_route_auth_no_store_and_unknown_failure(self):
  from fastapi import FastAPI
  from fastapi.testclient import TestClient
  from app.routers.manufacturing_recovery import router
  from app.deps_wms_auth import get_current_wms_user
  app=FastAPI();app.include_router(router,prefix='/api/manufacturing');client=TestClient(app)
  with patch.object(backend,'report',return_value={'scope':'current_user_login','services':[]}) as read:
   r=client.get('/api/manufacturing/recovery/services');self.assertEqual(r.status_code,401);self.assertEqual(r.headers['cache-control'],'no-store');read.assert_not_called()
   app.dependency_overrides[get_current_wms_user]=lambda:SimpleNamespace(is_admin=False)
   r=client.get('/api/manufacturing/recovery/services');self.assertEqual(r.status_code,403);read.assert_not_called()
   app.dependency_overrides[get_current_wms_user]=lambda:SimpleNamespace(is_admin=True)
   r=client.get('/api/manufacturing/recovery/services');self.assertEqual(r.status_code,200);self.assertEqual(r.headers['cache-control'],'no-store')
  with patch.object(backend,'report',side_effect=HTTPException(503,'fixture')):
   r=client.get('/api/manufacturing/recovery/services');self.assertEqual(r.status_code,503);self.assertEqual(r.headers['cache-control'],'no-store')
