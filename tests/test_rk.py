"""RK 工作台入口级集成的回归测试（不联网、不启动 DSH）。"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from app.api import rk
from app.main import app

BASE = Path(__file__).resolve().parent.parent
PLUGIN = BASE / "plugins" / "dsh-rk-workbench"


class RkStatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi.testclient import TestClient
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"TestClient 不可用: {exc}")
        cls.client = TestClient(app)
        cls._up = rk._harness_up
        rk._harness_up = lambda: False  # 不让测试真的去探 3080
        rk._CACHE.clear()

    @classmethod
    def tearDownClass(cls):
        rk._harness_up = cls._up
        rk._CACHE.clear()

    def test_status_shape(self):
        r = self.client.get("/api/rk/status")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        data = d["data"]
        self.assertEqual(data["plugin"]["name"], "dsh-rk-workbench")
        self.assertEqual(data["plugin"]["capabilities"], 6)
        self.assertEqual(len(data["checks"]), 5)
        self.assertFalse(data["verified"])
        self.assertIn("dsh plugin --profile desktop add", data["install_command"])
        self.assertIn("npx @deepseek-ai/dsh", data["npx_command"])
        self.assertEqual(data["harness_url"], "http://127.0.0.1:3080")

    def test_socs_come_from_plugin_single_source(self):
        """SoC 名单只允许来自插件的 lib/soc.js，工具箱不复制一份。"""
        socs = rk._soc_ids()
        self.assertEqual(socs, ["RK3568", "RK3506J", "RK3576", "RK3588"])
        data = self.client.get("/api/rk/status").json()["data"]
        self.assertEqual(data["plugin"]["socs"], socs)

    def test_checks_have_readable_detail(self):
        data = self.client.get("/api/rk/status").json()["data"]
        for c in data["checks"]:
            self.assertIn(c["key"], {"plugin", "node", "dsh", "profile", "harness"})
            self.assertIn(c["level"], {"ok", "warn", "todo"})
            self.assertTrue(c["label"] and c["detail"])

    def test_dsh_cli_probe_finds_desktop_install(self):
        """Windows 桌面版 dsh 不在 PATH, 但要能从默认安装路径只读探到。"""
        from unittest.mock import patch
        with patch.object(rk.shutil, "which", return_value=None), \
             patch.object(rk.Path, "is_file", return_value=True):
            self.assertEqual(rk._find_dsh(), rk._DSH_CLI_CANDIDATES[0])
        with patch.object(rk.shutil, "which", return_value=None), \
             patch.object(rk.Path, "is_file", return_value=False):
            self.assertEqual(rk._find_dsh(), "")

    def test_status_is_cached(self):
        rk._CACHE.clear()
        a = self.client.get("/api/rk/status").json()["data"]
        b = self.client.get("/api/rk/status").json()["data"]
        self.assertEqual(a, b)
        self.assertEqual(len(rk._CACHE), 1)


class RkPluginFilesTests(unittest.TestCase):
    def test_bundle_manifest(self):
        pkg = json.loads((PLUGIN / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["name"], "dsh-rk-workbench")
        self.assertEqual(pkg["dsh"]["bundle"]["patch"], "./cordis.patch.yml")
        self.assertEqual(pkg["dsh"]["client"]["platform"], "web")
        self.assertIn("dsh", pkg["engines"])

    def test_patch_inserts_bundle_row(self):
        text = (PLUGIN / "cordis.patch.yml").read_text(encoding="utf-8")
        self.assertIn("- insert:", text)
        self.assertIn("dsh-rk-workbench", text)

    def test_client_uses_module_loader_and_sooner_slots(self):
        text = (PLUGIN / "client.js").read_text(encoding="utf-8")
        self.assertIn("window.__ModuleLoader__.load", text)
        self.assertIn("sidebar.right.pane.tab", text)
        self.assertIn("inject: ['slots', 'locale']", text)

    def test_host_registers_tools_without_undeclared_service_read(self):
        text = (PLUGIN / "index.js").read_text(encoding="utf-8")
        self.assertIn("ctx.inject(['tools']", text)
        self.assertGreaterEqual(text.count("tool('rk_"), 20)

    def test_toolbox_frontend_wires_the_page(self):
        html = (BASE / "app" / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn('data-page="rk"', html)
        self.assertIn('id="page-rk"', html)
        self.assertIn("/static/js/rk.js", html)
        js = (BASE / "app" / "web" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("window.RK", js)


if __name__ == "__main__":
    unittest.main()
