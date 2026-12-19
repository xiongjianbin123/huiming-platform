from typing import Literal
from fastapi import APIRouter, Depends, Query, HTTPException, Response
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import connection
from app.manufacturing.tasks import queue
from app.database_wms import get_wms_db
from sqlalchemy.orm import Session
from app.routers import manufacturing_attention,manufacturing_responsibility

router=APIRouter()
router.include_router(manufacturing_attention.router)
router.include_router(manufacturing_responsibility.router)

@router.get('/tasks')
def tasks(response:Response, kind:Literal['','issue','care','hold','lab','rework','first_article','release','route','tooling','signal','spare_mapping','spare_plan','spare_stock','environment_point','environment_observation','environment_condition']='',
          mode:Literal['all','assigned','created','review','eligible_review','overdue','unassigned']='all',
          q:str=Query('',max_length=120), offset:int=Query(0,ge=0,le=5000), limit:int=Query(25,ge=1,le=50),
          user:WmsUser=Depends(get_current_wms_user), wms:Session=Depends(get_wms_db)):
    if len(q.split())>16: raise HTTPException(422,'关键词最多16个，请缩小查询范围')
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN')
        return queue(db,user.username,bool(user.is_admin),kind,mode,q,offset,limit,wms=wms)
