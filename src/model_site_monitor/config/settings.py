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
    app_root: str = Field(default="/www/wwwroot/apps", description="Node、Go、Java 和 Python 工程目录，不对外直接暴露文件")
    node_bin: str = Field(default="node", description="Node 可执行文件，填命令名或绝对路径")
    java_bin: str = Field(default="java", description="Java 可执行文件，填命令名或绝对路径")
    python_bin: str = Field(default="python3", description="Python 可执行文件，填命令名或绝对路径，需 3.9 及以上")
    app_user: str = Field(default="siteapp", description="Web 工程的运行用户")
    nginx_bin: str = Field(default="/www/server/nginx/sbin/nginx", description="Nginx 可执行文件")
    nginx_app_conf: str = Field(
        default="/www/server/nginx/conf/site-apps.conf",
        description="Web 工程反代片段，由程序整文件生成",
    )
    app_port_start: int = Field(default=18080, ge=1024, le=65535, description="Web 工程本机端口起始")
    app_port_end: int = Field(default=18179, ge=1024, le=65535, description="Web 工程本机端口结束")
    app_unpack_max_bytes: int = Field(default=83886080, ge=1, description="Web 工程解压后上限，字节")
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
    access_token_ttl_seconds: int = Field(default=7200, ge=60, le=604800, description="静态项目和 Web 服务访问令牌默认有效期，秒")
    service_check_token: str = Field(default="", description="开发自检固定令牌，可打开全部 /p/ 和 /s/ 服务；空则关闭")
    upload_max_bytes: int = Field(default=524288000, ge=1, description="单个项目压缩包上限，字节")
    mcp_token: str = Field(default="", description="原全局 MCP 令牌，启动时固定签发给管理员，不可变更")
    mcp_max_body_bytes: int = Field(default=134217728, ge=1024, description="MCP 请求体上限，字节")
    github_token: str = Field(default="", description="推送到 GitHub 组织的令牌，只从环境变量读取")
    github_org: str = Field(default="neuraforge-cn", description="MCP 发布的目标组织")
    github_author_name: str = Field(default="范江奇", description="MCP 提交使用的作者名，不改全局 Git 配置")
    github_author_email: str = Field(
        default="fanjiangqi@cmict.chinamobile.com",
        description="MCP 提交使用的作者邮箱，不改全局 Git 配置",
    )
    mysql_local_host: str = Field(default="127.0.0.1", description="线上服务连接 MySQL 的主机")
    mysql_local_port: int = Field(default=43306, ge=1, le=65535, description="线上服务连接 MySQL 的端口")
    mysql_remote_host: str = Field(default="8.145.62.249", description="远程连接 MySQL 的主机")
    mysql_remote_port: int = Field(default=43306, ge=1, le=65535, description="远程连接 MySQL 的端口")
    mysql_username: str = Field(default="root", description="MySQL 用户名")
    mysql_password: str = Field(default="", description="MySQL 密码，只从环境变量读取")
    redis_local_host: str = Field(default="127.0.0.1", description="线上服务连接 Redis 的主机")
    redis_local_port: int = Field(default=46379, ge=1, le=65535, description="线上服务连接 Redis 的端口")
    redis_remote_host: str = Field(default="8.145.62.249", description="远程连接 Redis 的主机")
    redis_remote_port: int = Field(default=46379, ge=1, le=65535, description="远程连接 Redis 的端口")
    redis_password: str = Field(default="", description="Redis 密码，只从环境变量读取")

    @property
    def database_path(self) -> Path:
        """SQLite 文件路径。"""
        return Path(self.data_dir) / "monitor.db"


@lru_cache
def get_settings() -> Settings:
    """返回进程内唯一配置对象。"""
    return Settings()
