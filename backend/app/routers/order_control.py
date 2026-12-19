import sqlite3
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Path
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.database import get_db
from app.database_wms import get_wms_db
from app.deps_wms_auth import get_current_wms_user
from app.private_route import PrivateRoute
from app.manufacturing.order_control import read

router = APIRouter(route_class=PrivateRoute)


@router.get('/{order_id}/control')
def control(order_id: int = Path(ge=1, lt=2**63),
            state: Literal['', 'awaiting_route', 'in_process', 'awaiting_release', 'pending_review', 'released', 'attention', 'unknown'] = '',
            page: int = Query(1, ge=1),
            user=Depends(get_current_wms_user), db: Session=Depends(get_db), wms: Session=Depends(get_wms_db)):
    try:
        return read(db, wms, order_id, user, state, page)
    except (sqlite3.Error, SQLAlchemyError):
        raise HTTPException(503, '订单全过程来源暂不可读取，请重新核对；旧结果不作为依据') from None
