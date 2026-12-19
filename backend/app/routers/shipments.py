from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import UUID
import sqlite3
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.database import get_db
from app.database_wms import get_wms_db
from app.deps_wms_auth import get_current_wms_admin
from app.private_route import PrivateRoute
from app.manufacturing import shipments as m, shipment_candidates
from app.schemas.shipment import PackingPlan, PackingCreate, ShipmentAction
from app.manufacturing import shipment_scan,shipment_batches
from app.schemas.shipment_batch import BatchPlan,BatchCreate,BoxCollection,ShipmentContentsAction

router = APIRouter(route_class=PrivateRoute, dependencies=[Depends(get_current_wms_admin)])
Identifier = Annotated[int, Path(ge=1, lt=2**63)]


@contextmanager
def controlled():
    try: yield
    except (SQLAlchemyError, sqlite3.Error, OSError):
        raise HTTPException(503, '装箱与交付依据暂不可读取或预留，请查询原请求；未补造或覆盖依据') from None


def reads(db, wms):
    m.c.begin_read(db); m.c.begin_read(wms)


@router.post('/batch/preview')
def batch_preview(body:BatchPlan,db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_admin)):
    with controlled(),m.manufacturing() as mf:
        reads(db,wms);return shipment_batches.preview(db,wms,mf,body,user)


@router.post('/batch',status_code=201)
def batch_create(body:BatchCreate,x_hm_actor_id:int=Header(...),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_admin)):
    if x_hm_actor_id!=user.id:raise HTTPException(403,'登录身份已变化')
    with controlled():return shipment_batches.create(db,wms,body,user)


@router.post('/collection')
def collection(body:BoxCollection,db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_admin)):
    from app.manufacturing.shipment_collection import read
    with controlled(),m.manufacturing() as mf:
        reads(db,wms);return read(db,wms,mf,user,body)


@router.post('/{ident}/contents')
def contents(ident:Identifier,body:ShipmentContentsAction,x_hm_actor_id:int=Header(...),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_admin)):
    if x_hm_actor_id!=user.id:raise HTTPException(403,'登录身份已变化')
    with controlled():return m.action(db,wms,ident,body,user)


@router.get('/candidates')
def candidates(kind: Literal['dispatch', 'package', 'serial', 'authorization'], mode: Literal['initial','replacement']='initial',
               order_id:int|None=Query(None,ge=1,lt=2**63), dispatch_id:int|None=Query(None,ge=1,lt=2**63),
               package_id:int|None=Query(None,ge=1,lt=2**63), q:str=Query('',max_length=120), page:int=Query(1,ge=1),
               db:Session=Depends(get_db), wms:Session=Depends(get_wms_db), user=Depends(get_current_wms_admin)):
    with controlled(), m.manufacturing() as mf:
        reads(db,wms)
        return shipment_candidates.read(db,wms,mf,user,kind,order_id=order_id,dispatch_id=dispatch_id,package_id=package_id,q=q,page=page,mode=mode)


@router.post('/scan')
def scan(body:shipment_scan.ScanRequest,db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_admin)):
    with controlled(), m.manufacturing() as mf:
        reads(db,wms);return shipment_scan.read(db,wms,mf,user,body)


@router.get('/{ident}/label')
def label(ident:Identifier,db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_admin)):
    with controlled(), m.manufacturing() as mf:
        reads(db,wms);return shipment_scan.label(db,wms,mf,user,ident)


@router.post('/preview')
def preview(body:PackingPlan, db:Session=Depends(get_db), wms:Session=Depends(get_wms_db), user=Depends(get_current_wms_admin)):
    with controlled(), m.manufacturing() as mf:
        reads(db,wms); return m.preview(db,wms,mf,body,user)


@router.get('/requests/{key}')
def lookup(key:UUID, db:Session=Depends(get_db), wms:Session=Depends(get_wms_db), user=Depends(get_current_wms_admin)):
    with controlled():
        reads(db,wms); found=m.replay(db,str(key),m.actor(wms,user))
        if not found: raise HTTPException(404,'尚未找到当前账号的原请求，请保留编号与输入')
        return found


@router.get('')
def directory(order_id:int|None=Query(None,ge=1,lt=2**63), dispatch_id:int|None=Query(None,ge=1,lt=2**63),
              serial:str=Query('',max_length=100), q:str=Query('',max_length=120),
              state:Literal['','packed','sealed','shipped','delivered','void']='',page:int=Query(1,ge=1),
              db:Session=Depends(get_db), wms:Session=Depends(get_wms_db), user=Depends(get_current_wms_admin)):
    with controlled():
        reads(db,wms); return m.listing(db,wms,None,user,order_id=order_id,dispatch_id=dispatch_id,serial=serial,q=q,state=state,page=page)


@router.post('',status_code=201)
def create(body:PackingCreate, x_hm_actor_id:int=Header(...), db:Session=Depends(get_db), wms:Session=Depends(get_wms_db), user=Depends(get_current_wms_admin)):
    if x_hm_actor_id != user.id: raise HTTPException(403,'登录身份已变化')
    with controlled(): return m.create(db,wms,body,user)


@router.get('/{ident}')
def detail(ident:Identifier, db:Session=Depends(get_db), wms:Session=Depends(get_wms_db), user=Depends(get_current_wms_admin)):
    with controlled(), m.manufacturing() as mf:
        reads(db,wms); return m.view(db,wms,mf,ident,user)


@router.get('/{ident}/events')
def history(ident:Identifier,page:int=Query(1,ge=1),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db)):
    with controlled():
        reads(db,wms);box=m.ledger.book(db)['boxes'].get(ident)
        if not box: raise HTTPException(404,'包装箱不存在')
        items=box['events'];return {'items':items[(page-1)*25:page*25],'total':len(items),'page':page,'page_size':25}


@router.post('/{ident}/actions')
def action(ident:Identifier,body:ShipmentAction,x_hm_actor_id:int=Header(...),db:Session=Depends(get_db),wms:Session=Depends(get_wms_db),user=Depends(get_current_wms_admin)):
    if x_hm_actor_id != user.id: raise HTTPException(403,'登录身份已变化')
    with controlled(): return m.action(db,wms,ident,body,user)
