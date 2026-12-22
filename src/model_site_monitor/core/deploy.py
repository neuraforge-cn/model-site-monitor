"""把上传的项目压缩包部署到固定静态根目录。"""

import shutil
import threading
import zipfile
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.description import (
    project_description,
    project_published_at,
    remember_description,
    remember_published_at,
)
from model_site_monitor.core.entries import project_entries
from model_site_monitor.core.agent_status import refresh_agent_doc_after_publish
from model_site_monitor.core.github_publish import (
    ensure_git_args_when_known,
    publish_mcp_project,
    read_publish_git,
)
from model_site_monitor.core.service import AppError, enable_site_by_name, get_site, run_scan
from model_site_monitor.core.upload_cleanup import drop_upload_artifacts

_deploy_lock = threading.Lock()


@dataclass(frozen=True)
class DeployResult:
    """一次静态项目部署的结果。"""

    action: str
    project_name: str
    public_url: str
    root_path: str
    description: str
    entries: tuple[tuple[str, str], ...]
    github_url: str = ""
    git_url: str = ""
    branch: str = ""


def list_static_projects() -> list[dict[str, object]]:
    """列出静态根目录下的一级项目。

    输出：项目名、对外入口和目录路径。隐藏目录不返回。
    """
    settings = get_settings()
    root = Path(settings.project_root)
    public_base = settings.project_public_base.rstrip("/")
    if not root.is_dir():
        return []
    rows: list[dict[str, object]] = []
    for child in sorted(root.iterdir(), key=lambda item: item.name):
        if not child.is_dir() or child.name.startswith("."):
            continue
        public_url = f"{public_base}/{child.name}/"
        rows.append(
            {
                "project_name": child.name,
                "description": project_description(child),
                "public_url": public_url,
                "entries": project_entries(child, public_url),
                "root_path": str(child.resolve()),
                "published_at": project_published_at(child),
                **read_publish_git(child),
            }
        )
    return rows


def deploy_static_archive(
    project_name: str,
    package_path: Path,
    description: str = "",
    note: str = "",
    branch: str = "",
    git_url: str = "",
) -> DeployResult:
    """按目录名部署静态项目。目录不存在为新增，已存在为更新。

    输入：项目目录名、已落盘的 zip 路径、显式描述、自然语言说明、分支、Git 地址。
    输出：新增或更新、对外入口、项目描述，以及本次使用的 Git 地址和分支。
    异常：名称不合法、包损坏或超出大小时抛出 AppError。
    """
    with _deploy_lock:
        settings = get_settings()
        name = _safe_name(project_name)
        root = Path(settings.project_root).resolve()
        root.mkdir(parents=True, exist_ok=True)
        target = (root / name).resolve()
        if root not in target.parents:
            raise AppError(400, "项目名称不合法")
        if target.exists() and not target.is_dir():
            raise AppError(400, "同名路径不是目录")
        action = "update" if target.is_dir() else "create"
        saved = read_publish_git(target) if target.is_dir() else {"git_url": "", "github_url": "", "branch": ""}
        branch, git_url = ensure_git_args_when_known(saved, branch, git_url)
        deploy_project(name, package_path, overwrite=True)
        summary = remember_description(target, description, note)
        remember_published_at(name)
        published = publish_mcp_project(target, name, action, summary, note, branch, git_url)
        refresh_agent_doc_after_publish(name, published["branch"], published["git_url"])
        public_base = settings.project_public_base.rstrip("/")
        public_url = f"{public_base}/{name}/"
        entries = tuple((item["name"], item["url"]) for item in project_entries(target, public_url))
        return DeployResult(
            action=action,
            project_name=name,
            public_url=public_url,
            root_path=str(target),
            description=summary,
            entries=entries,
            github_url=published["github_url"],
            git_url=published["git_url"],
            branch=published["branch"],
        )


