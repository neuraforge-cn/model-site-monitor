"""管理普通用户的 Web 工程 MCP 代理权限。"""

from sqlalchemy import select

from model_site_monitor.core.auth import ROLE_USER
from model_site_monitor.core.service import AppError
from model_site_monitor.db.models import AdminUser, McpProjectGrant, WebApp
from model_site_monitor.db.session import session_scope


def project_grants(user_id: int, selected: set[int] | None = None) -> list[dict]:
    """查询或原子替换授权。未传选择时只读，空集合表示全部撤销。"""
    with session_scope() as session:
        user = session.get(AdminUser, user_id)
        if not user:
            raise AppError(404, "用户不存在")
        if user.role != ROLE_USER:
            raise AppError(400, "仅普通用户需要项目授权")
        apps = session.execute(select(WebApp.id, WebApp.name).order_by(WebApp.name)).all()
        granted = {grant.app_id for grant in user.mcp_grants}
        if selected is not None:
            if not selected.issubset({app.id for app in apps}):
                raise AppError(400, "项目已变更，请重新打开授权窗口")
            user.mcp_grants = [g for g in user.mcp_grants if g.app_id in selected]
            user.mcp_grants.extend(McpProjectGrant(app_id=key) for key in selected - granted)
            granted = selected
        return [{"id": app.id, "name": app.name, "granted": app.id in granted} for app in apps]


def granted_app_ids(viewer: dict):
    """构造授权子查询，后台会话按账号匹配，MCP 令牌同时匹配用户 ID。"""
    query = select(McpProjectGrant.app_id).join(AdminUser).where(
        AdminUser.username == viewer.get("username"), AdminUser.role == ROLE_USER
    )
    if "user_id" in viewer:
        query = query.where(AdminUser.id == viewer["user_id"])
    return query
