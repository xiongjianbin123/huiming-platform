import sqlite3
from contextlib import contextmanager
from fastapi import APIRouter,Depends,Query,HTTPException
from sqlalchemy.orm import Session
from app.deps_wms_auth import get_current_wms_user,get_current_wms_admin
from app.models.wms import WmsUser
from app.database_wms import get_wms_db
from app.manufacturing.store import connection
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing import responsibility as m

router=APIRouter(route_class=PrivateRoute)

@contextmanager
def snapshot(write=False):
    try:
        with connection() as db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
    except sqlite3.DatabaseError:raise HTTPException(503,'管理分派来源暂不可读取，请重新核查') from None

@router.get('/responsibility/accounts')
def accounts(q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(get_wms_db)):
    if len(q.split())>16:raise HTTPException(422,'关键词最多16个')
    return m.directory(wms,q,offset)

@router.get('/responsibility')
def listing(kind:m.Kind|None=None,mode:m.Mode='all',q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),user:WmsUser=Depends(get_current_wms_user),wms:Session=Depends(get_wms_db)):
    if len(q.split())>16:raise HTTPException(422,'关键词最多16个')
    with snapshot() as db:return m.listing(db,wms,user.username,bool(user.is_admin),kind or '',mode,q,offset)

@router.get('/responsibility/target')
def target(kind:m.Kind,object_id:int=Query(ge=1,le=2**63-1),history_offset:int=Query(0,ge=0,le=5000),user:WmsUser=Depends(get_current_wms_user),wms:Session=Depends(get_wms_db)):
    with snapshot() as db:return m.target(db,wms,user.username,bool(user.is_admin),kind,object_id,history_offset)

@router.post('/responsibility/actions')
def action(body:m.Assignment,user:WmsUser=Depends(get_current_wms_admin),wms:Session=Depends(get_wms_db)):
    with snapshot(True) as db:return m.act(db,wms,body,user)
