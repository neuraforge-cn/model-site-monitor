"""通过 MCP 发布监测服务自身。不覆盖口令、数据库和虚拟环境。"""

import shutil
import subprocess
import threading
import time
from pathlib import Path

from loguru import logger

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.auth import ROLE_ADMIN
from model_site_monitor.core.deploy import _extract_zip
from model_site_monitor.core.mcp_context import current_mcp_user
from model_site_monitor.core.service import AppError

_publish_lock = threading.Lock()
_SERVICE = "model-site-monitor"
_KEEP_NAMES = {".env", ".env.prod", ".venv", "data"}
_ALLOWED_TOP = {"src", "requirements.txt", "deploy"}


def publish_monitor_archive(package_path: Path, note: str = "") -> dict[str, object]:
    """解压监测服务压缩包，替换程序文件，并在返回后重启服务。

    输入：zip 路径、本次发布说明。
    输出：安装目录、是否更新依赖、重启状态。
    异常：非管理员、压缩包不合法或替换失败时抛出 AppError。
    """
    _require_admin()
    with _publish_lock:
        root = _monitor_root()
        settings = get_settings()
        staging = Path(settings.data_dir) / "monitor-staging"
        backup = Path(settings.data_dir) / "monitor-backup"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)
        try:
            _extract_zip(package_path, staging, settings.upload_max_bytes)
            _validate_package(staging)
            requirements_changed = _requirements_changed(root, staging)
            _backup_current(root, backup)
            try:
                _replace_files(root, staging)
                if requirements_changed:
                    _install_requirements(root)
            except Exception:
                _restore_backup(root, backup)
                raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        _schedule_restart()
        logger.info("监测服务已写入，等待重启 note={}", (note or "")[:80])
        return {
            "root_path": str(root),
            "requirements_changed": requirements_changed,
            "restart": "scheduled",
            "note": (note or "").strip(),
        }


def _require_admin() -> None:
    """只有管理员 MCP 令牌可以发布监测服务。"""
    user = current_mcp_user.get()
    if user is None or str(user.get("role") or "") != ROLE_ADMIN:
        raise AppError(403, "只有管理员可以发布监测服务")


def _monitor_root() -> Path:
    """返回监测服务安装目录。"""
    return Path(__file__).resolve().parents[3]


def _validate_package(staging: Path) -> None:
    """确认压缩包是监测服务源码，且不含口令或数据库。"""
    names = {path.name for path in staging.iterdir()}
    if not names or not names.issubset(_ALLOWED_TOP):
        raise AppError(400, "监测服务压缩包只能包含 src、requirements.txt 和 deploy")
    main_file = staging / "src" / "model_site_monitor" / "main.py"
    proxy_file = staging / "src" / "model_site_monitor" / "api" / "proxy.py"
    if not main_file.is_file() or not proxy_file.is_file():
        raise AppError(400, "压缩包不是监测服务源码")
    for blocked in _KEEP_NAMES:
        if (staging / blocked).exists():
            raise AppError(400, "压缩包不能包含口令、数据库或虚拟环境")


def _requirements_changed(root: Path, staging: Path) -> bool:
    """比较依赖文件是否变化。"""
    incoming = staging / "requirements.txt"
    current = root / "requirements.txt"
    if not incoming.is_file():
        return False
    if not current.is_file():
        return True
    return incoming.read_bytes() != current.read_bytes()


def _backup_current(root: Path, backup: Path) -> None:
    """备份当前程序文件，失败时用来恢复。"""
    if backup.exists():
        shutil.rmtree(backup)
    backup.mkdir(parents=True)
    for name in _ALLOWED_TOP:
        source = root / name
        if source.is_dir():
            shutil.copytree(source, backup / name)
        elif source.is_file():
            shutil.copy2(source, backup / name)


def _replace_files(root: Path, staging: Path) -> None:
    """用压缩包内容覆盖程序文件，保留口令和数据目录。"""
    for name in _ALLOWED_TOP:
        source = staging / name
        target = root / name
        if not source.exists():
            continue
        if target.exists():
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)


def _restore_backup(root: Path, backup: Path) -> None:
    """发布失败时恢复上一版程序文件。"""
    if not backup.exists():
        return
    for name in _ALLOWED_TOP:
        source = backup / name
        target = root / name
        if target.exists():
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        if source.is_dir():
            shutil.copytree(source, target)
        elif source.is_file():
            shutil.copy2(source, target)


def _install_requirements(root: Path) -> None:
    """依赖变化时安装到现有虚拟环境。"""
    pip = root / ".venv" / "bin" / "pip"
    requirements = root / "requirements.txt"
    if not pip.is_file() or not requirements.is_file():
        raise AppError(500, "虚拟环境或依赖文件不存在")
    completed = subprocess.run(
        [str(pip), "install", "-r", str(requirements)],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if completed.returncode != 0:
        raise AppError(500, "安装依赖失败")


def _schedule_restart() -> None:
    """先让本次 MCP 响应返回，再重启监测服务。"""
    thread = threading.Thread(target=_restart_service, name="monitor-publish-restart", daemon=True)
    thread.start()


def _restart_service() -> None:
    """重启监测服务。普通 restart 卡住时改为强制拉起。"""
    time.sleep(1.5)
    restarted = subprocess.run(
        ["systemctl", "restart", _SERVICE],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if restarted.returncode == 0:
        return
    subprocess.run(["systemctl", "kill", "-s", "SIGKILL", _SERVICE], capture_output=True, timeout=10, check=False)
    subprocess.run(["systemctl", "reset-failed", _SERVICE], capture_output=True, timeout=10, check=False)
    subprocess.run(["systemctl", "start", _SERVICE], capture_output=True, timeout=20, check=False)
