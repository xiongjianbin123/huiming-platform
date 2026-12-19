"""Registered API and browser fixture; uses only fresh private databases."""
import json,sys,os
from pathlib import Path
from uuid import uuid4
import material_issue_app as base
from app.models.wms import WmsUser
from app.security import hash_password
from app.database import get_db
from app.database_wms import get_wms_db
from app.manufacturing.recovery import inventory,make_backup,restore_clone
from fastapi.responses import JSONResponse

with base.SessionLocal() as db:db.get(base.Inventory,2).冻结数量=2;db.commit()
with base.WmsSessionLocal() as db:
    db.add(WmsUser(username='fixture-review',display_name='隔离独立核对员',password_hash=hash_password('fixture-only-review'),is_active=True,is_admin=True));db.commit()

@base.app.middleware('http')
async def acceptance_conditions(request,call_next):
    if request.method=='GET' and 'correction' in request.url.path and (Path.cwd()/'fail-correction-read').exists():return JSONResponse({'detail':'隔离验收：更正依据暂不可读取'},status_code=503,headers={'Cache-Control':'no-store'})
    response=await call_next(request)
    if request.method=='POST' and 'correction' in request.url.path and response.status_code==200 and (Path.cwd()/'lost-correction-response').exists():return JSONResponse({'detail':'隔离验收：已提交但响应未送达'},status_code=503,headers={'Cache-Control':'no-store'})
    return response

def tests():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    client=TestClient(base.app)
    def login(username,password):
        r=client.post('/api/wms/auth/login',json={'username':username,'password':password});assert r.status_code==200;return {'Authorization':'Bearer '+r.json()['token'],'X-HM-Actor-ID':str(r.json()['user']['id'])}
    owner=login('fixture-issue','fixture-only-issue');reviewer=login('fixture-review','fixture-only-review')
    paths={n:Path.cwd()/'data'/f'{n}.db' for n in ('erp','wms','manufacturing')};before={n:inventory(p) for n,p in paths.items()}
    for path in ('/api/inventory/corrections','/api/inventory/2/correction-preview'):
        r=client.get(path);assert r.status_code==401 and r.headers['cache-control']=='no-store'
    preview=client.get('/api/inventory/2/correction-preview',headers=owner).json()
    body={'request_key':str(uuid4()),'expected_fingerprint':preview['source_fingerprint'],'document_number':'SYN-CORRECTION-001','on_hand':'9.0001','available':'7.0001','reason':'隔离测试原盘点数量差异','evidence':'隔离测试盘点记录，非正式业务','unit_confirmed':True}
    mismatch={**owner,'X-HM-Actor-ID':'99999'}
    assert client.post('/api/inventory/2/corrections',headers=mismatch,json=body).status_code==403
    assert client.post('/api/inventory/2/corrections',headers={'Authorization':owner['Authorization']},json=body).status_code==422
    (Path.cwd()/'lost-correction-response').touch();assert client.post('/api/inventory/2/corrections',headers=owner,json=body).status_code==503;(Path.cwd()/'lost-correction-response').unlink()
    lookup=f"/api/inventory/correction-requests/create/{body['request_key']}";r=client.get(lookup,headers=owner);assert r.status_code==200 and r.headers['cache-control']=='no-store';ident=r.json()['request']['id'];path=f'/api/inventory/corrections/{ident}'
    assert client.post('/api/inventory/2/corrections',headers=owner,json=body).json()['replayed']
    def action(action,headers):
        v=client.get(path,headers=headers).json();return {'action':action,'request_key':str(uuid4()),'expected_fingerprint':v['expected_fingerprint'],'evidence':'隔离独立核对及明确确认依据','unit_confirmed':True}
    assert client.post(path+'/actions',headers=owner,json=action('approve',owner)).status_code==403
    assert client.post(path+'/actions',headers=owner,json=action('apply',owner)).status_code==409
    assert client.post(path+'/actions',headers={**reviewer,'X-HM-Actor-ID':owner['X-HM-Actor-ID']},json=action('approve',reviewer)).status_code==403
    assert client.post(path+'/actions',headers=reviewer,json=action('approve',reviewer)).status_code==200
    assert client.get('/api/inventory/2',headers=owner).json()['现有数量']=='10.0000'
    apply=action('apply',owner);(Path.cwd()/'lost-correction-response').touch();assert client.post(path+'/actions',headers=owner,json=apply).status_code==503;(Path.cwd()/'lost-correction-response').unlink()
    result=client.get(f"/api/inventory/correction-requests/action/{apply['request_key']}",headers=owner);assert result.status_code==200 and result.json()['history']['state']=='applied'
    receipt=result.json()['history']['receipt'];assert receipt['inventory_after']['现有数量']=='9.0001' and receipt['inventory_after']['冻结数量']=='2.0000'
    state={n:inventory(p) for n,p in paths.items()};assert client.post(path+'/actions',headers=owner,json=apply).json()['replayed'];assert all(inventory(p)==state[n] for n,p in paths.items())
    assert state['wms']==before['wms'] and state['manufacturing']==before['manufacturing']
    assert client.get('/api/inventory/corrections',headers=owner).json()['total']==1
    bundle=make_backup(paths,Path.cwd()/'correction-backups');clone=Path.cwd()/'correction-restored';restore_clone(bundle,clone)
    engines=[create_engine('sqlite:///'+str(clone/f'{n}.db'),connect_args={'check_same_thread':False}) for n in ('erp','wms')]
    def erp():
        with Session(engines[0]) as db:yield db
    def wms():
        with Session(engines[1]) as db:yield db
    base.app.dependency_overrides[get_db]=erp;base.app.dependency_overrides[get_wms_db]=wms;os.environ['HM_MANUFACTURING_DB']=str(clone/'manufacturing.db')
    try:
        assert client.get(path,headers=owner).json()['history']['receipt']==receipt
        assert client.post(path+'/actions',headers=owner,json=apply).json()['replayed']
        assert client.get(lookup,headers=owner).json()['history']['receipt']==receipt
        assert all(inventory(clone/f'{n}.db')==state[n] for n in paths) and all(inventory(p)==state[n] for n,p in paths.items())
    finally:
        base.app.dependency_overrides.clear()
        for e in engines:e.dispose()
    return {'actor_identity_matches_intended_submitter':True,'auth_no_store':True,'independent_review_and_apply':True,'lost_create_and_apply_results_lookup':True,'once_only_replay':True,'frozen_and_other_ledgers_unchanged':True,'restored_real_api_and_all_three_databases_match':True}

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='serve':
        import uvicorn
        uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
    else:print(json.dumps(tests()))
