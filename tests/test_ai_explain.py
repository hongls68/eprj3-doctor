"""AI 解读模块单元测试（mock HTTP，不消耗真实 API key）。"""

import json
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from eprj3_doctor.ai_explain import (
    PROVIDERS,
    AIExplainError,
    build_prompt,
    build_validation_record,
    explain,
)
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
        with mock.patch.dict("os.environ", {}, clear=True), self.assertRaises(AIExplainError):
            explain(Report(project_root="/tmp/demo"), provider="deepseek", api_key=None)

    def test_unknown_provider_raises(self):
        with self.assertRaises(AIExplainError):
            explain(Report(project_root="/tmp/demo"), provider="unknown", api_key="x")

    def test_explain_parses_openai_compatible_response(self):
        report = _run_report(Path("tests/fixtures/bad_bom_project"))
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

    def test_all_five_providers_switchable(self):
        """5 家厂商 preset 齐全、URL 与环境变量唯一，换模型后调用链一致。"""
        self.assertEqual(set(PROVIDERS), {"deepseek", "qwen", "kimi", "glm", "doubao"})
        envs = [p["env"] for p in PROVIDERS.values()]
        self.assertEqual(len(envs), len(set(envs)))
        report = _run_report(Path("tests/fixtures/bad_bom_project"))
        body = json.dumps({
            "choices": [{"message": {"content": "修复建议"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }).encode("utf-8")
        for name, preset in PROVIDERS.items():
            resp = mock.MagicMock()
            resp.read.return_value = body
            resp.__enter__ = mock.Mock(return_value=resp)
            resp.__exit__ = mock.Mock(return_value=False)
            with mock.patch("urllib.request.urlopen", return_value=resp) as m:
                res = explain(report, provider=name, api_key="sk-test")
            self.assertEqual(res.vendor, preset["name"])
            self.assertEqual(res.model, preset["model"])
            self.assertIn(preset["base_url"].split("/")[2], m.call_args[0][0].full_url)

    def test_http_error_and_malformed_response(self):
        """HTTP 4xx 与畸形返回都降级为 AIExplainError，不带崩工具。"""
        report = Report(project_root="/tmp/demo")
        http_err = urllib.error.HTTPError(
            "https://api.deepseek.com/chat/completions", 401, "Unauthorized", {}, None
        )
        http_err.read = lambda: b'{"error":"bad key"}'
        with mock.patch("urllib.request.urlopen", side_effect=http_err), \
                self.assertRaisesRegex(AIExplainError, "HTTP 401"):
            explain(report, provider="deepseek", api_key="bad")
        resp = mock.MagicMock()
        resp.read.return_value = b'{"unexpected": true}'
        resp.__enter__ = mock.Mock(return_value=resp)
        resp.__exit__ = mock.Mock(return_value=False)
        with mock.patch("urllib.request.urlopen", return_value=resp), \
                self.assertRaisesRegex(AIExplainError, "返回格式异常"):
            explain(report, provider="deepseek", api_key="sk-test")

    def test_reasoning_model_temperature_fallback(self):
        """推理模型拒绝 temperature 时自动去掉重试一次，仍返回正常解读。"""
        report = Report(project_root="/tmp/demo")
        bad_temp = urllib.error.HTTPError(
            "https://api.moonshot.cn/v1/chat/completions", 400, "Bad Request", {}, None
        )
        bad_temp.read = lambda: b'{"error":{"message":"invalid temperature: only 1 is allowed"}}'
        ok_body = json.dumps({
            "choices": [{"message": {"content": "修复建议"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }).encode("utf-8")
        ok_resp = mock.MagicMock()
        ok_resp.read.return_value = ok_body
        ok_resp.__enter__ = mock.Mock(return_value=ok_resp)
        ok_resp.__exit__ = mock.Mock(return_value=False)
        with mock.patch("urllib.request.urlopen", side_effect=[bad_temp, ok_resp]) as m:
            res = explain(report, provider="kimi", model="kimi-k3", api_key="sk-test")
        self.assertEqual(res.explanation, "修复建议")
        self.assertEqual(m.call_count, 2)
        self.assertNotIn("temperature", json.loads(m.call_args[0][0].data.decode("utf-8")))

    def test_validation_record_has_official_fields_without_key(self):
        """生成的验证记录含官方全部字段，且绝不泄露 API key。"""
        report = _run_report(Path("tests/fixtures/bad_bom_project"))
        results = [{"provider": "deepseek", "vendor": "DeepSeek", "model": "deepseek-chat",
                    "explanation": "修复", "elapsed_seconds": 3.05,
                    "prompt_tokens": 404, "completion_tokens": 268}]
        cmd = "python -m eprj3_doctor ai tests/fixtures/bad_bom_project --provider all"
        record = build_validation_record(report, results, cmd)
        self.assertEqual(record["vendors"], ["DeepSeek"])
        self.assertIn("verification_note", record)
        r = record["results"][0]
        for field in ("model", "model_version", "test_sample", "expected_result",
                      "run_command", "passed"):
            self.assertIn(field, r)
        self.assertTrue(r["passed"])
        self.assertEqual(r["run_command"], cmd)
        self.assertNotIn("sk-", json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
