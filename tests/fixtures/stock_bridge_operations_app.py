"""Extra controls are ONLY in a fresh synthetic test app, never production routes."""
import sys,os,json
from pathlib import Path
import stock_bridge_app as fixture
base=fixture.base
from fastapi import Depends,HTTPException
from app.deps_wms_auth import get_current_wms_admin
from pydantic import BaseModel
from typing import Literal
class Control(BaseModel):
 action:Literal['stop','start']
@base.app.post('/fixture/bridge-control')
async def control(body:Control,user=Depends(get_current_wms_admin)):
 if not user.username.startswith('fixture-'):raise HTTPException(403,'仅合成账号验收')
 # All database paths were bound to a fresh test directory before importing app.
 if not os.environ.get('HM_MANUFACTURING_DB','').startswith(str(Path.cwd())):raise HTTPException(403,'仅隔离测试库')
 from app.main import start_stock_bridge,stop_stock_bridge
 if body.action=='stop':await stop_stock_bridge()
 else:
  if getattr(base.app.state,'stock_bridge_task',None) and not base.app.state.stock_bridge_task.done():raise HTTPException(409,'原任务仍在运行')
  os.environ['HM_STOCK_BRIDGE_ENABLED']='1';await start_stock_bridge()
 return {'action':body.action}
if __name__=='__main__':
 print(json.dumps(fixture.tests()),flush=True)
 os.environ['HM_STOCK_BRIDGE_ENABLED']='1'
 import uvicorn
 uvicorn.run(base.app,host='127.0.0.1',port=int(sys.argv[1]),log_level='warning')
