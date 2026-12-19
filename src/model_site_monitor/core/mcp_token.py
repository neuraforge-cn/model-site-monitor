"""按用户签发、校验 MCP 令牌，并记录调用。"""

import hashlib
import json
import secrets
from datetime import datetime

from sqlalchemy import func, select

from model_site_monitor.config.settings import Settings
from model_site_monitor.core.service import AppError
from model_site_monitor.db.models import AdminUser, McpCallLog, McpToken
from model_site_monitor.db.session import session_scope

_TOKEN_PREFIX = "msm_"


def list_user_tokens(username: str = "") -> list[dict[str, object]]:
    """列出用户及其 MCP 令牌状态。不返回完整令牌。传入账号时只返回该用户。"""
    with session_scope() as session:
        query = select(AdminUser).order_by(AdminUser.id)
        if username.strip():
            query = query.where(AdminUser.username == username.strip())
        users = session.scalars(query).all()
        tokens = {item.user_id: item for item in session.scalars(select(McpToken)).all()}
        rows = []
        for user in users:
            token = tokens.get(user.id)
            rows.append(
                {
                    "user_id": user.id,
                    "username": user.username,
                    "role": user.role,
                    "issued": bool(token and token.status == 1),
                    "locked": bool(token and token.status == 1 and token.locked == 1),
                    "token_prefix": token.token_prefix if token and token.status == 1 else "",
                    "created_at": token.created_at if token and token.status == 1 else None,
                    "last_used_at": token.last_used_at if token and token.status == 1 else None,
                }
            )
        return rows


def bind_legacy_admin_token(settings: Settings) -> None:
    """把原来的全局 MCP 令牌固定签发给管理员，之后不允许变更。"""
    plain = settings.mcp_token.strip()
    if not plain:
        return
    now = datetime.now()
    with session_scope() as session:
        user = session.scalar(select(AdminUser).where(AdminUser.username == settings.admin_username))
        if user is None:
            return
        token = session.scalar(select(McpToken).where(McpToken.user_id == user.id))
        digest = _hash_token(plain)
        prefix = plain[:10]
        if token is None:
            session.add(
                McpToken(
                    user_id=user.id,
                    token_hash=digest,
                    token_prefix=prefix,
                    status=1,
                    locked=1,
                    created_at=now,
                    last_used_at=None,
                )
            )
            return
        token.token_hash = digest
        token.token_prefix = prefix
        token.status = 1
        token.locked = 1


def issue_user_token(user_id: int) -> dict[str, object]:
    """为指定用户签发或轮换 MCP 令牌。完整令牌只在本次返回。"""
    plain = _TOKEN_PREFIX + secrets.token_urlsafe(32)
    now = datetime.now()
    with session_scope() as session:
        user = session.get(AdminUser, user_id)
        if user is None:
            raise AppError(404, "用户不存在")
        token = session.scalar(select(McpToken).where(McpToken.user_id == user_id))
        if token is not None and token.locked == 1:
            raise AppError(400, "该用户的 MCP 令牌不允许变更")
        if token is None:
            token = McpToken(
                user_id=user_id,
                token_hash=_hash_token(plain),
                token_prefix=plain[:10],
                status=1,
                created_at=now,
                last_used_at=None,
            )
            session.add(token)
        else:
            token.token_hash = _hash_token(plain)
            token.token_prefix = plain[:10]
            token.status = 1
            token.locked = 0
            token.created_at = now
            token.last_used_at = None
        session.flush()
        return {
            "user_id": user.id,
            "username": user.username,
            "token": plain,
            "token_prefix": token.token_prefix,
            "created_at": token.created_at,
        }


def revoke_user_token(user_id: int) -> None:
    """吊销指定用户的 MCP 令牌。"""
    with session_scope() as session:
        user = session.get(AdminUser, user_id)
        if user is None:
            raise AppError(404, "用户不存在")
        token = session.scalar(select(McpToken).where(McpToken.user_id == user_id))
        if token is None or token.status != 1:
            raise AppError(400, "该用户还没有有效的 MCP 令牌")
        if token.locked == 1:
            raise AppError(400, "该用户的 MCP 令牌不允许变更")
        token.status = 0


