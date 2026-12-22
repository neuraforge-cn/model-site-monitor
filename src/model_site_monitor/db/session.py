"""SQLite 会话。"""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from model_site_monitor.config.settings import get_settings
from model_site_monitor.db.models import Base

_engine = None
_session_factory = None


def _ensure_user_role(engine) -> None:
    """已有账号表补上角色字段。旧账号默认视为管理员。"""
    with engine.begin() as connection:
        columns = connection.execute(text("PRAGMA table_info(admin_user)")).fetchall()
        names = {row[1] for row in columns}
        if "role" not in names:
            connection.execute(text("ALTER TABLE admin_user ADD COLUMN role VARCHAR(16) NOT NULL DEFAULT 'admin'"))
        if "last_login_at" not in names:
            connection.execute(text("ALTER TABLE admin_user ADD COLUMN last_login_at DATETIME"))


def _ensure_mcp_token_locked(engine) -> None:
    """已有令牌表补上是否固定字段。"""
    with engine.begin() as connection:
        tables = {row[0] for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
        if "mcp_token" not in tables:
            return
        columns = connection.execute(text("PRAGMA table_info(mcp_token)")).fetchall()
        names = {row[1] for row in columns}
        if "locked" not in names:
            connection.execute(text("ALTER TABLE mcp_token ADD COLUMN locked INTEGER NOT NULL DEFAULT 0"))


def _ensure_site_enabled(engine) -> None:
    """已有站点表补上是否开放字段。旧站点默认开放。"""
    with engine.begin() as connection:
        tables = {row[0] for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
        if "site" not in tables:
            return
        columns = connection.execute(text("PRAGMA table_info(site)")).fetchall()
        names = {row[1] for row in columns}
        if "enabled" not in names:
            connection.execute(text("ALTER TABLE site ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1"))


def _ensure_agent_md(engine) -> None:
    """已有站点表和 Web 工程表补上 AGENT.md 状态字段。"""
    with engine.begin() as connection:
        tables = {row[0] for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
        for table in ("site", "web_app"):
            if table not in tables:
                continue
            columns = connection.execute(text(f"PRAGMA table_info({table})")).fetchall()
            names = {row[1] for row in columns}
            if "agent_md" not in names:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN agent_md VARCHAR(16) NOT NULL DEFAULT ''"))
            if "agent_md_branch" not in names:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN agent_md_branch VARCHAR(255) NOT NULL DEFAULT ''"))


def _ensure_web_enabled(engine) -> None:
    """已有 Web 工程表补上是否开放字段。旧工程默认开放。"""
    with engine.begin() as connection:
        tables = {row[0] for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
        if "web_app" not in tables:
            return
        columns = connection.execute(text("PRAGMA table_info(web_app)")).fetchall()
        names = {row[1] for row in columns}
        if "enabled" not in names:
            connection.execute(text("ALTER TABLE web_app ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1"))


def init_db() -> None:
    """创建数据目录和表。

    输出：无。数据目录不存在时会创建。
    异常：目录或数据库文件无法写入时由调用方记录日志。
    """
    global _engine, _session_factory
    # 数据目录与 SQLite 文件放在配置指定位置
    settings = get_settings()
    data_dir = settings.database_path.parent
    data_dir.mkdir(parents=True, exist_ok=True)
    _engine = create_engine(
        f"sqlite:///{settings.database_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(_engine)
    _ensure_user_role(_engine)
    _ensure_mcp_token_locked(_engine)
    _ensure_site_enabled(_engine)
    _ensure_web_enabled(_engine)
    _ensure_agent_md(_engine)
    _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """提供一次提交或回滚的数据库会话。

    输出：SQLAlchemy Session。
    异常：业务异常会回滚后原样抛出。
    """
    if _session_factory is None:
        init_db()
    # 正常结束才提交，避免半截扫描写入
    session = _session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
