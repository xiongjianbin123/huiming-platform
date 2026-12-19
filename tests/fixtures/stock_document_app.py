"""Fresh temporary database fixture for real three-kind ERP API/UI acceptance."""
import json
import os
from pathlib import Path
import sys
from uuid import uuid4
import material_issue_app as base
from fastapi.responses import JSONResponse
from app.models.purchase_receipt import PurchaseReceipt
from app.models.finished_goods_receipt import FinishedGoodsReceipt
from app.models.dispatch import Dispatch
from app.manufacturing.recovery import inventory,make_backup,restore_clone

with base.SessionLocal() as db:
    db.get(base.Inventory,2).冻结数量=2
    db.add_all([
        PurchaseReceipt(id=1,采购入库单号='SYN-PURCHASE-001',物料编码='SYN-M',物料名称='隔离测试物料',收货数量=8,合格数量=5,不合格数量=1,单据状态='已审核'),
        FinishedGoodsReceipt(id=1,成品入库单号='SYN-FINISHED-001',产品编码='SYN-M',产品名称='隔离测试物料',入库数量=8,合格数量=5,仓库编码='SYN-B',仓库名称='隔离指定仓',库位='B',单据状态='已审核'),
        Dispatch(id=1,出库单号='SYN-DISPATCH-001',物料编码='SYN-M',物料名称='隔离测试物料',出库数量=4,仓库编码='SYN-B',仓库名称='隔离指定仓',库位='B',单据状态='已审核'),
        PurchaseReceipt(id=2,采购入库单号='SYN-LEGACY-002',物料编码='SYN-M',合格数量=1,单据状态='已确认'),
        PurchaseReceipt(id=3,采购入库单号='SYN-DRAFT-003',物料编码='SYN-M',收货数量=8,合格数量=2,单据状态='草稿'),
    ]);db.commit()


@base.app.middleware('http')
async def isolated_stock_conditions(request,call_next):
    if request.url.path.endswith('/stock-preview') and (Path.cwd()/'fail-stock-preview').exists():
        return JSONResponse({'detail':'隔离验收：原单读取失败'},status_code=503,headers={'Cache-Control':'no-store'})
    if request.method=='POST' and request.url.path in ('/api/purchase-receipts/','/api/finished-receipts/','/api/dispatches/') and (Path.cwd()/'block-creation').exists():
        return JSONResponse({'detail':'隔离验收：提交前连接中断'},status_code=503,headers={'Cache-Control':'no-store'})
    reply=await call_next(request)
    if request.method=='POST' and request.url.path in ('/api/purchase-receipts/','/api/finished-receipts/','/api/dispatches/') and reply.status_code==200 and (Path.cwd()/'lost-creation-response').exists():
        return JSONResponse({'detail':'隔离验收：原草稿已保存，但响应未送达'},status_code=503,headers={'Cache-Control':'no-store'})
    if request.method=='POST' and request.url.path.endswith('/confirm') and reply.status_code==200 and (Path.cwd()/'lost-stock-response').exists():
        return JSONResponse({'detail':'隔离验收：已经提交，但响应未送达'},status_code=503,headers={'Cache-Control':'no-store'})
    return reply


