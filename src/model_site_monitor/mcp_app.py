"""MCP 接入。外部客户端按项目目录名上传静态站点。"""

import base64
import binascii
from pathlib import Path
from typing import Annotated
from urllib.parse import urlparse
from uuid import uuid4

from pydantic import Field
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.deploy import deploy_static_archive, list_static_projects
from model_site_monitor.core.agent_status import stored_agent_status
from model_site_monitor.core.github_publish import (
    ensure_git_args_when_known,
    list_github_commits,
    pull_github_project,
    saved_project_git,
)
from model_site_monitor.core.json_file import read_project_json, update_project_json
from model_site_monitor.core.mcp_context import current_mcp_user
from model_site_monitor.core.mcp_proxy import PlatformMCPServer, visible_catalog
from model_site_monitor.core.mcp_token import authenticate_mcp_token, parse_mcp_body, record_mcp_call
from model_site_monitor.core.middleware import get_middleware_config
from model_site_monitor.core.monitor_publish import publish_monitor_archive
from model_site_monitor.core.service import AppError, list_sites
from model_site_monitor.core.upload_cleanup import cleanup_package_file
from model_site_monitor.core.webapp import deploy_web_archive, list_web_projects

mcp_server = PlatformMCPServer(
    "model-site-monitor",
    instructions=(
        "静态站点用上传静态项目。Node、Go、Java 和 Python 的 Web 工程用上传 Web 工程，"
        "包内必须有 app.json。Node、Java、Go 需要先打包，把打包后的 www-web 文件夹放在源码根目录下，再对源码根目录打包上传，"
        "并且已经可以启动，服务器不会执行 npm install、go build 或 Maven 打包。"
        "发布完成后必须主动删除本次上传用的 zip 和 base64 文件。"
        "Python 工程由服务器创建虚拟环境，如有 requirements.txt 会安装依赖。"
        "目录不存在则新增，目录已存在则更新并重启。"
        "用户用自然语言说明项目时，把原话放进 note，服务会从中识别描述；"
        "没有说明时，从首页标题或简介自动补上描述。"
        "向 GitHub 提交代码时，提交说明写在 note 参数中；note 为空时才使用 description。"
        "note 必须使用中文描述本次变更，不能全是英文。"
        "静态站点和 Python 工程发布时根据实际情况传入 branch 和 git_url，这两个参数不是一律必填。"
        "当前工程已有分支和 Git 地址时必须传入：branch 填当前分支，例如 feature/login、develop；"
        "git_url 填当前仓库地址，支持 https://github.com/组织/仓库.git、SSH 地址，或 组织/仓库。"
        "新工程还没有这些信息时可以不传。不传时使用组织下与项目同名的仓库，并推送到 main。"
        "Node、Go、Java 等需要先打包的 Web 工程发布时不向 GitHub 推送，也不要求传入 branch 和 git_url。"
        "可先列出静态项目，查看已发布工程是否已有 branch 和 git_url。"
        "先查看目标仓库是否已存在。没有仓库则新建，写入 MCP 标识文件，并推送到指定分支。"
        "已有仓库且目标分支或 main 上有 MCP 标识文件时，再提交并推送到指定分支。"
        "已有仓库但没有标识文件时，不向 GitHub 提交，由用户自行提交。"
        "向 GitHub 提交时，用 note 中的中文说明和实际变更文件写提交信息。"
        "拉取代码前，按同样的 git_url 和 branch 查询提交记录，和本地提交号比对。已有这些信息时必须传入，没有时可以不传。"
        "确认需要更新后，再按项目名、Git 地址和分支拉取代码，并以 zip 的 base64 回传。"
        "覆盖写入项目 JSON 时，可向 /mcp/json 提交项目名、相对路径和 JSON 字符串，该接口不需要令牌。"
        "读取已发布项目的 JSON 时，使用读取项目 JSON 工具，只支持 JSON 文件。"
        "监测服务自身的改动用发布监测服务工具上传源码压缩包，只有管理员令牌可以调用。"
        "查询中间件配置可获取 MySQL 和 Redis 的本机地址、远程地址和鉴权信息。"
        "自动发现运行中 Web 工程的 Streamable HTTP MCP 工具，管理员可调用全部代理工具，普通用户仅可调用已授权项目的 web__ 或 webx__ 工具。"
        "app.json 可用 mcp_path 指定本机路径，默认 /mcp，设为 false 可关闭接入。"
    ),
)


