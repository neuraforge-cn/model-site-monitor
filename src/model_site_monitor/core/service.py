"""扫描、上传、删除的业务逻辑。"""

import hashlib
import hmac
import secrets
from datetime import datetime
from pathlib import Path

from loguru import logger
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from model_site_monitor.config.settings import Settings, get_settings
from model_site_monitor.core.scanner import MODEL_EXTENSIONS, DiscoveredSite, SiteScan, resolve_inside, scan_sites
from model_site_monitor.db.models import AdminUser, ModelAsset, Site
from model_site_monitor.db.session import session_scope


class AppError(Exception):
    """可返回给调用方的业务错误。"""

    def __init__(self, status_code: int, message: str) -> None:
        """记录 HTTP 状态和提示文案。"""
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def ensure_admin(settings: Settings) -> None:
    """保证至少有一个管理员。已有账号时不覆盖口令。"""
    with session_scope() as session:
        # 只在空库时写入初始账号，避免每次重启把口令改回去
        exists = session.scalar(select(func.count()).select_from(AdminUser))
        if exists:
            return
        salt = secrets.token_bytes(16)
        user = AdminUser(
            username=settings.admin_username,
            password_salt=salt.hex(),
            password_hash=_hash_password(settings.admin_password, salt),
            role="admin",
            created_at=datetime.now(),
        )
        session.add(user)
        logger.info("已创建管理员账号 username={}", settings.admin_username)


def authenticate(username: str, password: str) -> bool:
    """校验登录口令。

    输入：账号和明文口令。
    输出：匹配返回 True。
    """
    with session_scope() as session:
        user = session.scalar(select(AdminUser).where(AdminUser.username == username))
        if user is None:
            return False
        salt = bytes.fromhex(user.password_salt)
        expected = user.password_hash
        actual = _hash_password(password, salt)
        if not hmac.compare_digest(expected, actual):
            return False
        user.last_login_at = datetime.now()
        return True


def run_scan(settings: Settings | None = None) -> int:
    """扫描全部站点并刷新数据库。

    输出：本次识别到的站点数量。
    异常：数据库写入失败时抛出，由接口层记录。
    """
    current = settings or get_settings()
    scans = scan_sites(current)
    with session_scope() as session:
        # 按目录路径对齐站点，并删掉已经不存在的目录
        seen_paths: set[str] = set()
        for item in scans:
            _save_scan(session, item)
            seen_paths.add(item.site.root_path)
        stale = session.scalars(select(Site)).all()
        for site in stale:
            if site.root_path not in seen_paths:
                session.delete(site)
    logger.info("扫描完成 site_count={}", len(scans))
    return len(scans)


def list_sites(enabled_only: bool = False) -> list[Site]:
    """返回站点，按名称排序。enabled_only 为真时只返回仍开放访问的站点。"""
    with session_scope() as session:
        query = select(Site).order_by(Site.name)
        if enabled_only:
            query = query.where(Site.enabled == 1)
        sites = session.scalars(query).all()
        session.expunge_all()
        return list(sites)


def get_site(site_id: int) -> Site:
    """按主键取站点。不存在时抛出 AppError。"""
    with session_scope() as session:
        site = session.get(Site, site_id)
        if site is None:
            raise AppError(404, "站点不存在")
        session.expunge(site)
        return site


def set_site_enabled(site_id: int, enabled: bool) -> Site:
    """停止或启动静态站点。停止后监测站关闭对应 /p/ 入口。"""
    with session_scope() as session:
        site = session.get(Site, site_id)
        if site is None:
            raise AppError(404, "站点不存在")
        site.enabled = 1 if enabled else 0
        session.flush()
        session.expunge(site)
        logger.info("静态站点访问开关 site_id={} enabled={}", site_id, site.enabled)
        return site


def enable_site_by_name(name: str) -> None:
    """重新部署后恢复静态站点访问。记录不存在时忽略。"""
    with session_scope() as session:
        site = session.scalar(select(Site).where(Site.name == name))
        if site is not None:
            site.enabled = 1


def require_site_open(name: str) -> None:
    """静态站点已停止时拒绝访问。尚未入库的目录仍按开放处理。"""
    with session_scope() as session:
        site = session.scalar(select(Site).where(Site.name == name))
        if site is not None and not site.enabled:
            raise AppError(503, "服务已停止")


