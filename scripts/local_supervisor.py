#!/usr/bin/env python3
"""Owned local services; optionally hosted by the current user launchd agent."""
import argparse
import hashlib
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from local_services import (ROOT, RUNTIME, Manager, Service, alive, command_matches,
                            healthy, identity, locked, matches, owned_listener, read_json,
                            specifications, write_json)

WATCH_COMMAND = (sys.executable, str(Path(__file__).resolve()), 'watch')
POLL_INTERVAL = 5
_watch_children = []
REVISION = hashlib.sha256(Path(__file__).read_bytes() + Path(__file__).with_name('local_services.py').read_bytes()).hexdigest()


def watch_identity():
    record = read_json(RUNTIME / 'supervisor.json')
    current = identity(record.get('pid'))
    spec = Service('supervisor', 0, ROOT, WATCH_COMMAND, '/', ())
    return current if (current and current == record.get('identity')
                       and current['cwd'] == str(ROOT)
                       and command_matches(current['command'], spec)) else None


def monitor_ready():
    current = watch_identity()
    heartbeat = read_json(RUNTIME / 'supervisor.status.json')
    record = read_json(RUNTIME / 'supervisor.json')
    checked_at = heartbeat.get('checked_at', 0)
    if not isinstance(checked_at, (int, float)) or isinstance(checked_at, bool) or not math.isfinite(checked_at):
        return False
    return bool(current and record.get('revision') == REVISION and heartbeat.get('monitor_pid') == current['pid']
                and heartbeat.get('running') is True
                and -5 <= time.time() - checked_at <= 30)


def watch():
    stopped = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopped.set())
    try:
        with locked(RUNTIME / 'supervisor.lock', blocking=False):
            current = identity(os.getpid())
            if not current:
                raise RuntimeError('无法核验监测进程自身身份')
            write_json(RUNTIME / 'supervisor.json', {'pid': os.getpid(), 'identity': current, 'revision': REVISION})
            manager = Manager()
            results = []
            while not stopped.is_set():
                results = []
                for spec in specifications():
                    if stopped.is_set():
                        break
                    try:
                        results.append(manager.tick(spec, continuous=os.environ.get('HM_CONTINUOUS_RECOVERY') == '1'))
                    except Exception as error:
                        results.append({'name': spec.name, 'status': 'needs_attention', 'detail': type(error).__name__})
                write_json(RUNTIME / 'supervisor.status.json', {'monitor_pid': os.getpid(), 'checked_at': time.time(), 'running': True, 'services': results})
                stopped.wait(POLL_INTERVAL)
            write_json(RUNTIME / 'supervisor.status.json', {'monitor_pid': os.getpid(), 'checked_at': time.time(), 'running': False, 'services': results})
    except BlockingIOError:
        return 0
    return 0


def start_watch():
    import local_autostart as agent
    if ROOT == agent.ROOT and RUNTIME == agent.RUNTIME and agent.installed():
        try:
            agent.ensure_loaded()
            return monitor_ready()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            return False
    with locked(RUNTIME / 'watch-launch.lock'):
        current = watch_identity()
        if current and read_json(RUNTIME / 'supervisor.json').get('revision') != REVISION:
            if identity(current['pid']) != current:
                return False
            os.kill(current['pid'], signal.SIGTERM)
            for _ in range(100):
                try:
                    with locked(RUNTIME / 'supervisor.lock', blocking=False):
                        break
                except BlockingIOError:
                    time.sleep(.2)
            else:
                return False
        if monitor_ready():
            return True
        try:
            with locked(RUNTIME / 'supervisor.lock', blocking=False):
                pass
        except BlockingIOError:
            return False  # A starting monitor holds the singleton lock.
        with (RUNTIME / 'supervisor.log').open('ab') as log:
            process = subprocess.Popen(WATCH_COMMAND, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        _watch_children.append(process)
        for _ in range(40):
            if monitor_ready():
                return True
            if process.poll() is not None:
                break
            time.sleep(.1)
        return False


def stop_watch_only():
    with locked(RUNTIME / 'watch-launch.lock'):
        current = watch_identity()
        if current:
            if identity(current['pid']) != current:
                return False
            os.kill(current['pid'], signal.SIGTERM)
        for _ in range(100):
            try:
                with locked(RUNTIME / 'supervisor.lock', blocking=False):
                    return True
            except BlockingIOError:
                time.sleep(.2)
        return False


def stop_all():
    from local_autostart import suspend_agent
    try:
        suspend_agent(ROOT, RUNTIME)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'未能正常卸载自启任务，未停止应用：{error}')
        return False
    with locked(RUNTIME / 'operations.lock'), locked(RUNTIME / 'watch-launch.lock'):
        current = watch_identity()
        if current:
            if identity(current['pid']) != current:
                return False
            os.kill(current['pid'], signal.SIGTERM)
        for _ in range(100):
            try:
                with locked(RUNTIME / 'supervisor.lock', blocking=False):
                    break
            except BlockingIOError:
                time.sleep(.2)
        else:
            print('监测进程未正常停止；未停止应用，未强制结束。')
            return False
        manager = Manager()
        for child in _watch_children:
            child.poll()
        specs = specifications()
        valid = all([manager.stop(spec) for spec in specs])
        for _ in range(100):
            live = [alive(read_json(RUNTIME / f'{spec.name}.json').get('pid')) for spec in specs]
            if not any(live):
                break
            time.sleep(.2)
        else:
            valid = False
        print('本地监测与应用已正常停止。' if valid else '存在未核实或未退出进程；未强制终止，请查看状态。')
        return valid


def status():
    report = read_json(RUNTIME / 'supervisor.status.json')
    current = watch_identity()
    report['monitor_verified_alive'] = current is not None
    report['heartbeat_current'] = bool(current and report.get('monitor_pid') == current['pid'])
    report['monitor_ready'] = monitor_ready()
    report['monitor_revision_current'] = read_json(RUNTIME / 'supervisor.json').get('revision') == REVISION
    report['last_report_running'] = report.get('running')
    report['running'] = current is not None
    report['observed_at'] = time.time()
    report['current_services'] = []
    for spec in specifications():
        record = read_json(RUNTIME / f'{spec.name}.json')
        current = identity(record.get('pid'))
        report['current_services'].append({'name': spec.name, 'port': spec.port,
            'process_exists': alive(record.get('pid')),
            'identity_verified': bool(matches(current, spec) and current == record.get('identity')),
            'healthy': healthy(spec), 'owned_listener': bool(current and owned_listener(spec, current['pid']))})
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='本机服务监测、只读状态和正常停止。')
    parser.add_argument('action', choices=('watch', 'status', 'stop'))
    args = parser.parse_args()
    if args.action == 'watch':
        sys.exit(watch())
    if args.action == 'stop':
        sys.exit(0 if stop_all() else 1)
    import json
    print(json.dumps(status(), ensure_ascii=False, indent=2))