def tests():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.database import get_db
    from app.database_wms import get_wms_db
    client=TestClient(base.app)
    login=client.post('/api/wms/auth/login',json={'username':'fixture-issue','password':'fixture-only-issue'});assert login.status_code==200
    headers={'Authorization':'Bearer '+login.json()['token']}
    sources={n:Path.cwd()/'data'/f'{n}.db' for n in ('erp','wms','manufacturing')};before={n:inventory(p) for n,p in sources.items()}
    saved=[]
    for prefix in ('purchase-receipts','finished-receipts','dispatches'):
        path='/api/'+prefix+'/1'
        for suffix in ('/stock-preview','/stock-receipt'):
            r=client.get(path+suffix);assert r.status_code==401 and r.headers['Cache-Control']=='no-store'
            assert client.get(path+suffix,headers={'Authorization':'Bearer customer-invalid'}).status_code==401
        assert client.post(path+'/confirm',headers=headers).status_code==428
        p=client.get(path+'/stock-preview',headers=headers);assert p.status_code==200 and p.headers['Cache-Control']=='no-store'
        body={'request_key':p.json()['request_key'],'expected_fingerprint':p.json()['expected_fingerprint'],'unit_confirmed':True,'evidence':'隔离原单本行核对，非正式业务','allocations':[{'inventory_id':2,'quantity':p.json()['quantity']}]}
        r=client.post(path+'/confirm',headers=headers,json=body);assert r.status_code==200,r.text
        assert r.headers['Cache-Control']=='no-store' and r.json()['history']['total']==1
        receipt=r.json()['receipt'];saved.append((path,body,receipt))
        state={n:inventory(p) for n,p in sources.items()}
        replay=client.post(path+'/confirm',headers=headers,json=body);assert replay.status_code==200 and replay.json()['replayed'] and replay.json()['receipt']==receipt
        v=client.get(path+'/stock-preview',headers=headers).json()['document_fingerprint']
        assert client.put(path,headers=headers,json={'expected_fingerprint':v,'单据状态':'草稿'}).status_code==409
        assert client.request('DELETE',path,headers=headers,json={'expected_fingerprint':v}).status_code==409
        assert client.post(path+'/un-audit',headers=headers,json={'expected_fingerprint':v}).status_code==409
        assert all(inventory(p)==state[n] for n,p in sources.items())
    legacy='/api/purchase-receipts/2';p=client.get(legacy+'/stock-preview',headers=headers).json();assert p['receipt'] is None and not p['eligible']
    assert client.put(legacy,headers=headers,json={'expected_fingerprint':p['document_fingerprint'],'单据状态':'草稿'}).status_code==409
    draft='/api/purchase-receipts/3';p=client.get(draft+'/stock-preview',headers=headers).json()
    assert client.put(draft,headers=headers,json={'expected_fingerprint':p['document_fingerprint'],'合格数量':'2.0001'}).status_code==200
    assert client.post(draft+'/audit',headers=headers,json={'expected_fingerprint':p['document_fingerprint']}).status_code==409
    for action in ('audit','un-audit'):
        v=client.get(draft+'/stock-preview',headers=headers).json()['document_fingerprint'];assert client.post(draft+'/'+action,headers=headers,json={'expected_fingerprint':v}).status_code==200
    v=client.get(draft+'/stock-preview',headers=headers).json()['document_fingerprint'];assert client.request('DELETE',draft,headers=headers,json={'expected_fingerprint':v}).status_code==200
    assert client.get(draft,headers=headers).json()['单据状态']=='已作废'
    with base.SessionLocal() as db:
        stock=db.get(base.Inventory,2);assert str(stock.现有数量)=='16.0000' and str(stock.可用库存)=='14.0000' and str(stock.冻结数量)=='2.0000'
    created=[]
    for prefix,number in [('purchase-receipts','采购入库单号'),('finished-receipts','成品入库单号'),('dispatches','出库单号')]:
        key=str(uuid4());path='/api/'+prefix+'/';lookup=path+'creation-requests/'+key
        body={number:'SYN-CREATE-LINE', 'request_key':key,'单据状态':'草稿'}
        assert client.get(lookup).status_code==401 and client.get(lookup).headers['Cache-Control']=='no-store'
        assert client.get(lookup,headers=headers).status_code==404
        assert client.post(path,headers=headers,json={number:'missing nonce'}).status_code==422
        if prefix=='purchase-receipts':
            (Path.cwd()/'block-creation').touch();assert client.post(path,headers=headers,json=body).status_code==503
            assert client.get(lookup,headers=headers).status_code==404
            (Path.cwd()/'block-creation').unlink()
            (Path.cwd()/'lost-creation-response').touch();assert client.post(path,headers=headers,json=body).status_code==503
            (Path.cwd()/'lost-creation-response').unlink()
            assert client.get(lookup,headers=headers).status_code==200
        response=client.post(path,headers=headers,json=body);assert response.status_code==200,response.text
        original_row=response.json();ident=original_row['id']
        stamp_state={n:inventory(p) for n,p in sources.items()}
        assert client.post(path,headers=headers,json=body).json()==original_row
        assert all(inventory(p)==stamp_state[n] for n,p in sources.items())
        result=client.get(lookup,headers=headers);assert result.status_code==200 and result.headers['Cache-Control']=='no-store'
        assert result.json()['creation']['document_created']['id']==ident and result.json()['history']['total']==1
        changed={**body,number:'changed'};assert client.post(path,headers=headers,json=changed).status_code==409
        v=client.get(path+str(ident)+'/stock-preview',headers=headers).json()['document_fingerprint']
        assert client.put(path+str(ident),headers=headers,json={'expected_fingerprint':v,number:'SYN-EDITED-CREATE'}).status_code==200
        assert client.post(path,headers=headers,json=body).json()==original_row
        assert client.get(lookup,headers=headers).json()['document_current'][number]=='SYN-EDITED-CREATE'
        created.append((path,lookup,body,original_row))
    original={n:inventory(p) for n,p in sources.items()};assert original['wms']==before['wms'] and original['manufacturing']==before['manufacturing']
    bundle=make_backup(sources,Path.cwd()/'stock-backups');target=Path.cwd()/'stock-restored';restore_clone(bundle,target)
    engines=[create_engine('sqlite:///'+str(target/f'{n}.db'),connect_args={'check_same_thread':False}) for n in ('erp','wms')]
    def erp():
        with Session(engines[0]) as db:yield db
    def wms():
        with Session(engines[1]) as db:yield db
    base.app.dependency_overrides[get_db]=erp;base.app.dependency_overrides[get_wms_db]=wms;os.environ['HM_MANUFACTURING_DB']=str(target/'manufacturing.db')
    try:
        for path,body,receipt in saved:
            assert client.get(path+'/stock-receipt',headers=headers).json()['receipt']==receipt
            assert client.post(path+'/confirm',headers=headers,json=body).json()['replayed']
            assert client.get(path+'/stock-receipt').status_code==401
        for path,lookup,body,original_row in created:
            assert client.get(lookup,headers=headers).json()['creation']['document_created']['id']==original_row['id']
            assert client.post(path,headers=headers,json=body).json()==original_row
        assert client.get(draft,headers=headers).json()['单据状态']=='已作废'
        assert all(inventory(target/f'{n}.db')==original[n] for n in sources)
        assert all(inventory(p)==original[n] for n,p in sources.items())
    finally:
        base.app.dependency_overrides.clear()
        for e in engines:e.dispose()
        os.environ['HM_MANUFACTURING_DB']=str(sources['manufacturing'])
    return {'creation_nonce_lookup_edit_replay_and_restoration':True,'three_registered_workflows':True,'source_row_immutable':True,'legacy_protected':True,'stale_draft_and_soft_void':True,'auth_no_store':True,'replay_does_not_rebook':True,'wms_manufacturing_unchanged':True,'restored_receipts_and_replay_match':True,'restored_and_original_all_three_unchanged':True}


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='serve':
        import uvicorn
        uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
    else:print(json.dumps(tests()))
