"""HTTP 接口。只提供项目入口列表。"""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from model_site_monitor.api.schemas import AccessIssue, EntryView, JsonFileUpdate, Result, SiteView
from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.access import (
    apply_access_cookie,
    apply_standalone_cookie,
    apply_web_access_cookie,
    issue_access,
)
from model_site_monitor.core.auth import require_login
from model_site_monitor.core.description import project_description, project_published_at
from model_site_monitor.core.entries import project_entries
from model_site_monitor.core.json_file import update_project_json
from model_site_monitor.core.service import list_sites
from model_site_monitor.core.webapp import list_web_projects
from model_site_monitor.db.models import Site

router = APIRouter()
api_router = APIRouter(prefix="/api")


def ok(data: object | None = None, message: str = "ok") -> Result:
    """包装成功响应。"""
    return Result(code=0, message=message, data=data)


@router.post("/mcp/json", response_model=Result)
def update_json_file(payload: JsonFileUpdate) -> Result:
    """覆盖写入项目 JSON 文件。不要求 MCP 令牌。

    输入：项目名、相对路径、JSON 字符串。
    输出：是否新建，以及写入后的规范 JSON。
    """
    return ok(update_project_json(payload.project_name, payload.path, payload.content))


@api_router.post("/p-access", response_model=Result)
def issue_project_access(payload: AccessIssue, request: Request) -> JSONResponse:
    """签发访问令牌并写入 Cookie。分享链接使用返回地址，内部跳转只靠 Cookie。"""
    require_login(request)
    data = issue_access(payload.path, payload.ttl_seconds)
    response = JSONResponse(ok(data).model_dump())
    if data.get("kind") == "s":
        apply_web_access_cookie(response, str(data["project"]), str(data["token"]))
        return response
    apply_access_cookie(response, str(data["project"]), str(data["token"]))
    if payload.framed:
        apply_standalone_cookie(response, str(data["project"]), str(data["token"]), enabled=False)
    return response


@api_router.get("/sites", response_model=Result)
def sites(request: Request) -> Result:
    """列出已扫描到的项目入口。"""
    require_login(request)
    payload = [_site_view(item).model_dump() for item in list_sites(enabled_only=True)]
    payload.extend(_web_view(item) for item in list_web_projects() if item.get("enabled"))
    payload.sort(key=lambda item: str(item["name"]))
    return ok(payload)


def _site_view(site: Site) -> SiteView:
    """把站点行转成响应模型。"""
    return SiteView(
        id=site.id,
        name=site.name,
        root_path=site.root_path,
        server_name=site.server_name,
        source=site.source,
        file_count=site.file_count,
        model_count=site.model_count,
        total_bytes=site.total_bytes,
        public_url=_public_url(site.name),
        description=project_description(Path(site.root_path)),
        entries=[EntryView(name=item["name"], url=item["url"]) for item in project_entries(Path(site.root_path), _public_url(site.name))],
        scanned_at=site.scanned_at,
        published_at=project_published_at(Path(site.root_path)),
    )


def _web_view(item: dict[str, object]) -> dict[str, object]:
    """把 Web 工程整理成和静态站点相同的列表项。"""
    entries = item["entries"]
    return SiteView(
        id=int(item["id"]),
        name=str(item["project_name"]),
        root_path=str(item["root_path"]),
        server_name="",
        source="web",
        file_count=0,
        model_count=0,
        total_bytes=0,
        public_url=str(item["public_url"]),
        description=str(item["description"]),
        kind="web",
        runtime=str(item["runtime"]),
        status=str(item["status"]),
        entries=[EntryView(name=entry["name"], url=entry["url"]) for entry in entries],
        scanned_at=None,
        published_at=item.get("updated_at"),
    ).model_dump()


def _public_url(name: str) -> str:
    """拼出项目访问地址。"""
    base = get_settings().project_public_base.rstrip("/")
    return f"{base}/{name}/"
