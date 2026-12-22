"""读取线上服务和远程访问使用的中间件配置。"""

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.service import AppError


def get_middleware_config() -> dict[str, object]:
    """返回 MySQL 和 Redis 的本机地址、远程地址和鉴权信息。

    输入：无，配置来自环境变量。
    输出：mysql、redis 两组连接信息。
    异常：密码未配置时抛出 AppError。
    """
    settings = get_settings()
    # 查询结果包含口令，缺配置时直接拒绝，避免返回空密码
    if not settings.mysql_password.strip() or not settings.redis_password.strip():
        raise AppError(500, "中间件口令未配置")
    return {
        "mysql": {
            "local_host": settings.mysql_local_host,
            "local_port": settings.mysql_local_port,
            "local_address": f"{settings.mysql_local_host}:{settings.mysql_local_port}",
            "remote_host": settings.mysql_remote_host,
            "remote_port": settings.mysql_remote_port,
            "remote_address": f"{settings.mysql_remote_host}:{settings.mysql_remote_port}",
            "username": settings.mysql_username,
            "password": settings.mysql_password,
        },
        "redis": {
            "local_host": settings.redis_local_host,
            "local_port": settings.redis_local_port,
            "local_address": f"{settings.redis_local_host}:{settings.redis_local_port}",
            "remote_host": settings.redis_remote_host,
            "remote_port": settings.redis_remote_port,
            "remote_address": f"{settings.redis_remote_host}:{settings.redis_remote_port}",
            "password": settings.redis_password,
        },
    }
