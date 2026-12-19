from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,Header,HTTPException,Query
from sqlalchemy.orm import Session
from app.database import get_db
from app.database_wms import get_wms_db
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing import order_links as m
from app.schemas.order_link import Kind,LinkCreate,LinkAction
router=APIRouter(dependencies=[Depends(get_current_wms_user)])
@router.get('/sources')
def sources(kind:Kind,q:str=Query('',max_length=100),page:int=Query(1,ge=1),db:Session=Depends(get_db)):
 m.c.begin_read(db);return m.candidates(db,kind,q,page)
@router.get('/requests/{kind}/{key}')
def lookup(kind:Literal['create','action'],key:UUID,db:Session=Depends(get_db),user=Depends(get_current_wms_user)):
 m.c.begin_read(db);return m.lookup(db,kind,key,user)
@router.get('/orders/{order_id}/preview')
def preview(order_id:int,kind:Kind,source_id:int=Query(...,ge=1),db:Session=Depends(get_db)):
 m.c.begin_read(db);return m.preview(db,order_id,kind,source_id)
@router.get('/orders/{order_id}')
def directory(order_id:int,page:int=Query(1,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 m.c.begin_read(db);m.c.begin_read(wms);return m.directory(db,wms,order_id,user,page)
@router.post('/orders/{order_id}')
def create(order_id:int,body:LinkCreate,x_hm_actor_id:int=Header(...,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 if x_hm_actor_id!=user.id:raise HTTPException(403,'登录身份已变化，未登记关联')
 return m.create(db,wms,order_id,body,user)
@router.get('/{ident}')
def detail(ident:int,db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 m.c.begin_read(db);m.c.begin_read(wms);return m.detail(db,wms,ident,user)
@router.post('/{ident}/actions')
def act(ident:int,body:LinkAction,x_hm_actor_id:int=Header(...,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_user)):
 if x_hm_actor_id!=user.id:raise HTTPException(403,'登录身份已变化，未执行关联动作')
 return m.act(db,wms,ident,body,user)
