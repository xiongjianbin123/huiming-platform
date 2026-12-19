import sqlite3
from contextlib import contextmanager
from fastapi import APIRouter,Depends,Query,HTTPException
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.database_wms import get_wms_db
from sqlalchemy.orm import Session
from app.manufacturing.store import connection
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing import attention as m

router=APIRouter(route_class=PrivateRoute)

@contextmanager
def snapshot(write=False):
    try:
        with connection() as db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
    except sqlite3.DatabaseError:raise HTTPException(503,'个人关注来源暂不可读取，请重新核查') from None

@router.get('/attention')
def listing(mode:m.Mode='new',kind:m.Kind|None=None,q:str=Query('',max_length=120),offset:int=Query(0,ge=0,le=5000),limit:int=Query(25,ge=1,le=50),user:WmsUser=Depends(get_current_wms_user),wms:Session=Depends(get_wms_db)):
    if len(q.split())>16:raise HTTPException(422,'关键词最多16个')
    with snapshot() as db:return m.listing(db,user.username,bool(user.is_admin),wms,mode,kind or '',q,offset,limit)

@router.get('/attention/target')
def target(kind:m.Kind,object_id:int=Query(ge=1,le=2**63-1),history_offset:int=Query(0,ge=0,le=5000),user:WmsUser=Depends(get_current_wms_user),wms:Session=Depends(get_wms_db)):
    with snapshot() as db:return m.target(db,user.username,bool(user.is_admin),wms,kind,object_id,history_offset)

@router.post('/attention/actions')
def action(body:m.Action,user:WmsUser=Depends(get_current_wms_user),wms:Session=Depends(get_wms_db)):
    with snapshot(True) as db:return m.act(db,user.username,bool(user.is_admin),wms,body)
