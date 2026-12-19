import sqlite3
from contextlib import contextmanager
from fastapi import APIRouter,Depends,HTTPException,Query
from app.deps_wms_auth import get_current_wms_user,get_current_wms_admin
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing.store import connection
from app.manufacturing import monitoring as m

router=APIRouter(route_class=PrivateRoute)
@contextmanager
def snapshot(write=False):
    try:
        with connection() as db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN');yield db
    except sqlite3.DatabaseError:raise HTTPException(503,'监控入口来源暂不可读取，请重新核查') from None

@router.get('/monitoring')
def listing(q:str=Query('',max_length=120),state:str=Query('',pattern=r'^(draft|approved|retired)?$'),offset:int=Query(0,ge=0,le=5000),equipment:str='',user=Depends(get_current_wms_user)):
    if len(q.split())>16:raise HTTPException(422,'关键词最多16个')
    if equipment and equipment not in m.EQUIPMENT:raise HTTPException(422,'设备不在生产基地目录')
    with snapshot() as db:return m.listing(db,user,q,state,offset,equipment=equipment)
@router.get('/monitoring/scope')
def scope(_user=Depends(get_current_wms_user)):return m.scope()
@router.get('/monitoring/{ident}')
def detail(ident:int,user=Depends(get_current_wms_user)):
    if ident<1 or ident>2**63-1:raise HTTPException(422,'入口编号无效')
    with snapshot() as db:return m.detail(db,ident,user)
@router.post('/monitoring',status_code=201)
def create(body:m.Create,user=Depends(get_current_wms_admin)):
    with snapshot(True) as db:return m.create(db,body,user)
@router.post('/monitoring/{ident}/actions')
def act(ident:int,body:m.Action,user=Depends(get_current_wms_admin)):
    if ident<1 or ident>2**63-1:raise HTTPException(422,'入口编号无效')
    with snapshot(True) as db:return m.act(db,ident,body,user)
