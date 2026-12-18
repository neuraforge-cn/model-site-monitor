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
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="创建时间")


class WebApp(Base):
    """一个 Node 或 Go 的 Web 工程。"""

    __tablename__ = "web_app"
    __table_args__ = {"comment": "Node 或 Go Web 工程"}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, comment="主键")
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="项目目录名")
    runtime: Mapped[str] = mapped_column(String(16), nullable=False, comment="运行类型：node 或 go")
    root_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="项目目录绝对路径")
    command_json: Mapped[str] = mapped_column(String(1024), nullable=False, comment="启动参数 JSON 数组，不经过 shell")
    port: Mapped[int] = mapped_column(Integer, nullable=False, comment="本机监听端口，只绑定 127.0.0.1")
    health_path: Mapped[str] = mapped_column(String(255), nullable=False, default="/", comment="健康检查路径，以 / 开头")
    description: Mapped[str] = mapped_column(String(200), nullable=False, default="", comment="项目描述")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="stopped", comment="状态：running=运行中 failed=启动失败 stopped=已停止")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="最近部署时间")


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
