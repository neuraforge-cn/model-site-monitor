"""把 MCP 发布的项目推送到指定 Git 仓库和分支。"""

import base64
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.service import AppError

MARKER_NAME = ".mcp-publish.json"
AGENT_DOC_NAME = "AGENT.md"
_AGENT_DOC_CACHE: dict[str, tuple[float, dict[str, object]]] = {}
_AGENT_DOC_LOCK = threading.Lock()
_AGENT_DOC_TTL_SECONDS = 300
_AGENT_DOC_MAX_BYTES = 256 * 1024
_AGENT_DOC_WORKERS = 8
_REPO_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_ORG_NAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
_HTTPS_GIT = re.compile(
    r"^https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)/([A-Za-z0-9._-]+?)(?:\.git)?/?$",
    re.IGNORECASE,
)
_SSH_GIT = re.compile(
    r"^git@github\.com:([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)/([A-Za-z0-9._-]+?)(?:\.git)?$",
    re.IGNORECASE,
)
_SHORT_GIT = re.compile(
    r"^(?:github\.com/)?([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)/([A-Za-z0-9._-]+?)(?:\.git)?/?$",
    re.IGNORECASE,
)
_BRANCH_FORBIDDEN = set(" ~^:?*[\\")


def is_mcp_published(project_dir: Path) -> bool:
    """项目目录里的标识文件是否表示由 MCP 发布。"""
    path = project_dir / MARKER_NAME
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and data.get("source") == "mcp"


def ensure_git_args_when_known(
    saved: dict[str, str],
    branch: str,
    git_url: str,
) -> tuple[str, str]:
    """已有分支和 Git 地址时必须传入；新工程没有这些信息时允许不传。"""
    branch_name = (branch or "").strip()
    repo_url = (git_url or "").strip()
    known_branch = str(saved.get("branch") or "").strip()
    known_url = str(saved.get("git_url") or saved.get("github_url") or "").strip()
    if known_branch and known_url and (not branch_name or not repo_url):
        raise AppError(
            400,
            "该工程已有分支和 Git 地址，必须传入 branch 和 git_url。"
            "branch 填当前分支，例如 feature/login、develop；"
            "git_url 填当前仓库地址，支持 https://github.com/组织/仓库.git、SSH 地址，或 组织/仓库。"
            "新工程没有这些信息时可以不传",
        )
    return branch_name, repo_url


def saved_project_git(project_name: str) -> dict[str, str]:
    """读取已发布静态站点或 Web 工程记下的 Git 地址和分支。"""
    settings = get_settings()
    empty = {"git_url": "", "github_url": "", "branch": ""}
    for root in (settings.project_root, settings.app_root):
        path = Path(root) / project_name
        if path.is_dir():
            info = read_publish_git(path)
            if info["branch"] or info["git_url"] or info["github_url"]:
                return info
    return empty


def read_publish_git(project_dir: Path) -> dict[str, str]:
    """读取项目目录里记下的 Git 地址和分支。没有记录时返回空字符串。"""
    path = project_dir / MARKER_NAME
    empty = {"git_url": "", "github_url": "", "branch": ""}
    if not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict):
        return empty
    git_url = str(data.get("git_url") or "").strip()
    github_url = str(data.get("github_url") or "").strip()
    branch = str(data.get("branch") or "").strip()
    if not github_url and git_url.endswith(".git"):
        github_url = git_url[:-4]
    return {"git_url": git_url, "github_url": github_url, "branch": branch}


def publish_mcp_project(
    project_dir: Path,
    project_name: str,
    action: str = "update",
    description: str = "",
    note: str = "",
    branch: str = "",
    git_url: str = "",
) -> dict[str, str]:
    """按仓库、分支和标识文件决定是否由 MCP 推送。

    输入：已部署的项目目录、目录名、新增或更新、描述、用户原话、分支、Git 地址。
    输出：Git 地址、仓库页面地址和实际推送分支。已有仓库但没有 MCP 标识时只返回地址，不提交。
    异常：名称、分支、地址、令牌、建库或推送失败时抛出 AppError。
    """
    settings = get_settings()
    if not settings.github_token:
        raise AppError(500, "未配置 GitHub 令牌，无法核对仓库")
    if _REPO_NAME.fullmatch(project_name) is None:
        raise AppError(400, "项目名称不能作为 GitHub 仓库名")
    target = resolve_publish_target(project_name, branch, git_url)
    repo_exists = _repo_exists(target["repo"], target["org"], settings.github_token)
    if repo_exists and not _remote_has_marker(
        target["repo"],
        target["org"],
        settings.github_token,
        target["branch"],
    ):
        return _publish_view(target)
    _write_marker(project_dir, project_name, target)
    if not is_mcp_published(project_dir):
        raise AppError(500, "MCP 标识文件没有写成")
    if not repo_exists:
        _create_repo(target["repo"], target["org"], settings.github_token, target["branch"])
    _commit_and_push(project_dir, target, settings, action, description, note)
    return _publish_view(target)


