import json,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SCRIPT = r'''
import json,os,sqlite3,sys
from pathlib import Path
from datetime import datetime,timedelta
sys.path.insert(0,sys.argv[1]);os.environ['HM_MANUFACTURING_DB']=str(Path.cwd()/'data/manufacturing.db')
(Path.cwd()/'data').mkdir()
import contextlib,io
with contextlib.redirect_stdout(io.StringIO()):
 from app.main import app
from app.database import SessionLocal
from app.database_wms import WmsSessionLocal
from app.models.production_order import ProductionOrder
from app.models.bom import BOM
from app.models.inventory import Inventory
from app.models.wms import WmsUser,WmsSession
from fastapi.testclient import TestClient
with SessionLocal() as db:
 db.add_all([ProductionOrder(生产订单号=f'SYN-{i}',产品编码='P',订单数量=6,生产状态='待生产') for i in (1,2)])
 db.add(BOM(生产产品编码='P',物料编码='M',单位='个',用量=1,损耗率=0))
 db.add(Inventory(物料编码='M',单位='个',仓库编码='SYN-W',可用库存=10));db.commit()
with WmsSessionLocal() as db:
 user=WmsUser(username='synthetic-reader',display_name='隔离普通员工',password_hash='unused-synthetic-only',is_active=True,is_admin=False);db.add(user);db.flush()
 db.add(WmsSession(token='synthetic-coordination-token',user_id=user.id,expires_at=datetime.utcnow()+timedelta(hours=1)));db.commit()
def snapshot():
 return {n:'\n'.join(sqlite3.connect('file:'+str(Path.cwd()/'data'/f'{n}.db')+'?mode=ro',uri=True).iterdump()) for n in ('erp','wms')}
before=snapshot();client=TestClient(app);path='/api/production-orders/material-coordination'
for headers in ({},{'Authorization':'Bearer customer-invalid'},{'Cookie':'hm_customer_session=synthetic-customer'}):
 r=client.get(path,headers=headers);assert r.status_code==401,r.text;assert r.headers['Cache-Control']=='no-store'
staff={'Authorization':'Bearer synthetic-coordination-token'}
r=client.get(path,headers=staff);assert r.status_code==200,r.text
assert r.headers['Cache-Control']=='no-store'
data=r.json();assert data['counts']['shared']==1 and data['counts']['shortage']==1 and data['counts']['kit']==1
assert client.get(path,params={'scope':'invalid'},headers=staff).status_code==422
assert client.get(path,params=[('order_id','2'),('order_id','1')],headers=staff).json()['orders'][0]['order']['id']==2
assert client.get(path,params={'order_id':'1'},headers=staff).status_code==409
assert snapshot()==before
report={'authentication_and_customer_isolation':True,'no_store':True,'route_static_match':True,'invalid_scope_422':True,'incomplete_priority_409':True,'readonly_databases_unchanged':True,'counts':data['counts']}
print(json.dumps(report,ensure_ascii=False))

'''
class CoordinationApiTests(unittest.TestCase):
 def test_registered_route_authentication_snapshot_and_priority(self):
  with tempfile.TemporaryDirectory(prefix='huiming-coordination-api-') as directory:
   process=subprocess.run([sys.executable,'-c',SCRIPT,str(ROOT/'backend')],cwd=directory,capture_output=True,text=True,timeout=40)
  self.assertEqual(process.returncode,0,process.stderr[-4000:])
  result=json.loads(process.stdout.splitlines()[-1])
  self.assertTrue(result['authentication_and_customer_isolation'])
  self.assertTrue(result['readonly_databases_unchanged'])
  self.assertTrue(result['no_store'])
