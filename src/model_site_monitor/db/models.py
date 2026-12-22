"""监测库表。字段说明写在 comment 中，供建表时保留中文含义。"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """声明式基类。"""


class AdminUser(Base):
    """监测系统管理员。"""

    __tablename__ = "admin_user"
    __table_args__ = {"comment": "模型站点监测管理员"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="主键")
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="登录账号")
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False, comment="口令 PBKDF2 摘要，十六进制")
    password_salt: Mapped[str] = mapped_column(String(64), nullable=False, comment="口令盐，十六进制")
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="admin", comment="角色：admin=管理员 user=普通用户")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="创建时间")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="最近登录时间")
    mcp_grants: Mapped[list["McpProjectGrant"]] = relationship(cascade="all, delete-orphan")


class WebApp(Base):
    """一个 Node、Go、Java 或 Python 的 Web 工程。"""

    __tablename__ = "web_app"
    __table_args__ = {"comment": "Node、Go、Java 或 Python Web 工程"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="主键")
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="项目目录名")
    runtime: Mapped[str] = mapped_column(String(16), nullable=False, comment="运行类型：node、go、java 或 python")
    root_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="项目目录绝对路径")
    command_json: Mapped[str] = mapped_column(String(1024), nullable=False, comment="启动参数 JSON 数组，不经过 shell")
    port: Mapped[int] = mapped_column(Integer, nullable=False, comment="本机监听端口，只绑定 127.0.0.1")
    health_path: Mapped[str] = mapped_column(String(255), nullable=False, default="/", comment="健康检查路径，以 / 开头")
    description: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="项目描述")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="stopped", comment="状态：running=运行中 failed=启动失败 stopped=已停止")
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="是否开放访问：0=已停止 1=开放")
    agent_md: Mapped[str] = mapped_column(String(16), nullable=False, default="", comment="AGENT.md 状态：present=已有 missing=缺失 no_repo=无仓库 unknown=未核对")
    agent_md_branch: Mapped[str] = mapped_column(String(255), nullable=False, default="", comment="核对 AGENT.md 时使用的分支")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="最近部署时间")
    mcp_grants: Mapped[list["McpProjectGrant"]] = relationship(cascade="all, delete-orphan")


class McpProjectGrant(Base):
    """普通用户的项目代理权限，删除账号或工程时同步清理。"""

    __tablename__ = "mcp_project_grant"
    user_id: Mapped[int] = mapped_column(ForeignKey("admin_user.id"), primary_key=True, comment="用户")
    app_id: Mapped[int] = mapped_column(ForeignKey("web_app.id"), primary_key=True, comment="Web 工程")


class Site(Base):
    """一个 Nginx 静态目录对应一个网站。"""

    __tablename__ = "site"
    __table_args__ = {"comment": "Nginx 静态站点"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="主键")
    name: Mapped[str] = mapped_column(String(255), nullable=False, comment="站点名称，默认取目录名")
    root_path: Mapped[str] = mapped_column(String(1024), unique=True, nullable=False, comment="站点根目录绝对路径")
    server_name: Mapped[str] = mapped_column(String(1024), nullable=False, default="", comment="Nginx server_name，多个用空格分隔")
    source: Mapped[str] = mapped_column(String(32), nullable=False, comment="发现来源：nginx 或 directory")
    file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="目录内文件数")
    model_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="模型文件数")
    total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, comment="文件总字节数")
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="是否开放访问：0=已停止 1=开放")
    agent_md: Mapped[str] = mapped_column(String(16), nullable=False, default="", comment="AGENT.md 状态：present=已有 missing=缺失 no_repo=无仓库 unknown=未核对")
    agent_md_branch: Mapped[str] = mapped_column(String(255), nullable=False, default="", comment="核对 AGENT.md 时使用的分支")
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="最近扫描时间")

    assets: Mapped[list["ModelAsset"]] = relationship(
        back_populates="site",
        cascade="all, delete-orphan",
    )


class ModelAsset(Base):
    """站点目录中的文件。模型文件由扩展名标记。"""

    __tablename__ = "model_asset"
    __table_args__ = (
        UniqueConstraint("site_id", "rel_path", name="uk_site_rel_path"),
        {"comment": "站点目录中的文件与模型"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="主键")
    site_id: Mapped[int] = mapped_column(ForeignKey("site.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属站点")
    rel_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="相对站点根目录的路径，使用 / 分隔")
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, comment="文件名")
    extension: Mapped[str] = mapped_column(String(32), nullable=False, default="", comment="小写扩展名，含点")
    is_model: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="是否模型文件：0=否 1=是")
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, comment="文件大小，字节")
    modified_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="文件修改时间")

    site: Mapped[Site] = relationship(back_populates="assets")


class McpToken(Base):
    """按用户签发的 MCP 接入令牌。只保存摘要。"""

    __tablename__ = "mcp_token"
    __table_args__ = {"comment": "用户 MCP 接入令牌"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="主键")
    user_id: Mapped[int] = mapped_column(ForeignKey("admin_user.id", ondelete="CASCADE"), unique=True, nullable=False, comment="所属用户")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="令牌 SHA-256 摘要，十六进制")
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False, comment="令牌前缀，用于展示，不含完整令牌")
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=1, comment="状态：0=已吊销 1=有效")
    locked: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="是否固定：0=可轮换或吊销 1=不可变更")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="签发时间")
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="最近一次调用时间")


class McpCallLog(Base):
    """用户调用 MCP 的监测记录。"""

    __tablename__ = "mcp_call_log"
    __table_args__ = {"comment": "MCP 调用监测记录"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="主键")
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True, comment="调用用户，鉴权失败时为空")
    username: Mapped[str] = mapped_column(String(64), nullable=False, default="", index=True, comment="调用账号，鉴权失败时为空")
    rpc_method: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="JSON-RPC 方法，例如 tools/call")
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="MCP 工具名，非工具调用时为空")
    project_name: Mapped[str] = mapped_column(String(100), nullable=False, default="", comment="请求中的项目名，没有则为空")
    http_status: Mapped[int] = mapped_column(Integer, nullable=False, default=0, comment="HTTP 状态码")
    result: Mapped[str] = mapped_column(String(16), nullable=False, default="", comment="结果：ok=成功 error=失败 unauthorized=未授权")
    message: Mapped[str] = mapped_column(String(255), nullable=False, default="", comment="结果说明，不含令牌和压缩包内容")
    client_ip: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="调用方 IP")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True, comment="调用时间")
