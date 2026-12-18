"""运行配置。敏感项只从环境变量或 ENV_FILE 读取。"""

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _env_file() -> str | None:
    """返回实际存在的环境文件路径。

    输入：环境变量 ENV_FILE，缺省为当前目录 .env。
    输出：文件路径；文件不存在时返回 None，改由进程环境变量提供配置。
    """
    # 部署时通过 ENV_FILE 指向 .env.prod，本地默认 .env
    configured = os.environ.get("ENV_FILE", ".env")
    if Path(configured).is_file():
        return configured
    return None


class Settings(BaseSettings):
    """监测服务配置。"""

    model_config = SettingsConfigDict(
        env_file=_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    project_root: str = Field(default="/www/wwwroot/projects", description="Nginx 静态根目录，一级子目录是一个项目")
    project_public_base: str = Field(
        default="http://8.145.62.249:9410/p",
        description="项目对外访问前缀，后面拼接项目目录名",
    )
    www_root: str = Field(default="/www/wwwroot", description="宝塔网站根目录")
    nginx_vhost_dir: str = Field(
        default="/www/server/panel/vhost/nginx",
        description="宝塔 Nginx 站点配置目录",
    )
    data_dir: str = Field(default="data", description="SQLite 与日志目录")
    session_secret: str = Field(min_length=16, description="登录会话签名密钥")
    admin_username: str = Field(default="admin", min_length=1, description="管理员账号")
    admin_password: str = Field(min_length=8, description="管理员初始口令")
    scan_interval_seconds: int = Field(default=5, ge=5, le=86400, description="定时扫描间隔秒")
    upload_max_bytes: int = Field(default=524288000, ge=1, description="单个项目压缩包上限，字节")
    mcp_token: str = Field(default="", description="MCP 接入令牌，请求头 Authorization: Bearer")
    mcp_max_body_bytes: int = Field(default=134217728, ge=1024, description="MCP 请求体上限，字节")

    @property
    def database_path(self) -> Path:
        """SQLite 文件路径。"""
        return Path(self.data_dir) / "monitor.db"


@lru_cache
def get_settings() -> Settings:
    """返回进程内唯一配置对象。"""
    return Settings()
