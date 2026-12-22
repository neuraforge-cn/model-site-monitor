"""打包类 Web 工程必须把部署包放在 www-web 后再上传。"""

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from model_site_monitor.core.deploy import _extract_zip
from model_site_monitor.core.service import AppError
from model_site_monitor.core.webapp import load_manifest, package_root


def _write_manifest(folder: Path, runtime: str, command: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "app.json").write_text(
        json.dumps({"runtime": runtime, "command": command}),
        encoding="utf-8",
    )


class WebappPackageTests(unittest.TestCase):
    def test_node_requires_www_web(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _write_manifest(root, "node", ["node", "server.js"])
            (root / "server.js").write_text("console.log(1)\n", encoding="utf-8")
            with self.assertRaises(AppError) as raised:
                load_manifest(root, require_package_dir=True)
            self.assertIn("www-web", raised.exception.message)
            self.assertIn("源码根目录", raised.exception.message)

    def test_node_starts_from_www_web(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _write_manifest(root, "node", ["node", "server.js"])
            package = root / "www-web"
            package.mkdir()
            (package / "server.js").write_text("console.log(1)\n", encoding="utf-8")
            runtime, command, health = load_manifest(root, require_package_dir=True)
            self.assertEqual(runtime, "node")
            self.assertEqual(command, ["node", "server.js"])
            self.assertEqual(health, "/")
            self.assertEqual(package_root(root, runtime), package)

    def test_java_jar_must_be_inside_www_web(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            package = root / "www-web"
            _write_manifest(package, "java", ["java", "-jar", "app.jar"])
            (package / "app.jar").write_bytes(b"PK\x03\x04jar")
            runtime, command, _health = load_manifest(root, require_package_dir=True)
            self.assertEqual(runtime, "java")
            self.assertEqual(command[2], "app.jar")
            self.assertTrue((root / "app.json").is_file())

    def test_go_binary_must_be_inside_www_web(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _write_manifest(root, "go", ["./app"])
            package = root / "www-web"
            package.mkdir()
            (package / "app").write_bytes(b"\x7fELF" + b"\x00" * 12)
            runtime, command, _health = load_manifest(root, require_package_dir=True)
            self.assertEqual(runtime, "go")
            self.assertEqual(command, ["./app"])

    def test_python_keeps_root_layout(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _write_manifest(root, "python", ["python", "app.py"])
            (root / "app.py").write_text("print(1)\n", encoding="utf-8")
            runtime, command, _health = load_manifest(root, require_package_dir=True)
            self.assertEqual(runtime, "python")
            self.assertEqual(command, ["python", "app.py"])
            self.assertEqual(package_root(root, runtime), root)

    def test_legacy_node_without_www_web_can_still_load(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _write_manifest(root, "node", ["node", "server.js"])
            (root / "server.js").write_text("console.log(1)\n", encoding="utf-8")
            runtime, _command, _health = load_manifest(root)
            self.assertEqual(runtime, "node")
            self.assertEqual(package_root(root, runtime), root)

    def test_extract_keeps_www_web_folder(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            archive = root / "pkg.zip"
            staging = root / "staging"
            staging.mkdir()
            with zipfile.ZipFile(archive, "w") as zipped:
                zipped.writestr("www-web/app.json", '{"runtime":"node","command":["node","server.js"]}')
                zipped.writestr("www-web/server.js", "console.log(1)\n")
            _extract_zip(archive, staging, 1024 * 1024, keep_top_names=("www-web",))
            self.assertTrue((staging / "www-web" / "server.js").is_file())
            runtime, _command, _health = load_manifest(staging, require_package_dir=True)
            self.assertEqual(runtime, "node")
