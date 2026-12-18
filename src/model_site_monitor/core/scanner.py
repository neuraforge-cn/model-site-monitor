"""从 Nginx 配置和网站根目录发现站点，并遍历其中的模型文件。"""

import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from loguru import logger

from model_site_monitor.config.settings import Settings

MODEL_EXTENSIONS = {
    ".glb",
    ".gltf",
    ".obj",
    ".fbx",
    ".stl",
    ".ply",
    ".usdz",
    ".onnx",
    ".pt",
    ".pth",
    ".safetensors",
    ".bin",
    ".pkl",
    ".gguf",
    ".h5",
    ".pdparams",
}
SKIP_DIR_NAMES = {".git", ".svn", "node_modules", "__pycache__", ".idea"}
SKIP_CONF_NAMES = {"0.fastcgi_cache.conf", "0.site_total_log_format.conf", "0.websocket.conf", "waf2monitor_data.conf", "phpfpm_status.conf"}
MAX_DEPTH = 8
MAX_FILES = 5000


@dataclass
class DiscoveredSite:
    """扫描前识别出的一个网站目录。"""

    name: str
    root_path: str
    server_name: str
    source: str


@dataclass
class DiscoveredAsset:
    """目录中的一个文件。"""

    rel_path: str
    file_name: str
    extension: str
    is_model: int
    size_bytes: int
    modified_at: datetime


@dataclass
class SiteScan:
    """一个站点及其文件清单。"""

    site: DiscoveredSite
    assets: list[DiscoveredAsset] = field(default_factory=list)


def discover_sites(settings: Settings) -> list[DiscoveredSite]:
    """只扫描固定静态根目录下的一级子目录，每个子目录是一个项目。

    输入：配置中的 project_root。
    输出：项目列表。根目录不存在时会创建。
    """
    # 项目目录由 Nginx root 直接对外，扫描结果必须和磁盘一级目录一致
    root = Path(settings.project_root)
    root.mkdir(parents=True, exist_ok=True)
    sites: list[DiscoveredSite] = []
    try:
        children = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError as exc:
        logger.error("列出项目根目录失败 path={} error={}", root, exc)
        return []
    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        sites.append(
            DiscoveredSite(
                name=child.name,
                root_path=str(child.resolve()),
                server_name="",
                source="project",
            )
        )
    return sites


def scan_sites(settings: Settings) -> list[SiteScan]:
    """发现站点并读取每个目录中的文件。

    输入：运行配置。
    输出：每个站点一份文件清单。单个目录无法读取时跳过并写日志。
    """
    scans: list[SiteScan] = []
    for site in discover_sites(settings):
        # 目录消失或无权限时保留其他站点的结果
        try:
            assets = list_assets(Path(site.root_path))
        except OSError as exc:
            logger.error("读取站点目录失败 path={} error={}", site.root_path, exc)
            assets = []
        scans.append(SiteScan(site=site, assets=assets))
    return scans


def list_assets(root: Path) -> list[DiscoveredAsset]:
    """遍历站点根目录下的文件。

    输入：站点根目录。
    输出：文件清单，最多 MAX_FILES 条。隐藏目录和依赖目录不进入。
    异常：根目录不存在时抛出 FileNotFoundError。
    """
    if not root.is_dir():
        raise FileNotFoundError(root)
    assets: list[DiscoveredAsset] = []
    # 限制深度和数量，避免大目录把 1.8G 内存的机器扫满
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        depth = len(current.relative_to(root).parts)
        dirnames[:] = [name for name in dirnames if _keep_dir(name)]
        if depth >= MAX_DEPTH:
            dirnames[:] = []
        for filename in filenames:
            if filename.startswith("."):
                continue
            file_path = current / filename
            asset = _read_asset(root, file_path)
            if asset is None:
                continue
            assets.append(asset)
            if len(assets) >= MAX_FILES:
                return assets
    return assets


def is_model_file(path: Path) -> bool:
    """按扩展名判断是否为模型文件。"""
    return path.suffix.lower() in MODEL_EXTENSIONS


def resolve_inside(root: Path, relative_path: str) -> Path:
    """把相对路径解析到站点根目录之内。

    输入：站点根目录和用户传入的相对路径。
    输出：解析后的绝对路径。
    异常：路径为空、越界或指向根目录本身时抛出 ValueError。
    """
    # 去掉绝对路径和盘符，只保留相对部分
    cleaned = relative_path.replace("\\", "/").lstrip("/")
    if cleaned == "" or cleaned == ".":
        raise ValueError("路径不能是站点根目录")
    root_resolved = root.resolve()
    target = (root_resolved / cleaned).resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise ValueError("路径超出站点目录")
    return target


