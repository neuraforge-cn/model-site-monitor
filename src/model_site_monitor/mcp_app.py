"""MCP 接入。外部客户端按项目目录名上传静态站点。"""

import base64
import binascii
import hmac
from pathlib import Path
from urllib.parse import urlparse

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.deploy import deploy_static_archive, list_static_projects
from model_site_monitor.core.service import AppError

mcp_server = MCPServer(
    "model-site-monitor",
    instructions=(
        "按项目目录名上传静态站点。目录不存在则新增服务，目录已存在则更新并覆盖该服务。"
        "用户用自然语言说明项目时，把原话放进 note，服务会从中识别描述；"
        "没有说明时，从首页标题或简介自动补上描述。"
    ),
)


@mcp_server.tool(title="上传静态项目")
def deploy_static_project(
    project_name: str,
    archive_base64: str,
    description: str = "",
    note: str = "",
) -> dict[str, object]:
    """上传一个静态站点 zip，并按目录名判断新增或更新。

    输入：项目目录名、zip 的 base64、显式描述、用户原话。
    输出：action 为 create 或 update、对外入口和项目描述。
    异常：名称、压缩包或大小不合法时抛出 ValueError。
    description 可直接给描述。note 放用户的自然语言，例如「描述：智慧园区三维展示」。
    两者都空时，从首页标题、简介或 README 自动识别。
    """
    payload = _decode_archive(archive_base64)
    settings = get_settings()
    if len(payload) > settings.upload_max_bytes:
        raise ValueError("压缩包超过大小限制")
    temp_dir = Path(settings.data_dir) / "upload"
    temp_dir.mkdir(parents=True, exist_ok=True)
    package_path = temp_dir / "mcp-project.zip"
    try:
        package_path.write_bytes(payload)
        result = deploy_static_archive(project_name, package_path, description, note)
    except AppError as exc:
        raise ValueError(exc.message) from exc
    finally:
        package_path.unlink(missing_ok=True)
    return {
        "action": result.action,
        "project_name": result.project_name,
        "public_url": result.public_url,
        "root_path": result.root_path,
        "description": result.description,
        "entries": [{"name": name, "url": url} for name, url in result.entries],
    }


@mcp_server.tool(title="列出静态项目")
def list_static_services() -> list[dict[str, object]]:
    """列出已经部署的静态服务入口。"""
    return list_static_projects()


class _BearerGate:
    """只放行带正确 Bearer 令牌的 MCP 请求。"""

    def __init__(self, app: ASGIApp) -> None:
        """保存下游 ASGI 应用。"""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """校验 Authorization，通过后交给 MCP 服务。"""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        token = get_settings().mcp_token
        authorization = _header(scope, b"authorization")
        if not _token_ok(authorization, token):
            response = JSONResponse({"message": "MCP 令牌不正确"}, status_code=401)
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def build_mcp_app() -> ASGIApp:
    """构建挂到 /mcp 的应用。内部路径为 /，对外地址是 /mcp。"""
    settings = get_settings()
    inner = mcp_server.streamable_http_app(
        streamable_http_path="/",
        json_response=True,
        stateless_http=True,
        host="0.0.0.0",
        transport_security=_security(),
        max_request_body_size=settings.mcp_max_body_bytes,
    )
    return _BearerGate(inner)


def _decode_archive(archive_base64: str) -> bytes:
    """把 base64 或 data URL 还原成 zip 字节。"""
    raw = "".join(archive_base64.split())
    if raw.startswith("data:") and "," in raw:
        raw = "".join(raw.split(",", 1)[1].split())
    padding = (-len(raw)) % 4
    try:
        return base64.b64decode(raw + ("=" * padding), validate=True)
    except binascii.Error as exc:
        raise ValueError("压缩包不是合法的 base64") from exc


def _token_ok(authorization: str, token: str) -> bool:
    """比较 Bearer 令牌。空令牌一律拒绝。"""
    if not token:
        return False
    expected = f"Bearer {token}"
    if len(authorization) != len(expected):
        return False
    return hmac.compare_digest(authorization, expected)


def _header(scope: Scope, name: bytes) -> str:
    """读取一个请求头，没有时返回空字符串。"""
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return value.decode("latin1")
    return ""


def _security() -> TransportSecuritySettings:
    """允许本机和配置里的公网地址访问 MCP。"""
    settings = get_settings()
    parsed = urlparse(settings.project_public_base)
    host = parsed.hostname or "127.0.0.1"
    origin = f"{parsed.scheme or 'http'}://{host}"
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[host, f"{host}:*", "127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*"],
        allowed_origins=[
            origin,
            f"{origin}:*",
            "http://127.0.0.1",
            "http://127.0.0.1:*",
            "http://localhost",
            "http://localhost:*",
        ],
    )


mcp_http_app = build_mcp_app()
