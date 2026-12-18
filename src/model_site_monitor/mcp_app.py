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
from model_site_monitor.core.github_publish import list_github_commits, pull_github_project
from model_site_monitor.core.json_file import read_project_json, update_project_json
from model_site_monitor.core.service import AppError
from model_site_monitor.core.webapp import deploy_web_archive, list_web_projects

mcp_server = MCPServer(
    "model-site-monitor",
    instructions=(
        "静态站点用上传静态项目。Node 和 Go 的 Web 工程用上传 Web 工程，"
        "包内必须有 app.json，并且已经可以启动，服务器不会执行 npm install 或 go build。"
        "目录不存在则新增，目录已存在则更新并重启。"
        "用户用自然语言说明项目时，把原话放进 note，服务会从中识别描述；"
        "没有说明时，从首页标题或简介自动补上描述。"
        "部署时先查看 neuraforge-cn 是否已有同名仓库。"
        "没有仓库则新建，写入 MCP 标识文件，并只推送到 main。"
        "已有仓库且 main 上有 MCP 标识文件时，再提交并推送到 main。"
        "已有仓库但没有标识文件时，不向 GitHub 提交，由用户自行提交。"
        "向 GitHub 提交时，用本次部署的说明和实际变更文件写提交信息。"
        "拉取代码前，先查询 neuraforge-cn 仓库 main 的提交记录，和本地提交号比对。"
        "确认需要更新后，再按项目名拉取 main，并以 zip 的 base64 回传。"
        "覆盖写入项目 JSON 时，可向 /mcp/json 提交项目名、相对路径和 JSON 字符串，该接口不需要令牌。"
        "读取已发布项目的 JSON 时，使用读取项目 JSON 工具，只支持 JSON 文件。"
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
    需要向 GitHub 提交时，note 或 description 会作为本次功能变更说明。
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
        "github_url": result.github_url,
    }


@mcp_server.tool(title="上传 Web 工程")
def deploy_web_project(
    project_name: str,
    archive_base64: str,
    description: str = "",
    note: str = "",
) -> dict[str, object]:
    """上传一个 Node 或 Go 的 Web 工程，并按目录名判断新增或更新。

    输入：项目目录名、zip 的 base64、显式描述、用户原话。
    输出：action 为 create 或 update、对外入口、运行类型和状态。
    异常：名称、压缩包或启动失败时抛出 ValueError。
    zip 根目录需要 app.json。runtime 为 node 或 go。
    Node 的 command 形如 ["node", "server.js"]，包内已包含可运行文件。
    Go 的 command 形如 ["./app"]，app 必须是 Linux 可执行文件。
    进程监听环境变量 PORT，对外地址是 /s/项目名/。
    """
    payload = _decode_archive(archive_base64)
    settings = get_settings()
    if len(payload) > settings.upload_max_bytes:
        raise ValueError("压缩包超过大小限制")
    temp_dir = Path(settings.data_dir) / "upload"
    temp_dir.mkdir(parents=True, exist_ok=True)
    package_path = temp_dir / "mcp-web.zip"
    try:
        package_path.write_bytes(payload)
        result = deploy_web_archive(project_name, package_path, description, note)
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
        "runtime": _runtime_of(result.project_name),
        "status": "running",
        "github_url": result.github_url,
    }


@mcp_server.tool(title="查询 GitHub 提交记录")
def list_github_commit_log(
    project_name: str,
    limit: int = 20,
    local_commit: str = "",
) -> dict[str, object]:
    """查询 neuraforge-cn 仓库 main 分支的提交记录。

    输入：项目目录名、返回条数、可选的本地提交号。
    输出：当前 main 提交号、提交列表。传入 local_commit 时同时返回是否一致。
    异常：仓库不存在、没有 main 或条数不合法时抛出 ValueError。
    调用方应先比对本接口，再决定是否拉取代码。只查询 main。
    """
    try:
        return list_github_commits(project_name, limit, local_commit)
    except AppError as exc:
        raise ValueError(exc.message) from exc


@mcp_server.tool(title="拉取 GitHub 项目")
def pull_github_archive(project_name: str) -> dict[str, object]:
    """从 neuraforge-cn 拉取项目 main 分支代码，并回传给调用端。

    输入：项目目录名，也就是 GitHub 仓库名。
    输出：仓库地址、分支、提交号、文件数，以及 zip 的 base64。
    异常：仓库不存在、没有 main 或内容超限时抛出 ValueError。
    只拉取 main，压缩包不含 .git。
    """
    try:
        return pull_github_project(project_name)
    except AppError as exc:
        raise ValueError(exc.message) from exc


def _runtime_of(name: str) -> str:
    """从刚发布的工程列表里取运行类型。"""
    for item in list_web_projects():
        if item["project_name"] == name:
            return str(item["runtime"])
    return ""


@mcp_server.tool(title="写入项目 JSON")
def write_published_json(project_name: str, path: str, content: str) -> dict[str, object]:
    """覆盖写入已发布项目中的 JSON 文件。文件不存在时创建。

    输入：项目名、相对路径、JSON 字符串。
    输出：是否新建，以及写入后的规范 JSON。
    异常：路径非法或 JSON 不规范时抛出 ValueError。
    只支持 JSON 文件。
    """
    try:
        return update_project_json(project_name, path, content)
    except AppError as exc:
        raise ValueError(exc.message) from exc


@mcp_server.tool(title="读取项目 JSON")
def read_published_json(project_name: str, path: str) -> dict[str, object]:
    """读取已发布到服务器上的项目 JSON 文件。

    输入：项目名、相对路径。
    输出：项目名、相对路径和解析后的 JSON 内容。
    异常：文件不存在、不是 JSON 或内容不规范时抛出 ValueError。
    只支持 JSON 文件。
    """
    try:
        return read_project_json(project_name, path)
    except AppError as exc:
        raise ValueError(exc.message) from exc


@mcp_server.tool(title="列出静态项目")
def list_static_services() -> list[dict[str, object]]:
    """列出已经部署的静态站点和 Web 工程。"""
    rows: list[dict[str, object]] = list_static_projects()
    for item in rows:
        item["kind"] = "static"
        item["runtime"] = ""
        item["status"] = ""
    rows.extend(list_web_projects())
    return rows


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