def list_github_commits(
    project_name: str,
    limit: int = 20,
    local_commit: str = "",
    branch: str = "",
    git_url: str = "",
) -> dict[str, object]:
    """读取指定仓库和分支的提交记录，供调用方和本地提交号比对。

    输入：仓库名、返回条数、可选的本地提交号、分支、Git 地址。
    输出：当前提交号、提交列表，以及是否与本地一致。
    异常：名称、分支、地址不合法，仓库不存在或查询失败时抛出 AppError。
    """
    settings = get_settings()
    if not settings.github_token:
        raise AppError(500, "未配置 GitHub 令牌，无法查询提交记录")
    if _REPO_NAME.fullmatch(project_name) is None:
        raise AppError(400, "项目名称不能作为 GitHub 仓库名")
    if limit < 1 or limit > 100:
        raise AppError(400, "提交记录条数需要在 1 到 100 之间")
    target = resolve_publish_target(project_name, branch, git_url)
    if not _repo_exists(target["repo"], target["org"], settings.github_token):
        raise AppError(404, "GitHub 上没有这个仓库")
    encoded_branch = urllib.parse.quote(target["branch"], safe="")
    status, body = _api(
        "GET",
        f"/repos/{target['org']}/{target['repo']}/commits?sha={encoded_branch}&per_page={limit}",
        settings.github_token,
    )
    if status == 404:
        raise AppError(404, f"仓库没有 {target['branch']} 分支")
    if status != 200 or not isinstance(body, list):
        raise AppError(500, "查询 GitHub 提交记录失败")
    commits = [_commit_view(item) for item in body if isinstance(item, dict)]
    head = commits[0]["sha"] if commits else ""
    local = local_commit.strip()
    matched = _commits_match(head, local)
    return {
        "project_name": project_name,
        "github_url": target["github_url"],
        "git_url": target["git_url"],
        "branch": target["branch"],
        "head": head,
        "local_commit": local,
        "matched": matched if local else False,
        "commits": commits,
    }


def pull_github_project(
    project_name: str,
    branch: str = "",
    git_url: str = "",
) -> dict[str, object]:
    """从指定仓库和分支拉取代码，并打包回传给调用端。

    输入：仓库名，以及可选的分支和 Git 地址。
    输出：仓库地址、分支、提交号和 zip 的 base64。
    异常：名称、分支、地址不合法，仓库不存在、没有对应分支或内容超限时抛出 AppError。
    """
    settings = get_settings()
    if not settings.github_token:
        raise AppError(500, "未配置 GitHub 令牌，无法拉取仓库")
    if _REPO_NAME.fullmatch(project_name) is None:
        raise AppError(400, "项目名称不能作为 GitHub 仓库名")
    target = resolve_publish_target(project_name, branch, git_url)
    if not _repo_exists(target["repo"], target["org"], settings.github_token):
        raise AppError(404, "GitHub 上没有这个仓库")
    work_root = Path(settings.data_dir) / "github-pull"
    checkout = work_root / project_name
    package_path = work_root / f"{project_name}.zip"
    if checkout.exists():
        shutil.rmtree(checkout)
    work_root.mkdir(parents=True, exist_ok=True)
    try:
        _clone_branch(checkout, target, settings)
        commit = _git(str(checkout.resolve()), ["rev-parse", "HEAD"])
        archive_bytes = _zip_checkout(checkout, package_path, settings.upload_max_bytes)
        payload = base64.b64encode(package_path.read_bytes()).decode("ascii")
        return {
            "project_name": project_name,
            "github_url": target["github_url"],
            "git_url": target["git_url"],
            "branch": target["branch"],
            "commit": (commit.stdout or "").strip() if commit is not None else "",
            "archive_base64": payload,
            "archive_bytes": archive_bytes,
            "file_count": _file_count(checkout),
        }
    finally:
        if checkout.exists():
            shutil.rmtree(checkout, ignore_errors=True)
        package_path.unlink(missing_ok=True)


