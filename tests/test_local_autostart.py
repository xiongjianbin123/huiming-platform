"""Pure policy tests; all plist writes are in disposable folders."""
import unittest,sys,tempfile,plistlib,os
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import local_autostart as a
import local_supervisor as s
import local_services as services

class ConfigurationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve();self.path=self.root/'launch.plist'
 def tearDown(self):self.tmp.cleanup()
 def write(self,config):self.path.write_bytes(plistlib.dumps(config));self.path.chmod(0o600)
 def test_absolute_paths_roundtrip_and_no_secrets_or_login_shell(self):
  c=a.configuration();r=plistlib.loads(plistlib.dumps(c));self.assertEqual(c,r)
  self.assertTrue(c['KeepAlive']);self.assertTrue(c['RunAtLoad']);self.assertTrue(c['AbandonProcessGroup'])
  self.assertGreaterEqual(c['ThrottleInterval'],10);self.assertEqual(c['EnvironmentVariables']['HM_CONTINUOUS_RECOVERY'],'1')
  self.assertEqual(c['ProgramArguments'][-1],'watch');self.assertTrue(Path(c['ProgramArguments'][0]).is_absolute())
  self.assertFalse(any(k in c for k in ('UserName','GroupName','StartInterval')))
 def test_foreign_configuration_bad_permissions_and_symlink_are_not_adopted(self):
  c=a.configuration();self.write(c);self.assertEqual(a.validate(self.path),c)
  self.path.chmod(0o666)
  with self.assertRaises(RuntimeError):a.validate(self.path)
  self.write(c|{'WorkingDirectory':'/unrelated'})
  with self.assertRaises(RuntimeError):a.validate(self.path)
  other=self.root/'link.plist';other.symlink_to(self.path)
  with self.assertRaises(RuntimeError):a.validate(other)
 def test_install_does_not_overwrite_unknown_existing_file(self):
  self.write({'Label':a.LABEL,'ProgramArguments':['/bin/false']});before=self.path.read_bytes()
  with patch.object(a,'agent_path',return_value=self.path),patch.object(a,'ensure_loaded') as load:
   with self.assertRaises(RuntimeError):a.install()
  self.assertEqual(self.path.read_bytes(),before);load.assert_not_called()
 def test_launchctl_absence_and_domain_failure_are_distinct(self):
  with patch.object(a,'launchctl',return_value=type('R',(),{'returncode':113,'stderr':'Could not find service "sample" in domain for user gui: 501'})()):self.assertIsNone(a.loaded())
  with patch.object(a,'launchctl',return_value=type('R',(),{'returncode':1,'stderr':'Could not find domain'})()):
   with self.assertRaises(RuntimeError):a.loaded()
 def test_different_loaded_plist_is_not_signalled(self):
  response=type('R',(),{'returncode':0,'stdout':'path = /different.plist\npid = 1\n'})()
  with patch.object(a,'launchctl',return_value=response):
   with self.assertRaises(RuntimeError):a.loaded()
 def test_fixture_monitor_cannot_unload_real_agent(self):
  with patch.object(a,'installed',return_value=True),patch.object(a,'launchctl') as ctl:
   a.suspend_agent(self.root,self.root/'runtime')
  ctl.assert_not_called()
 def test_idempotent_ensure_loaded_does_not_stop_healthy_job(self):
  with patch.object(a,'validate'),patch.object(a,'loaded',return_value={'pid':123}),patch.object(s,'monitor_ready',return_value=True),patch.object(s,'stop_watch_only') as stop,patch.object(a,'launchctl') as ctl:
   a.ensure_loaded();a.ensure_loaded()
  stop.assert_not_called();ctl.assert_not_called()
 def test_graceful_suspend_before_stop_and_bootout_failure_prevents_service_stop(self):
  with patch.object(a,'suspend_agent',side_effect=RuntimeError('fixture failure')),patch.object(s,'Manager') as manager:
   self.assertFalse(s.stop_all())
  manager.assert_not_called()

class ContinuousRecoveryTests(unittest.TestCase):
 def test_five_failures_cool_down_then_resume_without_reset_on_watcher_restart(self):
  with tempfile.TemporaryDirectory() as folder:
   now=[100.];root=Path(folder);manager=services.Manager(root/'runtime',clock=lambda:now[0]);spec=services.Service('fixture',59999,root,('/bin/false',),'/',())
   services.write_json(manager.runtime/'fixture.health.json',{'failures':5})
   with patch.object(services,'identity',return_value=None),patch.object(services,'alive',return_value=False),patch.object(services,'occupied',return_value=False),patch.object(services.subprocess,'Popen',side_effect=OSError('fixture')) as spawn:
    r=manager.tick(spec,continuous=True);self.assertEqual(r['status'],'backoff');self.assertEqual(r['recovery_after'],400.)
    now[0]=399.;manager=services.Manager(manager.runtime,clock=lambda:now[0]);manager.tick(spec,continuous=True);spawn.assert_not_called()
    now[0]=401.;r=manager.tick(spec,continuous=True);self.assertEqual(r['failures'],1);self.assertEqual(spawn.call_count,1)
 def test_foreign_port_stays_untouched_even_after_cooldown(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);manager=services.Manager(root/'runtime');spec=services.Service('fixture',59999,root,('/bin/false',),'/',())
   services.write_json(manager.runtime/'fixture.health.json',{'failures':5,'recovery_after':0})
   with patch.object(services,'identity',return_value=None),patch.object(services,'alive',return_value=False),patch.object(services,'occupied',return_value=True),patch.object(services.subprocess,'Popen') as spawn,patch.object(services.os,'kill') as kill:
    self.assertEqual(manager.tick(spec,continuous=True)['status'],'needs_attention')
   spawn.assert_not_called();kill.assert_not_called()

class LoginEnabledTests(unittest.TestCase):
 def test_macos_enable_override_formats_and_absent_default(self):
  for value,expected in [('enabled',True),('disabled',False),('false',True),('true',False)]:
   r=type('R',(),{'stdout':f'"{a.LABEL}" => {value}'})()
   with patch.object(a,'launchctl',return_value=r):self.assertEqual(a.login_enabled(),expected)
  with patch.object(a,'launchctl',return_value=type('R',(),{'stdout':'disabled services = {}'})()):self.assertTrue(a.login_enabled())
  with patch.object(a,'launchctl',return_value=type('R',(),{'stdout':f'"{a.LABEL}" => UNKNOWN'})()):
   with self.assertRaises(RuntimeError):a.login_enabled()
