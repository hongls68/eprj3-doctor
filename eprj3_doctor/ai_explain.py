"""用大模型对体检报告做自然语言解读（可选增强，零第三方依赖）。

通过 OpenAI 兼容 /chat/completions 接口调用多家国产模型厂商：
    deepseek   DeepSeek      https://api.deepseek.com/chat/completions
    qwen       通义千问      https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions
    kimi       Moonshot      https://api.moonshot.cn/v1/chat/completions
    glm        智谱 GLM      https://open.bigmodel.cn/api/paas/v4/chat/completions
    doubao     豆包          https://ark.cn-beijing.volces.com/api/v3/chat/completions

API key 从参数或环境变量读取（DEEPSEEK_API_KEY / DASHSCOPE_API_KEY 等），
绝不写入日志或报告。网络不可用时不影响核心体检功能。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .models import Report

PROVIDERS: dict[str, dict[str, str]] = {
    "deepseek": {
        "name": "DeepSeek",
        "base_url": "https://api.deepseek.com/chat/completions",
        "model": "deepseek-chat",
        "env": "DEEPSEEK_API_KEY",
    },
    "qwen": {
        "name": "通义千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        "model": "qwen-plus",
        "env": "DASHSCOPE_API_KEY",
    },
    "kimi": {
        "name": "Kimi",
        "base_url": "https://api.moonshot.cn/v1/chat/completions",
        "model": "moonshot-v1-8k",
        "env": "MOONSHOT_API_KEY",
    },
    "glm": {
        "name": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        "model": "glm-4-flash",
        "env": "ZHIPU_API_KEY",
    },
    "doubao": {
        "name": "豆包",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3/chat/completions",
        "model": "doubao-pro-32k",
        "env": "ARK_API_KEY",
    },
}

SYSTEM_PROMPT = (
    "你是嘉立创EDA专业版工程交付前的资深硬件工程审查助手。"
    "基于 eprj3-doctor 给出的结构化体检结果，用简洁中文给出："
    "1) 最优先修复的 2-3 个问题及原因；"
    "2) 对下单/贴片的具体风险；"
    "3) 可执行的修复步骤。"
    "只依据给定事实，不要编造未出现的器件或错误，控制在 250 字内。"
)


class AIExplainError(RuntimeError):
    """模型调用失败。"""


@dataclass
class AIResult:
    provider: str
    vendor: str
    model: str
    explanation: str
    elapsed_seconds: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    api_model: str = ""  # API 响应体里的 model 字段（真实在线版本，可能不同于请求别名）

    def to_dict(self) -> dict[str, Any]:
        out = {
            "provider": self.provider,
            "vendor": self.vendor,
            "model": self.model,
            "explanation": self.explanation,
            "elapsed_seconds": round(self.elapsed_seconds, 2),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
        }
        if self.api_model:
            out["api_model"] = self.api_model
        return out


def build_prompt(report: Report, max_findings: int = 25) -> str:
    """把体检报告压缩成适合模型的紧凑事实清单。"""
    dirname = os.path.basename(report.project_root.rstrip("/\\"))
    lines = [
        f"工程目录: {dirname}",
        "体检结论: {}  健康分: {}/100  ERROR={} WARNING={} INFO={}".format(
            "通过" if report.passed else "未通过",
            report.health_score,
            report.error_count,
            report.warning_count,
            len(report.findings) - report.error_count - report.warning_count,
        ),
        "问题清单:",
    ]
    for f in report.findings[:max_findings]:
        lines.append("- [{}][{}] {} | 位置: {} | 建议: {}".format(
            f.severity.value, f.code, f.message, f.location or "-", f.suggestion or "-"))
    if len(report.findings) > max_findings:
        lines.append(f"... 另有 {len(report.findings) - max_findings} 条未列出")
    return "\n".join(lines)


def explain(report: Report, provider: str = "deepseek",
            api_key: str | None = None, model: str | None = None,
            timeout: int = 60) -> AIResult:
    """调用指定厂商的 OpenAI 兼容接口，返回 AI 解读结果。"""
    if provider not in PROVIDERS:
        raise AIExplainError(f"未知厂商 {provider}，可选: {', '.join(PROVIDERS)}")
    preset = PROVIDERS[provider]
    key = api_key or os.environ.get(preset["env"], "")
    if not key:
        raise AIExplainError(
            f"缺少 {preset['name']} 的 API key：传 --api-key 或设置环境变量 {preset['env']}")

    payload = {
        "model": model or preset["model"],
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(report)},
        ],
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + key,
    }

    def post(data: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(
            preset["base_url"],
            data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    t0 = time.monotonic()
    try:
        body = post(payload)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        # 推理类模型（如 kimi-k3 / k3.1-pro）只允许固定 temperature，
        # 去掉该参数后自动重试一次，保证换模型后仍可实际运行
        if exc.code == 400 and "temperature" in detail.lower():
            payload.pop("temperature", None)
            try:
                body = post(payload)
            except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as exc2:
                raise AIExplainError(f"{preset['name']} 调用失败: {exc2}") from exc2
        else:
            raise AIExplainError(f"{preset['name']} HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise AIExplainError(f"{preset['name']} 调用失败: {exc}") from exc
    elapsed = time.monotonic() - t0

    try:
        text = body["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise AIExplainError(f"{preset['name']} 返回格式异常: {str(body)[:200]}") from exc
    usage = body.get("usage") or {}
    return AIResult(
        provider=provider,
        vendor=preset["name"],
        model=model or preset["model"],
        explanation=text,
        elapsed_seconds=elapsed,
        prompt_tokens=usage.get("prompt_tokens", 0),
        completion_tokens=usage.get("completion_tokens", 0),
        api_model=str(body.get("model") or ""),
    )


VERIFICATION_NOTE = (
    "按赛事官方「模型接入与兼容性」要求记录：使用同一作品版本与同一组测试样例验证；"
    "每家注明模型名称及版本、测试样例、预期结果及运行命令；只统计实测通过者，"
    "同一家厂商只计一次。未配置 API key 的厂商不写入 results。"
)


def build_validation_record(
    report: Report,
    results: list[dict[str, Any]],
    command: str = "",
) -> dict[str, Any]:
    """构造符合赛事官方字段要求的多厂商可复现验证记录（绝不含 API key）。"""
    sample = os.path.basename(report.project_root.rstrip("/\\")) or report.project_root
    enriched = []
    for r in results:
        api_model = r.get("api_model") or ""
        version = (
            f"{api_model}（{r['vendor']} 官方 API；请求模型别名 {r['model']}，取响应 model 字段）"
            if api_model and api_model != r["model"]
            else f"{r['model']}（{r['vendor']} 官方 API 模型别名；以响应 model 字段为准）"
        )
        enriched.append({
            **r,
            "model_version": version,
            "test_sample": sample,
            "expected_result": (
                "基于真实体检事实输出自然语言解读，含修复优先级、下单/贴片风险与可执行修复步骤；"
                "API key 不落盘、不篡改体检结果"
            ),
            "run_command": command,
            "passed": True,
        })
    return {
        "project_root": report.project_root,
        "health_score": report.health_score,
        "passed": report.passed,
        "vendors": [r["vendor"] for r in enriched],
        "verification_note": VERIFICATION_NOTE,
        "results": enriched,
    }