def inspect_agent_doc(
    project_name: str,
    branch: str = "",
    git_url: str = "",
    fresh: bool = False,
) -> dict[str, object]:
    """查看发布分支上是否有 AGENT.md。文件名不区分大小写。核对失败时返回 unknown，不打断列表。"""
    cache_key = f"{project_name}|{branch}|{git_url}"
    now = time.time()
    if not fresh:
        with _AGENT_DOC_LOCK:
            cached = _AGENT_DOC_CACHE.get(cache_key)
            if cached and now - cached[0] < _AGENT_DOC_TTL_SECONDS:
                return dict(cached[1])
    result = _inspect_agent_doc(project_name, branch, git_url)
    with _AGENT_DOC_LOCK:
        _AGENT_DOC_CACHE[cache_key] = (time.time(), result)
    return dict(result)


def inspect_agent_docs(items: list[tuple[str, str, str]]) -> list[dict[str, object]]:
    """并行核对多个项目的 AGENT.md。输出顺序与输入一致。"""
    if not items:
        return []
    workers = min(_AGENT_DOC_WORKERS, len(items))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda item: inspect_agent_doc(*item), items))


def _inspect_agent_doc(project_name: str, branch: str, git_url: str) -> dict[str, object]:
    """实际请求 GitHub，判断仓库和 AGENT.md 是否存在。文件名不区分大小写。"""
    empty = {
        "agent_md": "unknown",
        "agent_md_branch": (branch or "").strip() or "main",
        "github_url": "",
        "git_url": (git_url or "").strip(),
    }
    settings = get_settings()
    if not settings.github_token:
        return empty
    try:
        target = resolve_publish_target(project_name, branch, git_url)
    except AppError:
        return empty
    empty["github_url"] = target["github_url"]
    empty["git_url"] = target["git_url"]
    empty["agent_md_branch"] = target["branch"]
    try:
        found = _branch_has_agent_doc(
            target["repo"],
            target["org"],
            settings.github_token,
            target["branch"],
        )
        if found is False and not _repo_exists(target["repo"], target["org"], settings.github_token):
            empty["agent_md"] = "no_repo"
            return empty
    except AppError:
        return empty
    if found is True:
        empty["agent_md"] = "present"
        return empty
    if found is False:
        empty["agent_md"] = "missing"
        return empty
    return empty


def _branch_has_agent_doc(repo: str, org: str, token: str, branch: str) -> bool | None:
    """判断分支根目录是否有 AGENT.md。文件名不区分大小写。核对失败返回 None。"""
    encoded_branch = urllib.parse.quote(branch, safe="")
    list_status, listing = _api(
        "GET",
        f"/repos/{org}/{repo}/contents/?ref={encoded_branch}&per_page=100",
        token,
    )
    if list_status == 404:
        return False
    if list_status != 200 or not isinstance(listing, list):
        return None
    expected = AGENT_DOC_NAME.lower()
    for item in listing:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        if name.lower() == expected and item.get("type") == "file":
            return True
    return False