def deploy_project(project_name: str, package_path: Path, overwrite: bool) -> str:
    """解压项目包到静态根目录的一级子目录。

    输入：项目名、已落盘的 zip 路径、是否覆盖同名项目。
    输出：项目目录名。
    异常：名称不合法、包损坏、超出大小或目标已存在时抛出 AppError。
    """
    settings = get_settings()
    name = _safe_name(project_name)
    root = Path(settings.project_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = (root / name).resolve()
    if root not in target.parents:
        raise AppError(400, "项目名称不合法")
    if target.exists() and not overwrite:
        raise AppError(400, "同名项目已存在")
    # 先解到临时目录，成功后再替换正式目录，避免半截覆盖
    staging = root / f".deploy-{name}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir()
    try:
        _extract_zip(package_path, staging, settings.upload_max_bytes)
        drop_upload_artifacts(staging)
        if target.exists():
            shutil.rmtree(target)
        staging.rename(target)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise
    logger.info("项目已部署 name={} path={}", name, target)
    run_scan(settings)
    enable_site_by_name(name)
    return name


def delete_project(site_id: int) -> None:
    """删除一个项目目录。只允许删静态根目录下的一级子目录。"""
    settings = get_settings()
    site = get_site(site_id)
    root = Path(settings.project_root).resolve()
    target = Path(site.root_path).resolve()
    if root not in target.parents or target.parent != root:
        raise AppError(400, "只能删除项目根目录下的项目")
    if not target.is_dir():
        raise AppError(404, "项目目录不存在")
    try:
        shutil.rmtree(target)
    except OSError as exc:
        logger.error("删除项目失败 path={} error={}", target, exc)
        raise AppError(500, "删除项目失败") from exc
    run_scan(settings)


def _safe_name(project_name: str) -> str:
    """校验项目目录名，禁止路径分隔符。"""
    name = project_name.strip()
    if name in {"", ".", ".."} or name.startswith(".") or "/" in name or "\\" in name or ".." in name:
        raise AppError(400, "项目名称不合法")
    if any(ord(char) < 32 for char in name):
        raise AppError(400, "项目名称不合法")
    return name


def _extract_zip(
    package_path: Path,
    staging: Path,
    limit: int,
    keep_top_names: tuple[str, ...] = (),
) -> None:
    """解压 zip，并挡住目录穿越和超大包。

    keep_top_names 中的顶层目录会保留，避免把 www-web 这一层剥掉。
    """
    if not zipfile.is_zipfile(package_path):
        raise AppError(400, "请上传 zip 压缩包")
    with zipfile.ZipFile(package_path) as archive:
        names = [info.filename.replace("\\", "/") for info in archive.infolist() if not info.is_dir()]
        prefix = _single_top_dir(names)
        if prefix.rstrip("/") in keep_top_names:
            prefix = ""
        written = 0
        for info in archive.infolist():
            relative = info.filename.replace("\\", "/")
            if relative.startswith(prefix):
                relative = relative[len(prefix):]
            if relative == "" or relative.endswith("/"):
                continue
            destination = _safe_member(staging, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, destination.open("wb") as handle:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > limit:
                        raise AppError(400, "解压后超过大小限制")
                    handle.write(chunk)


def _single_top_dir(names: list[str]) -> str:
    """压缩包只有一个顶层目录时，部署时去掉这一层。"""
    tops = set()
    for name in names:
        parts = [part for part in name.split("/") if part]
        if not parts:
            continue
        if len(parts) == 1:
            return ""
        tops.add(parts[0])
    if len(tops) == 1:
        return next(iter(tops)) + "/"
    return ""


def _safe_member(staging: Path, relative: str) -> Path:
    """把压缩包内路径限制在临时目录内。"""
    if relative.startswith("/") or ".." in Path(relative).parts:
        raise AppError(400, "压缩包包含非法路径")
    destination = (staging / relative).resolve()
    if staging.resolve() not in destination.parents:
        raise AppError(400, "压缩包包含非法路径")
    return destination