def list_site_assets(
    site_id: int,
    keyword: str,
    model_only: bool,
    page: int,
    page_size: int,
) -> tuple[int, list[ModelAsset]]:
    """分页查询一个站点下的文件。

    输出：总数和当前页记录。
    """
    get_site(site_id)
    with session_scope() as session:
        # 关键字匹配相对路径，模型开关只保留模型扩展名
        filters = [ModelAsset.site_id == site_id]
        if model_only:
            filters.append(ModelAsset.is_model == 1)
        if keyword.strip():
            filters.append(ModelAsset.rel_path.contains(keyword.strip()))
        total = session.scalar(select(func.count()).select_from(ModelAsset).where(*filters)) or 0
        offset = (page - 1) * page_size
        rows = session.scalars(
            select(ModelAsset)
            .where(*filters)
            .order_by(ModelAsset.is_model.desc(), ModelAsset.rel_path)
            .offset(offset)
            .limit(page_size)
        ).all()
        session.expunge_all()
        return int(total), list(rows)


def save_upload(site_id: int, filename: str, chunks) -> str:
    """把上传的模型文件保存到站点的 models 目录。

    输入：站点主键、原始文件名、按块产出字节的迭代器。
    输出：保存后的相对路径。
    异常：类型不符、超过大小或写盘失败时抛出 AppError。
    """
    settings = get_settings()
    site = get_site(site_id)
    extension = Path(filename).suffix.lower()
    if extension not in MODEL_EXTENSIONS:
        raise AppError(400, "只允许上传模型文件")
    # 固定落到站点内的 models 目录，文件名只取最后一段
    try:
        target = resolve_inside(Path(site.root_path), f"models/{Path(filename).name}")
    except ValueError as exc:
        raise AppError(400, str(exc)) from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    written = _write_chunks(target, chunks, settings.upload_max_bytes)
    logger.info("已保存模型 site_id={} path={} bytes={}", site_id, target, written)
    run_scan(settings)
    return target.relative_to(Path(site.root_path).resolve()).as_posix()


def delete_asset(site_id: int, rel_path: str) -> None:
    """删除站点目录中的一个文件，不能删除目录。"""
    site = get_site(site_id)
    try:
        target = resolve_inside(Path(site.root_path), rel_path)
    except ValueError as exc:
        raise AppError(400, str(exc)) from exc
    if not target.is_file():
        raise AppError(404, "文件不存在")
    try:
        target.unlink()
    except OSError as exc:
        logger.error("删除文件失败 path={} error={}", target, exc)
        raise AppError(500, "删除文件失败") from exc
    run_scan(get_settings())


def _write_chunks(target: Path, chunks, limit: int) -> int:
    """按块写入文件，超过上限时删除半成品并报错。"""
    written = 0
    try:
        with target.open("wb") as handle:
            for chunk in chunks:
                written += len(chunk)
                if written > limit:
                    raise AppError(400, "文件超过上传大小限制")
                handle.write(chunk)
    except AppError:
        target.unlink(missing_ok=True)
        raise
    except OSError as exc:
        target.unlink(missing_ok=True)
        logger.error("保存上传文件失败 path={} error={}", target, exc)
        raise AppError(500, "保存文件失败") from exc
    return written


def _save_scan(session: Session, item: SiteScan) -> None:
    """用一次扫描结果覆盖该站点的文件记录。"""
    site = session.scalar(select(Site).where(Site.root_path == item.site.root_path))
    if site is None:
        site = Site(
            root_path=item.site.root_path,
            name=item.site.name,
            server_name="",
            source=item.site.source,
            file_count=0,
            model_count=0,
            total_bytes=0,
            enabled=1,
        )
        session.add(site)
        session.flush()
    _fill_site(site, item.site, item.assets)
    session.execute(delete(ModelAsset).where(ModelAsset.site_id == site.id))
    for asset in item.assets:
        session.add(
            ModelAsset(
                site_id=site.id,
                rel_path=asset.rel_path,
                file_name=asset.file_name,
                extension=asset.extension,
                is_model=asset.is_model,
                size_bytes=asset.size_bytes,
                modified_at=asset.modified_at,
            )
        )


def _fill_site(site: Site, discovered: DiscoveredSite, assets) -> None:
    """把发现信息和汇总数字写回站点行。"""
    site.name = discovered.name
    site.server_name = discovered.server_name
    site.source = discovered.source
    site.file_count = len(assets)
    site.model_count = sum(asset.is_model for asset in assets)
    site.total_bytes = sum(asset.size_bytes for asset in assets)
    site.scanned_at = datetime.now()


def _hash_password(password: str, salt: bytes) -> str:
    """计算口令摘要。"""
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
    return digest.hex()