def read_agent_doc(project_name: str, branch: str = "", git_url: str = "") -> dict[str, object]:
    """读取发布分支上的 AGENT 流程源文件。文件名不区分大小写。

    输入：项目名，以及可选的分支和 Git 地址。
    输出：实际文件名、分支、仓库地址和源文件正文。
    异常：未配置令牌、仓库不存在、文件不存在、内容超限或读取失败时抛出 AppError。
    """
    settings = get_settings()
    if not settings.github_token:
        raise AppError(500, "未配置 GitHub 令牌，无法读取 AGENT.md")
    if _REPO_NAME.fullmatch(project_name) is None:
        raise AppError(400, "项目名称不能作为 GitHub 仓库名")
    target = resolve_publish_target(project_name, branch, git_url)
    if not _repo_exists(target["repo"], target["org"], settings.github_token):
        raise AppError(404, "GitHub 上没有这个仓库")
    filename = _find_agent_doc_name(
        target["repo"],
        target["org"],
        settings.github_token,
        target["branch"],
    )
    if not filename:
        raise AppError(404, "仓库中没有 AGENT.md")
    encoded_branch = urllib.parse.quote(target["branch"], safe="")
    encoded_name = urllib.parse.quote(filename, safe="")
    status, body = _api(
        "GET",
        f"/repos/{target['org']}/{target['repo']}/contents/{encoded_name}?ref={encoded_branch}",
        settings.github_token,
    )
    if status == 404:
        raise AppError(404, "仓库中没有 AGENT.md")
    if status != 200 or not isinstance(body, dict):
        raise AppError(500, "读取 AGENT.md 失败")
    content = _decode_agent_doc(body)
    return {
        "project_name": project_name,
        "filename": filename,
        "branch": target["branch"],
        "github_url": target["github_url"],
        "git_url": target["git_url"],
        "content": content,
        "size": len(content.encode("utf-8")),
    }


def _find_agent_doc_name(repo: str, org: str, token: str, branch: str) -> str:
    """返回分支根目录里 AGENT 流程文件的实际文件名。没有时返回空字符串。"""
    encoded_branch = urllib.parse.quote(branch, safe="")
    status, body = _api(
        "GET",
        f"/repos/{org}/{repo}/contents/{AGENT_DOC_NAME}?ref={encoded_branch}",
        token,
    )
    if status == 200 and isinstance(body, dict) and body.get("type") == "file":
        return str(body.get("name") or AGENT_DOC_NAME)
    if status not in {200, 404}:
        raise AppError(500, "读取 AGENT.md 失败")
    list_status, listing = _api(
        "GET",
        f"/repos/{org}/{repo}/contents/?ref={encoded_branch}&per_page=100",
        token,
    )
    if list_status == 404:
        return ""
    if list_status != 200 or not isinstance(listing, list):
        raise AppError(500, "读取 AGENT.md 失败")
    expected = AGENT_DOC_NAME.lower()
    for item in listing:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        if name.lower() == expected and item.get("type") == "file":
            return name
    return ""


def _decode_agent_doc(body: dict[str, object]) -> str:
    """把 GitHub 文件内容解码成文本。超过查看上限时拒绝。"""
    size = int(body.get("size") or 0)
    if size > _AGENT_DOC_MAX_BYTES:
        raise AppError(400, "AGENT.md 超过查看上限")
    raw = str(body.get("content") or "")
    encoding = str(body.get("encoding") or "")
    if encoding == "base64":
        data = base64.b64decode(raw)
    else:
        data = raw.encode("utf-8")
    if len(data) > _AGENT_DOC_MAX_BYTES:
        raise AppError(400, "AGENT.md 超过查看上限")
    return data.decode("utf-8", "replace")


def resolve_publish_target(project_name: str, branch: str = "", git_url: str = "") -> dict[str, str]:
    """整理发布用的组织、仓库、分支和 Git 地址。

    输入：项目名、分支、Git 地址。分支为空时用 main；地址为空时用配置组织和项目名。
    输出：org、repo、branch、git_url、github_url。
    异常：分支或地址不合法，或不属于配置组织时抛出 AppError。
    """
    settings = get_settings()
    org = settings.github_org.strip()
    if _ORG_NAME.fullmatch(org) is None:
        raise AppError(500, "GitHub 组织配置不正确")
    repo = project_name
    raw_url = (git_url or "").strip()
    if raw_url:
        parsed_org, parsed_repo = _parse_git_url(raw_url)
        if parsed_org.lower() != org.lower():
            raise AppError(400, "Git 地址必须属于当前配置的 GitHub 组织")
        repo = parsed_repo
    if _REPO_NAME.fullmatch(repo) is None:
        raise AppError(400, "Git 地址中的仓库名不合法")
    resolved_branch = _safe_branch(branch)
    github_url = f"https://github.com/{org}/{repo}"
    return {
        "org": org,
        "repo": repo,
        "branch": resolved_branch,
        "github_url": github_url,
        "git_url": f"{github_url}.git",
    }


