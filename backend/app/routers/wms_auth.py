from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database_wms import get_wms_db as get_db
from app.deps_wms_auth import get_current_wms_admin, get_current_wms_user
from app.models.wms import WmsSession, WmsUser
from app.security import generate_token, hash_password, verify_password

router = APIRouter()

SESSION_TTL_DAYS = 30


class LoginBody(BaseModel):
    username: str
    password: str


class ChangePasswordBody(BaseModel):
    old_password: str
    new_password: str


class CreateUserBody(BaseModel):
    username: str
    password: str
    display_name: str
    is_admin: bool = False


class UpdateUserBody(BaseModel):
    display_name: Optional[str] = None
    is_active: Optional[bool] = None
    is_admin: Optional[bool] = None
    new_password: Optional[str] = None


def _user_out(user: WmsUser):
    return {
        "id": user.id,
        "username": user.username,
        "displayName": user.display_name,
        "isAdmin": user.is_admin,
        "isActive": user.is_active,
    }


@router.post("/login")
def login(body: LoginBody, db: Session = Depends(get_db)):
    user = db.query(WmsUser).filter(WmsUser.username == body.username).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "用户名或密码错误")
    if not user.is_active:
        raise HTTPException(403, "账号已被禁用")

    session = WmsSession(
        token=generate_token(),
        user_id=user.id,
        expires_at=datetime.utcnow() + timedelta(days=SESSION_TTL_DAYS),
    )
    db.add(session)
    db.commit()
    return {"token": session.token, "user": _user_out(user)}


@router.post("/logout")
def logout(
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    db.query(WmsSession).filter(WmsSession.user_id == user.id).delete()
    db.commit()
    return {"message": "已登出"}


@router.get("/me")
def me(user: WmsUser = Depends(get_current_wms_user)):
    return _user_out(user)


@router.put("/me/password")
def change_password(
    body: ChangePasswordBody,
    user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "原密码不正确")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"message": "密码已更新"}


@router.get("/users")
def list_users(
    _admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    users = db.query(WmsUser).order_by(WmsUser.id).all()
    return [_user_out(u) for u in users]


@router.get("/approvers")
def list_approvers(
    _user: WmsUser = Depends(get_current_wms_user),
    db: Session = Depends(get_db),
):
    """轻量用户列表，供任意登录用户挑选出库单的临时审批人使用"""
    users = db.query(WmsUser).filter(WmsUser.is_active.is_(True)).order_by(WmsUser.display_name).all()
    return [{"id": u.id, "displayName": u.display_name} for u in users]


@router.post("/users")
def create_user(
    body: CreateUserBody,
    _admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    if db.query(WmsUser).filter(WmsUser.username == body.username).first():
        raise HTTPException(400, "用户名已存在")
    user = WmsUser(
        username=body.username,
        password_hash=hash_password(body.password),
        display_name=body.display_name,
        is_admin=body.is_admin,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.put("/users/{id}")
def update_user(
    id: int,
    body: UpdateUserBody,
    _admin: WmsUser = Depends(get_current_wms_admin),
    db: Session = Depends(get_db),
):
    user = db.query(WmsUser).filter(WmsUser.id == id).first()
    if not user:
        raise HTTPException(404, "用户不存在")
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.is_admin is not None:
        user.is_admin = body.is_admin
    if body.new_password:
        user.password_hash = hash_password(body.new_password)
    db.commit()
    return _user_out(user)
