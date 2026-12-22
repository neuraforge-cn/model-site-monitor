"""发现已部署 Web 工程的 MCP 工具，并按项目授权代理调用。"""

import asyncio
import hashlib
import json
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import httpx2
from loguru import logger
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult, PaginatedRequestParams, TextContent, Tool
from sqlalchemy import select

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.auth import ROLE_ADMIN, ROLE_USER
from model_site_monitor.core.mcp_grants import granted_app_ids
from model_site_monitor.core.mcp_context import current_mcp_user
from model_site_monitor.db.models import WebApp
from model_site_monitor.db.session import session_scope


@dataclass(frozen=True)
class Endpoint:
    """绑定到一次部署的本机地址，不接受调用方指定主机或端口。"""

    name: str
    port: int
    version: datetime
    path: str


@dataclass(frozen=True)
class Catalog:
    """一次发现的不可变快照，键为代理名，值保留上游原始定义。"""

    endpoint: Endpoint
    tools: dict[str, Tool]
    expires: float
    status: str


_catalogs: dict[str, Catalog] = {}
_refresh_lock = asyncio.Lock()
_discovery_slots = asyncio.Semaphore(6)
_HAN = re.compile(r"[\u4e00-\u9fff]")


def _has_chinese(text: str) -> bool:
    """判断说明里是否已经有中文。"""
    return bool(_HAN.search(text or ""))


def schema_fields(schema: object) -> list[dict]:
    """把工具的入参或返回结构整理成字段列表，供详情展示。"""
    if not isinstance(schema, dict):
        return []
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return []
    required = {item for item in schema.get("required") or [] if isinstance(item, str)}
    fields = []
    for name, spec in properties.items():
        if not isinstance(name, str) or not isinstance(spec, dict):
            continue
        kind = spec.get("type")
        if not isinstance(kind, str):
            options = spec.get("anyOf") or spec.get("oneOf") or []
            kind = " / ".join(
                item.get("type") for item in options if isinstance(item, dict) and isinstance(item.get("type"), str)
            ) or "object"
        fields.append({
            "name": name,
            "type": kind,
            "required": name in required,
            "description": str(spec.get("description") or ""),
        })
    return fields


def proxy_copy(project: str, tool: Tool) -> tuple[str, str]:
    """生成代理工具的中文标题和说明。上游已有中文时沿用，否则补上来源说明。"""
    title = (tool.title or "").strip()
    description = (tool.description or "").strip()
    if _has_chinese(title):
        short = title
    elif _has_chinese(description):
        short = description.split("。", 1)[0][:40]
    else:
        short = f"{project} 代理工具"
    if _has_chinese(description):
        detail = description
    elif _has_chinese(title):
        detail = title
    elif description:
        detail = f"来自项目 {project} 的工具 {tool.name}。上游说明：{description}"
    else:
        detail = f"来自项目 {project} 的工具 {tool.name}，上游未提供中文说明。"
    if not detail.startswith("来自项目"):
        detail = f"来自项目 {project}。{detail}"
    return short[:40], detail[:2048]


def _read_manifest(project_dir: Path) -> dict:
    """读取工程 app.json。根目录没有时，再看 www-web。"""
    for relative in ("app.json", "www-web/app.json"):
        path = project_dir / relative
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("app.json 格式不正确")
            return data
    raise OSError("缺少 app.json")


def _active_endpoints(*, viewer: dict | None = None, discovery: bool = False) -> dict[str, Endpoint]:
    """仅选择平台托管、已启用且在运行的工程；清单可指定本机路径或关闭发现。"""
    settings = get_settings()
    endpoints = {}
    with session_scope() as session:
        query = select(WebApp).where(WebApp.enabled == 1, WebApp.status == "running")
        if not discovery:
            if not viewer or viewer.get("role") not in (ROLE_ADMIN, ROLE_USER):
                return {}
            if viewer["role"] == ROLE_USER:
                query = query.where(WebApp.id.in_(granted_app_ids(viewer)))
        for app in session.scalars(query):
            if not settings.app_port_start <= app.port <= settings.app_port_end:
                continue
            try:
                manifest = _read_manifest(Path(app.root_path))
            except (OSError, ValueError):
                continue
            if not isinstance(manifest, dict):
                continue
            path = manifest.get("mcp_path", "/mcp")
            if not isinstance(path, str) or not re.fullmatch(r"/(?!/)[a-zA-Z0-9._/-]{0,199}", path) or ".." in path:
                continue
            endpoints[app.name] = Endpoint(app.name, app.port, app.updated_at, path)
    return endpoints


def _alias(project: str, name: str) -> str:
    """生成稳定的工具名，长名称和特殊字符用摘要消歧。"""
    alias = f"web__{project}__{name}"
    if len(alias) <= 64 and "__" not in project and not project.endswith("_") and re.fullmatch(r"[A-Za-z0-9_-]+", alias):
        return alias
    digest = hashlib.sha256(f"{project}\0{name}".encode()).hexdigest()[:16]
    prefix = re.sub("[^A-Za-z0-9_-]", "_", f"{project[:20]}__{name[:18]}")
    return f"webx__{prefix}_{digest}"