def _publish_view(target: dict[str, str]) -> dict[str, str]:
    """返回给部署结果的 Git 信息。"""
    return {
        "github_url": target["github_url"],
        "git_url": target["git_url"],
        "branch": target["branch"],
    }


def _parse_git_url(git_url: str) -> tuple[str, str]:
    """从 HTTPS、SSH 或 org/repo 写法里取出组织和仓库名。"""
    text = git_url.strip()
    for pattern in (_HTTPS_GIT, _SSH_GIT, _SHORT_GIT):
        matched = pattern.fullmatch(text)
        if matched is not None:
            return matched.group(1), matched.group(2)
    raise AppError(400, "Git 地址不合法")


def _safe_branch(branch: str) -> str:
    """校验分支名。空值按 main 处理，兼容原来的固定分支调用。"""
    name = (branch or "").strip() or "main"
    if len(name) > 200 or name in {"@", "HEAD"}:
        raise AppError(400, "分支名称不合法")
    if name.startswith("/") or name.endswith("/") or name.endswith("."):
        raise AppError(400, "分支名称不合法")
    if ".." in name or "//" in name or "@{" in name or "\\" in name:
        raise AppError(400, "分支名称不合法")
    if any(char in _BRANCH_FORBIDDEN or ord(char) < 32 or char == "\x7f" for char in name):
        raise AppError(400, "分支名称不合法")
    for part in name.split("/"):
        if not part or part.startswith(".") or part.endswith(".lock"):
            raise AppError(400, "分支名称不合法")
    return name


def _commits_match(head: str, local: str) -> bool:
    """完整提交号或不少于 7 位的前缀相同，视为本地与远程一致。"""
    if not head or not local:
        return False
    if head == local:
        return True
    shorter, longer = (local, head) if len(local) <= len(head) else (head, local)
    return len(shorter) >= 7 and longer.startswith(shorter)


def _commit_view(item: dict[str, object]) -> dict[str, str]:
    """把 GitHub 提交记录整理成回传字段。"""
    detail = item.get("commit")
    commit = detail if isinstance(detail, dict) else {}
    author = commit.get("author")
    author_info = author if isinstance(author, dict) else {}
    message = str(commit.get("message") or "")
    return {
        "sha": str(item.get("sha") or ""),
        "message": message.splitlines()[0] if message else "",
        "author": str(author_info.get("name") or ""),
        "committed_at": str(author_info.get("date") or ""),
    }


def _write_marker(project_dir: Path, project_name: str, target: dict[str, str]) -> None:
    """写入或更新 MCP 发布标识，记下 Git 地址和分支。"""
    payload = {
        "source": "mcp",
        "org": target["org"],
        "repo": target["repo"],
        "branch": target["branch"],
        "project": project_name,
        "git_url": target["git_url"],
        "github_url": target["github_url"],
        "deployed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    path = project_dir / MARKER_NAME
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o644)


def _repo_exists(repo: str, org: str, token: str) -> bool:
    """查询组织里是否已有同名仓库。"""
    status, _body = _api("GET", f"/repos/{org}/{repo}", token)
    if status == 200:
        return True
    if status == 404:
        return False
    raise AppError(500, "查询 GitHub 仓库失败")


def _remote_has_marker(repo: str, org: str, token: str, branch: str) -> bool:
    """查看目标分支或 main 上是否已有 MCP 标识文件。"""
    if _branch_has_marker(repo, org, token, branch):
        return True
    if branch != "main" and _branch_has_marker(repo, org, token, "main"):
        return True
    return False


def _branch_has_marker(repo: str, org: str, token: str, branch: str) -> bool:
    """查看指定分支是否已有 MCP 标识文件。分支不存在时视为没有。"""
    path = urllib.parse.quote(MARKER_NAME)
    encoded_branch = urllib.parse.quote(branch, safe="")
    status, body = _api(
        "GET",
        f"/repos/{org}/{repo}/contents/{path}?ref={encoded_branch}",
        token,
    )
    if status == 404:
        return False
    if status != 200 or not isinstance(body, dict):
        raise AppError(500, "查询 GitHub 标识文件失败")
    raw = body.get("content")
    if not isinstance(raw, str) or body.get("encoding") != "base64":
        return False
    try:
        payload = json.loads(base64.b64decode(raw).decode("utf-8"))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return False
    return isinstance(payload, dict) and payload.get("source") == "mcp"


