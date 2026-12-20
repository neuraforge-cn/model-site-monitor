"""登录会话和管理后台接口。"""

from fastapi import APIRouter, Query, Request

from model_site_monitor.api.schemas import (
    AssetPage,
    AssetView,
    LoginRequest,
    PasswordUpdate,
    Result,
    ScanResult,
    UserCreate,
    UserView,
)
from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.auth import ROLE_ADMIN, require_admin, require_login
from model_site_monitor.core.mcp_token import issue_user_token, list_mcp_logs, list_user_tokens, revoke_user_token
from model_site_monitor.core.deploy import delete_project
from model_site_monitor.core.service import AppError, authenticate, list_site_assets, list_sites, run_scan, set_site_enabled
from model_site_monitor.core.users import change_password, create_user, delete_user, list_users
from model_site_monitor.core.webapp import delete_web_app, list_web_projects, restart_web_app, start_web_app, stop_web_app

auth_router = APIRouter(prefix="/api")
admin_router = APIRouter(prefix="/api/admin")

_MCP_TOOLS = [
    {"name": "deploy_static_project", "title": "上传静态项目"},
    {"name": "deploy_web_project", "title": "上传 Web 工程"},
    {"name": "list_github_commit_log", "title": "查询 GitHub 提交记录"},
    {"name": "pull_github_archive", "title": "拉取 GitHub 项目"},
    {"name": "write_published_json", "title": "写入项目 JSON"},
    {"name": "read_published_json", "title": "读取项目 JSON"},
    {"name": "list_static_services", "title": "列出静态项目"},
    {"name": "publish_monitor", "title": "发布监测服务"},
]


def ok(data: object | None = None, message: str = "ok") -> Result:
    """包装成功响应。"""
    return Result(code=0, message=message, data=data)


def current_username(request: Request) -> str:
    """读取当前登录账号。未登录时拒绝。"""
    return require_login(request)["username"]


def current_admin(request: Request) -> str:
    """读取当前管理员账号。非管理员拒绝。"""
    return require_admin(request)["username"]


@auth_router.post("/login", response_model=Result)
def login(payload: LoginRequest, request: Request) -> Result:
    """校验账号口令并写入会话。"""
    if not authenticate(payload.username, payload.password):
        raise AppError(401, "账号或口令不正确")
    request.session["username"] = payload.username
    user = require_login(request)
    return ok(UserView(username=user["username"], role=user["role"]).model_dump())


@auth_router.post("/logout", response_model=Result)
def logout(request: Request) -> Result:
    """清除当前会话。"""
    request.session.clear()
    return ok()


@auth_router.get("/me", response_model=Result)
def me(request: Request) -> Result:
    """返回当前登录用户。"""
    user = require_login(request)
    return ok(UserView(username=user["username"], role=user["role"]).model_dump())


@auth_router.get("/session-check")
def session_check(request: Request) -> Result:
    """给 Nginx 检查登录态。已登录返回成功，否则 401。"""
    require_login(request)
    return ok()


@admin_router.get("/overview", response_model=Result)
def overview(request: Request) -> Result:
    """返回监测概览。"""
    current_admin(request)
    sites = list_sites()
    webs = list_web_projects()
    last_scan = max((site.scanned_at for site in sites if site.scanned_at), default=None)
    return ok(
        {
            "site_count": len(sites),
            "web_count": len(webs),
            "file_count": sum(site.file_count for site in sites),
            "model_count": sum(site.model_count for site in sites),
            "total_bytes": sum(site.total_bytes for site in sites),
            "running_web": sum(1 for item in webs if item.get("status") == "running"),
            "last_scan_at": last_scan,
            "scan_interval_seconds": get_settings().scan_interval_seconds,
        }
    )


@admin_router.post("/scan", response_model=Result)
def scan_now(request: Request) -> Result:
    """立即扫描静态站点。"""
    current_admin(request)
    return ok(ScanResult(site_count=run_scan()).model_dump())


