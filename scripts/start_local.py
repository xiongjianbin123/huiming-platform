#!/usr/bin/env python3
"""Start/retry owned local services; preserve LAN mode and attach one monitor."""
import argparse
import sys
import time

from local_services import RUNTIME, Manager, locked, specifications, write_json
from local_supervisor import start_watch, monitor_ready
from local_autostart import installed, ensure_loaded


def main():
    parser = argparse.ArgumentParser(description='启动并监测平台；--lan 开启局域网，--local 恢复本机。切换前先正常停止应用。')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--lan', action='store_true')
    mode.add_argument('--local', action='store_true')
    args = parser.parse_args()
    agent = installed()
    if agent:
        try:
            ensure_loaded()
        except (OSError, ValueError, RuntimeError) as error:
            print(f'后台自启未能启动：{error}')
            return 1
    manager = Manager()
    with locked(RUNTIME / 'operations.lock'):
        if args.lan or args.local:
            write_json(RUNTIME / 'network.json', {'lan': args.lan})
        failed = False
        for spec in specifications():
            result = manager.tick(spec, retry=True)
            deadline = time.monotonic() + 25
            while result['status'] not in ('ready', 'needs_attention') and time.monotonic() < deadline:
                time.sleep(.25)
                result = manager.tick(spec)
            print(f"{spec.name}: {result['detail']} ({spec.port})")
            failed |= result['status'] != 'ready'
        if not failed:
            if (monitor_ready() if agent else start_watch()):
                print('登录自启与持续恢复已启用；停止入口可暂停到下次登录。' if agent else '本地服务监测已启用；异常恢复最多5次，停止入口：停止本地平台.command')
            else:
                print('服务已运行，但监测未就绪；请查看 .runtime/local-services/supervisor.log')
                failed = True
        return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
