"""记录并读取服务的 AGENT.md 状态。"""

from pathlib import Path

from sqlalchemy import select

from model_site_monitor.core.github_publish import inspect_agent_doc, inspect_agent_docs, read_publish_git
from model_site_monitor.db.models import Site, WebApp
from model_site_monitor.db.session import session_scope

_KNOWN_STATUS = {"present", "missing", "no_repo", "unknown"}


def agent_status_view(status: str, branch: str = "") -> dict[str, str]:
    """把库里的状态整理成接口字段。尚未记录时返回 unknown。"""
    value = status if status in _KNOWN_STATUS else "unknown"
    return {
        "agent_md": value,
        "agent_md_branch": (branch or "").strip() or "main",
    }


def refresh_agent_doc_after_publish(project_name: str, branch: str = "", git_url: str = "") -> None:
    """发布或更新后核对 AGENT.md。已经记录为已有时不再检测。"""
    current = _current_status(project_name)
    if current == "present":
        return
    result = inspect_agent_doc(project_name, branch, git_url, fresh=True)
    _save_status(project_name, result)


def bootstrap_agent_docs() -> None:
    """给还没有记录的服务补一次 AGENT.md 状态。已有记录的不再检测。"""
    jobs: list[tuple[str, str, str, str]] = []
    with session_scope() as session:
        for site in session.scalars(select(Site).order_by(Site.name)).all():
            if site.agent_md:
                continue
            git_info = read_publish_git(Path(site.root_path))
            jobs.append(("site", site.name, git_info["branch"], git_info["git_url"]))
        for app in session.scalars(select(WebApp).order_by(WebApp.name)).all():
            if app.agent_md:
                continue
            git_info = read_publish_git(Path(app.root_path))
            jobs.append(("web", app.name, git_info["branch"], git_info["git_url"]))
    if not jobs:
        return
    checked = inspect_agent_docs([(name, branch, git_url) for _kind, name, branch, git_url in jobs])
    for (_kind, name, _branch, _git_url), result in zip(jobs, checked):
        _save_status(name, result)


def stored_agent_status(project_name: str) -> dict[str, str]:
    """读取已记录的 AGENT.md 状态。没有记录时返回 unknown。"""
    with session_scope() as session:
        site = session.scalar(select(Site).where(Site.name == project_name))
        if site is not None:
            return agent_status_view(site.agent_md, site.agent_md_branch)
        app = session.scalar(select(WebApp).where(WebApp.name == project_name))
        if app is not None:
            return agent_status_view(app.agent_md, app.agent_md_branch)
    return agent_status_view("", "")


def _current_status(project_name: str) -> str:
    """读取已记录的 AGENT.md 状态。没有记录时返回空字符串。"""
    with session_scope() as session:
        site = session.scalar(select(Site).where(Site.name == project_name))
        if site is not None:
            return site.agent_md or ""
        app = session.scalar(select(WebApp).where(WebApp.name == project_name))
        if app is not None:
            return app.agent_md or ""
    return ""


def _save_status(project_name: str, result: dict[str, object]) -> None:
    """把核对结果写回站点或 Web 工程。"""
    status = str(result.get("agent_md") or "unknown")
    if status not in _KNOWN_STATUS or status == "unknown":
        return
    branch = str(result.get("agent_md_branch") or "")
    with session_scope() as session:
        site = session.scalar(select(Site).where(Site.name == project_name))
        if site is not None:
            site.agent_md = status
            site.agent_md_branch = branch
            return
        app = session.scalar(select(WebApp).where(WebApp.name == project_name))
        if app is not None:
            app.agent_md = status
            app.agent_md_branch = branch
