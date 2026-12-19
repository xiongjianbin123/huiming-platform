from datetime import datetime

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.database_wms import get_wms_db
from app.models.wms import WmsSession, WmsUser


def get_current_wms_user(
    authorization: str = Header(None),
    db: Session = Depends(get_wms_db),
) -> WmsUser:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "未登录")
    token = authorization[len("Bearer "):].strip()
    session = db.query(WmsSession).filter(WmsSession.token == token).first()
    if not session or session.expires_at < datetime.utcnow():
        raise HTTPException(401, "登录已过期，请重新登录")
    user = db.query(WmsUser).filter(WmsUser.id == session.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(401, "账号不可用")
    return user


def get_current_wms_admin(user: WmsUser = Depends(get_current_wms_user)) -> WmsUser:
    if not user.is_admin:
        raise HTTPException(403, "需要管理员权限")
    return user