_BRANCH_FIELD = Field(
    default="",
    description="当前分支，例如 feature/login、develop。工程已有该信息时必须传入；新工程没有时可以不传。",
)
_GIT_URL_FIELD = Field(
    default="",
    description="当前仓库地址，支持 https://github.com/组织/仓库.git、SSH 地址，或 组织/仓库。工程已有该信息时必须传入；新工程没有时可以不传。",
)
_NOTE_FIELD = Field(
    default="",
    description="本次发布的代码提交说明。请写在这个参数里，使用中文描述本次变更，不能全是英文。",
)
_DESCRIPTION_FIELD = Field(
    default="",
    description="项目描述。note 为空时，也会作为 Git 提交说明的补充；如填写请使用中文，不能全是英文。",
)


@mcp_server.tool(title="上传静态项目")
def deploy_static_project(
    project_name: str,
    archive_base64: str,
    branch: Annotated[str, _BRANCH_FIELD] = "",
    git_url: Annotated[str, _GIT_URL_FIELD] = "",
    description: Annotated[str, _DESCRIPTION_FIELD] = "",
    note: Annotated[str, _NOTE_FIELD] = "",
) -> dict[str, object]:
    """上传一个静态站点 zip，并按目录名判断新增或更新。

    请根据实际情况传入 branch 和 git_url，这两个参数不是一律必填：
    当前工程已有分支和 Git 地址时必须传入。
    branch：当前分支，例如 feature/login、develop。
    git_url：当前仓库地址，支持 https://github.com/组织/仓库.git、SSH 地址，或 组织/仓库。
    新工程还没有这些信息时可以不传。不传时使用组织下与项目同名的仓库，并推送到 main。
    可先调用列出静态项目，查看该工程是否已有 branch 和 git_url。
    向 GitHub 提交代码时，提交说明写在 note 参数中；note 为空时才使用 description。
    note 必须使用中文描述本次变更，不能全是英文。例如「发布园区三维展示首页」。
    输入：项目目录名、zip 的 base64、分支、Git 地址、显式描述、用户原话。
    输出：action 为 create 或 update、对外入口、项目描述，以及实际使用的 Git 地址和分支。
    异常：名称、压缩包、分支、Git 地址或大小不合法时抛出 ValueError。
    description 可直接给描述。note 放用户的自然语言，例如「描述：智慧园区三维展示」。
    两者都空时，从首页标题、简介或 README 自动识别。
    发布完成后删除本次上传用的 zip 和 base64 文件。
    """
    payload = _decode_archive(archive_base64)
    settings = get_settings()
    if len(payload) > settings.upload_max_bytes:
        raise ValueError("压缩包超过大小限制")
    package_path = _upload_package_path("mcp-project")
    try:
        package_path.write_bytes(payload)
        result = deploy_static_archive(project_name, package_path, description, note, branch, git_url)
    except AppError as exc:
        raise ValueError(exc.message) from exc
    finally:
        cleanup_package_file(package_path)
    return {
        "action": result.action,
        "project_name": result.project_name,
        "public_url": result.public_url,
        "root_path": result.root_path,
        "description": result.description,
        "entries": [{"name": name, "url": url} for name, url in result.entries],
        "github_url": result.github_url,
        "git_url": result.git_url,
        "branch": result.branch,
    }


