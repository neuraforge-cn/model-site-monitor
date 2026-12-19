"""静态项目访问令牌。跳转时签发，默认两小时有效。"""

import hashlib
import hmac
import secrets
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.deploy import _safe_name
from model_site_monitor.core.service import AppError

_INDEX_NAMES = ("index.html", "index.htm")
_BLOCKED_PARTS = {".git", ".mcp-publish.json"}
_SHARE_TTL_SECONDS = {3600, 7200, 28800, 86400, 604800}
_MAX_TTL_SECONDS = 604800
_SHARE_TZ = ZoneInfo("Asia/Shanghai")
_INVALID_SHARE = "分享链接无效"


def issue_access(path: str, ttl_seconds: int | None = None) -> dict[str, object]:
    """为 /p/ 下的入口签发访问令牌，并返回带令牌的地址。"""
    project, clean_path = _parse_project_path(path)
    _ensure_project(project)
    settings = get_settings()
    ttl = settings.access_token_ttl_seconds if ttl_seconds is None else ttl_seconds
    if ttl_seconds is not None and ttl not in _SHARE_TTL_SECONDS:
        raise AppError(400, "分享有效期不在可选范围内")
    if ttl < 60 or ttl > _MAX_TTL_SECONDS:
        raise AppError(400, "分享有效期不在可选范围内")
    expires_at = int(time.time()) + ttl
    token = _sign(project, expires_at)
    public = settings.project_public_base.rstrip("/")
    origin = public[:-2] if public.endswith("/p") else public
    url = f"{origin}{clean_path}"
    joiner = "&" if "?" in url else "?"
    return {
        "url": f"{url}{joiner}token={token}",
        "token": token,
        "expires_at": expires_at,
        "expires_in": ttl,
        "project": project,
    }


def token_project(token: str) -> str:
    """校验令牌并返回项目名。能读出过期时间时提示具体失效时刻，否则提示分享链接无效。"""
    parts = token.split(".")
    if len(parts) != 4:
        raise AppError(401, _INVALID_SHARE)
    project, expires_text, nonce, signature = parts
    if not project or not expires_text.isdigit() or not nonce or not signature:
        raise AppError(401, _INVALID_SHARE)
    expires_at = int(expires_text)
    expected = _signature(project, expires_at, nonce)
    if not hmac.compare_digest(expected, signature):
        raise AppError(401, _INVALID_SHARE)
    if expires_at < int(time.time()):
        raise AppError(401, f"分享链接已于 {_format_expires_at(expires_at)} 失效")
    return project


def request_token(query_token: str, cookie_token: str) -> str:
    """优先使用地址中的令牌，否则使用 Cookie。"""
    return (query_token or cookie_token or "").strip()


def cookie_name(project: str) -> str:
    """项目访问 Cookie 名。"""
    return f"msm_p_{project}"


def standalone_cookie_name(project: str) -> str:
    """分享打开时的单页 Cookie 名。"""
    return f"msm_s_{project}"


def cookie_ttl(token: str) -> int:
    """按令牌剩余有效期计算 Cookie 秒数。"""
    remaining = max(1, int(token.split(".")[1]) - int(time.time()))
    return min(remaining, _MAX_TTL_SECONDS)


def apply_access_cookie(response, project: str, token: str) -> None:
    """把项目访问令牌写入 Cookie，供内部跳转使用。"""
    response.set_cookie(
        cookie_name(project),
        token,
        max_age=cookie_ttl(token),
        path=f"/p/{project}/",
        httponly=True,
        samesite="lax",
    )


def apply_standalone_cookie(response, project: str, token: str, enabled: bool) -> None:
    """分享打开记为单页；门户内部打开时清掉该标记。"""
    name = standalone_cookie_name(project)
    path = f"/p/{project}/"
    if enabled:
        response.set_cookie(name, "1", max_age=cookie_ttl(token), path=path, httponly=True, samesite="lax")
        return
    response.delete_cookie(name, path=path)


def resolve_project_file(project: str, relative: str) -> Path:
    """把 /p/ 相对路径解析成项目内文件。目录则落到首页。"""
    name = _safe_name(project)
    root = Path(get_settings().project_root).resolve()
    base = (root / name).resolve()
    if root not in base.parents or not base.is_dir():
        raise AppError(404, "项目不存在")
    rel = relative.replace("\\", "/").lstrip("/")
    parts = [part for part in rel.split("/") if part and part != "."]
    if any(part == ".." or part in _BLOCKED_PARTS or part.startswith(".git") for part in parts):
        raise AppError(404, "文件不存在")
    target = base.joinpath(*parts).resolve() if parts else base
    if target != base and base not in target.parents:
        raise AppError(404, "文件不存在")
    if target.is_dir():
        for index_name in _INDEX_NAMES:
            candidate = target / index_name
            if candidate.is_file():
                return candidate
        raise AppError(404, "文件不存在")
    if not target.is_file():
        raise AppError(404, "文件不存在")
    return target


def _parse_project_path(path: str) -> tuple[str, str]:
    """从入口地址取出项目名和规范路径。"""
    raw = path.strip()
    parsed = urlparse(raw)
    pathname = parsed.path or raw
    if not pathname.startswith("/p/"):
        raise AppError(400, "只能为静态项目入口签发令牌")
    parts = [part for part in pathname.split("/") if part]
    if len(parts) < 2:
        raise AppError(400, "入口地址不完整")
    project = _safe_name(parts[1])
    clean = "/" + "/".join(parts)
    if pathname.endswith("/") and not clean.endswith("/"):
        clean += "/"
    return project, clean


def _ensure_project(project: str) -> None:
    """项目目录不存在时拒绝签发。"""
    root = Path(get_settings().project_root).resolve()
    target = (root / project).resolve()
    if root not in target.parents or not target.is_dir():
        raise AppError(404, "项目不存在")


def _sign(project: str, expires_at: int) -> str:
    """生成带过期时间的签名令牌。"""
    nonce = secrets.token_hex(8)
    return f"{project}.{expires_at}.{nonce}.{_signature(project, expires_at, nonce)}"


def _signature(project: str, expires_at: int, nonce: str) -> str:
    """计算令牌签名。"""
    secret = get_settings().session_secret.encode("utf-8")
    body = f"{project}.{expires_at}.{nonce}".encode("utf-8")
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def _format_expires_at(expires_at: int) -> str:
    """把令牌过期时间格式化成东八区可读时间。"""
    return datetime.fromtimestamp(expires_at, _SHARE_TZ).strftime("%Y-%m-%d %H:%M:%S")
