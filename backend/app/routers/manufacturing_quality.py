from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Query, HTTPException, Response
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import connection, CATALOG
from app.manufacturing.quality import analyse

router = APIRouter()

@router.get('/quality/analysis')
def analysis(response: Response, scope: Literal['individual','sampling','type','research']='individual',
             product: str=Query('',max_length=80), equipment: str=Query('',max_length=80), process: str=Query('',max_length=80),
             start: date|None=None, end: date|None=None, offset: int=Query(0,ge=0,le=5000), limit: int=Query(25,ge=1,le=50),
             user: WmsUser=Depends(get_current_wms_user)):
    for value,key in ((product,'products'),(equipment,'equipment'),(process,'processes')):
        if value and value not in {item['id'] for item in CATALOG[key]}: raise HTTPException(422,'筛选编号不在基地目录中')
    if start and end and start>end: raise HTTPException(422,'开始日期不能晚于结束日期')
    response.headers['Cache-Control']='no-store'
    with connection() as db:
        db.execute('BEGIN')
        return analyse(db,scope,product,equipment,process,start,end,offset,limit)
