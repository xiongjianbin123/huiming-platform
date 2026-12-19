#!/usr/bin/env python3
"""User-owned launchd integration; no sudo, power or network-policy changes."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import time

from local_services import ROOT, RUNTIME, identity, alive, locked, matches, read_json

LABEL = 'com.huiming.manufacturing.platform'


def agent_path():
    return Path.home() / 'Library' / 'LaunchAgents' / f'{LABEL}.plist'


def domain():
    return f'gui/{os.getuid()}'


def target():
    return f'{domain()}/{LABEL}'


def configuration(root=ROOT):
    node = shutil.which('node')
    if not node or not Path(node).is_file():
        raise RuntimeError('Node.js 路径未能确认，未安装自启')
    runtime = root / '.runtime' / 'local-services'
    return {
        'Label': LABEL,
        'ProgramArguments': [sys.executable, str(root / 'scripts' / 'local_supervisor.py'), 'watch'],
        'WorkingDirectory': str(root),
        'RunAtLoad': True, 'KeepAlive': True, 'ThrottleInterval': 15,
        'ExitTimeOut': 25, 'AbandonProcessGroup': True,
        'ProcessType': 'Background',
        'EnvironmentVariables': {
            'PATH': ':'.join(dict.fromkeys([str(Path(node).parent), str(Path(sys.executable).parent), '/usr/bin', '/bin', '/usr/sbin', '/sbin'])),
            'PYTHONUNBUFFERED': '1', 'HM_CONTINUOUS_RECOVERY': '1',
        },
        'StandardOutPath': str(runtime / 'launchd.log'),
        'StandardErrorPath': str(runtime / 'launchd.log'),
    }


def installed():
    path = agent_path()
    return path.exists() or path.is_symlink()


def validate(path=None):
    path = path or agent_path()
    if path.is_symlink() or not path.is_file():
        raise RuntimeError('自启配置不是普通文件，未加载或覆盖')
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o022:
        raise RuntimeError('自启配置所有者或写权限不符合要求')
    config = plistlib.loads(path.read_bytes())
    expected = configuration()
    if config != expected:
        raise RuntimeError('同名自启配置与当前项目不同，未接管；请核对路径或配置')
    return config


def launchctl(*args, check=True):
    if sys.platform != 'darwin':
        raise RuntimeError('此入口仅支持 macOS')
    result = subprocess.run(['/bin/launchctl', *args], capture_output=True, text=True, timeout=30)
    if check and result.returncode:
        raise RuntimeError(f'launchctl {args[0]} 未完成：{result.stderr.strip()[:500]}')
    return result


def loaded():
    """Distinguish an absent job from an unavailable bootstrap domain."""
    result = launchctl('print', target(), check=False)
    if result.returncode:
        if 'Could not find service' in result.stderr or 'service not found' in result.stderr.lower():
            return None
        raise RuntimeError('无法读取当前用户后台任务状态：' + result.stderr.strip()[:300])
    # Never bootout a same-label job registered from an unrelated plist.
    path = re.search(r'^\s*path = (.+)$', result.stdout, re.M)
    if not path or Path(path.group(1).strip()) != agent_path():
        raise RuntimeError('同名后台任务的配置路径不属于当前安装，未接管')
    pid = re.search(r'^\s*pid = (\d+)$', result.stdout, re.M)
    if pid:
        from local_supervisor import WATCH_COMMAND
        from local_services import Service
        current = identity(int(pid.group(1)))
        if current is None and not alive(int(pid.group(1))):
            return {'pid': None}
        if not matches(current, Service('supervisor', 0, ROOT, WATCH_COMMAND, '/', ())):
            raise RuntimeError('后台任务 PID 身份未核实，未发送操作')
    return {'pid': int(pid.group(1)) if pid else None}


def suspend_agent(root=ROOT, runtime=RUNTIME):
    """Unload for this login only. The plist starts it again at the next login."""
    if Path(root) != ROOT or Path(runtime) != RUNTIME:
        return  # A disposable test monitor never controls the real login agent.
    if not installed():
        return
    validate()
    if loaded() is not None:
        launchctl('bootout', target())
    for _ in range(50):
        if loaded() is None:
            return
        time.sleep(.1)
    raise RuntimeError('后台任务仍未卸载，未重复启动')


def ensure_loaded():
    validate()
    from local_supervisor import monitor_ready, stop_watch_only, watch_identity, REVISION
    with locked(RUNTIME / 'autostart.lock'):
        state = loaded()
        previous = read_json(RUNTIME / 'supervisor.json')
        current = watch_identity()
        if state is not None and current and state.get('pid') == current['pid'] and previous.get('revision') != REVISION:
            # Refresh only this verified job after a watcher code update.
            launchctl('bootout', target())
            state = None
        if state is None:
            # Migrate the old, exactly identified manual watcher. Keep healthy apps.
            if not stop_watch_only():
                raise RuntimeError('旧监测进程尚未退出，未创建第二个监测')
            launchctl('enable', target())
            launchctl('bootstrap', domain(), str(agent_path()))
        for _ in range(100):
            if monitor_ready():
                return
            time.sleep(.1)
        raise RuntimeError('后台任务已加载，但监测尚未就绪；请查看 launchd.log')


def install():
    config = configuration()
    path = agent_path()
    RUNTIME.mkdir(parents=True, exist_ok=True)
    os.chmod(RUNTIME, 0o700)
    path.parent.mkdir(parents=True, exist_ok=True)
    if installed():
        validate()
    else:
        # O_EXCL avoids overwriting an unobserved concurrent or foreign file.
        with path.open('xb') as stream:
            os.chmod(path, 0o600)
            stream.write(plistlib.dumps(config, sort_keys=False))
    validate()
    ensure_loaded()
    return status()


def login_enabled():
    result = launchctl('print-disabled', domain())
    match = re.search(r'"' + re.escape(LABEL) + r'"\s*=>\s*(\w+)', result.stdout)
    if match is None:
        return True  # No override: the validated plist has no Disabled key.
    value = match.group(1).lower()
    if value in ('false', 'enabled'):
        return True
    if value in ('true', 'disabled'):
        return False
    raise RuntimeError('无法确认本应用的登录自启启用状态')


def status():
    result = {'label': LABEL, 'plist': str(agent_path()), 'installed': installed(),
              'login_scope': 'current user after login', 'loaded': False}
    if result['installed']:
        validate()
        state = loaded()
        result.update(loaded=state is not None, job_pid=state['pid'] if state else None, enabled=login_enabled())
    from local_supervisor import monitor_ready
    result['monitor_ready'] = monitor_ready()
    return result


def remove():
    if installed():
        validate()
        suspend_agent()
        archive = RUNTIME / f'disabled-launchd-{time.time_ns()}.plist'
        agent_path().rename(archive)
        return {'autostart_removed': True, 'configuration_preserved': str(archive)}
    return {'autostart_removed': True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='当前用户登录自启，保留既有服务身份、网络及业务数据库。')
    parser.add_argument('action', choices=('install', 'start', 'status', 'remove'))
    args = parser.parse_args()
    try:
        if args.action == 'install':
            result = install()
        elif args.action == 'start':
            ensure_loaded()
            result = status()
        elif args.action == 'remove':
            result = remove()
        else:
            result = status()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
