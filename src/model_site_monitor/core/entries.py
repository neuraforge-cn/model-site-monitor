"""项目可访问入口。根目录没有首页时，改用一级子目录。"""

import re
from html import unescape
from pathlib import Path

_INDEX_NAMES = ("index.html", "index.htm")
_TITLE_PATTERN = re.compile(r"<title>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_DIR_LABELS = {
    "admin": "管理端",
    "portal": "门户",
    "web": "网站",
    "www": "网站",
    "h5": "移动端",
    "mobile": "移动端",
    "pc": "电脑端",
    "docs": "文档",
    "doc": "文档",
}


def project_entries(project_dir: Path, public_url: str) -> list[dict[str, str]]:
    """列出项目可打开的页面。

    输入：项目目录和项目根地址。
    输出：按钮名称和访问地址。根目录有首页时只返回这一条。
    """
    root_url = public_url if public_url.endswith("/") else public_url + "/"
    if _has_index(project_dir):
        return [{"name": "进入", "url": root_url}]
    entries: list[dict[str, str]] = []
    if project_dir.is_dir():
        for child in sorted(project_dir.iterdir(), key=lambda item: item.name):
            if not child.is_dir() or child.name.startswith(".") or not _has_index(child):
                continue
            entries.append({"name": _entry_name(child), "url": f"{root_url}{child.name}/"})
    if not entries:
        return [{"name": "进入", "url": root_url}]
    return entries


def _has_index(directory: Path) -> bool:
    """目录里有 Nginx 会打开的首页。"""
    return any((directory / name).is_file() for name in _INDEX_NAMES)


def _entry_name(directory: Path) -> str:
    """按一级子目录识别按钮名称。"""
    folder = directory.name.strip()
    if re.search(r"[\u4e00-\u9fff]", folder):
        return folder
    mapped = _DIR_LABELS.get(folder.lower())
    if mapped:
        return mapped
    title = _page_title(directory)
    if title:
        return title
    return folder


def _page_title(directory: Path) -> str:
    """读取子目录首页标题，用作不认识的目录名。"""
    for name in _INDEX_NAMES:
        path = directory / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")[:20_000]
        except OSError:
            return ""
        matched = _TITLE_PATTERN.search(text)
        if not matched:
            return ""
        title = re.sub(r"\s+", " ", unescape(matched.group(1))).strip()
        if title.lower() in {"", "index", "home", directory.name.lower()}:
            return ""
        return title[:40]
    return ""
