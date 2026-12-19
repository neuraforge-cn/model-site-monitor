"""部署 Node 和 Go 的 Web 工程，并用 Nginx 反代到本机进程。"""

import json
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from loguru import logger
from sqlalchemy import select

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.deploy import DeployResult, _extract_zip, _safe_name
from model_site_monitor.core.description import _from_text, detect_directory_description
from model_site_monitor.core.github_publish import publish_mcp_project
from model_site_monitor.core.service import AppError
from model_site_monitor.db.models import WebApp
from model_site_monitor.db.session import session_scope

_deploy_lock = threading.Lock()
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_HEALTH_PATTERN = re.compile(r"/[A-Za-z0-9._/-]{0,200}")
_FORBIDDEN_DIRS = {"node_modules", ".venv", "venv", "vendor"}
_UNSAFE_CHARS = set(" \t\n\r\"'\\$`;&|<>")
_NODE_EVAL = {"-e", "--eval", "-p", "--print"}
_WEB_ID_BASE = 1_000_000


def deploy_web_archive(
    project_name: str,
    package_path: Path,
    description: str = "",
    note: str = "",
) -> DeployResult:
    """按目录名部署 Node 或 Go 工程。目录不存在为新增，已存在为更新。

    输入：项目目录名、zip 路径、显式描述、自然语言说明。
    输出：新增或更新、对外入口和描述。
    异常：包不合法、进程起不来或反代失败时抛出 AppError，并恢复上一版。
    """
    with _deploy_lock:
        settings = get_settings()
        name = _web_name(project_name)
        if (Path(settings.project_root) / name).exists():
            raise AppError(400, "已有同名静态项目")
        root = Path(settings.app_root).resolve()
        root.mkdir(parents=True, exist_ok=True)
        target = (root / name).resolve()
        if root not in target.parents:
            raise AppError(400, "项目名称不合法")
        staging = root / f".staging-{name}"
        backup = root / f".backup-{name}"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir()
        try:
            _extract_zip(package_path, staging, settings.app_unpack_max_bytes)
            _reject_forbidden(staging)
            runtime, command, health = load_manifest(staging)
            _prepare_files(runtime, command, staging, settings)
            summary = _choose_description(staging, description, note, _saved_description(name))
            port, action = _reserve(name, runtime, command, health, summary, target)
            try:
                if backup.exists():
                    shutil.rmtree(backup)
                if target.exists():
                    _control(name, "stop", required=False)
                    target.rename(backup)
                staging.rename(target)
                _own(target, settings.app_user)
                _write_unit(name, target, port, runtime, command, settings)
                _control(name, "restart", required=True)
                _wait_health(port, health)
                _publish_nginx()
                _set_status(name, "running")
                github_url = publish_mcp_project(target, name, action, summary, note)
                if backup.exists():
                    shutil.rmtree(backup)
            except Exception:
                _rollback(name, target, backup, settings)
                raise
        finally:
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
        public_url = web_public_url(name)
        return DeployResult(
            action=action,
            project_name=name,
            public_url=public_url,
            root_path=str(target),
            description=summary,
            entries=(("进入", public_url),),
            github_url=github_url,
        )


def list_web_projects() -> list[dict[str, object]]:
    """列出已经部署的 Node 和 Go 工程。"""
    settings = get_settings()
    rows: list[dict[str, object]] = []
    with session_scope() as session:
        apps = session.scalars(select(WebApp).order_by(WebApp.name)).all()
        for app in apps:
            status = _live_status(app.name, app.status)
            if status != app.status:
                app.status = status
            public_url = web_public_url(app.name)
            rows.append(
                {
                    "project_name": app.name,
                    "description": app.description,
                    "public_url": public_url,
                    "entries": [{"name": "进入", "url": public_url}],
                    "root_path": app.root_path,
                    "runtime": app.runtime,
                    "status": status,
                    "kind": "web",
                    "port": app.port,
                    "id": _WEB_ID_BASE + app.id,
                    "updated_at": app.updated_at,
                }
            )
        if not Path(settings.app_root).exists():
            return rows
    return rows


def restart_web_app(name: str) -> dict[str, object]:
    """重启一个已部署的 Web 工程，并返回最新状态。"""
    project = _web_name(name)
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == project))
        if app is None:
            raise AppError(404, "Web 工程不存在")
    _control(project, "restart", required=True)
    status = _live_status(project, "stopped")
    _set_status(project, status)
    return {"project_name": project, "status": status}


