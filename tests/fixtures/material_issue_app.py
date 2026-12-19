"""Synthetic local API/browser fixture. Run only with a temporary cwd."""
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if Path.cwd() in (ROOT, ROOT / 'backend') or (Path.cwd() / 'data').exists():
    raise RuntimeError('fixture requires a fresh temporary directory')
(Path.cwd() / 'data').mkdir()
os.environ['HM_MANUFACTURING_DB'] = str(Path.cwd() / 'data/manufacturing.db')
os.environ['HM_BACKUP_ROOT'] = str(Path.cwd() / 'scheduled-backups')
os.environ['HM_AUTO_BACKUP_ENABLED'] = '0'
sys.path.insert(0, str(ROOT / 'backend'))
with contextlib.redirect_stdout(io.StringIO()):
    from app.main import app
from fastapi.responses import JSONResponse


@app.middleware('http')
async def isolated_list_failure(request, call_next):
    if request.url.path == '/api/material-requisitions/' and (Path.cwd() / 'fail-list').exists():
        return JSONResponse({'detail': '隔离验收读取失败'}, status_code=503, headers={'Cache-Control': 'no-store'})
    return await call_next(request)

from app.database import SessionLocal
from app.database_wms import WmsSessionLocal
from app.models.inventory import Inventory
from app.models.material_requisition import MaterialRequisition
from app.models.wms import WmsUser
from app.security import hash_password

with SessionLocal() as db:
    db.add_all([
        Inventory(id=1, 物料编码='SYN-M', 物料名称='隔离测试物料', 单位='个', 仓库编码='SYN-A', 仓库名称='隔离其他仓', 库位='A', 现有数量=100, 可用库存=100),
        Inventory(id=2, 物料编码='SYN-M', 物料名称='隔离测试物料', 单位='个', 仓库编码='SYN-B', 仓库名称='隔离指定仓', 库位='B', 现有数量=10, 可用库存=8),
        Inventory(id=3, 物料编码='SYN-M', 物料名称='隔离测试物料', 单位='个', 仓库编码='SYN-B', 仓库名称='隔离指定仓', 库位='C', 现有数量=3, 可用库存=3),
        MaterialRequisition(id=1, 领料单号='SYN-ISSUE-001', 生产订单号='SYN-MO', 物料编码='SYN-M', 物料名称='隔离测试物料', 领料数量=5, 仓库='隔离指定仓', 单据状态='已审核'),
        MaterialRequisition(id=2, 领料单号='SYN-DRAFT-002', 物料编码='SYN-M', 物料名称='隔离测试物料', 领料数量=2, 仓库='隔离指定仓', 单据状态='草稿'),
    ])
    db.commit()
with WmsSessionLocal() as db:
    default = db.query(WmsUser).filter_by(username='admin').first()
    if default:
        default.is_active = False
    db.add(WmsUser(username='fixture-issue', display_name='隔离验收（非正式数据）', password_hash=hash_password('fixture-only-issue'), is_active=True, is_admin=False))
    db.commit()


from app.manufacturing.store import connection
with connection():
    pass