@admin_router.get("/sites", response_model=Result)
def admin_sites(request: Request) -> Result:
    """列出静态站点监测数据。"""
    current_admin(request)
    rows = []
    for site in list_sites():
        rows.append(
            {
                "id": site.id,
                "name": site.name,
                "root_path": site.root_path,
                "source": site.source,
                "file_count": site.file_count,
                "model_count": site.model_count,
                "total_bytes": site.total_bytes,
                "scanned_at": site.scanned_at,
                "enabled": 1 if site.enabled else 0,
                "status": "running" if site.enabled else "stopped",
            }
        )
    return ok(rows)


@admin_router.post("/sites/{site_id}/stop", response_model=Result)
def admin_stop_site(site_id: int, request: Request) -> Result:
    """停止静态站点，并关闭监测站 /p/ 入口。"""
    current_admin(request)
    site = set_site_enabled(site_id, False)
    return ok({"id": site.id, "name": site.name, "status": "stopped", "enabled": 0})


@admin_router.post("/sites/{site_id}/start", response_model=Result)
def admin_start_site(site_id: int, request: Request) -> Result:
    """启动静态站点，并重新开放监测站 /p/ 入口。"""
    current_admin(request)
    site = set_site_enabled(site_id, True)
    return ok({"id": site.id, "name": site.name, "status": "running", "enabled": 1})


@admin_router.delete("/sites/{site_id}", response_model=Result)
def admin_delete_site(site_id: int, request: Request) -> Result:
    """删除静态站点目录和监测记录。"""
    current_admin(request)
    delete_project(site_id)
    return ok()