@asynccontextmanager
async def _session(endpoint: Endpoint):
    """为单次发现或调用建立独立会话，不转发平台身份、Cookie 或环境代理。"""
    url = f"http://127.0.0.1:{endpoint.port}{endpoint.path}"
    async with httpx2.AsyncClient(trust_env=False, timeout=30) as client:
        async with streamable_http_client(url, http_client=client) as streams:
            async with ClientSession(*streams) as session:
                init = await session.initialize()
                if init.capabilities.tools is None:
                    raise ValueError("未声明工具能力")
                yield session


async def _discover(endpoint: Endpoint) -> Catalog:
    """只执行握手与分页列举。限制总耗时和工具数，失败不影响其他工程。"""
    tools = {}
    try:
        async with _discovery_slots, asyncio.timeout(5), _session(endpoint) as session:
            params = None
            for _ in range(16):
                page = await session.list_tools(params=params)
                for tool in page.tools:
                    alias = _alias(endpoint.name, tool.name)
                    if alias in tools or len(tools) >= 256:
                        raise ValueError("工具重复或数量超限")
                    tools[alias] = tool
                if not page.next_cursor:
                    break
                params = PaginatedRequestParams(cursor=page.next_cursor)
            else:
                raise ValueError("工具分页超限")
    except Exception:
        return Catalog(endpoint, {}, time.monotonic() + 300, "未发现或不可用")
    return Catalog(endpoint, tools, time.monotonic() + 300, "已接入" if tools else "无工具")


async def _current_catalogs() -> list[Catalog]:
    """请求只读取当前版本的快照，不等待其他工程的网络请求。"""
    active = await asyncio.to_thread(_active_endpoints, viewer=current_mcp_user.get())
    return [item for name, item in _catalogs.items() if active.get(name) == item.endpoint]


async def refresh_catalogs() -> None:
    """复用同一版本的清单；下线立即移除，更新后仅重新发现变动的工程。"""
    async with _refresh_lock:
        active = await asyncio.to_thread(_active_endpoints, discovery=True)
        for name, catalog in list(_catalogs.items()):
            if active.get(name) != catalog.endpoint:
                _catalogs.pop(name, None)
        pending = [ep for name, ep in active.items()
                   if name not in _catalogs or _catalogs[name].expires <= time.monotonic()]
        if not pending:
            return
        # 服务可能在握手期间停止、删除或重新部署，不能把旧清单挂到新版本上。
        async def update(endpoint):
            result = await _discover(endpoint)
            _catalogs[endpoint.name] = result

        await asyncio.gather(*map(update, pending))


async def discovery_loop(stop: asyncio.Event) -> None:
    """后台检查部署变化；监测站启动和业务发布均不等待上游响应。"""
    while not stop.is_set():
        try:
            await refresh_catalogs()
        except Exception as exc:
            logger.warning("刷新 Web MCP 清单失败：{}", type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=5)
        except TimeoutError:
            continue


def visible_catalog(viewer: dict) -> tuple[list[dict], list[dict]]:
    """在后台展示已发现的工具和各工程状态，不展示连接凭据。"""
    rows, tools = [], []
    for name, endpoint in _active_endpoints(viewer=viewer).items():
        catalog = _catalogs.get(name)
        if not catalog or catalog.endpoint != endpoint:
            rows.append({"name": name, "status": "待检测", "count": 0})
            continue
        rows.append({"name": name, "status": catalog.status, "count": len(catalog.tools)})
        for alias, tool in catalog.tools.items():
            short, detail = proxy_copy(name, tool)
            tools.append({
                "name": alias,
                "title": detail,
                "source": name,
                "label": short,
                "original_name": tool.name,
                "description": detail,
                "parameters": schema_fields(tool.input_schema),
                "outputs": schema_fields(tool.output_schema),
            })
    return rows, tools


class PlatformMCPServer(MCPServer):
    """共享标准 MCP 协议处理器，内置工具仍交给 SDK 处理。"""

    async def list_tools(self) -> list[Tool]:
        """仅附加当前用户有权访问的工程工具。"""
        tools = await super().list_tools()
        if current_mcp_user.get():
            for catalog in await _current_catalogs():
                for alias, tool in catalog.tools.items():
                    short, detail = proxy_copy(catalog.endpoint.name, tool)
                    tools.append(Tool(
                        name=alias,
                        title=short,
                        description=detail,
                        input_schema=tool.input_schema,
                        output_schema=tool.output_schema,
                    ))
        return tools

    async def call_tool(self, name, arguments, context=None):
        """仅路由清单中已登记的代理名。调用最多执行一次，不自动重试写操作。"""
        if not name.startswith(("web__", "webx__")):
            return await super().call_tool(name, arguments, context)
        message = "代理工具不存在、已下线或无权访问"
        if current_mcp_user.get():
            catalog = next((item for item in await _current_catalogs() if name in item.tools), None)
            if catalog:
                try:
                    async with asyncio.timeout(35), _session(catalog.endpoint) as session:
                        return await session.call_tool(catalog.tools[name].name, arguments)
                except Exception as exc:
                    logger.warning("Web MCP 调用失败 tool={} type={}", name, type(exc).__name__)
                    message = "上游工具超时或不可用，请先确认执行结果"
        return CallToolResult(is_error=True, content=[TextContent(type="text", text=message)])
