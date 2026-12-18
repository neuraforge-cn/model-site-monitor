"""SQLite 会话。"""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from model_site_monitor.config.settings import get_settings
from model_site_monitor.db.models import Base

_engine = None
_session_factory = None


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