def _sites_from_nginx(vhost_dir: str) -> list[DiscoveredSite]:
    """读取宝塔 vhost 目录里的站点 root。"""
    directory = Path(vhost_dir)
    if not directory.is_dir():
        logger.warning("Nginx 站点目录不存在 path={}", vhost_dir)
        return []
    sites: list[DiscoveredSite] = []
    for conf in directory.glob("*.conf"):
        if conf.name in SKIP_CONF_NAMES or conf.name.startswith("0."):
            continue
        try:
            text = conf.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            logger.error("读取 Nginx 配置失败 file={} error={}", conf, exc)
            continue
        sites.extend(_sites_in_conf(text))
    return sites


def _sites_in_conf(text: str) -> list[DiscoveredSite]:
    """从一个配置文件的 server 块提取站点。"""
    sites: list[DiscoveredSite] = []
    for block in _server_blocks(text):
        root_path = _first_www_root(block)
        if root_path is None:
            continue
        server_name = _server_name(block)
        sites.append(
            DiscoveredSite(
                name=Path(root_path).name or server_name or root_path,
                root_path=root_path,
                server_name=server_name,
                source="nginx",
            )
        )
    return sites


def _sites_from_directories(www_root: str) -> list[DiscoveredSite]:
    """把网站根目录下的每个一级目录视为一个网站。"""
    root = Path(www_root)
    if not root.is_dir():
        logger.warning("网站根目录不存在 path={}", www_root)
        return []
    sites: list[DiscoveredSite] = []
    try:
        children = list(root.iterdir())
    except OSError as exc:
        logger.error("列出网站根目录失败 path={} error={}", www_root, exc)
        return []
    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        resolved = str(child.resolve())
        sites.append(
            DiscoveredSite(
                name=child.name,
                root_path=resolved,
                server_name="",
                source="directory",
            )
        )
    return sites


def _server_blocks(text: str) -> list[str]:
    """按花括号切出 server 块正文。"""
    blocks: list[str] = []
    cursor = 0
    while True:
        match = re.search(r"server\s*\{", text[cursor:])
        if match is None:
            return blocks
        start = cursor + match.end() - 1
        depth = 0
        end = None
        for pos in range(start, len(text)):
            if text[pos] == "{":
                depth += 1
            elif text[pos] == "}":
                depth -= 1
                if depth == 0:
                    end = pos
                    break
        if end is None:
            return blocks
        blocks.append(text[start + 1:end])
        cursor = end + 1


def _first_www_root(block: str) -> str | None:
    """取 server 块中位于网站目录下的 root。"""
    roots = re.findall(r"(?m)^\s*root\s+([^;]+);", block)
    cleaned = [item.strip().strip("'\"") for item in roots]
    for item in cleaned:
        if "/www/wwwroot" in item.replace("\\", "/"):
            return str(Path(item).resolve()) if Path(item).is_dir() else None
    for item in cleaned:
        path = Path(item)
        if path.is_dir():
            return str(path.resolve())
    return None


def _server_name(block: str) -> str:
    """取第一个有意义的 server_name。"""
    match = re.search(r"(?m)^\s*server_name\s+([^;]+);", block)
    if match is None:
        return ""
    names = [item for item in match.group(1).split() if item not in {"_", "localhost"}]
    return " ".join(names)


def _keep_dir(name: str) -> bool:
    """判断子目录是否继续遍历。"""
    return name not in SKIP_DIR_NAMES and not name.startswith(".")


def _read_asset(root: Path, file_path: Path) -> DiscoveredAsset | None:
    """读取单个文件的大小和修改时间。读不到时返回 None。"""
    try:
        stat = file_path.stat()
    except OSError as exc:
        logger.warning("读取文件信息失败 path={} error={}", file_path, exc)
        return None
    if not file_path.is_file():
        return None
    extension = file_path.suffix.lower()
    return DiscoveredAsset(
        rel_path=file_path.relative_to(root).as_posix(),
        file_name=file_path.name,
        extension=extension,
        is_model=1 if is_model_file(file_path) else 0,
        size_bytes=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime),
    )
