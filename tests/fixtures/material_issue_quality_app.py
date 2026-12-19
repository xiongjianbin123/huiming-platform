"""Actual registered APIs and browser fixture, with synthetic isolated quality cases."""
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone
from uuid import uuid4
import material_issue_app as base
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import get_db
from app.database_wms import get_wms_db
from app.models.wms import WmsProduct
from app.manufacturing.recovery import inventory, make_backup, restore_clone


def bootstrap():
    with base.SessionLocal() as db:
        db.add(base.Inventory(id=4, 物料编码='SYN-M', 物料名称='隔离测试物料', 单位='个', 仓库编码='SYN-B', 仓库名称='隔离指定仓', 库位='D', 现有数量=7, 可用库存=7))
        db.add(base.MaterialRequisition(id=3, 领料单号='SYN-QUALITY-003', 物料编码='SYN-M', 物料名称='隔离测试物料', 领料数量=5, 仓库='隔离指定仓', 单据状态='已审核'))
        db.commit()
    with base.WmsSessionLocal() as db:
        db.add(base.WmsUser(username='fixture-review', display_name='隔离质量核验（非正式数据）', password_hash=base.hash_password('fixture-only-review'), is_active=True, is_admin=True))
        db.add(WmsProduct(id=1, sku='SYN-M', name='隔离WMS候选物料', unit='个'))
        db.commit()
    client = TestClient(base.app)
    result = client.post('/api/wms/auth/login', json={'username': 'fixture-issue', 'password': 'fixture-only-issue'})
    assert result.status_code == 200
    headers = {'Authorization': 'Bearer ' + result.json()['token']}
    def lot(source, ident, label):
        read = client.get(f'/api/manufacturing/materials/source/{source}/{ident}', headers=headers)
        assert read.status_code == 200, read.text
        response = client.post('/api/manufacturing/materials/lots', headers=headers, json={'request_id': str(uuid4()), 'source': source, 'source_id': ident,
            'source_fingerprint': read.json()['fingerprint'], 'supplier': '隔离验收供应商', 'supplier_lot': label, 'unit': '个', 'received_quantity': '5', 'evidence': '隔离验收：合成来料标签，非正式业务'})
        assert response.status_code == 201, response.text
        return response.json()
    def hold(lot_id):
        response = client.post('/api/manufacturing/material-holds', headers=headers, json={'request_id': str(uuid4()), 'lot_id': lot_id,
            'title': '隔离验收：来料抽检待复核', 'owner': '隔离质量员', 'detected_at': datetime.now(timezone.utc).isoformat(), 'evidence': '隔离验收：合成抽检依据，非正式现场数据'})
        assert response.status_code == 201, response.text
        return response.json()
    blocked = lot('erp', 2, 'SYN-LOT-HELD')
    hold_record = hold(blocked['id'])
    lot('erp', 4, 'SYN-LOT-REGISTERED')
    return client, headers, hold_record, lot, hold