def tests():
    from fastapi.testclient import TestClient
    from app.manufacturing.recovery import make_backup, restore_clone, inventory
    client = TestClient(app)
    response = client.post('/api/wms/auth/login', json={'username': 'fixture-issue', 'password': 'fixture-only-issue'})
    assert response.status_code == 200
    headers = {'Authorization': 'Bearer ' + response.json()['token']}
    assert client.get('/api/manufacturing/units', headers=headers).status_code == 200
    assert client.get('/api/material-requisitions/999/issue-receipt', headers=headers).status_code == 404
    path = '/api/material-requisitions/1'
    for suffix in ('/issue-preview', '/issue-receipt'):
        for auth in ({}, {'Authorization': 'Bearer customer-invalid'}):
            r = client.get(path + suffix, headers=auth)
            assert r.status_code == 401 and r.headers['Cache-Control'] == 'no-store'
    assert client.post(path + '/issue', headers=headers).status_code == 428
    assert client.put(path, headers=headers, json={'expected_fingerprint': '0' * 64, '单据状态': '已领料'}).status_code == 409
    p = client.get(path + '/issue-preview', headers=headers)
    assert p.status_code == 200 and p.headers['Cache-Control'] == 'no-store'
    body = {'request_key': p.json()['request_key'], 'expected_fingerprint': p.json()['expected_fingerprint'], 'unit_confirmed': True, 'allocations': [{'inventory_id': 2, 'quantity': '5'}]}
    result = client.post(path + '/issue', headers=headers, json=body)
    assert result.status_code == 200, result.text
    receipt = result.json()['receipt']
    assert result.json()['history']['total'] == 1
    assert receipt['requisition_after']['单据状态'] == '已领料'
    replay = client.post(path + '/issue', headers=headers, json=body)
    assert replay.status_code == 200 and replay.json()['replayed'] is True
    assert replay.json()['history']['total'] == 1
    assert replay.json()['receipt']['id'] == receipt['id']
    info = client.get(path + '/issue-receipt', headers=headers).json()
    assert info['receipt'] == receipt and info['history']['items'][-1]['action'] == 'issue'
    fresh = client.get(path + '/issue-preview', headers=headers).json()
    assert client.request('DELETE', path, headers=headers, json={'expected_fingerprint': fresh['requisition_fingerprint']}).status_code == 409
    d = '/api/material-requisitions/2'
    version = client.get(d + '/issue-preview', headers=headers).json()['requisition_fingerprint']
    assert client.post(d + '/audit', headers=headers, json={'expected_fingerprint': version}).status_code == 200
    assert client.put(d, headers=headers, json={'expected_fingerprint': version, '备注': '旧窗口'}).status_code == 409
    version = client.get(d + '/issue-preview', headers=headers).json()['requisition_fingerprint']
    assert client.post(d + '/un-audit', headers=headers, json={'expected_fingerprint': version}).status_code == 200
    version = client.get(d + '/issue-preview', headers=headers).json()['requisition_fingerprint']
    assert client.request('DELETE', d, headers=headers, json={'expected_fingerprint': version}).status_code == 200
    assert client.get(d, headers=headers).json()['单据状态'] == '已作废'
    sources = {n: Path.cwd() / 'data' / (n + '.db') for n in ('erp', 'wms', 'manufacturing')}
    original = {n: inventory(p) for n, p in sources.items()}
    bundle = make_backup(sources, Path.cwd() / 'backups')
    restored = Path.cwd() / 'restored'
    restore_clone(bundle, restored)
    assert all(inventory(restored / (n + '.db')) == value for n, value in original.items())
    raw = sqlite3.connect(restored / 'erp.db')
    restored_receipt = json.loads(raw.execute('SELECT payload FROM material_issue_receipt').fetchone()[0])
    assert restored_receipt['requisition_id'] == 1 and restored_receipt['allocations'][0]['after']['可用库存'] == '3.0000'
    assert raw.execute('SELECT COUNT(*) FROM material_requisition_event').fetchone()[0] == 4
    raw.close()
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.database import get_db
    from app.database_wms import get_wms_db
    restored_erp = create_engine('sqlite:///' + str(restored / 'erp.db'), connect_args={'check_same_thread': False})
    restored_wms = create_engine('sqlite:///' + str(restored / 'wms.db'), connect_args={'check_same_thread': False})
    def restored_db():
        with Session(restored_erp) as db:
            yield db
    def restored_wms_db():
        with Session(restored_wms) as db:
            yield db
    app.dependency_overrides[get_db] = restored_db
    app.dependency_overrides[get_wms_db] = restored_wms_db
    os.environ['HM_MANUFACTURING_DB'] = str(restored / 'manufacturing.db')
    try:
        restored_info = client.get(path + '/issue-receipt', headers=headers)
        assert restored_info.status_code == 200 and restored_info.json()['receipt'] == receipt
        restored_replay = client.post(path + '/issue', headers=headers, json=body)
        assert restored_replay.status_code == 200 and restored_replay.json()['replayed'] is True
        assert restored_replay.json()['history']['total'] == 1
        assert client.get(d, headers=headers).json()['单据状态'] == '已作废'
        assert client.get('/api/manufacturing/units', headers=headers).json() == []
        assert client.get(path + '/issue-receipt').status_code == 401
        assert all(inventory(restored / (n + '.db')) == value for n, value in original.items())
        assert all(inventory(sources[n]) == value for n, value in original.items())
    finally:
        app.dependency_overrides.clear()
        restored_erp.dispose()
        restored_wms.dispose()
        os.environ['HM_MANUFACTURING_DB'] = str(sources['manufacturing'])
    return {'api_workflow': True, 'auth_isolation': True, 'no_store': True, 'old_body_rejected': True, 'replay_one_deduction': True, 'issued_immutable': True, 'stale_edit_rejected': True, 'void_keeps_original': True, 'restored_three_databases_match': True, 'restored_receipt_and_events': True, 'restored_actual_registered_api': True, 'restored_replay_no_deduction': True, 'original_sources_unchanged_after_restore_api': True}


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'serve':
        import uvicorn
        uvicorn.run(app, host='127.0.0.1', port=int(sys.argv[2]), log_level='warning')
    else:
        result = tests()
        print(json.dumps(result, ensure_ascii=False))
