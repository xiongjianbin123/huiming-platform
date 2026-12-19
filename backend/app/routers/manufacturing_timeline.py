from typing import Literal
from fastapi import APIRouter, Depends, Query, Response
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import connection
from app.manufacturing.timeline import replay

router=APIRouter()
Kind=Literal['','archive','route','order','material','assembly','process','inspection','note','issue','laboratory','first_article','rework','release','hold']

@router.get('/units/{serial}/timeline')
def timeline(serial:str,response:Response,mode:Literal['recorded','actual']='recorded',kind:Kind='',offset:int=Query(0,ge=0,le=50000),limit:int=Query(25,ge=1,le=50),focus:str=Query('',max_length=160),user:WmsUser=Depends(get_current_wms_user)):
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN')
        return replay(db,serial,mode,kind,offset,limit,focus)
