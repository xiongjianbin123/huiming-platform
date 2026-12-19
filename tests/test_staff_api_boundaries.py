"""Exercise registered application routes against fresh isolated databases."""
import json,subprocess,sys,tempfile,unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=r'''
import json,os,re,sys,sqlite3
from datetime import datetime,timedelta
from pathlib import Path
sys.path.insert(0,sys.argv[1]);os.environ['HM_MANUFACTURING_DB']=str(Path.cwd()/'data/manufacturing.db')
(Path.cwd()/'data').mkdir()
from app.main import app
from app.database_wms import WmsSessionLocal
from app.models.wms import WmsUser,WmsSession
from fastapi.testclient import TestClient
from fastapi.routing import APIRoute
with WmsSessionLocal() as db:
 user=WmsUser(username='synthetic-reader',display_name='隔离普通员工',password_hash='unused-synthetic-only',is_active=True,is_admin=False);db.add(user);db.flush()
 db.add(WmsSession(token='synthetic-staff-session',user_id=user.id,expires_at=datetime.utcnow()+timedelta(hours=1)));db.commit()
def snapshots():
 return {n:'\n'.join(sqlite3.connect('file:'+str(Path.cwd()/'data'/f'{n}.db')+'?mode=ro',uri=True).iterdump()) for n in ('erp','wms')}
before=snapshots();c=TestClient(app);checks=[]
for r in app.routes:
 if not isinstance(r,APIRoute) or not r.path.startswith('/api/wms/') or r.path.startswith('/api/wms/auth/'):continue
 path=re.sub(r'\{[^}]+\}','1',r.path)
 for method in sorted(r.methods&{'GET','POST','PUT','PATCH','DELETE'}):
  for headers in ({},{'Authorization':'Bearer customer_synthetic_invalid'}):
   response=c.request(method,path,headers=headers,json={} if method in {'POST','PUT','PATCH'} else None)
   assert response.status_code==401,(method,path,response.status_code,response.text)
   assert response.headers.get('Cache-Control')=='no-store'
  checks.append({'path':r.path,'method':method,'anonymous':401,'customer_bearer':401})
assert len(checks)>=20
for path in ('/api/wms/products/','/api/wms/warehouses/','/api/wms/inventory/'):
 r=c.get(path,headers={'Authorization':'Bearer synthetic-staff-session'});assert r.status_code==200,(path,r.status_code,r.text)
for path in ('/api/wms/auth/me','/api/manufacturing/spares/mappings'):
 assert c.get(path).status_code==401
assert c.get('/api/manufacturing/spares/mappings',headers={'Authorization':'Bearer synthetic-staff-session'}).status_code==403
assert c.get('/api/manufacturing/catalog').status_code==200
assert snapshots()==before,'authenticated checks or rejected operations changed business data'
report={'registered_wms_operations_checked':len(checks),'all_operations_anonymous_and_customer_denied':True,'existing_staff_read_routes_ok':True,'spares_ordinary_denied':True,'catalog_public':True,'business_snapshots_unchanged':True,'checks':checks}
if os.environ.get('HM_STAFF_BOUNDARY_REPORT'):Path(os.environ['HM_STAFF_BOUNDARY_REPORT']).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False))
'''

class StaffBoundaryTests(unittest.TestCase):
    def test_all_registered_wms_business_operations_require_staff_authentication(self):
        with tempfile.TemporaryDirectory(prefix='huiming-staff-boundary-') as directory:
            r=subprocess.run([sys.executable,'-c',SCRIPT,str(ROOT/'backend')],cwd=directory,capture_output=True,text=True,timeout=40)
        self.assertEqual(r.returncode,0,r.stderr[-4000:]);report=json.loads(r.stdout.splitlines()[-1])
        self.assertGreaterEqual(report['registered_wms_operations_checked'],20)
        self.assertTrue(report['all_operations_anonymous_and_customer_denied'])
