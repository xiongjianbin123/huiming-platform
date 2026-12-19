"""Synthetic API/UI verification. Base fixture enforces fresh temporary cwd."""
import json
import sys
import os
from pathlib import Path
import material_issue_app as base
from fastapi.testclient import TestClient
from fastapi.responses import JSONResponse
from app.models.wms import WmsProduct, WmsWarehouse, WmsInventory
from app.manufacturing.recovery import inventory, make_backup, restore_clone
from app.database import get_db
from app.database_wms import get_wms_db
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

with base.WmsSessionLocal() as db:
    db.add_all([WmsProduct(id=1,sku='SYN-M',name='合成材料',unit='个'),WmsWarehouse(id=1,code='W',name='隔离WMS仓',is_active=True)])
    db.flush();db.add(WmsInventory(id=1,product_id=1,warehouse_id=1,quantity=99));db.commit()
with base.SessionLocal() as db:
    for ident in range(4,135):
        db.add(base.Inventory(id=ident,物料编码=f'SYN-ONLY-{ident:03}',物料名称='隔离ERP单边物料',单位='个',仓库编码='E',仓库名称='隔离ERP仓',库位=str(ident),现有数量=1,可用库存=1))
    db.commit()


@base.app.middleware('http')
async def failed_report(request, call_next):
    if request.url.path == '/api/inventory/reconciliation' and (Path.cwd()/'fail-reconciliation').exists():
        return JSONResponse({'detail':'隔离验收：对账读取失败'}, status_code=503, headers={'Cache-Control':'no-store'})
    return await call_next(request)


def tests():
    client=TestClient(base.app)
    login=client.post('/api/wms/auth/login',json={'username':'fixture-issue','password':'fixture-only-issue'})
    assert login.status_code==200
    auth={'Authorization':'Bearer '+login.json()['token']}
    path='/api/inventory/reconciliation'
    for headers in ({},{'Authorization':'Bearer customer-invalid'}):
        response=client.get(path,headers=headers);assert response.status_code==401 and response.headers['Cache-Control']=='no-store'
    client.get('/api/manufacturing/units',headers=auth)
    sources={n:Path.cwd()/'data'/f'{n}.db' for n in ('erp','wms','manufacturing')}
    original={n:inventory(p) for n,p in sources.items()}
    assert client.post('/api/inventory/',headers=auth,json={'物料编码':'SYN-UNCONTROLLED','现有数量':'1'}).status_code==409
    assert client.put('/api/inventory/1',headers=auth,json={'现有数量':'1'}).status_code==409
    assert client.delete('/api/inventory/1',headers=auth).status_code==409
    response=client.get(path,headers=auth);assert response.status_code==200 and response.headers['Cache-Control']=='no-store'
    result=response.json();assert result['total']==132 and result['counts']['candidate_difference']==1
    row=client.get(path,headers=auth,params={'keyword':'SYN-M'}).json()['items'][0]
    assert row['erp_on_hand']=='113.0000' and row['wms_quantity']=='99' and row['candidate_difference']=='14.0000'
    assert len(row['erp'])==3 and row['mapping_status']=='unconfirmed'
    tail=client.get(path,headers=auth,params={'category':'erp_only','page':6}).json()
    assert tail['total']==131 and len(tail['items'])==6
    assert client.get(path,headers=auth,params={'page':0}).status_code==422
    assert client.get(path,headers=auth,params={'category':'approved'}).status_code==422
    assert all(inventory(p)==original[n] for n,p in sources.items())
    bundle=make_backup(sources,Path.cwd()/'reconciliation-backups');target=Path.cwd()/'reconciliation-restored';restore_clone(bundle,target)
    engines=[create_engine('sqlite:///'+str(target/f'{n}.db'),connect_args={'check_same_thread':False}) for n in ('erp','wms')]
    def erp():
        with Session(engines[0]) as db:yield db
    def wms():
        with Session(engines[1]) as db:yield db
    base.app.dependency_overrides[get_db]=erp;base.app.dependency_overrides[get_wms_db]=wms
    os.environ['HM_MANUFACTURING_DB']=str(target/'manufacturing.db')
    try:
        restored=client.get(path,headers=auth).json()
        assert restored['source_fingerprint']==result['source_fingerprint']
        assert client.get(path,headers=auth,params={'keyword':'SYN-M'}).json()['items'][0]==row
        assert client.get(path).status_code==401
        assert all(inventory(target/f'{n}.db')==original[n] for n in sources)
        assert all(inventory(p)==original[n] for n,p in sources.items())
    finally:
        base.app.dependency_overrides.clear()
        for engine in engines:engine.dispose()
        os.environ['HM_MANUFACTURING_DB']=str(sources['manufacturing'])
    return {'actual_registered_api':True,'auth_and_no_store':True,'raw_inventory_mutations_rejected':True,'on_hand_not_available':True,'complete_tail_page':True,'unconfirmed_mapping':True,'source_three_databases_unchanged':True,'restored_api_matches':True,'restored_auth':True,'restored_three_databases_unchanged':True}

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='serve':
        import uvicorn
        uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
    else:print(json.dumps(tests(),ensure_ascii=False))