@admin_router.get("/sites/{site_id}/assets", response_model=Result)
def admin_assets(
    site_id: int,
    request: Request,
    keyword: str = "",
    model_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> Result:
    """分页查看一个站点的文件。"""
    current_admin(request)
    total, records = list_site_assets(site_id, keyword, model_only, page, page_size)
    payload = AssetPage(
        total=total,
        page=page,
        page_size=page_size,
        records=[
            AssetView(
                id=item.id,
                rel_path=item.rel_path,
                file_name=item.file_name,
                extension=item.extension,
                is_model=item.is_model,
                size_bytes=item.size_bytes,
                modified_at=item.modified_at,
            )
            for item in records
        ],
    )
    return ok(payload.model_dump())


@admin_router.get("/webapps", response_model=Result)
def admin_webapps(request: Request) -> Result:
    """列出 Web 工程运行状态。"""
    current_admin(request)
    rows = []
    for item in list_web_projects():
        rows.append(
            {
                "name": item["project_name"],
                "runtime": item["runtime"],
                "status": item["status"],
                "port": item["port"],
                "public_url": item["public_url"],
                "root_path": item["root_path"],
                "description": item["description"],
                "updated_at": item.get("updated_at"),
                "enabled": item.get("enabled", 1),
            }
        )
    return ok(rows)


@admin_router.post("/webapps/{name}/restart", response_model=Result)
def admin_restart_webapp(name: str, request: Request) -> Result:
    """重启一个 Web 工程。"""
    current_admin(request)
    return ok(restart_web_app(name))


@admin_router.post("/webapps/{name}/stop", response_model=Result)
def admin_stop_webapp(name: str, request: Request) -> Result:
    """停止一个 Web 工程，并关闭监测站 /s/ 入口。"""
    current_admin(request)
    return ok(stop_web_app(name))


@admin_router.post("/webapps/{name}/start", response_model=Result)
def admin_start_webapp(name: str, request: Request) -> Result:
    """启动一个已停止的 Web 工程。"""
    current_admin(request)
    return ok(start_web_app(name))


@admin_router.delete("/webapps/{name}", response_model=Result)
def admin_delete_webapp(name: str, request: Request) -> Result:
    """删除一个 Web 工程。"""
    current_admin(request)
    return ok(delete_web_app(name))


@admin_router.get("/users", response_model=Result)
def admin_users(request: Request) -> Result:
    """列出管理员。"""
    current_admin(request)
    return ok(list_users())


@admin_router.post("/users", response_model=Result)
def admin_create_user(payload: UserCreate, request: Request) -> Result:
    """新增管理员。"""
    current_admin(request)
    return ok(create_user(payload.username, payload.password, payload.role))


@admin_router.post("/users/{user_id}/password", response_model=Result)
def admin_change_password(user_id: int, payload: PasswordUpdate, request: Request) -> Result:
    """重置管理员口令。"""
    current_admin(request)
    change_password(user_id, payload.password)
    return ok()


@admin_router.delete("/users/{user_id}", response_model=Result)
def admin_delete_user(user_id: int, request: Request) -> Result:
    """删除管理员。"""
    username = current_admin(request)
    delete_user(user_id, username)
    return ok()


def _mcp_endpoint() -> str:
    """返回对外 MCP 接入地址。"""
    settings = get_settings()
    public_base = settings.project_public_base.rstrip("/")
    origin = public_base[:-2] if public_base.endswith("/p") else public_base
    return f"{origin}/mcp"


@admin_router.get("/mcp", response_model=Result)
def admin_mcp(request: Request) -> Result:
    """返回 MCP 接入信息。管理员看全部用户，普通用户只看自己。不回传令牌明文。"""
    viewer = require_login(request)
    settings = get_settings()
    is_admin = viewer["role"] == ROLE_ADMIN
    return ok(
        {
            "endpoint": _mcp_endpoint(),
            "token_mode": "user",
            "github_configured": bool(settings.github_token) if is_admin else None,
            "github_org": settings.github_org if is_admin else "",
            "json_write_path": "/mcp/json",
            "json_write_auth": False,
            "tools": _MCP_TOOLS,
            "users": list_user_tokens() if is_admin else list_user_tokens(viewer["username"]),
            "can_manage_tokens": is_admin,
            "log_scope": "all" if is_admin else "self",
        }
    )


@admin_router.get("/mcp/config", response_model=Result)
def admin_mcp_config(request: Request) -> Result:
    """返回当前用户可复制的 MCP 接入配置。管理员固定令牌可直接带回。"""
    viewer = require_login(request)
    settings = get_settings()
    token = ""
    if viewer["username"] == settings.admin_username:
        token = settings.mcp_token.strip()
    return ok(
        {
            "endpoint": _mcp_endpoint(),
            "username": viewer["username"],
            "token": token,
            "token_ready": bool(token),
        }
    )


@admin_router.post("/mcp/users/{user_id}/token", response_model=Result)
def admin_issue_mcp_token(user_id: int, request: Request) -> Result:
    """为指定用户签发或轮换 MCP 令牌。完整令牌只返回一次。"""
    current_admin(request)
    return ok(issue_user_token(user_id))


@admin_router.delete("/mcp/users/{user_id}/token", response_model=Result)
def admin_revoke_mcp_token(user_id: int, request: Request) -> Result:
    """吊销指定用户的 MCP 令牌。"""
    current_admin(request)
    revoke_user_token(user_id)
    return ok()


@admin_router.get("/mcp/logs", response_model=Result)
def admin_mcp_logs(
    request: Request,
    username: str = "",
    result: str = "",
    unauthorized: bool = False,
    exact: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> Result:
    """分页查看 MCP 调用记录。管理员可看全部，普通用户只能看自己的。"""
    viewer = require_login(request)
    if viewer["role"] == ROLE_ADMIN:
        total, records = list_mcp_logs(
            "" if exact else username,
            page,
            page_size,
            exact_username=username if exact else "",
            result=result,
            unauthorized=unauthorized,
        )
        scope = "all"
    else:
        total, records = list_mcp_logs(
            "",
            page,
            page_size,
            exact_username=viewer["username"],
            result=result,
        )
        scope = "self"
    return ok({"total": total, "page": page, "page_size": page_size, "scope": scope, "records": records})
