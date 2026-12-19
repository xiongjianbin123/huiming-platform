"""Registered application plus a complete synthetic order; fresh temporary cwd only."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if Path.cwd() in (ROOT, ROOT/'backend') or (Path.cwd()/'data').exists():
    raise RuntimeError('requires a fresh temporary directory')
(Path.cwd()/'data').mkdir()
sys.path.insert(0, str(ROOT/'tests'))
os.environ['HM_AUTO_BACKUP_ENABLED'] = '0'
os.environ['HM_BACKUP_ROOT'] = str(Path.cwd()/'backups')
from test_order_control import OrderControlTests
from app.security import hash_password
from app.models.wms import WmsUser
from app.manufacturing import order_control as control, order_links as links, stock_documents as stock
from app.schemas.order_link import LinkCreate, LinkAction
from app.schemas.stock_document import StockDocumentConfirm
from app.models.forecast import Forecast
from app.models.purchase_request import PurchaseRequest
from app.models.purchase_receipt import PurchaseReceipt
from app.models.dispatch import Dispatch
from app.models.inventory import Inventory
from app.database import get_db
from app.database_wms import get_wms_db
from app.manufacturing.store import connection
from types import SimpleNamespace

fixture = OrderControlTests(); fixture.setUp()
released = fixture.release(); fixture.package(released)
unit = fixture.f.unit('EXEC-002', route=True)
fixture.f.rf.event(unit)
unit = fixture.f.unit('EXEC-003', route=True)
r, _ = fixture.f.rf.event(unit)
fixture.f.rf.event(r.json(), index=1, result='fail', measured=20)
with connection() as db:
    a = dict(db.execute('SELECT * FROM unit_orders LIMIT 1').fetchone())
    for i in range(26):
        serial = f'SYN-QUEUE-{i:02}'
        db.execute('INSERT INTO units(id,product_id,lot,order_ref,created_at,created_by) SELECT ?,product_id,lot,order_ref,created_at,created_by FROM units WHERE id=?', (serial,'EXEC-001'))
        db.execute('INSERT INTO unit_orders(request_id,unit_id,erp_order_id,mapping_id,snapshot,evidence,actor,created_at) VALUES (?,?,?,?,?,?,?,?)', (str(uuid4()),serial,1,a['mapping_id'],a['snapshot'],a['evidence'],a['actor'],a['created_at']))
with fixture.f.wms_session() as db:
    u = db.get(WmsUser,1); u.username='fixture-control'; u.display_name='隔离联动验收员'; u.password_hash=hash_password('fixture-only-control')
    db.add(WmsUser(id=2,username='fixture-peer',display_name='隔离独立核对员',password_hash=hash_password('fixture-only-peer'),is_admin=True,is_active=True)); db.commit()
owner = SimpleNamespace(id=1,username='fixture-control',display_name='隔离联动验收员')
peer = SimpleNamespace(id=2,username='fixture-peer',display_name='隔离独立核对员')
with fixture.f.erp_session() as erp, fixture.f.wms_session() as wms:
    erp.add_all([
        Forecast(id=1,单据编号='SYN-SALES-01',物料编码='ERP-S001',数量=3,单位='个'),
        PurchaseRequest(id=1,采购申请单号='SYN-PR-01',物料编码='M01',申请数量=10),
        PurchaseReceipt(id=1,采购入库单号='SYN-PO-01',物料编码='M01',收货数量=10),
        Inventory(id=3,物料编码='ERP-S001',单位='个',仓库编码='SYN-W',仓库名称='隔离成品仓',库位='SYN-A',现有数量=3,可用库存=3,冻结数量=0),
        Dispatch(id=1,出库单号='SYN-DISPATCH-01',物料编码='ERP-S001',出库数量=3,仓库编码='SYN-W',仓库名称='隔离成品仓',库位='SYN-A',单据状态='已审核')]); erp.commit()
    p = stock.preview(erp,'dispatch',1)
    stock.confirm(erp,'dispatch',1,StockDocumentConfirm(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],allocations=[{'inventory_id':3,'quantity':'3'}],unit_confirmed=True,evidence='隔离合成出库回执'),owner)
    def link(kind, qty, parent=None):
        p = links.preview(erp,1,kind,1)
        b = LinkCreate(request_key=uuid4(),expected_fingerprint=p['expected_fingerprint'],kind=kind,source_id=1,parent_id=parent,quantity=qty,unit='个',reference='SYN-REFERENCE',evidence='隔离合成原单关联依据',counterparty='隔离客户',unit_confirmed=True)
        ident = links.create(erp,wms,1,b,owner)['request']['id']
        v = links.detail(erp,wms,ident,peer)
        links.act(erp,wms,ident,LinkAction(request_key=uuid4(),expected_fingerprint=v['expected_fingerprint'],action='approve',evidence='隔离独立核对原数量'),peer)
        return ident
    sales = link('forecast','3'); purchase = link('purchase_request','10'); link('purchase_receipt','10',purchase)
    dispatch = link('dispatch','3',sales); link('customer_receipt','1',dispatch)
    checked = control.read(erp,wms,1,owner)
    assert checked['counts']['released']==1 and checked['counts']['attention']==1 and checked['counts']['in_process']==1
    assert checked['packaged_released_units']==1 and checked['unit_total']==29

with contextlib.redirect_stdout(io.StringIO()):
    from app.main import app
app.dependency_overrides[get_db] = fixture.f.app.dependency_overrides[get_db]
app.dependency_overrides[get_wms_db] = fixture.f.app.dependency_overrides[get_wms_db]
from fastapi.responses import JSONResponse
@app.middleware('http')
async def fail_control(request, call_next):
    if request.url.path.endswith('/control') and (Path.cwd()/'fail-control').exists():
        return JSONResponse({'detail':'隔离验收：原依据暂不可读取'},status_code=503,headers={'Cache-Control':'no-store'})
    return await call_next(request)
metadata = {'manufacturing':os.environ['HM_MANUFACTURING_DB'], 'erp':fixture.f.erp_engine.url.database, 'wms':fixture.f.wms_engine.url.database}
(Path.cwd()/'fixture-paths.json').write_text(json.dumps(metadata))
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='serve':
        import uvicorn
        try: uvicorn.run(app,host='127.0.0.1',port=int(sys.argv[2]),log_level='warning')
        finally: fixture.tearDown()
    else:
        from fastapi.testclient import TestClient
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from app.manufacturing.recovery import inventory,make_backup,restore_clone
        client = TestClient(app)
        anon = client.get('/api/production-orders/1/control')
        assert anon.status_code==401 and anon.headers['cache-control']=='no-store'
        login = client.post('/api/wms/auth/login',json={'username':'fixture-control','password':'fixture-only-control'})
        assert login.status_code==200,login.text
        headers = {'Authorization':'Bearer '+login.json()['token']}
        current = client.get('/api/production-orders/1/control',headers=headers)
        assert current.status_code==200,current.text
        assert current.json()['counts']==checked['counts'] and current.json()['packaged_released_units']==1
        paths = {k:Path(v) for k,v in metadata.items()}; before = {k:inventory(p) for k,p in paths.items()}
        bundle = make_backup(paths,Path.cwd()/'backup-proof'); clone = Path.cwd()/'restored';restore_clone(bundle,clone)
        engines = {k:create_engine('sqlite:///'+str(clone/(k+'.db'))) for k in ('erp','wms')}
        def erp_clone():
            with Session(engines['erp']) as db:yield db
        def wms_clone():
            with Session(engines['wms']) as db:yield db
        app.dependency_overrides[get_db]=erp_clone;app.dependency_overrides[get_wms_db]=wms_clone
        original = os.environ['HM_MANUFACTURING_DB'];os.environ['HM_MANUFACTURING_DB']=str(clone/'manufacturing.db')
        try:
            restored = client.get('/api/production-orders/1/control',headers=headers)
            assert restored.status_code==200,restored.text
            assert restored.json()['counts']==current.json()['counts']
            assert restored.json()['commercial']==current.json()['commercial']
            assert restored.json()['packaged_released_units']==1
            assert all(inventory(clone/(k+'.db'))==v and inventory(paths[k])==v for k,v in before.items())
        finally:
            for engine in engines.values():engine.dispose()
            os.environ['HM_MANUFACTURING_DB']=original
        print(json.dumps({'registered_api':True,'restored_api':True,'restored_read_immutable':True,'units':29,'released':1,'in_process':1,'attention':1,'reviewed_packet':1,'partial_customer_receipt':True}))
        fixture.tearDown()
