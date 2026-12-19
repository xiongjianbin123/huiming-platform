from typing import Literal
from fastapi import APIRouter, Depends, Query, HTTPException, Response
from sqlalchemy.orm import Session
from app.database import get_db
from app.deps_wms_auth import get_current_wms_user
from app.models.wms import WmsUser
from app.manufacturing.store import connection
from app.manufacturing.search import search

router = APIRouter()
Kind = Literal['','equipment','product','process','zone','order','unit','event','lot','handling_package','board','package','issue','care','hold','route','lab','rework','first_article','release','energy_meter','tooling','signal','document']

@router.get('/search')
def global_search(response: Response, q: str = Query('',max_length=120), kind: Kind = '',
                  offset: int = Query(0,ge=0,le=5000), limit: int = Query(25,ge=1,le=50),
                  user: WmsUser = Depends(get_current_wms_user), erp: Session = Depends(get_db)):
    if len(q.split()) > 16:
        raise HTTPException(422,'搜索关键词最多16个，请缩小查询范围')
    response.headers['Cache-Control'] = 'no-store'
    with connection() as db:
        db.execute('BEGIN')
        return search(db,erp,q,kind,offset,limit,bool(user.is_admin))
