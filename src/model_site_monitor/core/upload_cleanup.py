"""清理发布过程中产生的上传压缩包和 base64 文件。"""

from pathlib import Path

_BASE64_SUFFIXES = {".b64", ".base64"}
_ZIP_SUFFIXES = {".zip"}


def drop_upload_artifacts(directory: Path) -> None:
    """删除源码根目录中的上传 zip，以及项目内的 base64 文件。

    输入：解压后的项目目录。
    输出：无。目录不存在时直接返回。
    """
    if not directory.is_dir():
        return
    for path in directory.iterdir():
        if path.is_file() and path.suffix.lower() in _BASE64_SUFFIXES | _ZIP_SUFFIXES:
            path.unlink(missing_ok=True)
    nested = directory / "www-web"
    if nested.is_dir():
        for path in nested.iterdir():
            if path.is_file() and path.suffix.lower() in _BASE64_SUFFIXES:
                path.unlink(missing_ok=True)
    for path in directory.rglob("*"):
        if path.is_file() and path.suffix.lower() in _BASE64_SUFFIXES:
            path.unlink(missing_ok=True)


def cleanup_package_file(package_path: Path) -> None:
    """删除本次落盘的 zip，以及同名的 base64 文件。"""
    package_path.unlink(missing_ok=True)
    for suffix in (".b64", ".base64"):
        package_path.with_suffix(suffix).unlink(missing_ok=True)
        Path(str(package_path) + suffix).unlink(missing_ok=True)