@mcp_server.tool(title="上传 Web 工程")
def deploy_web_project(
    project_name: str,
    archive_base64: str,
    branch: Annotated[str, _BRANCH_FIELD] = "",
    git_url: Annotated[str, _GIT_URL_FIELD] = "",
    description: Annotated[str, _DESCRIPTION_FIELD] = "",
    note: Annotated[str, _NOTE_FIELD] = "",
) -> dict[str, object]:
    """上传一个 Node、Go、Java 或 Python 的 Web 工程，并按目录名判断新增或更新。

    Python 工程请根据实际情况传入 branch 和 git_url，这两个参数不是一律必填：
    当前工程已有分支和 Git 地址时必须传入。
    branch：当前分支，例如 feature/login、develop。
    git_url：当前仓库地址，支持 https://github.com/组织/仓库.git、SSH 地址，或 组织/仓库。
    新工程还没有这些信息时可以不传。不传时使用组织下与项目同名的仓库，并推送到 main。
    可先调用列出静态项目，查看该工程是否已有 branch 和 git_url。
    Node、Go、Java 等需要先打包的工程发布时不向 GitHub 推送，不必传入 branch 和 git_url。
    向 GitHub 提交代码时，提交说明写在 note 参数中；note 为空时才使用 description。
    note 必须使用中文描述本次变更，不能全是英文。例如「更新登录页并修复验证码校验」。
    输入：项目目录名、zip 的 base64、分支、Git 地址、显式描述、用户原话。
    输出：action 为 create 或 update、对外入口、运行类型、状态，以及实际使用的 Git 地址和分支。
    异常：名称、压缩包、分支、Git 地址或启动失败时抛出 ValueError。
    zip 内需要 app.json，可放在源码根目录或 www-web 内。runtime 为 node、go、java 或 python。
    Node、Java、Go 的 www-web 必须位于源码根目录下，部署包放在该目录中，启动路径相对 www-web。
    发布完成后删除本次上传用的 zip 和 base64 文件。
    Node 的 command 形如 ["node", "server.js"]，www-web 内已包含可运行文件。
    Go 的 command 形如 ["./app"]，www-web/app 必须是 Linux 可执行文件。
    Java 的 command 形如 ["java", "-jar", "app.jar"]，www-web/app.jar 必须是可运行的 jar。服务器使用 Java 17，进程读取 PORT；Spring Boot 也可读取 SERVER_PORT。
    Python 的 command 形如 ["python", "app.py"] 或 ["python", "-m", "uvicorn", "app:app"]。
    Python 不要上传 .venv；服务器会创建虚拟环境，并在存在 requirements.txt 时安装依赖。
    进程监听环境变量 PORT，对外地址是 /s/项目名/。
    """
    payload = _decode_archive(archive_base64)
    settings = get_settings()
    if len(payload) > settings.upload_max_bytes:
        raise ValueError("压缩包超过大小限制")
    package_path = _upload_package_path("mcp-web")
    try:
        package_path.write_bytes(payload)
        result = deploy_web_archive(project_name, package_path, description, note, branch, git_url)
    except AppError as exc:
        raise ValueError(exc.message) from exc
    finally:
        cleanup_package_file(package_path)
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
        "git_url": result.git_url,
        "branch": result.branch,
    }


@mcp_server.tool(title="查询 GitHub 提交记录")
def list_github_commit_log(
    project_name: str,
    branch: Annotated[str, _BRANCH_FIELD] = "",
    git_url: Annotated[str, _GIT_URL_FIELD] = "",
    limit: int = 20,
    local_commit: str = "",
) -> dict[str, object]:
    """查询指定仓库和分支的提交记录。

    请根据实际情况传入 branch 和 git_url，这两个参数不是一律必填：
    当前工程已有分支和 Git 地址时必须传入。
    branch：当前分支，例如 feature/login、develop。
    git_url：当前仓库地址，支持 https://github.com/组织/仓库.git、SSH 地址，或 组织/仓库。
    新工程还没有这些信息时可以不传。
    输入：项目目录名、分支、Git 地址、返回条数、可选的本地提交号。
    输出：当前提交号、提交列表、Git 地址和分支。传入 local_commit 时同时返回是否一致。
    异常：仓库不存在、没有对应分支或条数不合法时抛出 ValueError。
    调用方应先比对本接口，再决定是否拉取代码。
    """
    try:
        branch, git_url = ensure_git_args_when_known(saved_project_git(project_name), branch, git_url)
        return list_github_commits(project_name, limit, local_commit, branch, git_url)
    except AppError as exc:
        raise ValueError(exc.message) from exc