def _create_repo(repo: str, org: str, token: str, branch: str) -> None:
    """在组织下创建仓库。默认分支先按本次发布分支登记。"""
    created, body = _api(
        "POST",
        f"/orgs/{org}/repos",
        token,
        {"name": repo, "private": True, "default_branch": branch, "auto_init": False},
    )
    if created not in {201, 422}:
        detail = body if isinstance(body, str) else "创建 GitHub 仓库失败"
        raise AppError(500, str(detail)[:300])


def _commit_and_push(
    project_dir: Path,
    target: dict[str, str],
    settings,
    action: str,
    description: str,
    note: str,
) -> None:
    """在项目目录提交当前文件，并推送到指定分支。"""
    token = settings.github_token
    directory = str(project_dir.resolve())
    branch = target["branch"]
    url = target["git_url"]
    _git(directory, ["init", "-b", branch], required=False)
    _git(directory, ["init"])
    _git(directory, ["symbolic-ref", "HEAD", f"refs/heads/{branch}"])
    current_ref = _git(directory, ["rev-parse", "--abbrev-ref", "HEAD"], required=False)
    current = (current_ref.stdout or "").strip() if current_ref is not None else ""
    if current not in {"", "HEAD", branch}:
        _git(directory, ["checkout", "-B", branch])
    _ensure_origin(directory, url)
    fetched = _git(directory, ["fetch", "origin", branch], token=token, required=False)
    if fetched is not None and fetched.returncode == 0:
        _git(directory, ["reset", "--mixed", f"origin/{branch}"])
    _git(directory, ["add", "-A"])
    pending = _git(directory, ["status", "--porcelain"])
    if pending is not None and (pending.stdout or "").strip():
        subject, body = _commit_message(
            target["repo"],
            action,
            description,
            note,
            pending.stdout or "",
        )
        commit_args = [
            "-c",
            f"user.name={settings.github_author_name}",
            "-c",
            f"user.email={settings.github_author_email}",
            "commit",
            "-m",
            subject,
        ]
        if body:
            commit_args.extend(["-m", body])
        _git(directory, commit_args)
    _git(directory, ["push", "-u", "origin", branch], token=token)
    git_dir = project_dir / ".git"
    if git_dir.is_dir():
        git_dir.chmod(0o700)


def _commit_message(
    project_name: str,
    action: str,
    description: str,
    note: str,
    porcelain: str,
) -> tuple[str, str]:
    """根据用户说明和实际文件变更生成提交说明。"""
    changes = _changed_files(porcelain)
    summary = _change_summary(note, description, action, project_name, changes)
    commit_type = "fix" if _looks_like_fix(note or description) else "feat"
    subject = f"{commit_type}({project_name}): {summary}"
    body_lines: list[str] = []
    detail = _clean_text(note)
    if detail and detail != summary:
        body_lines.append(detail)
    elif _clean_text(description) and _clean_text(description) != summary:
        body_lines.append(_clean_text(description))
    if changes:
        body_lines.append("本次变更文件：")
        for status, path in changes[:12]:
            body_lines.append(f"- {status} {path}")
        leftover = len(changes) - 12
        if leftover > 0:
            body_lines.append(f"- 其余 {leftover} 个文件")
    return subject[:72], "\n".join(body_lines)


def _changed_files(porcelain: str) -> list[tuple[str, str]]:
    """解析 git status，忽略 MCP 标识文件。"""
    labels = {"A": "新增", "M": "修改", "D": "删除", "R": "重命名", "C": "复制"}
    rows: list[tuple[str, str]] = []
    for line in porcelain.splitlines():
        if len(line) < 4:
            continue
        code = line[:2].strip() or line[0]
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path == MARKER_NAME or path.endswith("/" + MARKER_NAME):
            continue
        rows.append((labels.get(code[:1], "变更"), path))
    return rows


