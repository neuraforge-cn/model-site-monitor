"""登录会话读取。门户和管理接口都从这里确认当前用户。"""

from fastapi import Request
from sqlalchemy import select

from model_site_monitor.core.service import AppError
from model_site_monitor.db.models import AdminUser
from model_site_monitor.db.session import session_scope

ROLE_ADMIN = "admin"
ROLE_USER = "user"
_ROLES = {ROLE_ADMIN, ROLE_USER}


def normalize_role(role: str) -> str:
    """校验角色取值。"""
    value = (role or ROLE_USER).strip()
    if value not in _ROLES:
        raise AppError(400, "角色只能是管理员或普通用户")
    return value


def session_user(request: Request) -> dict[str, str]:
    """读取当前登录用户。未登录或账号已删除时拒绝。"""
    username = request.session.get("username")
    if not isinstance(username, str) or not username:
        raise AppError(401, "请先登录")
    with session_scope() as session:
        user = session.scalar(select(AdminUser).where(AdminUser.username == username))
        if user is None:
            request.session.clear()
            raise AppError(401, "请先登录")
        return {"username": user.username, "role": user.role or ROLE_ADMIN}


def require_login(request: Request) -> dict[str, str]:
    """要求已登录。"""
    return session_user(request)


def require_admin(request: Request) -> dict[str, str]:
    """要求管理员。"""
    user = session_user(request)
    if user["role"] != ROLE_ADMIN:
        raise AppError(403, "没有管理权限")
    return user


def logged_in(request: Request) -> bool:
    """当前请求是否已登录。"""
    try:
        session_user(request)
        return True
    except AppError:
        return False
