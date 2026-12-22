"""发布完成后删除上传用的 zip 和 base64。"""

import tempfile
import unittest
from pathlib import Path

from model_site_monitor.core.upload_cleanup import cleanup_package_file, drop_upload_artifacts


class UploadCleanupTests(unittest.TestCase):
    def test_drop_root_and_www_web_upload_files(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            package = root / "www-web"
            package.mkdir()
            (root / "app.json").write_text("{}", encoding="utf-8")
            (root / "upload.zip").write_bytes(b"PK")
            (root / "upload.b64").write_text("YQ==", encoding="utf-8")
            (package / "server.js").write_text("console.log(1)\n", encoding="utf-8")
            (package / "app.b64").write_text("YQ==", encoding="utf-8")
            nested = root / "assets"
            nested.mkdir()
            keep_zip = nested / "demo.zip"
            keep_zip.write_bytes(b"PK")
            drop_upload_artifacts(root)
            self.assertTrue((root / "app.json").is_file())
            self.assertTrue((package / "server.js").is_file())
            self.assertTrue(keep_zip.is_file())
            self.assertFalse((root / "upload.zip").exists())
            self.assertFalse((root / "upload.b64").exists())
            self.assertFalse((package / "app.b64").exists())

    def test_cleanup_package_and_sidecar_base64(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            package = root / "mcp-web.zip"
            sidecar = root / "mcp-web.b64"
            package.write_bytes(b"PK")
            sidecar.write_text("YQ==", encoding="utf-8")
            cleanup_package_file(package)
            self.assertFalse(package.exists())
            self.assertFalse(sidecar.exists())
