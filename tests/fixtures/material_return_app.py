"""Actual API/browser fixture; fresh private temp cwd is enforced by base."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from uuid import uuid4
import material_issue_app as base
from app.manufacturing import material_issue as issue
from app.manufacturing.recovery import make_backup, restore_clone, inventory
from app.models.wms import WmsUser
from app.schemas.material_requisition import MaterialIssueRequest
from fastapi.responses import JSONResponse

with base.WmsSessionLocal() as db:
    source=db.query(WmsUser).filter_by(username='fixture-issue').one()
    user=SimpleNamespace(id=source.id,username=source.username,display_name=source.display_name)
with base.SessionLocal() as db:
    p=issue.preview(db,1)
    issue.issue(db,1,MaterialIssueRequest(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],allocations=[{'inventory_id':2,'quantity':'5'}],unit_confirmed=True),user)


@base.app.middleware('http')
async def isolated_return_conditions(request,call_next):
    if request.url.path.endswith('/return-preview') and (Path.cwd()/'fail-return-read').exists():
        return JSONResponse({'detail':'隔离验收：退料读取失败'},status_code=503,headers={'Cache-Control':'no-store'})
    result=await call_next(request)
    if request.method=='POST' and request.url.path.endswith('/return') and result.status_code==200 and (Path.cwd()/'lost-return-response').exists():
        return JSONResponse({'detail':'隔离验收：已提交，但响应未送达'},status_code=503,headers={'Cache-Control':'no-store'})
    return result


def tests():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.database import get_db
    from app.database_wms import get_wms_db
    client=TestClient(base.app)
    login=client.post('/api/wms/auth/login',json={'username':'fixture-issue','password':'fixture-only-issue'})
    assert login.status_code==200
    auth={'Authorization':'Bearer '+login.json()['token']}
    path='/api/material-requisitions/1'
    p=client.get(path+'/return-preview',headers=auth)
    assert p.status_code==200 and p.headers['Cache-Control']=='no-store'
    assert p.json()['gross_issued']=='5.0000' and p.json()['net_issued']=='5.0000'
    body={'request_key':p.json()['request_key'],'expected_fingerprint':p.json()['expected_fingerprint'],'document_number':'SYN-RETURN-API-001','evidence':'隔离收料凭据，仅用于测试','allocations':[{'inventory_id':2,'quantity':'2'}],'frozen_confirmed':True}
    assert client.get(path+'/return-receipt/'+body['request_key'],headers=auth).json()['receipt'] is None
    for headers in ({},{'Authorization':'Bearer customer-invalid'}):
        for suffix in ('/return-preview','/return-receipt/'+body['request_key']):
            r=client.get(path+suffix,headers=headers);assert r.status_code==401 and r.headers['Cache-Control']=='no-store'
        assert client.post(path+'/return',headers=headers,json=body).status_code==401
    sources={n:Path.cwd()/'data'/f'{n}.db' for n in ('erp','wms','manufacturing')}
    before={n:inventory(p) for n,p in sources.items()}
    reply=client.post(path+'/return',headers=auth,json=body);assert reply.status_code==200,reply.text
    receipt=reply.json()['receipt'];assert receipt['allocations'][0]['after']['可用库存']=='3.0000' and receipt['allocations'][0]['after']['冻结数量']=='2.0000'
    assert reply.headers['Cache-Control']=='no-store'
    original={n:inventory(p) for n,p in sources.items()}
    assert before['wms']==original['wms'] and before['manufacturing']==original['manufacturing']
    replay=client.post(path+'/return',headers=auth,json=body);assert replay.status_code==200 and replay.json()['replayed'] and replay.json()['receipt']==receipt
    assert client.get(path+'/return-receipt/'+body['request_key'],headers=auth).json()['receipt']==receipt
    p=client.get(path+'/return-preview',headers=auth).json();assert p['returned']=='2.0000' and p['net_issued']=='3.0000'
    assert client.post(path+'/return',headers=auth,json=body|{'request_key':str(uuid4()),'expected_fingerprint':p['expected_fingerprint']}).status_code==409
    assert client.get(path+'/return-receipt/invalid',headers=auth).status_code==422
    assert all(inventory(p)==original[n] for n,p in sources.items())
    bundle=make_backup(sources,Path.cwd()/'return-backups');target=Path.cwd()/'return-restored';restore_clone(bundle,target)
    engines=[create_engine('sqlite:///'+str(target/f'{n}.db'),connect_args={'check_same_thread':False}) for n in ('erp','wms')]
    def erp():
        with Session(engines[0]) as db:yield db
    def wms():
        with Session(engines[1]) as db:yield db
    base.app.dependency_overrides[get_db]=erp;base.app.dependency_overrides[get_wms_db]=wms
    os.environ['HM_MANUFACTURING_DB']=str(target/'manufacturing.db')
    try:
        assert client.get(path+'/return-receipt/'+body['request_key'],headers=auth).json()['receipt']==receipt
        assert client.get(path+'/return-preview',headers=auth).json()['net_issued']=='3.0000'
        assert client.post(path+'/return',headers=auth,json=body).json()['replayed']
        assert client.get(path+'/return-preview').status_code==401
        assert all(inventory(target/f'{n}.db')==original[n] for n in sources)
        assert all(inventory(p)==original[n] for n,p in sources.items())
    finally:
        base.app.dependency_overrides.clear()
        for engine in engines:engine.dispose()
        os.environ['HM_MANUFACTURING_DB']=str(sources['manufacturing'])
    return {'actual_registered_api':True,'frozen_not_available':True,'nonce_and_document_number_deduplicated':True,'auth_no_store':True,'wms_and_manufacturing_unchanged':True,'restored_receipt_net_and_replay':True,'restored_and_original_three_sources_unchanged':True}


if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='serve':
        import uvicorn
        uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
    else:print(json.dumps(tests(),ensure_ascii=False))
