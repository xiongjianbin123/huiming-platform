"""Recovery is exercised on disposable ports and processes, never formal services."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import local_services as services
import local_supervisor as supervisor


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.spec = services.Service('fixture', 59999, self.root, (sys.executable, '-m', 'http.server', '59999'), '/', (b'fixture',))
        self.now = 100.
        self.manager = services.Manager(self.root / 'runtime', clock=lambda: self.now)
        self.current = {'pid': 54321, 'started': 'fixture start', 'command': ' '.join(self.spec.command), 'cwd': str(self.root)}
        services.write_json(self.manager.runtime / 'fixture.json', {'pid': 54321, 'identity': self.current, 'booted_at': 0})

    def tearDown(self):
        self.temp.cleanup()

    def tick(self, current=None, health=False, busy=False, listener=False):
        with patch.object(services, 'identity', return_value=current), patch.object(services, 'alive', return_value=current is not None), patch.object(services, 'healthy', return_value=health), patch.object(services, 'occupied', return_value=busy), patch.object(services, 'owned_listener', return_value=listener):
            return self.manager.tick(self.spec)

    def test_reused_pid_is_never_signalled_or_adopted_from_a_healthy_port(self):
        foreign = self.current | {'started': 'different start'}
        with patch.object(services.os, 'kill') as kill:
            result = self.tick(foreign, health=True, busy=True, listener=True)
        self.assertEqual(result['status'], 'needs_attention')
        kill.assert_not_called()

    def test_healthy_other_application_on_the_port_is_not_adopted(self):
        with patch.object(services.subprocess, 'Popen') as spawn:
            result = self.tick(health=True, busy=True)
        self.assertEqual(result['status'], 'needs_attention')
        spawn.assert_not_called()

    def test_probe_failures_need_three_checks_and_only_graceful_signal(self):
        with patch.object(services.os, 'kill') as kill:
            self.assertEqual(self.tick(self.current)['status'], 'degraded')
            self.assertEqual(self.tick(self.current)['status'], 'degraded')
            self.assertEqual(self.tick(self.current)['status'], 'stopping')
            self.now += services.STOP_GRACE + 1
            self.assertEqual(self.tick(self.current)['status'], 'needs_attention')
        kill.assert_called_once_with(54321, services.signal.SIGTERM)

    def test_identity_change_at_signal_boundary_prevents_termination(self):
        services.write_json(self.manager.runtime / 'fixture.health.json', {'misses': 2})
        with patch.object(services, 'identity', side_effect=[self.current, self.current | {'started': 'reused'}]), patch.object(services, 'healthy', return_value=False), patch.object(services.os, 'kill') as kill:
            result = self.manager.tick(self.spec)
        self.assertEqual(result['status'], 'needs_attention')
        kill.assert_not_called()

    def test_temporary_identity_read_failure_does_not_start_another_process(self):
        with patch.object(services, 'identity', return_value=None), patch.object(services, 'alive', return_value=True), patch.object(services.subprocess, 'Popen') as spawn:
            result = self.manager.tick(self.spec)
        self.assertEqual(result['status'], 'needs_attention')
        spawn.assert_not_called()

    def test_restart_budget_and_backoff_survive_manager_recreation(self):
        with patch.object(services.subprocess, 'Popen', side_effect=OSError('fixture fail')) as spawn:
            for index, delay in enumerate(services.BACKOFF):
                result = self.tick()
                self.assertEqual(result['failures'], index + 1)
                self.assertEqual(self.tick()['status'], 'backoff' if index < 4 else 'needs_attention')
                self.manager = services.Manager(self.manager.runtime, clock=lambda: self.now)
                self.now += delay
            self.assertEqual(self.tick()['status'], 'needs_attention')
        self.assertEqual(spawn.call_count, 5)

    def test_manual_retry_opens_a_new_budget_and_stable_health_resets_failures(self):
        path = self.manager.runtime / 'fixture.health.json'
        services.write_json(path, {'failures': 5, 'next_retry': 0})
        with patch.object(services, 'identity', return_value=self.current), patch.object(services, 'healthy', return_value=True), patch.object(services, 'owned_listener', return_value=True):
            self.assertEqual(self.manager.tick(self.spec)['failures'], 5)
            self.now += services.STABLE_WINDOW
            self.assertEqual(self.manager.tick(self.spec)['failures'], 0)
        services.write_json(path, {'failures': 5})
        with patch.object(services, 'identity', return_value=None), patch.object(services, 'alive', return_value=False), patch.object(services, 'occupied', return_value=False), patch.object(services.subprocess, 'Popen', side_effect=OSError('fixture fail')):
            self.assertEqual(self.manager.tick(self.spec, retry=True)['failures'], 1)

    def test_singleton_lock_rejects_a_second_monitor(self):
        with services.locked(self.root / 'singleton.lock'):
            with self.assertRaises(BlockingIOError):
                with services.locked(self.root / 'singleton.lock', blocking=False):
                    self.fail('lock should be held')

    def test_stop_refuses_foreign_identity_and_unreadable_live_process(self):
        with patch.object(services, 'identity', return_value=self.current | {'started': 'different'}), patch.object(services.os, 'kill') as kill:
            self.assertFalse(self.manager.stop(self.spec))
        kill.assert_not_called()
        with patch.object(services, 'identity', return_value=None), patch.object(services, 'alive', return_value=True):
            self.assertFalse(self.manager.stop(self.spec))

    def test_status_only_reads_without_starting_or_signalling(self):
        with patch.object(supervisor, 'RUNTIME', self.manager.runtime), patch.object(supervisor, 'specifications', return_value=[self.spec]), patch.object(supervisor, 'watch_identity', return_value=None), patch.object(supervisor, 'identity', return_value=None), patch.object(supervisor, 'healthy', return_value=False), patch.object(supervisor, 'alive', return_value=False), patch.object(services.subprocess, 'Popen') as spawn, patch.object(services.os, 'kill') as kill:
            self.assertFalse(supervisor.status()['monitor_verified_alive'])
        spawn.assert_not_called()
        kill.assert_not_called()

    def test_old_heartbeat_cannot_prove_a_new_monitor_is_ready(self):
        with patch.object(supervisor, 'RUNTIME', self.manager.runtime), patch.object(supervisor, 'watch_identity', return_value=self.current):
            services.write_json(self.manager.runtime / 'supervisor.json', {'revision': supervisor.REVISION})
            services.write_json(self.manager.runtime / 'supervisor.status.json', {'monitor_pid': 1, 'running': True, 'checked_at': time.time()})
            self.assertFalse(supervisor.monitor_ready())
            for bad_time in ('bad', None, True, float('nan')):
                services.write_json(self.manager.runtime / 'supervisor.status.json', {'monitor_pid': 54321, 'running': True, 'checked_at': bad_time})
                self.assertFalse(supervisor.monitor_ready())
            services.write_json(self.manager.runtime / 'supervisor.status.json', {'monitor_pid': 54321, 'running': True, 'checked_at': time.time()-100})
            self.assertFalse(supervisor.monitor_ready())
            services.write_json(self.manager.runtime / 'supervisor.status.json', {'monitor_pid': 54321, 'running': True, 'checked_at': time.time()})
            self.assertTrue(supervisor.monitor_ready())


class ActualRecoveryTests(unittest.TestCase):
    def test_detached_monitor_recovers_without_manual_tick_and_stop_prevents_respawn(self):
        with tempfile.TemporaryDirectory(prefix='汇铭-智能服务-monitor-fixture-') as directory:
            root = Path(directory).resolve()
            runtime = root / 'runtime'
            (root / 'index.html').write_text('isolated-huiming-fixture')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            command = (sys.executable, '-m', 'http.server', str(port), '--bind', '127.0.0.1')
            spec = services.Service('fixture', port, root, command, '/', (b'isolated-huiming-fixture',))
            runner = root / 'fixture-monitor.py'
            runner.write_text(f'''import sys
from pathlib import Path
sys.path.insert(0, {str(SCRIPTS)!r})
import local_services as s
import local_supervisor as m
m.ROOT=Path({str(root)!r})
m.RUNTIME=Path({str(runtime)!r})
m.WATCH_COMMAND=(sys.executable,__file__,'watch')
m.POLL_INTERVAL=.2
m.Manager=lambda: s.Manager(m.RUNTIME)
spec=s.Service('fixture',{port},m.ROOT,{command!r},'/',(b'isolated-huiming-fixture',))
m.specifications=lambda:[spec]
raise SystemExit(m.watch())
''')
            manager = services.Manager(runtime)
            patches = [patch.object(supervisor, 'ROOT', root), patch.object(supervisor, 'RUNTIME', runtime),
                       patch.object(supervisor, 'WATCH_COMMAND', (sys.executable, str(runner), 'watch')),
                       patch.object(supervisor, 'specifications', return_value=[spec]),
                       patch.object(supervisor, 'Manager', side_effect=lambda: services.Manager(runtime))]
            for item in patches:
                item.start()
            try:
                manager.tick(spec)
                deadline = time.monotonic() + 8
                while not services.healthy(spec) and time.monotonic() < deadline:
                    manager.tick(spec)
                    time.sleep(.1)
                self.assertTrue(services.healthy(spec))
                self.assertTrue(supervisor.start_watch())
                watcher = supervisor.watch_identity()['pid']
                self.assertTrue(supervisor.start_watch())
                self.assertEqual(supervisor.watch_identity()['pid'], watcher)
                first = services.read_json(runtime / 'fixture.json')['pid']
                self.assertTrue(manager.stop(spec))
                manager.children['fixture'].wait(timeout=5)
                deadline = time.monotonic() + 10
                second = first
                # Observation only: the actual detached watcher performs recovery.
                while time.monotonic() < deadline:
                    second = services.read_json(runtime / 'fixture.json').get('pid', first)
                    if second != first and services.healthy(spec):
                        break
                    time.sleep(.1)
                self.assertNotEqual(first, second)
                self.assertTrue(services.healthy(spec))
                record = services.read_json(runtime / 'supervisor.json')
                services.write_json(runtime / 'supervisor.json', record | {'revision': 'older-fixture-version'})
                self.assertTrue(supervisor.start_watch())
                self.assertNotEqual(supervisor.watch_identity()['pid'], watcher)
                self.assertEqual(services.read_json(runtime / 'fixture.json')['pid'], second)
                self.assertTrue(services.healthy(spec))
                self.assertTrue(supervisor.stop_all())
                self.assertIsNone(supervisor.watch_identity())
                self.assertFalse(services.occupied(port))
                time.sleep(.5)  # Three fixture watch intervals: no restart after explicit stop.
                self.assertFalse(services.occupied(port))
            finally:
                supervisor.stop_all()
                for child in supervisor._watch_children:
                    child.poll()
                for child in manager.children.values():
                    child.poll()
                for item in reversed(patches):
                    item.stop()

    def test_disposable_http_service_exit_recovers_with_new_owned_pid(self):
        with tempfile.TemporaryDirectory(prefix='huiming-service-fixture-') as directory:
            root = Path(directory).resolve()
            (root / 'index.html').write_text('isolated-huiming-fixture')
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            spec = services.Service('fixture', port, root, (sys.executable, '-m', 'http.server', str(port), '--bind', '127.0.0.1'), '/', (b'isolated-huiming-fixture',))
            manager = services.Manager(root / 'runtime')
            def ready():
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    result = manager.tick(spec)
                    if result['status'] == 'ready':
                        return result
                    time.sleep(.1)
                self.fail('isolated service did not become ready')
            try:
                self.assertEqual(manager.tick(spec)['status'], 'starting')
                ready()
                first = services.read_json(manager.runtime / 'fixture.json')['pid']
                self.assertTrue(manager.stop(spec))
                manager.children['fixture'].wait(timeout=5)
                ready()
                second = services.read_json(manager.runtime / 'fixture.json')['pid']
                self.assertNotEqual(first, second)
                self.assertTrue(services.owned_listener(spec, second))
                record = services.read_json(manager.runtime / 'fixture.json')
                self.assertEqual(record['identity'], services.identity(second))
                self.assertEqual((manager.runtime / 'fixture.json').stat().st_mode & 0o777, 0o600)
                self.assertEqual(manager.runtime.stat().st_mode & 0o777, 0o700)
            finally:
                manager.stop(spec)
                for child in manager.children.values():
                    child.wait(timeout=5)


if __name__ == '__main__':
    unittest.main()
