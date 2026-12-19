"""Mac service ownership, health checks and bounded recovery. No business writes."""
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / '.runtime' / 'local-services'
BACKOFF = (2, 5, 10, 30, 60)
START_GRACE = 25
STABLE_WINDOW = 30
STOP_GRACE = 20


def read_json(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w') as stream:
        os.chmod(temp, 0o600)
        json.dump(value, stream, ensure_ascii=False, indent=2)
    temp.replace(path)


@contextmanager
def locked(path, blocking=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as stream:
        os.chmod(path, 0o600)
        fcntl.flock(stream, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


@dataclass(frozen=True)
class Service:
    name: str
    port: int
    cwd: Path
    command: tuple
    path: str
    markers: tuple
    host: str = '127.0.0.1'


def specifications(root=ROOT, runtime=RUNTIME):
    host = '0.0.0.0' if read_json(runtime / 'network.json').get('lan') is True else '127.0.0.1'
    node = shutil.which('node') or '/opt/homebrew/bin/node'
    factory = root.parents[2] / '22、智能生产基地三维网站' / 'app'
    return [
        Service('api', 8000, root / 'backend', (sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000'), '/openapi.json', (b'openapi', b'/api/manufacturing/tooling', b'/api/wms/auth/login')),
        Service('platform', 5173, root / 'frontend', (node, 'node_modules/vite/bin/vite.js', '--host', host, '--port', '5173', '--strictPort'), '/', (b'/@vite/client', '汇铭智造平台'.encode()), host),
        Service('factory', 5179, factory, (node, 'node_modules/vite/bin/vite.js', '--host', host, '--port', '5179', '--strictPort'), '/', (b'/@vite/client', '智能生产基地'.encode()), host),
    ]


def identity(pid):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid < 2:
        return None
    def ps(field):
        # C locale keeps birth time stable but escapes Chinese command paths on macOS.
        locale = 'en_US.UTF-8' if field == 'command' else 'C'
        return subprocess.check_output(['ps', '-ww', '-p', str(pid), '-o', field + '='], text=True, env={**os.environ, 'LC_ALL': locale}, timeout=3).strip()
    try:
        if 'Z' in ps('stat'):
            return None
        command, started = ps('command'), ps('lstart')
        cwd = subprocess.check_output(['lsof', '-a', '-p', str(pid), '-d', 'cwd', '-Fn'], text=True, timeout=3)
        directories = [line[1:] for line in cwd.splitlines() if line.startswith('n')]
        if not command or not started or len(directories) != 1:
            return None
        return {'pid': pid, 'started': started, 'command': command, 'cwd': directories[0]}
    except (OSError, subprocess.SubprocessError):
        return None


def command_matches(actual, spec):
    executable, _, args = actual.partition(' ')
    allowed = {os.path.realpath(spec.command[0])}
    # python.org's Mac framework launcher execs this exact bundled binary.
    framework = Path(sys.base_prefix) / 'Resources/Python.app/Contents/MacOS/Python'
    if sys.platform == 'darwin' and os.path.realpath(spec.command[0]) == os.path.realpath(sys.executable) and framework.is_file():
        allowed.add(str(framework.resolve()))
    return (os.path.realpath(executable) in allowed
            and args == ' '.join(spec.command[1:]))


def matches(current, spec):
    return bool(current and current['cwd'] == str(spec.cwd.resolve()) and command_matches(current['command'], spec))


def alive(pid):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid < 2:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def owned_listener(spec, pid):
    try:
        output = subprocess.check_output(['lsof', '-nP', '-a', '-p', str(pid), f'-iTCP:{spec.port}', '-sTCP:LISTEN', '-Fpn'], text=True, timeout=3)
        address = '*' if spec.host == '0.0.0.0' else spec.host
        return f'p{pid}' in output.splitlines() and f'n{address}:{spec.port}' in output.splitlines()
    except (OSError, subprocess.SubprocessError):
        return False


def occupied(port):
    with socket.socket() as sock:
        sock.settimeout(.3)
        return sock.connect_ex(('127.0.0.1', port)) == 0


def healthy(spec):
    try:
        with build_opener(ProxyHandler({})).open(f'http://127.0.0.1:{spec.port}{spec.path}', timeout=1.5) as response:
            body = response.read(4 * 1024 * 1024)
            return response.status == 200 and all(marker in body for marker in spec.markers)
    except (OSError, ValueError):
        return False


class Manager:
    def __init__(self, runtime=RUNTIME, clock=time.time):
        self.runtime, self.clock = Path(runtime), clock
        self.runtime.mkdir(parents=True, exist_ok=True)
        os.chmod(self.runtime, 0o700)
        self.children = {}

    def tick(self, spec, retry=False, continuous=False):
        with locked(self.runtime / 'services.lock'):
            return self._tick(spec, retry, continuous)

    def _tick(self, spec, retry, continuous=False):
        now = self.clock()
        record_path = self.runtime / f'{spec.name}.json'
        health_path = self.runtime / f'{spec.name}.health.json'
        record, state = read_json(record_path), read_json(health_path)
        if retry:
            state = {'failures': 0, 'next_retry': 0}
        state['checked_at'] = now
        def finish(status, detail):
            state.update(status=status, detail=detail)
            write_json(health_path, state)
            return {**state, 'name': spec.name, 'port': spec.port}

        child = self.children.get(spec.name)
        if child is not None:
            child.poll()  # Reap our own dead child before checking PID reuse.
        current = identity(record.get('pid'))
        if current is None and alive(record.get('pid')) and not (child is not None and child.poll() is not None):
            return finish('needs_attention', '进程仍存在但身份读取失败，未重复启动')
        owned = matches(current, spec) and (record.get('identity') == current or not record.get('identity'))
        # Legacy startup records are adopted only with an exact command, cwd and listener.
        if owned and not record.get('identity'):
            if not healthy(spec) or not owned_listener(spec, current['pid']):
                if child is not None and now - record.get('booted_at', now) < START_GRACE:
                    return finish('starting', '等待新进程启动并完成身份核验')
                return finish('needs_attention', '旧进程身份尚未完整核验，未终止或重复启动')
            record.update(identity=current, booted_at=now, port=spec.port, cwd=str(spec.cwd))
            write_json(record_path, record)

        if owned:
            if healthy(spec) and owned_listener(spec, current['pid']):
                state['misses'] = 0
                state.setdefault('stable_since', now)
                if now - state['stable_since'] >= STABLE_WINDOW:
                    state.update(failures=0, next_retry=0)
                return finish('ready', '服务正常')
            state.pop('stable_since', None)
            if state.get('terminate_at'):
                if now - state['terminate_at'] >= STOP_GRACE:
                    return finish('needs_attention', '服务未正常退出；保留进程，未强制终止')
                return finish('stopping', '等待服务正常退出')
            if now - record.get('booted_at', now) < START_GRACE:
                return finish('starting', '等待启动完成')
            state['misses'] = state.get('misses', 0) + 1
            if state['misses'] < 3:
                return finish('degraded', '连续探测失败，暂未重启')
            # Recheck immediately before signalling. Never signal a reused/foreign PID.
            if identity(current['pid']) != record['identity']:
                return finish('needs_attention', '进程身份改变，未终止')
            os.kill(current['pid'], signal.SIGTERM)
            state['terminate_at'] = now
            state['failures'] = max(1, state.get('failures', 0))
            return finish('stopping', '发送正常退出请求；不强制结束，不重放业务请求')

        state.pop('stable_since', None)
        state.pop('terminate_at', None)
        state['misses'] = 0
        if occupied(spec.port):
            return finish('needs_attention', '端口由未核实进程占用，未终止或接管')
        failures = state.get('failures', 0)
        if failures >= len(BACKOFF):
            if not continuous:
                return finish('needs_attention', '连续恢复已达5次；请检查日志后手动重新启动')
            state['recovery_after'] = min(state.get('recovery_after', now + 300), now + 300)
            if now < state['recovery_after']:
                return finish('backoff', '连续恢复5次未就绪，冷却5分钟后自动再试；不强制接管端口')
            state.update(failures=0, next_retry=0)
            state.pop('recovery_after', None)
            failures = 0
        # Bound persisted waits even if the system wall clock moved backwards.
        state['next_retry'] = min(state.get('next_retry', 0), now + BACKOFF[-1])
        if now < state['next_retry']:
            return finish('backoff', '等待下一次有限恢复')
        state.update(failures=failures + 1, next_retry=now + BACKOFF[failures])
        if not spec.cwd.is_dir():
            return finish('backoff', '应用目录不存在')
        try:
            with (self.runtime / f'{spec.name}.log').open('ab') as log:
                child = subprocess.Popen(spec.command, cwd=spec.cwd, env={**os.environ, 'HM_DEV_HOST': spec.host}, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
            self.children[spec.name] = child
            current = identity(child.pid)
            if not matches(current, spec):
                # Keep the PID so a later successful health probe can adopt it safely.
                write_json(record_path, {'pid': child.pid, 'port': spec.port, 'cwd': str(spec.cwd), 'booted_at': now})
            else:
                write_json(record_path, {'pid': child.pid, 'identity': current, 'port': spec.port, 'cwd': str(spec.cwd), 'booted_at': now})
            return finish('starting', '已启动独立服务进程')
        except OSError as error:
            return finish('backoff', f'启动失败：{type(error).__name__}')

    def stop(self, spec):
        with locked(self.runtime / 'services.lock'):
            child = self.children.get(spec.name)
            if child is not None:
                child.poll()
            record = read_json(self.runtime / f'{spec.name}.json')
            current = identity(record.get('pid'))
            if current is None:
                return not alive(record.get('pid'))
            if not matches(current, spec) or current != record.get('identity'):
                return False
            if identity(current['pid']) != current:
                return False
            os.kill(current['pid'], signal.SIGTERM)
            return True
