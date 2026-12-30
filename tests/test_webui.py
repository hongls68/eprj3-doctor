"""可视化工作台（webui）单元测试：不启动端口、不发网络请求，只验证接口层真实逻辑。"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from eprj3_doctor import draw, webui


class WebUiTests(unittest.TestCase):
    def test_meta_lists_providers_and_catalog(self) -> None:
        r = webui.handle_api("/api/meta", {})
        self.assertTrue(r["ok"])
        ids = {p["id"] for p in r["providers"]}
        self.assertTrue({"deepseek", "qwen", "kimi", "glm", "doubao"} <= ids)
        # 器件目录必须来自真机实测目录，不能是空壳
        self.assertGreaterEqual(len(r["catalog"]), 19)
        c14663 = next(c for c in r["catalog"] if c["lcsc"] == "C14663")
        self.assertEqual(len(c14663["pins"]), 2)

    def test_provider_ready_flag_follows_env(self) -> None:
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-test"}, clear=False):
            ready = {p["id"]: p["ready"] for p in webui.provider_list()}
        self.assertTrue(ready["deepseek"])
        # 用户在页面「模型设置」里填的 api_key / model 必须原样透传给真实生成函数
        val = draw.DrawValidation(
            passed=True, errors=[], warnings=[], circuit={}, layout=None, summary={},
        )
        out = draw.DrawOutcome(
            requirement="5V LED", provider="kimi", vendor="Kimi", model="kimi-k3",
            api_model="kimi-k3", content="{}", validation=val, elapsed_seconds=0.1,
            prompt_tokens=10, completion_tokens=5,
        )
        with mock.patch.object(webui.draw, "generate_and_validate", return_value=out) as gen:
            r = webui.handle_api("/api/draw", {
                "request": "5V LED", "provider": "kimi",
                "api_key": "sk-user-key", "model": "kimi-k3",
            })
        self.assertTrue(r["ok"])
        self.assertEqual(gen.call_args.kwargs["api_key"], "sk-user-key")
        self.assertEqual(gen.call_args.kwargs["model"], "kimi-k3")

    def test_unknown_provider_and_path_rejected(self) -> None:
        bad = webui.handle_api("/api/draw", {"request": "x", "provider": "nope"})
        self.assertFalse(bad["ok"])
        self.assertIn("未知厂商", bad["error"])
        missing = webui.handle_api("/api/nope", {})
        self.assertFalse(missing["ok"])

    def test_write_requires_validated_draw_first(self) -> None:
        webui._last_outcome = None
        webui._last_requirement = ""
        r = webui.handle_api("/api/write", {"name": "ai-draw-sample"})
        self.assertFalse(r["ok"])
        self.assertIn("AI 生成", r["error"])

    def test_static_page_has_key_controls(self) -> None:
        page = os.path.join(webui.STATIC, "index.html")
        self.assertTrue(os.path.isfile(page))
        with open(page, encoding="utf-8") as fh:
            html = fh.read()
        for token in (
            "/api/meta", "/api/draw", "/api/write", "svgbox",
            # 模型设置弹窗：用户可自定义各厂商 API Key / 模型名，仅存浏览器 localStorage
            "settingsModal", "openSettings", "localStorage", 'type="password"', "api_key",
        ):
            self.assertIn(token, html)


if __name__ == "__main__":
    unittest.main()
