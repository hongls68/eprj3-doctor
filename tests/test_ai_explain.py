# -*- coding: utf-8 -*-
"""AI 解读模块单元测试（mock HTTP，不消耗真实 API key）。"""
import io
import json
import unittest
from unittest import mock

from eprj3_doctor.ai_explain import AIExplainError, PROVIDERS, build_prompt, explain
from eprj3_doctor.cli import _run_report
from eprj3_doctor.models import Finding, Report, Severity


class TestAIExplain(unittest.TestCase):
    def test_providers_include_deepseek_and_qwen(self):
        self.assertIn("deepseek", PROVIDERS)
        self.assertIn("qwen", PROVIDERS)
        for p in PROVIDERS.values():
            self.assertTrue(p["base_url"].startswith("https://"))
            self.assertTrue(p["env"].endswith("_KEY"))

    def test_build_prompt_contains_findings(self):
        report = Report(project_root="/tmp/demo")
        report.results.append(
            type("R", (), {"findings": [Finding(Severity.ERROR, "BOM_MISSING_LCSC",
                                                "C1 缺立创编号", "BOM.csv", "补填 C 编号")]})()
        )
        text = build_prompt(report)
        self.assertIn("未通过", text)
        self.assertIn("BOM_MISSING_LCSC", text)
        self.assertIn("C1 缺立创编号", text)

    def test_missing_key_raises(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(AIExplainError):
                explain(Report(project_root="/tmp/demo"), provider="deepseek", api_key=None)

    def test_unknown_provider_raises(self):
        with self.assertRaises(AIExplainError):
            explain(Report(project_root="/tmp/demo"), provider="unknown", api_key="x")

    def test_explain_parses_openai_compatible_response(self):
        report = _run_report(__import__("pathlib").Path("tests/fixtures/bad_bom_project"))
        body = json.dumps({
            "choices": [{"message": {"content": "优先补齐 C1、U1 的立创编号。"}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 30},
        }).encode("utf-8")
        resp = mock.MagicMock()
        resp.read.return_value = body
        resp.__enter__ = mock.Mock(return_value=resp)
        resp.__exit__ = mock.Mock(return_value=False)

        with mock.patch("urllib.request.urlopen", return_value=resp) as m:
            result = explain(report, provider="deepseek", api_key="sk-test")
        self.assertEqual(result.vendor, "DeepSeek")
        self.assertEqual(result.model, "deepseek-chat")
        self.assertIn("立创编号", result.explanation)
        self.assertEqual(result.prompt_tokens, 120)
        self.assertEqual(result.completion_tokens, 30)
        # 校验请求头与 payload 不含敏感信息泄露到 URL
        req = m.call_args[0][0]
        self.assertIn("api.deepseek.com", req.full_url)
        self.assertEqual(req.headers["Authorization"], "Bearer sk-test")
        payload = json.loads(req.data.decode("utf-8"))
        self.assertIn("BOM_MISSING_LCSC", payload["messages"][1]["content"])


if __name__ == "__main__":
    unittest.main()
