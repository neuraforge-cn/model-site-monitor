"""当前 MCP 调用者。发布监测服务时用来确认管理员身份。"""

from contextvars import ContextVar

current_mcp_user: ContextVar[dict[str, object] | None] = ContextVar("current_mcp_user", default=None)
