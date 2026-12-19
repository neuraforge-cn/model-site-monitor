"""项目描述。发布时写入，列表读取。"""

import json
import re
from datetime import datetime
from html import unescape
from pathlib import Path

from model_site_monitor.config.settings import get_settings

_LABEL_PATTERN = re.compile(
    r"(?:项目描述|服务描述|项目简介|简介|描述|说明|description|desc)\s*[:：]\s*(.+)",
    re.IGNORECASE,
)
_CLAUSE_PATTERN = re.compile(r"((?:这是|本项目是|本服务是|用于|用来).{2,160})")
_QUOTE_PATTERN = re.compile(r"[「“\"]([^」”\"]{2,200})[」”\"]")
_META_DESCRIPTION = re.compile(
    r"<meta\s+[^>]*name\s*=\s*['\"]description['\"][^>]*content\s*=\s*['\"]([^'\"]+)['\"]"
    r"|<meta\s+[^>]*content\s*=\s*['\"]([^'\"]+)['\"][^>]*name\s*=\s*['\"]description['\"]",
    re.IGNORECASE,
)
_TITLE_PATTERN = re.compile(r"<title>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_MAX_LENGTH = 200


def remember_published_at(project_name: str) -> datetime:
    """记下这次静态项目的发布时间。"""
    published_at = datetime.now().replace(microsecond=0)
    payload = _read_meta(project_name)
    payload["published_at"] = published_at.isoformat(sep=" ")
    _write_meta(project_name, payload)
    return published_at


def project_published_at(project_dir: Path) -> datetime | None:
    """读取最近发布时间。没有记录时，用 MCP 标识或目录修改时间。"""
    saved = _parse_time(_read_meta(project_dir.name).get("published_at"))
    if saved is not None:
        return saved
    marker = project_dir / ".mcp-publish.json"
    if marker.is_file():
        try:
            payload = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        marked = _parse_time(payload.get("deployed_at") if isinstance(payload, dict) else "")
        if marked is not None:
            meta = _read_meta(project_dir.name)
            meta["published_at"] = marked.isoformat(sep=" ")
            _write_meta(project_dir.name, meta)
            return marked
    fallback = None
    if project_dir.is_dir():
        fallback = datetime.fromtimestamp(project_dir.stat().st_mtime).replace(microsecond=0)
    if fallback is None:
        return None
    payload = _read_meta(project_dir.name)
    payload["published_at"] = fallback.isoformat(sep=" ")
    _write_meta(project_dir.name, payload)
    return fallback


def remember_description(project_dir: Path, description: str = "", note: str = "") -> str:
    """保存项目描述。没有新描述时保留已有内容，仍没有则从站点文件识别。

    输入：项目目录、显式描述、自然语言说明。
    输出：最终采用的描述，识别不到时为空字符串。
    """
    chosen = _from_text(description) or _from_text(note)
    if not chosen:
        chosen = read_saved_description(project_dir.name)
    if not chosen:
        chosen = detect_directory_description(project_dir)
    if chosen:
        _write_saved(project_dir.name, chosen)
    return chosen


def project_description(project_dir: Path) -> str:
    """读取项目描述。已保存的优先，否则从页面或说明文件识别。"""
    saved = read_saved_description(project_dir.name)
    if saved:
        return saved
    if project_dir.is_dir():
        return detect_directory_description(project_dir)
    return ""


def read_saved_description(project_name: str) -> str:
    """读取发布时写入的描述。文件不存在时返回空字符串。"""
    path = _meta_path(project_name)
    if not path.is_file():
        return ""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    text = payload.get("description", "")
    if not isinstance(text, str):
        return ""
    return _one_line(text)


def detect_directory_description(project_dir: Path) -> str:
    """从首页标题、简介或 README 识别描述。"""
    index_text = _read_limited(_find_file(project_dir, ("index.html", "index.htm")))
    if index_text:
        meta = _META_DESCRIPTION.search(index_text)
        if meta:
            content = meta.group(1) or meta.group(2) or ""
            text = _one_line(unescape(content))
            if text:
                return text
        title = _TITLE_PATTERN.search(index_text)
        if title:
            text = _one_line(unescape(title.group(1)))
            if text:
                return text
    readme = _read_limited(_find_file(project_dir, ("README.md", "readme.md", "README.txt")))
    if readme:
        text = _readme_summary(readme)
        if text:
            return text
    package = _read_limited(_find_file(project_dir, ("package.json",)))
    if package:
        try:
            data = json.loads(package)
        except json.JSONDecodeError:
            data = {}
        summary = data.get("description", "") if isinstance(data, dict) else ""
        if isinstance(summary, str):
            return _one_line(summary)
    return ""


def _from_text(text: str) -> str:
    """从一段自然语言里取出项目描述。"""
    raw = text.strip()
    if not raw:
        return ""
    labeled = _LABEL_PATTERN.search(raw)
    if labeled:
        return _one_line(labeled.group(1))
    quoted = _QUOTE_PATTERN.findall(raw)
    if quoted:
        return _one_line(max(quoted, key=len))
    clause = _CLAUSE_PATTERN.search(raw)
    if clause:
        return _one_line(clause.group(1))
    if re.fullmatch(r"(发布|上传|部署|更新)[^。]{0,40}", raw):
        return ""
    if len(raw) <= 80 and "http://" not in raw.lower() and "https://" not in raw.lower():
        return _one_line(raw)
    return ""


def _readme_summary(text: str) -> str:
    """取 README 里第一段正文，跳过标题。"""
    for line in text.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped and not stripped.startswith("```"):
            return _one_line(stripped)
    return ""


def _find_file(project_dir: Path, names: tuple[str, ...]) -> Path | None:
    """在项目根目录查找给定文件名。"""
    for name in names:
        candidate = project_dir / name
        if candidate.is_file():
            return candidate
    return None


def _read_limited(path: Path | None) -> str:
    """读取文件前 200KB，避免把大页面全部放进内存。"""
    if path is None:
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="ignore")[:200_000]
    except OSError:
        return ""


def _one_line(text: str) -> str:
    """整理成一行描述，并限制长度。"""
    compact = re.sub(r"\s+", " ", text).strip(" \t\r\n。.;；")
    if len(compact) <= _MAX_LENGTH:
        return compact
    return compact[:_MAX_LENGTH].rstrip() + "…"


def _write_saved(project_name: str, description: str) -> None:
    """把描述写到数据目录，避免被静态包覆盖。"""
    payload = _read_meta(project_name)
    payload["description"] = description
    _write_meta(project_name, payload)


def _read_meta(project_name: str) -> dict[str, object]:
    """读取项目元数据。文件不存在或损坏时返回空对象。"""
    path = _meta_path(project_name)
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_meta(project_name: str, payload: dict[str, object]) -> None:
    """写入项目元数据。"""
    path = _meta_path(project_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _parse_time(value: object) -> datetime | None:
    """解析发布时间。无法识别时返回空。"""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed.replace(microsecond=0)


def _meta_path(project_name: str) -> Path:
    """描述文件路径。项目名已校验，不能包含路径分隔符。"""
    return Path(get_settings().data_dir) / "project-meta" / f"{project_name}.json"