def _change_summary(
    note: str,
    description: str,
    action: str,
    project_name: str,
    changes: list[tuple[str, str]],
) -> str:
    """优先使用用户说明，否则按新增或更新概括真实变更。"""
    for text in (note, description):
        cleaned = _clean_text(text)
        if cleaned:
            return cleaned[:50]
    if action == "create":
        return f"首次发布 {project_name}"
    if not changes:
        return f"更新 {project_name} 发布内容"
    names = "、".join(path for _status, path in changes[:3])
    if len(changes) > 3:
        names += f" 等 {len(changes)} 个文件"
    return f"更新 {names}"


def _clean_text(text: str) -> str:
    """去掉空白，保留一句可读说明。"""
    cleaned = " ".join((text or "").split())
    for separator in ("。", "！", "？", "\n"):
        if separator in cleaned:
            cleaned = cleaned.split(separator, 1)[0]
            break
    return cleaned.strip(" .;；")


def _looks_like_fix(text: str) -> bool:
    """说明里明确是修复时，提交类型用 fix。"""
    lowered = (text or "").lower()
    return any(word in lowered for word in ("修复", "修正", "bug", "fix", "hotfix"))


def _clone_branch(checkout: Path, target: dict[str, str], settings) -> None:
    """把指定分支克隆到临时目录。"""
    parent = str(checkout.parent.resolve())
    completed = _git(
        parent,
        [
            "clone",
            "--branch",
            target["branch"],
            "--single-branch",
            "--depth",
            "1",
            target["git_url"],
            checkout.name,
        ],
        token=settings.github_token,
        required=False,
    )
    if completed is None:
        raise AppError(500, "Git 命令没有完成")
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        token = settings.github_token
        if token:
            detail = detail.replace(token, "***").replace(urllib.parse.quote(token, safe=""), "***")
        lowered = detail.lower()
        if "not found" in lowered or "remote branch" in lowered or "could not find remote branch" in lowered:
            raise AppError(404, f"仓库没有 {target['branch']} 分支")
        raise AppError(500, detail[:300] or "拉取 GitHub 仓库失败")


def _zip_checkout(checkout: Path, package_path: Path, limit: int) -> int:
    """把克隆结果打成 zip，不包含 .git。"""
    raw_bytes = 0
    with zipfile.ZipFile(package_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(checkout.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(checkout).as_posix()
            if relative == ".git" or relative.startswith(".git/"):
                continue
            raw_bytes += path.stat().st_size
            if raw_bytes > limit:
                raise AppError(400, "仓库内容超过大小限制")
            archive.write(path, relative)
    packed = package_path.stat().st_size
    if packed > limit:
        raise AppError(400, "压缩包超过大小限制")
    return packed


def _file_count(checkout: Path) -> int:
    """统计回传文件数，不含 .git。"""
    count = 0
    for path in checkout.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(checkout).as_posix()
        if relative == ".git" or relative.startswith(".git/"):
            continue
        count += 1
    return count


def _ensure_origin(directory: str, url: str) -> None:
    """把 origin 固定到目标仓库，地址里不放令牌。"""
    current = _git(directory, ["remote", "get-url", "origin"], required=False)
    if current is None or current.returncode != 0:
        _git(directory, ["remote", "add", "origin", url])
        return
    _git(directory, ["remote", "set-url", "origin", url])


def _git(
    directory: str,
    args: list[str],
    token: str = "",
    required: bool = True,
) -> subprocess.CompletedProcess[str] | None:
    """在项目目录执行 git，不修改全局配置。"""
    command = ["git", "-C", directory, "-c", f"safe.directory={directory}"]
    if token:
        quoted = urllib.parse.quote(token, safe="")
        command.extend(
            [
                "-c",
                f"url.https://x-access-token:{quoted}@github.com/.insteadOf=https://github.com/",
            ]
        )
    command.extend(args)
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        if not required:
            return None
        raise AppError(500, "Git 命令没有完成") from exc
    if required and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "Git 命令失败").strip()
        if token:
            detail = detail.replace(token, "***").replace(urllib.parse.quote(token, safe=""), "***")
        raise AppError(500, detail[:300])
    return completed


def _api(method: str, path: str, token: str, body: dict[str, object] | None = None) -> tuple[int, object]:
    """调用 GitHub API。输出状态码和响应体，不抛出 HTTP 错误。"""
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        "https://api.github.com" + path,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "model-site-monitor",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=30) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        return exc.code, raw[:300]