@mcp_server.tool(title="拉取 GitHub 项目")
def pull_github_archive(
    project_name: str,
    branch: Annotated[str, _BRANCH_FIELD] = "",
    git_url: Annotated[str, _GIT_URL_FIELD] = "",
) -> dict[str, object]:
    """从指定仓库和分支拉取项目代码，并回传给调用端。

    请根据实际情况传入 branch 和 git_url，这两个参数不是一律必填：
    当前工程已有分支和 Git 地址时必须传入。
    branch：当前分支，例如 feature/login、develop。
    git_url：当前仓库地址，支持 https://github.com/组织/仓库.git、SSH 地址，或 组织/仓库。
    新工程还没有这些信息时可以不传。
    输入：项目目录名、分支、Git 地址。
    输出：仓库地址、分支、提交号、文件数，以及 zip 的 base64。
    异常：仓库不存在、没有对应分支或内容超限时抛出 ValueError。
    压缩包不含 .git。
    """
    try:
        branch, git_url = ensure_git_args_when_known(saved_project_git(project_name), branch, git_url)
        return pull_github_project(project_name, branch, git_url)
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


@mcp_server.tool(title="发布监测服务")
def publish_monitor(
    archive_base64: str,
    note: Annotated[str, _NOTE_FIELD] = "",
) -> dict[str, object]:
    """上传监测服务源码压缩包并发布。只有管理员令牌可以调用。

    输入：zip 的 base64、本次功能变更说明。
    本次发布说明写在 note 参数中，必须使用中文，不能全是英文。
    输出：安装目录、依赖是否变化、重启状态。
    异常：非管理员、压缩包不合法或替换失败时抛出 ValueError。
    压缩包只需包含 src、requirements.txt 和 deploy，不要带口令、数据库或虚拟环境。
    写入成功后服务会自动重启。
    发布完成后删除本次上传用的 zip 和 base64 文件。
    """
    payload = _decode_archive(archive_base64)
    settings = get_settings()
    if len(payload) > settings.upload_max_bytes:
        raise ValueError("压缩包超过大小限制")
    package_path = _upload_package_path("mcp-monitor")
    try:
        package_path.write_bytes(payload)
        return publish_monitor_archive(package_path, note)
    except AppError as exc:
        raise ValueError(exc.message) from exc
    finally:
        cleanup_package_file(package_path)


@mcp_server.tool(title="查询中间件配置")
def get_middleware_info() -> dict[str, object]:
    """查询 MySQL 和 Redis 的连接配置。

    输入：无。
    输出：线上服务使用的本机地址、远程地址、用户名和密码。
    异常：中间件口令未配置时抛出 ValueError。
    """
    try:
        return get_middleware_config()
    except AppError as exc:
        raise ValueError(exc.message) from exc


@mcp_server.tool(title="列出静态项目")
def list_static_services() -> list[dict[str, object]]:
    """列出已经部署的静态站点和 Web 工程。按项目授权显示 MCP 接入状态和工具数量。"""
    sites = {site.name: site for site in list_sites()}
    rows: list[dict[str, object]] = list_static_projects()
    for item in rows:
        site = sites.get(str(item["project_name"]))
        enabled = 1 if site is None or site.enabled else 0
        item["kind"] = "static"
        item["runtime"] = ""
        item["status"] = "running" if enabled else "stopped"
        item["enabled"] = enabled
        item.update(stored_agent_status(str(item["project_name"])))
    web_rows = list_web_projects()
    viewer = current_mcp_user.get() or {}
    projects = {row["name"]: row for row in visible_catalog(viewer)[0]}
    for item in web_rows:
        if viewer.get("role") == "admin" or item["project_name"] in projects:
            info = projects.get(item["project_name"], {})
            item["mcp_status"] = info.get("status", "未参与检测")
            item["mcp_tool_count"] = info.get("count", 0)
        item.update(stored_agent_status(str(item["project_name"])))
        rows.append(item)
    return rows


