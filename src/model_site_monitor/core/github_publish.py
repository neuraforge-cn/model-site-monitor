"""把 MCP 发布的项目推送到 neuraforge-cn 的 main 分支。"""

import base64
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.service import AppError

MARKER_NAME = ".mcp-publish.json"
_REPO_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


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


def publish_mcp_project(
    project_dir: Path,
    project_name: str,
    action: str = "update",
    description: str = "",
    note: str = "",
) -> str:
    """按仓库和标识文件决定是否由 MCP 推送到 main。

    输入：已部署的项目目录、目录名、新增或更新、描述、用户原话。
    输出：GitHub 仓库地址。已有仓库但没有 MCP 标识时只返回地址，不提交。
    异常：名称、令牌、建库或推送失败时抛出 AppError。只推送 main。
    """
    settings = get_settings()
    if not settings.github_token:
        raise AppError(500, "未配置 GitHub 令牌，无法核对仓库")
    if _REPO_NAME.fullmatch(project_name) is None:
        raise AppError(400, "项目名称不能作为 GitHub 仓库名")
    github_url = f"https://github.com/{settings.github_org}/{project_name}"
    repo_exists = _repo_exists(project_name, settings.github_org, settings.github_token)
    if repo_exists and not _remote_has_marker(project_name, settings.github_org, settings.github_token):
        return github_url
    _write_marker(project_dir, project_name, settings.github_org)
    if not is_mcp_published(project_dir):
        raise AppError(500, "MCP 标识文件没有写成")
    if not repo_exists:
        _create_repo(project_name, settings.github_org, settings.github_token)
    _commit_and_push(project_dir, project_name, settings, action, description, note)
    _keep_main_default(project_name, settings.github_org, settings.github_token)
    return github_url


def list_github_commits(
    project_name: str,
    limit: int = 20,
    local_commit: str = "",
) -> dict[str, object]:
    """读取仓库 main 的提交记录，供调用方和本地提交号比对。

    输入：仓库名、返回条数、可选的本地提交号。
    输出：当前 main 提交号、提交列表，以及是否与本地一致。
    异常：名称不合法、仓库不存在或查询失败时抛出 AppError。
    """
    settings = get_settings()
    if not settings.github_token:
        raise AppError(500, "未配置 GitHub 令牌，无法查询提交记录")
    if _REPO_NAME.fullmatch(project_name) is None:
        raise AppError(400, "项目名称不能作为 GitHub 仓库名")
    if limit < 1 or limit > 100:
        raise AppError(400, "提交记录条数需要在 1 到 100 之间")
    if not _repo_exists(project_name, settings.github_org, settings.github_token):
        raise AppError(404, "GitHub 上没有这个仓库")
    status, body = _api(
        "GET",
        f"/repos/{settings.github_org}/{project_name}/commits?sha=main&per_page={limit}",
        settings.github_token,
    )
    if status == 404:
        raise AppError(404, "仓库没有 main 分支")
    if status != 200 or not isinstance(body, list):
        raise AppError(500, "查询 GitHub 提交记录失败")
    commits = [_commit_view(item) for item in body if isinstance(item, dict)]
    head = commits[0]["sha"] if commits else ""
    local = local_commit.strip()
    matched = _commits_match(head, local)
    return {
        "project_name": project_name,
        "github_url": f"https://github.com/{settings.github_org}/{project_name}",
        "branch": "main",
        "head": head,
        "local_commit": local,
        "matched": matched if local else False,
        "commits": commits,
    }


def pull_github_project(project_name: str) -> dict[str, object]:
    """从组织仓库的 main 拉取代码，并打包回传给调用端。

    输入：仓库名，与项目目录名相同。
    输出：仓库地址、分支、提交号和 zip 的 base64。
    异常：名称不合法、仓库不存在、没有 main 或内容超限时抛出 AppError。
    """
    settings = get_settings()
    if not settings.github_token:
        raise AppError(500, "未配置 GitHub 令牌，无法拉取仓库")
    if _REPO_NAME.fullmatch(project_name) is None:
        raise AppError(400, "项目名称不能作为 GitHub 仓库名")
    if not _repo_exists(project_name, settings.github_org, settings.github_token):
        raise AppError(404, "GitHub 上没有这个仓库")
    work_root = Path(settings.data_dir) / "github-pull"
    checkout = work_root / project_name
    package_path = work_root / f"{project_name}.zip"
    if checkout.exists():
        shutil.rmtree(checkout)
    work_root.mkdir(parents=True, exist_ok=True)
    try:
        _clone_main(checkout, project_name, settings)
        commit = _git(str(checkout.resolve()), ["rev-parse", "HEAD"])
        archive_bytes = _zip_checkout(checkout, package_path, settings.upload_max_bytes)
        payload = base64.b64encode(package_path.read_bytes()).decode("ascii")
        return {
            "project_name": project_name,
            "github_url": f"https://github.com/{settings.github_org}/{project_name}",
            "branch": "main",
            "commit": (commit.stdout or "").strip() if commit is not None else "",
            "archive_base64": payload,
            "archive_bytes": archive_bytes,
            "file_count": _file_count(checkout),
        }
    finally:
        if checkout.exists():
            shutil.rmtree(checkout, ignore_errors=True)
        package_path.unlink(missing_ok=True)


