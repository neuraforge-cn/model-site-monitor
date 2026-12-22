"""用本地 ASGI 传输验证 MCP 发现、路由和权限，不连接生产服务。"""

import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx2
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from model_site_monitor.core import mcp_proxy as proxy
from model_site_monitor.core.mcp_grants import project_grants
from model_site_monitor.db import session as db
from model_site_monitor.db.models import AdminUser, Base, WebApp


class ProxyTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovery_and_call(self):
        upstream = proxy.MCPServer("test")
        calls = []

        @upstream.tool()
        def echo(value: int) -> dict[str, int]:
            """回显传入的数字。"""
            calls.append(value)
            return {"value": value}

        gateway = proxy.PlatformMCPServer("gateway")

        @gateway.tool()
        def builtin() -> str:
            return "ok"

        app = upstream.streamable_http_app(streamable_http_path="/mcp", stateless_http=True, json_response=True)
        root = Path(self.enterContext(TemporaryDirectory()))
        engine = create_engine(f"sqlite:///{root / 'test.db'}")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.enterContext(patch.object(db, "_session_factory", sessionmaker(bind=engine)))
        self.enterContext(patch.object(proxy, "get_settings", return_value=SimpleNamespace(
            app_port_start=18080, app_port_end=18179)))
        with db.session_scope() as session:
            session.add(AdminUser(id=1, username="test", role="user", password_hash="", password_salt="",
                                  created_at=datetime.now()))
            for i, name in enumerate("abc", 1):
                folder = root / name
                folder.mkdir()
                (folder / "app.json").write_text('{"mcp_path":"/missing"}' if name == "c" else "{}")
                session.add(WebApp(id=i, name=name, root_path=str(folder), port=18079+i, runtime="python",
                                   command_json="[]", status="running", updated_at=datetime.now()))
        client = httpx2.AsyncClient
        token = proxy.current_mcp_user.set({"role": "admin"})
        self.addCleanup(proxy.current_mcp_user.reset, token)
        self.addCleanup(proxy._catalogs.clear)
        with patch.object(
            httpx2, "AsyncClient", side_effect=lambda **kw: client(transport=httpx2.ASGITransport(app=app), **kw)
        ):
            async with upstream.session_manager.run():
                await proxy.refresh_catalogs()
                self.assertEqual(calls, [])
                names = {t.name for t in await gateway.list_tools()}
                self.assertEqual(names, {"builtin", "web__a__echo", "web__b__echo"})
                result = await gateway.call_tool("web__a__echo", {"value": 7})
                self.assertEqual(result.structured_content, {"value": 7}, result)
                viewer = {"role": "user", "username": "test", "user_id": 1}
                proxy.current_mcp_user.set(viewer)
                self.assertEqual([t.name for t in await gateway.list_tools()], ["builtin"])
                project_grants(1, {2})
                self.assertEqual([t.name for t in await gateway.list_tools()], ["builtin", "web__b__echo"])
                catalog_tool = proxy.visible_catalog(viewer)[1][0]
                self.assertEqual(catalog_tool["name"], "web__b__echo")
                self.assertIn("回显传入的数字", catalog_tool["title"])
                self.assertEqual(catalog_tool["original_name"], "echo")
                self.assertEqual(catalog_tool["parameters"][0]["name"], "value")
                self.assertTrue(catalog_tool["parameters"][0]["required"])
                listed = {item.name: item for item in await gateway.list_tools()}
                self.assertEqual(listed["web__b__echo"].title, "回显传入的数字")
                self.assertIn("来自项目 b", listed["web__b__echo"].description)
                self.assertTrue((await gateway.call_tool("web__a__echo", {})).is_error)
                self.assertFalse((await gateway.call_tool("web__b__echo", {"value": 9})).is_error)
                project_grants(1, set())
                self.assertEqual([t.name for t in await gateway.list_tools()], ["builtin"])
                self.assertTrue((await gateway.call_tool("web__b__echo", {"value": 8})).is_error)
                self.assertEqual(calls, [7, 9])
                project_grants(1, {1, 2})
                with db.session_scope() as session:
                    session.delete(session.get(WebApp, 1))
                self.assertEqual([r["id"] for r in project_grants(1) if r["granted"]], [2])

    def test_aliases(self):
        self.assertNotEqual(proxy._alias("a__b", "c"), proxy._alias("a", "b__c"))
        self.assertLessEqual(len(proxy._alias("a" * 60, "b" * 128)), 64)
