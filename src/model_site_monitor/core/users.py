"""登录账号的查询、新增、改口令和删除。"""

import secrets
from datetime import datetime

from sqlalchemy import func, select

from model_site_monitor.core.auth import ROLE_ADMIN, normalize_role
from model_site_monitor.core.service import AppError, _hash_password
from model_site_monitor.db.models import AdminUser, McpToken
from model_site_monitor.db.session import session_scope


def list_users() -> list[dict[str, object]]:
    """列出全部账号，不返回口令摘要。"""
    with session_scope() as session:
        rows = session.scalars(select(AdminUser).order_by(AdminUser.id)).all()
        return [
            {
                "id": user.id,
                "username": user.username,
                "role": user.role,
                "created_at": user.created_at,
                "last_login_at": user.last_login_at,
            }
            for user in rows
        ]


def create_user(username: str, password: str, role: str = "user") -> dict[str, object]:
    """新增账号。账号重复时拒绝。"""
    name = username.strip()
    if not name:
        raise AppError(400, "请输入账号")
    _check_password(password)
    user_role = normalize_role(role)
    with session_scope() as session:
        exists = session.scalar(select(AdminUser).where(AdminUser.username == name))
        if exists is not None:
            raise AppError(400, "账号已存在")
        salt = secrets.token_bytes(16)
        user = AdminUser(
            username=name,
            password_salt=salt.hex(),
            password_hash=_hash_password(password, salt),
            role=user_role,
            created_at=datetime.now(),
        )
        session.add(user)
        session.flush()
        return {
            "id": user.id,
            "username": user.username,
            "role": user.role,
            "created_at": user.created_at,
            "last_login_at": user.last_login_at,
        }


def change_password(user_id: int, password: str) -> None:
    """重置指定账号的口令。"""
    _check_password(password)
    with session_scope() as session:
        user = session.get(AdminUser, user_id)
        if user is None:
            raise AppError(404, "用户不存在")
        salt = secrets.token_bytes(16)
        user.password_salt = salt.hex()
        user.password_hash = _hash_password(password, salt)


def delete_user(user_id: int, current_username: str) -> None:
    """删除账号。不能删除当前登录账号，也不能删掉最后一个管理员。"""
    with session_scope() as session:
        user = session.get(AdminUser, user_id)
        if user is None:
            raise AppError(404, "用户不存在")
        if user.username == current_username:
            raise AppError(400, "不能删除当前登录账号")
        if user.role == ROLE_ADMIN:
            admin_count = session.scalar(select(func.count()).select_from(AdminUser).where(AdminUser.role == ROLE_ADMIN)) or 0
            if admin_count <= 1:
                raise AppError(400, "至少保留一个管理员")
        token = session.scalar(select(McpToken).where(McpToken.user_id == user.id))
        if token is not None:
            session.delete(token)
        session.delete(user)


def _check_password(password: str) -> None:
    """口令长度不符合要求时拒绝。"""
    if len(password) < 8 or len(password) > 128:
        raise AppError(400, "口令长度须为 8 到 128 位")
