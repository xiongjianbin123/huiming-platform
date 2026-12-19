import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.database import get_db
from app.deps_wms_auth import get_current_wms_user
from app.manufacturing import order_execution as m, sources
from app.manufacturing.customer_access import PrivateRoute
from app.manufacturing.store import connection

router = APIRouter(route_class=PrivateRoute)


@router.get('/orders/{order_id}/execution')
def execution(order_id: int, q: str = Query('', max_length=120),
              stage: Literal['', 'awaiting_route', 'in_process', 'awaiting_release', 'pending_review', 'released', 'attention', 'unknown'] = '',
              offset: int = Query(0, ge=0, le=5000), _user=Depends(get_current_wms_user), erp: Session=Depends(get_db)):
    if len(q.split()) > 16:
        raise HTTPException(422, '关键词最多16个')
    try:
        order = sources.get_order(erp, order_id)
        with connection() as db:
            db.execute('BEGIN')
            return m.board(db, order, q, stage, offset)
    except (sqlite3.DatabaseError, SQLAlchemyError):
        raise HTTPException(503, '订单执行来源暂不可读取，请重读原记录') from None