def authenticate_mcp_token(authorization: str) -> dict[str, object] | None:
    """校验 Bearer 令牌并返回对应用户。无效时返回 None。"""
    plain = _bearer_token(authorization)
    if not plain:
        return None
    digest = _hash_token(plain)
    with session_scope() as session:
        token = session.scalar(select(McpToken).where(McpToken.token_hash == digest, McpToken.status == 1))
        if token is None:
            return None
        user = session.get(AdminUser, token.user_id)
        if user is None:
            return None
        token.last_used_at = datetime.now()
        return {"user_id": user.id, "username": user.username, "role": user.role}


def record_mcp_call(
    *,
    user_id: int | None,
    username: str,
    rpc_method: str,
    tool_name: str,
    project_name: str,
    http_status: int,
    result: str,
    message: str,
    client_ip: str,
) -> None:
    """写入一条 MCP 调用记录。记录失败不影响本次调用。"""
    try:
        with session_scope() as session:
            session.add(
                McpCallLog(
                    user_id=user_id,
                    username=username[:64],
                    rpc_method=rpc_method[:64],
                    tool_name=tool_name[:64],
                    project_name=project_name[:100],
                    http_status=http_status,
                    result=result[:16],
                    message=message[:255],
                    client_ip=client_ip[:64],
                    created_at=datetime.now(),
                )
            )
    except Exception:
        return


def list_mcp_logs(
    username: str,
    page: int,
    page_size: int,
    *,
    exact_username: str = "",
    result: str = "",
    unauthorized: bool = False,
) -> tuple[int, list[dict[str, object]]]:
    """分页查询 MCP 调用记录。exact_username 有值时只返回该账号。"""
    with session_scope() as session:
        filters = []
        if unauthorized:
            filters.append(McpCallLog.username == "")
        elif exact_username.strip():
            filters.append(McpCallLog.username == exact_username.strip())
        elif username.strip():
            filters.append(McpCallLog.username.contains(username.strip()))
        if result.strip():
            filters.append(McpCallLog.result == result.strip())
        count_stmt = select(func.count()).select_from(McpCallLog)
        query = select(McpCallLog).order_by(McpCallLog.id.desc())
        if filters:
            count_stmt = count_stmt.where(*filters)
            query = query.where(*filters)
        total = session.scalar(count_stmt) or 0
        rows = session.scalars(query.offset((page - 1) * page_size).limit(page_size)).all()
        return int(total), [
            {
                "id": item.id,
                "user_id": item.user_id,
                "username": item.username,
                "rpc_method": item.rpc_method,
                "tool_name": item.tool_name,
                "project_name": item.project_name,
                "http_status": item.http_status,
                "result": item.result,
                "message": item.message,
                "client_ip": item.client_ip,
                "created_at": item.created_at,
            }
            for item in rows
        ]


def parse_mcp_body(body: bytes) -> tuple[str, str, str]:
    """从 MCP 请求体取出方法、工具名和项目名。解析失败时返回空值。"""
    if not body:
        return "", "", ""
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "", "", ""
    if isinstance(payload, list):
        payload = payload[0] if payload else {}
    if not isinstance(payload, dict):
        return "", "", ""
    method = str(payload.get("method") or "")
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    tool_name = str(params.get("name") or "") if method == "tools/call" else ""
    arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
    project_name = str(arguments.get("project_name") or "")
    return method, tool_name, project_name


def _hash_token(token: str) -> str:
    """计算令牌摘要。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _bearer_token(authorization: str) -> str:
    """从 Authorization 头取出 Bearer 令牌。"""
    text = authorization.strip()
    if not text.lower().startswith("bearer "):
        return ""
    return text[7:].strip()