class _BearerGate:
    """只放行带有效用户 MCP 令牌的请求，并记录调用。"""

    def __init__(self, app: ASGIApp) -> None:
        """保存下游 ASGI 应用。"""
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """校验用户令牌，记录调用结果，再交给 MCP 服务。"""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        body, disconnected = await _read_body(receive)
        if disconnected:
            return
        rpc_method, tool_name, project_name = parse_mcp_body(body)
        client_ip = _client_ip(scope)
        user = authenticate_mcp_token(_header(scope, b"authorization"))
        status_code = 401
        token = current_mcp_user.set(user)
        if user is None:
            response = JSONResponse({"message": "MCP 令牌不正确"}, status_code=401)
            await response(scope, _replay_body(body, receive), send)
            record_mcp_call(
                user_id=None,
                username="",
                rpc_method=rpc_method,
                tool_name=tool_name,
                project_name=project_name,
                http_status=401,
                result="unauthorized",
                message="MCP 令牌不正确",
                client_ip=client_ip,
            )
            current_mcp_user.reset(token)
            return

        async def send_wrapper(message: dict) -> None:
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status") or 0)
            await send(message)

        try:
            try:
                await self.app(scope, _replay_body(body, receive), send_wrapper)
                result = "ok" if status_code < 400 else "error"
                message = "ok" if result == "ok" else f"HTTP {status_code}"
            except Exception as exc:
                status_code = 500
                result = "error"
                message = str(exc)[:255]
                record_mcp_call(
                    user_id=int(user["user_id"]),
                    username=str(user["username"]),
                    rpc_method=rpc_method,
                    tool_name=tool_name,
                    project_name=project_name,
                    http_status=status_code,
                    result=result,
                    message=message,
                    client_ip=client_ip,
                )
                raise
            record_mcp_call(
                user_id=int(user["user_id"]),
                username=str(user["username"]),
                rpc_method=rpc_method,
                tool_name=tool_name,
                project_name=project_name,
                http_status=status_code,
                result=result,
                message=message,
                client_ip=client_ip,
            )
        finally:
            current_mcp_user.reset(token)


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


def _upload_package_path(prefix: str) -> Path:
    """为本次上传生成独立的临时 zip 路径。"""
    temp_dir = Path(get_settings().data_dir) / "upload"
    temp_dir.mkdir(parents=True, exist_ok=True)
    return temp_dir / f"{prefix}-{uuid4().hex}.zip"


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


def _header(scope: Scope, name: bytes) -> str:
    """读取一个请求头，没有时返回空字符串。"""
    for key, value in scope.get("headers", []):
        if key.lower() == name:
            return value.decode("latin1")
    return ""


async def _read_body(receive: Receive) -> tuple[bytes, bool]:
    """读完本次请求体，便于鉴权后回放，并解析调用内容。"""
    chunks: list[bytes] = []
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return b"", True
        chunks.append(message.get("body", b""))
        if not message.get("more_body"):
            return b"".join(chunks), False


def _replay_body(body: bytes, receive: Receive) -> Receive:
    """把已读取的请求体重新交给下游。"""
    sent = False

    async def replay() -> dict:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return replay


def _client_ip(scope: Scope) -> str:
    """优先取反向代理传来的客户端地址。"""
    forwarded = _header(scope, b"x-forwarded-for")
    if forwarded:
        return forwarded.split(",", 1)[0].strip()
    client = scope.get("client")
    if isinstance(client, (list, tuple)) and client:
        return str(client[0])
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