def tests():
    client, headers, hold_record, lot, hold = bootstrap()
    path = '/api/material-requisitions/1'
    response = client.get(path + '/issue-preview', headers=headers)
    assert response.status_code == 200
    preview = response.json()
    assert preview['quality']['readable'] and preview['positions'][1]['quality']['status'] == 'blocked'
    old = {'request_key': preview['request_key'], 'expected_fingerprint': preview['expected_fingerprint'], 'unit_confirmed': True, 'allocations': [{'inventory_id': 2, 'quantity': '5'}]}
    original_stock = inventory(Path.cwd() / 'data/erp.db')
    assert client.post(path + '/issue', headers=headers, json=old).status_code == 409
    assert inventory(Path.cwd() / 'data/erp.db') == original_stock
    def action(record, name, auth):
        return client.post(f'/api/manufacturing/material-holds/{record["id"]}/actions', headers=auth, json={'request_id': str(uuid4()), 'revision': record['revision'], 'action': name,
            'owner': '隔离质量员', 'evidence': '隔离验收：合成处置核对记录', 'report_number': 'SYN-QUALITY-REPORT' if name == 'submit' else ''})
    response = action(hold_record, 'start', headers); assert response.status_code == 200
    response = action(response.json(), 'submit', headers); assert response.status_code == 200
    submitted = response.json()
    assert action(submitted, 'approve', headers).status_code == 403
    login = client.post('/api/wms/auth/login', json={'username': 'fixture-review', 'password': 'fixture-only-review'})
    reviewer = {'Authorization': 'Bearer ' + login.json()['token']}
    response = action(submitted, 'approve', reviewer); assert response.status_code == 200
    assert client.post(path + '/issue', headers=headers, json=old).status_code == 409
    preview = client.get(path + '/issue-preview', headers=headers).json()
    confirmed = old | {'request_key': preview['request_key'], 'expected_fingerprint': preview['expected_fingerprint']}
    response = client.post(path + '/issue', headers=headers, json=confirmed)
    assert response.status_code == 200, response.text
    receipt = response.json()['receipt']
    exact = next(p for p in receipt['quality']['positions'] if p['inventory_id'] == 2)
    assert exact['status'] == 'no_open_hold' and exact['holds'][0]['status'] == 'closed'
    hold(lot('wms', 1, 'SYN-WMS-CANDIDATE')['id'])
    path3 = '/api/material-requisitions/3'
    current = client.get(path3 + '/issue-preview', headers=headers).json()
    assert not current['eligible'] and all(p['status'] == 'scope_unconfirmed' for p in current['quality']['positions'])
    replay = client.post(path + '/issue', headers=headers, json=confirmed)
    assert replay.status_code == 200 and replay.json()['replayed'] and replay.json()['receipt'] == receipt
    sources = {n: Path.cwd() / 'data' / (n + '.db') for n in ('erp', 'wms', 'manufacturing')}
    snapshots = {n: inventory(p) for n, p in sources.items()}
    bundle = make_backup(dict(reversed(list(sources.items()))), Path.cwd() / 'quality-backups')
    restored = Path.cwd() / 'quality-restored'
    restore_clone(bundle, restored)
    erp = create_engine('sqlite:///' + str(restored / 'erp.db'), connect_args={'check_same_thread': False})
    wms = create_engine('sqlite:///' + str(restored / 'wms.db'), connect_args={'check_same_thread': False})
    def restored_erp():
        with Session(erp) as db:
            yield db
    def restored_wms():
        with Session(wms) as db:
            yield db
    base.app.dependency_overrides[get_db] = restored_erp
    base.app.dependency_overrides[get_wms_db] = restored_wms
    os.environ['HM_MANUFACTURING_DB'] = str(restored / 'manufacturing.db')
    try:
        response = client.get(path + '/issue-receipt', headers=headers)
        assert response.status_code == 200 and response.json()['receipt'] == receipt
        response = client.get(path3 + '/issue-preview', headers=headers)
        assert response.status_code == 200 and not response.json()['eligible']
        assert response.json()['quality']['fingerprint'] == current['quality']['fingerprint']
        assert client.post(path + '/issue', headers=headers, json=confirmed).json()['replayed']
        assert client.get(path3 + '/issue-preview').status_code == 401
        assert all(inventory(restored / (n + '.db')) == value for n, value in snapshots.items())
        assert all(inventory(sources[n]) == value for n, value in snapshots.items())
    finally:
        base.app.dependency_overrides.clear(); erp.dispose(); wms.dispose()
        os.environ['HM_MANUFACTURING_DB'] = str(sources['manufacturing'])
    return {'actual_registered_api': True, 'exact_hold_blocks_deduction': True, 'staff_cannot_approve': True, 'closed_hold_requires_fresh_preview': True,
            'receipt_freezes_quality_source': True, 'wms_same_code_is_unconfirmed': True, 'replay_preserves_original_receipt': True,
            'restored_actual_api_keeps_isolation': True, 'restored_replay_no_deduction': True, 'restored_auth': True, 'source_three_databases_unchanged': True}


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'serve':
        bootstrap()
        import uvicorn
        uvicorn.run(base.app, host='127.0.0.1', port=int(sys.argv[2]), log_level='warning')
    else:
        print(json.dumps(tests(), ensure_ascii=False))
