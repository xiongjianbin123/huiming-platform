import sqlite3
from typing import Literal
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy.orm import Session
from app.database_wms import get_wms_db
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing.store import connection
from app.manufacturing import equipment_board as m

router=APIRouter(route_class=PrivateRoute)

@router.get('/equipment-board')
def board(origin:Literal['import','manual']='import',q:str=Query('',max_length=120),category:Literal['','production','inspection']='',zone:str='',equipment:str='',offset:int=Query(0,ge=0,le=5000),user=Depends(get_current_wms_user),wms:Session=Depends(get_wms_db)):
    if len(q.split())>16:raise HTTPException(422,'关键词最多16个')
    if zone and zone not in m.ZONES:raise HTTPException(422,'区域不在生产基地目录')
    if equipment and equipment not in m.EQUIPMENT:raise HTTPException(404,'设备不在生产基地目录')
    try:
        with connection() as db:
            db.execute('BEGIN');return m.board(db,user,wms,origin,q,category,zone,equipment,offset)
    except sqlite3.DatabaseError:raise HTTPException(503,'设备关联来源暂不可读取，请重读；当前状态不沿旧记录显示') from None
