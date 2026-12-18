"""按项目相对路径读写 JSON 文件。"""

import json
from pathlib import Path

from model_site_monitor.config.settings import get_settings
from model_site_monitor.core.deploy import _safe_name
from model_site_monitor.core.service import AppError

_MAX_BYTES = 1024 * 1024
_BLOCKED_NAMES = {".mcp-publish.json"}


def read_project_json(project_name: str, relative_path: str) -> dict[str, object]:
    """读取已发布项目中的 JSON 文件。

    输入：项目名、相对路径。
    输出：项目名、相对路径和解析后的 JSON 内容。
    异常：项目或文件不存在、路径非法或 JSON 不规范时抛出 AppError。
    """
    name = _safe_name(project_name)
    root = _project_root(name)
    target = _safe_json_path(root, relative_path)
    if not target.is_file():
        raise AppError(404, "JSON 文件不存在")
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise AppError(500, "读取 JSON 文件失败") from exc
    payload = _parse_json(text, "文件不是规范 JSON")
    return {
        "project_name": name,
        "path": target.relative_to(root).as_posix(),
        "content": payload,
    }


def update_project_json(project_name: str, relative_path: str, content: str) -> dict[str, object]:
    """覆盖写入项目中的 JSON 文件。文件不存在时创建。

    输入：项目名、相对路径、JSON 字符串。
    输出：项目名、相对路径、是否新建，以及写入后的对象。
    异常：项目不存在、路径非法或 JSON 不规范时抛出 AppError。
    """
    name = _safe_name(project_name)
    root = _project_root(name)
    target = _safe_json_path(root, relative_path)
    payload = _parse_json(content, "提交的 JSON 不规范")
    created = not target.exists()
    if target.exists() and not target.is_file():
        raise AppError(400, "目标路径不是文件")
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    encoded = text.encode("utf-8")
    if len(encoded) > _MAX_BYTES:
        raise AppError(400, "JSON 文件超过大小限制")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target.with_name(target.name + ".tmp")
    temp_path.write_bytes(encoded)
    temp_path.replace(target)
    target.chmod(0o644)
    return {
        "project_name": name,
        "path": target.relative_to(root).as_posix(),
        "created": created,
        "content": payload,
    }


def _project_root(project_name: str) -> Path:
    """定位已部署的静态项目或 Web 工程目录。"""
    settings = get_settings()
    static_root = (Path(settings.project_root) / project_name).resolve()
    if static_root.is_dir():
        return static_root
    web_root = (Path(settings.app_root) / project_name).resolve()
    if web_root.is_dir():
        return web_root
    raise AppError(404, "项目不存在")


def _safe_json_path(root: Path, relative_path: str) -> Path:
    """把相对路径限制在项目目录内，并且只允许 JSON 文件。"""
    raw = relative_path.strip().replace("\\", "/")
    if not raw or raw.startswith("/") or raw.endswith("/"):
        raise AppError(400, "文件相对路径不合法")
    parts = Path(raw).parts
    if any(part in {"", ".", ".."} for part in parts):
        raise AppError(400, "文件相对路径不合法")
    if any(part == ".git" for part in parts):
        raise AppError(400, "不能访问该路径")
    if parts[-1] in _BLOCKED_NAMES or not parts[-1].lower().endswith(".json"):
        raise AppError(400, "只能读写 JSON 文件")
    target = (root / raw).resolve()
    if root not in target.parents:
        raise AppError(400, "文件相对路径不合法")
    return target


def _parse_json(content: str, message: str) -> object:
    """解析 JSON 字符串，拒绝空内容和不规范文本。"""
    text = content.strip()
    if not text:
        raise AppError(400, message)
    if len(text.encode("utf-8")) > _MAX_BYTES:
        raise AppError(400, "JSON 内容超过大小限制")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise AppError(400, message) from exc
