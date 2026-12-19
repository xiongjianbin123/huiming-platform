#!/usr/bin/env python3
"""Read-only local readiness checks, including the frontend API proxy."""
import json
import argparse
import ipaddress
import sys
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def response(url):
    try:
        with urlopen(url, timeout=5) as reply:
            return reply.status, reply.read()
    except HTTPError as error:
        return error.code, error.read()


def check(lan_host=None):
    checks = []
    targets = [
        ('后台路由', 'http://127.0.0.1:8000/openapi.json', 'api'),
        ('平台首页', 'http://127.0.0.1:5173/', 'frontend'),
        ('治具页面入口', 'http://127.0.0.1:5173/manufacturing?section=tooling', 'frontend'),
        ('三维基地首页', 'http://127.0.0.1:5179/', 'frontend'),
        ('平台后台代理与登录保护', 'http://127.0.0.1:5173/api/manufacturing/tooling', 'private'),
    ]
    if lan_host:
        host = str(ipaddress.IPv4Address(lan_host))
        targets.extend([
            ('LAN 平台首页', f'http://{host}:5173/', 'frontend'),
            ('LAN 三维基地首页', f'http://{host}:5179/', 'frontend'),
            ('LAN ERP 登录保护', f'http://{host}:5173/api/dashboard/stats', 'private'),
            ('LAN WMS 登录保护', f'http://{host}:5173/api/wms/dashboard/overview', 'private'),
            ('LAN 制造运营登录保护', f'http://{host}:5173/api/manufacturing/tooling', 'private'),
        ])
    for name, url, kind in targets:
        result = {'name': name, 'url': url}
        try:
            status, body = response(url)
            if kind == 'api':
                data = json.loads(body)
                valid = status == 200 and all(path in data.get('paths', {}) for path in (
                    '/api/manufacturing/tooling', '/api/manufacturing/catalog', '/api/wms/auth/login'))
            elif kind == 'private':
                valid = status == 401 and isinstance(json.loads(body).get('detail'), str)
            else:
                valid = status == 200 and b'/@vite/client' in body and b'<html' in body
            result.update(status=status, passed=valid)
        except (OSError, URLError, ValueError, TypeError) as error:
            result.update(passed=False, error=type(error).__name__)
        checks.append(result)
    return {'checked_at': datetime.now(timezone.utc).isoformat(),
            'passed': all(item['passed'] for item in checks), 'checks': checks,
            'scope': 'HTTP readiness only; browser rendering and authenticated operations require separate verification.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='只读检查本机或指定 LAN IPv4 入口。')
    parser.add_argument('--lan-host', type=lambda value: str(ipaddress.IPv4Address(value)))
    args = parser.parse_args()
    report = check(args.lan_host)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report['passed'] else 1)