def _commits_match(head: str, local: str) -> bool:
    """完整提交号或不少于 7 位的前缀相同，视为本地与 main 一致。"""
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


def _write_marker(project_dir: Path, project_name: str, org: str) -> None:
    """写入或更新 MCP 发布标识。"""
    payload = {
        "source": "mcp",
        "org": org,
        "branch": "main",
        "project": project_name,
        "deployed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    path = project_dir / MARKER_NAME
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o644)


def _repo_exists(project_name: str, org: str, token: str) -> bool:
    """查询组织里是否已有同名仓库。"""
    status, _body = _api("GET", f"/repos/{org}/{project_name}", token)
    if status == 200:
        return True
    if status == 404:
        return False
    raise AppError(500, "查询 GitHub 仓库失败")


def _remote_has_marker(project_name: str, org: str, token: str) -> bool:
    """查看仓库 main 分支是否已有 MCP 标识文件。"""
    path = urllib.parse.quote(MARKER_NAME)
    status, body = _api(
        "GET",
        f"/repos/{org}/{project_name}/contents/{path}?ref=main",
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


def _create_repo(project_name: str, org: str, token: str) -> None:
    """在组织下创建仓库，默认分支为 main。"""
    created, body = _api(
        "POST",
        f"/orgs/{org}/repos",
        token,
        {"name": project_name, "private": True, "default_branch": "main", "auto_init": False},
    )
    if created not in {201, 422}:
        detail = body if isinstance(body, str) else "创建 GitHub 仓库失败"
        raise AppError(500, str(detail)[:300])


def _keep_main_default(project_name: str, org: str, token: str) -> None:
    """把仓库默认分支固定为 main。"""
    status, body = _api("GET", f"/repos/{org}/{project_name}", token)
    if status != 200 or not isinstance(body, dict):
        raise AppError(500, "查询 GitHub 仓库失败")
    if body.get("default_branch") == "main":
        return
    updated, detail = _api(
        "PATCH",
        f"/repos/{org}/{project_name}",
        token,
        {"default_branch": "main"},
    )
    if updated != 200:
        raise AppError(500, str(detail)[:300] if detail else "无法把默认分支设为 main")


def _commit_and_push(
    project_dir: Path,
    project_name: str,
    settings,
    action: str,
    description: str,
    note: str,
) -> None:
    """在项目目录提交当前文件，并只推送 main。"""
    token = settings.github_token
    directory = str(project_dir.resolve())
    url = f"https://github.com/{settings.github_org}/{project_name}.git"
    _git(directory, ["init", "-b", "main"], required=False)
    _git(directory, ["init"])
    _git(directory, ["symbolic-ref", "HEAD", "refs/heads/main"])
    branch = _git(directory, ["rev-parse", "--abbrev-ref", "HEAD"], required=False)
    current = (branch.stdout or "").strip() if branch is not None else ""
    if current not in {"", "HEAD", "main"}:
        _git(directory, ["checkout", "-B", "main"])
    _ensure_origin(directory, url)
    fetched = _git(directory, ["fetch", "origin", "main"], token=token, required=False)
    if fetched is not None and fetched.returncode == 0:
        _git(directory, ["reset", "--mixed", "origin/main"])
    _git(directory, ["add", "-A"])
    pending = _git(directory, ["status", "--porcelain"])
    if pending is not None and (pending.stdout or "").strip():
        subject, body = _commit_message(
            project_name,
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
    _git(directory, ["push", "-u", "origin", "main"], token=token)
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


def _clone_main(checkout: Path, project_name: str, settings) -> None:
    """把仓库 main 克隆到临时目录。"""
    parent = str(checkout.parent.resolve())
    url = f"https://github.com/{settings.github_org}/{project_name}.git"
    _git(
        parent,
        ["clone", "--branch", "main", "--single-branch", "--depth", "1", url, checkout.name],
        token=settings.github_token,
    )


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
    """把 origin 固定到组织仓库，地址里不放令牌。"""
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