def web_public_url(name: str) -> str:
    """拼出 Web 工程的对外地址。"""
    base = get_settings().project_public_base.rstrip("/")
    origin = base[:-2] if base.endswith("/p") else base
    return f"{origin}/s/{name}/"


def load_manifest(staging: Path) -> tuple[str, list[str], str]:
    """读取并校验 app.json。

    输出：运行类型、启动参数、健康检查路径。
    异常：文件缺失或字段不合法时抛出 AppError。
    """
    path = staging / "app.json"
    if not path.is_file():
        raise AppError(400, "缺少 app.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AppError(400, "app.json 不是合法 JSON") from exc
    if not isinstance(data, dict):
        raise AppError(400, "app.json 格式不正确")
    runtime = data.get("runtime")
    if runtime not in {"node", "go"}:
        raise AppError(400, "runtime 只能是 node 或 go")
    command = data.get("command")
    if not isinstance(command, list) or not 1 <= len(command) <= 16:
        raise AppError(400, "command 必须是启动参数数组")
    args: list[str] = []
    for item in command:
        if not isinstance(item, str) or not item or any(char in item for char in _UNSAFE_CHARS):
            raise AppError(400, "启动参数不能包含空格或特殊字符")
        args.append(item)
    health = data.get("health_path") or "/"
    if not isinstance(health, str) or _HEALTH_PATTERN.fullmatch(health) is None or ".." in health:
        raise AppError(400, "health_path 不合法")
    _check_command(runtime, args, staging)
    return runtime, args, health


def _web_name(project_name: str) -> str:
    """校验能安全写入 systemd 和 Nginx 的项目名。"""
    name = _safe_name(project_name)
    if _NAME_PATTERN.fullmatch(name) is None:
        raise AppError(400, "项目名称只能包含字母、数字、下划线和短横线")
    return name


def _reject_forbidden(staging: Path) -> None:
    """拒绝自带依赖目录的压缩包。"""
    for directory in staging.rglob("*"):
        if directory.is_dir() and directory.name in _FORBIDDEN_DIRS:
            raise AppError(400, "运行包不能包含依赖目录")


def _check_command(runtime: str, command: list[str], staging: Path) -> None:
    """确认启动文件在项目目录内。"""
    if runtime == "node":
        if command[0] != "node":
            raise AppError(400, "Node 启动命令必须以 node 开头")
        if any(item in _NODE_EVAL for item in command):
            raise AppError(400, "不允许用 node 直接执行代码")
        if not any(not item.startswith("-") for item in command[1:]):
            raise AppError(400, "Node 启动命令必须包含启动文件")
        for item in command[1:]:
            if item.startswith("-"):
                continue
            path = _inside(staging, item)
            if not path.is_file():
                raise AppError(400, "找不到 Node 启动文件")
        return
    relative = command[0][2:] if command[0].startswith("./") else command[0]
    path = _inside(staging, relative)
    if not path.is_file():
        raise AppError(400, "找不到 Go 可执行文件")
    try:
        magic = path.read_bytes()[:4]
    except OSError as exc:
        raise AppError(400, "无法读取 Go 可执行文件") from exc
    if magic != b"\x7fELF":
        raise AppError(400, "Go 工程必须上传 Linux 可执行文件")


def _prepare_files(runtime: str, command: list[str], staging: Path, settings) -> None:
    """给 Go 二进制加执行权限，并确认 Node 已安装。"""
    if runtime == "node":
        _node_binary(settings)
        return
    relative = command[0][2:] if command[0].startswith("./") else command[0]
    path = _inside(staging, relative)
    path.chmod(path.stat().st_mode | 0o755)


def _inside(staging: Path, relative: str) -> Path:
    """把启动文件限制在项目目录内。"""
    if relative.startswith("/") or ".." in Path(relative).parts:
        raise AppError(400, "启动文件必须在项目目录内")
    path = (staging / relative).resolve()
    root = staging.resolve()
    if root != path and root not in path.parents:
        raise AppError(400, "启动文件必须在项目目录内")
    return path


def _choose_description(staging: Path, description: str, note: str, saved: str) -> str:
    """显式描述优先，其次自然语言，再其次已保存的描述和目录识别。"""
    chosen = _from_text(description) or _from_text(note) or saved
    if not chosen:
        chosen = detect_directory_description(staging)
    return chosen


def _saved_description(name: str) -> str:
    """读取这个工程上次保存的描述。"""
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        if app is None:
            return ""
        return app.description


def _reserve(
    name: str,
    runtime: str,
    command: list[str],
    health: str,
    description: str,
    target: Path,
) -> tuple[int, str]:
    """分配或沿用本机端口，并记下这次部署。"""
    settings = get_settings()
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        action = "update" if app is not None else "create"
        if app is None:
            used = set(session.scalars(select(WebApp.port)).all())
            port = _free_port(used, settings.app_port_start, settings.app_port_end)
            app = WebApp(
                name=name,
                runtime=runtime,
                root_path=str(target),
                command_json=json.dumps(command, ensure_ascii=False),
                port=port,
                health_path=health,
                description=description,
                status="stopped",
                updated_at=datetime.now(),
            )
            session.add(app)
        else:
            port = app.port
            app.runtime = runtime
            app.root_path = str(target)
            app.command_json = json.dumps(command, ensure_ascii=False)
            app.health_path = health
            app.description = description
            app.status = "stopped"
            app.updated_at = datetime.now()
        return port, action


def _free_port(used: set[int], start: int, end: int) -> int:
    """在端口段里找一个未占用的端口。"""
    if end < start:
        raise AppError(500, "端口段配置不正确")
    for port in range(start, end + 1):
        if port not in used:
            return port
    raise AppError(400, "本机端口已分配完")


def _rollback(name: str, target: Path, backup: Path, settings) -> None:
    """启动失败时恢复上一版；没有上一版就删除这次部署。"""
    logger.warning("Web 工程启动失败，开始恢复 name={}", name)
    _control(name, "stop", required=False)
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    if backup.exists():
        backup.rename(target)
        try:
            runtime, command, health = load_manifest(target)
            _own(target, settings.app_user)
            port = _port_of(name)
            _write_unit(name, target, port, runtime, command, settings)
            _sync_release(name, runtime, command, health)
            _control(name, "restart", required=True)
            _set_status(name, "running")
        except Exception as exc:
            logger.error("恢复上一版失败 name={} error={}", name, exc)
            _set_status(name, "failed")
    else:
        _remove_unit(name)
        _delete_app(name)
    try:
        _publish_nginx()
    except AppError as exc:
        logger.error("恢复反代失败 name={} error={}", name, exc.message)


def _port_of(name: str) -> int:
    """读取工程已分配的端口。"""
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        if app is None:
            raise AppError(500, "找不到工程端口")
        return app.port


def _sync_release(name: str, runtime: str, command: list[str], health: str) -> None:
    """回滚文件后，把数据库里的启动信息改回这一版。"""
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        if app is None:
            return
        app.runtime = runtime
        app.command_json = json.dumps(command, ensure_ascii=False)
        app.health_path = health


def _set_status(name: str, status: str) -> None:
    """更新工程状态。记录不存在时忽略。"""
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        if app is not None:
            app.status = status
            app.updated_at = datetime.now()


def _delete_app(name: str) -> None:
    """删除还没成功发布的工程记录。"""
    with session_scope() as session:
        app = session.scalar(select(WebApp).where(WebApp.name == name))
        if app is not None:
            session.delete(app)


def _write_unit(name: str, directory: Path, port: int, runtime: str, command: list[str], settings) -> None:
    """写入 systemd 单元。进程只监听本机端口。"""
    if runtime == "node":
        executable = _node_binary(settings)
        exec_start = " ".join([executable, *command[1:]])
    else:
        relative = command[0][2:] if command[0].startswith("./") else command[0]
        exec_start = " ".join([str(directory / relative), *command[1:]])
    text = "\n".join(
        [
            "[Unit]",
            f"Description=Web app {name}",
            "After=network.target",
            "",
            "[Service]",
            "Type=simple",
            f"User={settings.app_user}",
            f"Group={settings.app_user}",
            f"WorkingDirectory={directory}",
            f"Environment=PORT={port}",
            "Environment=HOST=127.0.0.1",
            f"Environment=BASE_PATH=/s/{name}",
            f"ExecStart={exec_start}",
            "Restart=on-failure",
            "RestartSec=2",
            "MemoryMax=256M",
            "NoNewPrivileges=true",
            "",
            "[Install]",
            "WantedBy=multi-user.target",
            "",
        ]
    )
    path = Path("/etc/systemd/system") / f"site-app-{name}.service"
    path.write_text(text, encoding="utf-8")
    _run(["systemctl", "daemon-reload"])
    _run(["systemctl", "enable", f"site-app-{name}"])


def _remove_unit(name: str) -> None:
    """停掉并删除 systemd 单元。"""
    _control(name, "disable", required=False)
    path = Path("/etc/systemd/system") / f"site-app-{name}.service"
    if path.exists():
        path.unlink()
    _run(["systemctl", "daemon-reload"], required=False)


def _publish_nginx() -> None:
    """按数据库里的工程重写反代，并让 Nginx 重新加载。"""
    settings = get_settings()
    with session_scope() as session:
        apps = session.scalars(select(WebApp).order_by(WebApp.name)).all()
        body = _nginx_text([(item.name, item.port) for item in apps])
    path = Path(settings.nginx_app_conf)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    _run([settings.nginx_bin, "-t"])
    # 这台机器上 nginx -s reload 经常不换上新的 location，重启才能让反代生效
    init_script = Path("/etc/init.d/nginx")
    if init_script.is_file():
        _run([str(init_script), "restart"])
    else:
        _run([settings.nginx_bin, "-s", "reload"])


def _nginx_text(apps: list[tuple[str, int]]) -> str:
    """生成全部 Web 工程的 location。"""
    lines = ["# 由服务站点生成，勿手改\n"]
    for name, port in apps:
        lines.append(
            "\n".join(
                [
                    f"location = /s/{name} {{",
                    f"    return 301 /s/{name}/;",
                    "}",
                    f"location /s/{name}/ {{",
                    "    auth_request /internal/session;",
                    "    error_page 401 = @login_redirect;",
                    f"    proxy_pass http://127.0.0.1:{port}/;",
                    "    proxy_http_version 1.1;",
                    "    proxy_set_header Host $host;",
                    "    proxy_set_header X-Real-IP $remote_addr;",
                    "    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;",
                    "    proxy_set_header X-Forwarded-Proto $scheme;",
                    f"    proxy_set_header X-Forwarded-Prefix /s/{name};",
                    "    proxy_set_header Upgrade $http_upgrade;",
                    '    proxy_set_header Connection "upgrade";',
                    "    proxy_read_timeout 300s;",
                    "}",
                    "",
                ]
            )
        )
    return "".join(lines)


def _wait_health(port: int, health: str) -> None:
    """等待本机进程返回成功状态。"""
    url = f"http://127.0.0.1:{port}{health}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    last = "进程没有在时限内就绪"
    for _ in range(20):
        try:
            with opener.open(url, timeout=1) as response:
                if response.status < 400:
                    return
                last = f"健康检查返回 {response.status}"
        except urllib.error.HTTPError as exc:
            last = f"健康检查返回 {exc.code}"
            if exc.code < 400:
                return
        except Exception as exc:
            last = str(exc)
        _sleep()
    raise AppError(500, last)


def _sleep() -> None:
    """健康检查的间隔。单独放出来，便于测试时替换。"""
    import time

    time.sleep(0.5)


def _live_status(name: str, stored: str) -> str:
    """用 systemd 的实际状态覆盖数据库里的记录。"""
    completed = _run(["systemctl", "is-active", f"site-app-{name}"], required=False)
    if completed is None:
        return stored
    text = completed.stdout.strip()
    if text == "active":
        return "running"
    if text == "failed":
        return "failed"
    return "stopped"


def _control(name: str, action: str, required: bool) -> None:
    """对工程的 systemd 单元执行一个动作。"""
    _run(["systemctl", action, f"site-app-{name}"], required=required)


def _own(directory: Path, user_name: str) -> None:
    """把项目目录交给运行用户。"""
    try:
        import grp
        import pwd
    except ImportError as exc:
        raise AppError(500, "当前系统不能切换运行用户") from exc
    try:
        user = pwd.getpwnam(user_name)
        group = grp.getgrnam(user_name)
    except KeyError as exc:
        raise AppError(500, "运行用户不存在") from exc
    os.chown(directory, user.pw_uid, group.gr_gid)
    for path in directory.rglob("*"):
        os.chown(path, user.pw_uid, group.gr_gid)


def _node_binary(settings) -> str:
    """找到 Node 可执行文件。"""
    configured = settings.node_bin
    candidate = Path(configured)
    if candidate.is_file():
        return str(candidate)
    found = shutil.which(configured)
    if not found:
        raise AppError(500, "服务器未安装 Node")
    return found


def _run(args: list[str], required: bool = True) -> subprocess.CompletedProcess[str] | None:
    """执行系统命令。失败时抛出简短的业务错误。"""
    try:
        completed = subprocess.run(args, capture_output=True, text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        if not required:
            return None
        raise AppError(500, "系统命令没有完成") from exc
    if required and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "系统命令失败").strip()
        raise AppError(500, detail[:300])
    return completed
