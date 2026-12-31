# 模型兼容性与可复现验证记录（v0.3.0）

> #嘉立创EDA AI生态热身赛 · 工具生态赛道
> 依据官方要求：同一作品版本 + 同一组测试样例实测不同厂商；每家注明**模型名称及版本、测试样例、预期结果、运行命令**；只统计实测通过者，同一家厂商只计一次；未配置 key 的厂商不编造结果。

## 任务 A：AI 解读体检报告

- **测试样例**：`tests/fixtures/bad_bom_project`（故意埋入缺立创编号、位号重复、单引脚悬空网络的坏 BOM 工程，健康分 51/100）
- **预期结果**：基于真实体检事实输出自然语言解读，含修复优先级、下单/贴片风险与可执行修复步骤；API key 不落盘、不篡改体检结果
- **通过标准**：返回非空；提到 C1/U1 缺编号、R1 重复、NC_PIN；给出修复步骤

| 厂商 | 模型名称及版本 | 运行命令 | 耗时 | tokens | 结果 |
|---|---|---|---|---|---|
| DeepSeek | `deepseek-chat`（官方 API 别名，不提供固定快照版本） | `python -m eprj3_doctor ai tests/fixtures/bad_bom_project --provider deepseek` | 3.05s | 404 / 268 | ✅ 通过 |
| 通义千问 | `qwen-plus`（官方 API 别名） | `python -m eprj3_doctor ai tests/fixtures/bad_bom_project --provider qwen` | 5.64s | 439 / 232 | ✅ 通过 |
| Kimi | `kimi-k3`（Moonshot 官方 API；该 key 授权 kimi-k3 / kimi-k3.1-pro） | `python -m eprj3_doctor ai tests/fixtures/bad_bom_project --provider kimi --model kimi-k3` | 12.77s | 468 / 518 | ✅ 通过 |
| 智谱 GLM | — | — | — | — | 未实测（未配置 key） |
| 豆包 | — | — | — | — | 未实测（未配置 key） |

一键复跑（配哪家 key 测哪家，不含 key 落盘）：

```bash
python -m eprj3_doctor ai tests/fixtures/bad_bom_project --provider all --out docs/model_compatibility.json
```

原始机读记录：见 `docs/model_compatibility.json` 的 `results` 与 `docs/ai_validation.json`。

## 任务 B：AI 在嘉立创 EDA 中绘制电路（`draw` 子命令）

- **统一需求**：「5V 电源经限流电阻驱动一个红色 LED 指示灯，用 2 脚 XH-2A 接口供电（1 脚 VCC、2 脚 GND）」
- **预期结果**：模型输出合法结构化电路 JSON → 本地确定性校验通过 → 真实写入 `.eprj3` 工程 → 磁盘落盘计数与网表逐引脚核对 0 不一致
- **通过标准**：JSON 合法、通过本地校验、成功写入原理图并落盘、网表核对无差异

| 厂商 | 模型名称及版本 | 运行命令 | 耗时 | tokens | 结果 |
|---|---|---|---|---|---|
| DeepSeek | `deepseek-flash`（请求别名 `deepseek-chat`，取 API 响应 `model` 字段） | `python -m eprj3_doctor draw "5V 电源经限流电阻驱动一个红色 LED 指示灯，用 2 脚 XH-2A 接口供电（1 脚 VCC、2 脚 GND）" --provider deepseek --project docs/ai_draw_sample --out docs/ai_draw_validation.json` | 1.14s | 2199 / 180 | ✅ 通过 |
| Kimi | `kimi-k3`（Moonshot 官方 API；取响应 `model` 字段） | `python -m eprj3_doctor draw "5V 电源经限流电阻驱动一个红色 LED 指示灯，用 2 脚 XH-2A 接口供电（1 脚 VCC、2 脚 GND）" --provider kimi --model kimi-k3 --project docs/ai_draw_sample_kimi --out docs/ai_draw_validation_kimi.json` | 28.03s | 2311 / 1198 | ✅ 通过 |
| 通义千问 | `qwen-plus`（DashScope 兼容模式 API；取响应 `model` 字段） | `python -m eprj3_doctor draw "5V 电源经限流电阻驱动一个红色 LED 指示灯，用 2 脚 XH-2A 接口供电（1 脚 VCC、2 脚 GND）" --provider qwen --project docs/ai_draw_sample_qwen --out docs/ai_draw_validation_qwen.json` | 6.15s | 2603 / 254 | ✅ 通过 |

**真机核验证据**（`docs/ai_draw_validation.json`，示例工程 `docs/ai_draw_sample/`）：
- 器件 4 个：`C1 / D1 / J1 / R1`（全部为真实立创库编号 C14663 / C2286 / C2908600 / C21190）；
- 源文件落盘：`WIRE 8` 条、`ATTR key="NET"` 8 个，网络 `VCC / LED_A / GND`，无 `.tmp` 残留；
- 网表逐引脚核对（`sch_ManufactureData.getNetlistFile`）：8 个已连引脚 **0 个不一致**；
- 对生成工程跑 `eprj3-doctor check`：结论通过，健康分 97/100。

**Kimi 真机核验证据**（`docs/ai_draw_validation_kimi.json`，示例工程 `docs/ai_draw_sample_kimi/`）：
- 器件 3 个：`D1 / J1 / R1`（模型按同一需求给出不含退耦电容的最小实现，均为真实立创库编号 C2286 / C2908600 / C21190）；
- 源文件落盘：`WIRE 6` 条、`ATTR key="NET"` 6 个，网络 `VCC / LED_A / GND`，无 `.tmp` 残留；
- 网表逐引脚核对：6 个已连引脚 **0 个不一致**；
- 对生成工程跑 `eprj3-doctor check`：结论通过，健康分 97/100。

**通义千问真机核验证据**（`docs/ai_draw_validation_qwen.json`，示例工程 `docs/ai_draw_sample_qwen/`）：
- 器件 3 个：`D1 / J1 / R1`（与 Kimi 一致的最小实现，均为真实立创库编号 C2286 / C2908600 / C21190）；
- 源文件落盘：`WIRE 6` 条、`ATTR key="NET"` 6 个，网络 `VCC / LED_A / GND`，无 `.tmp` 残留；
- 网表逐引脚核对：6 个已连引脚 **0 个不一致**；
- 对生成工程跑 `eprj3-doctor check`：结论通过，健康分 97/100。

> 任务 B 的其余厂商（智谱 GLM / 豆包）当前环境未配置对应 API key，标为「未实测」，不写入通过名单。配好 key 后用同样的 `draw` 命令即可按同一任务追加实测。

## 现有限制（与官方教程一致）

- AI 生成的原理图**仍需在嘉立创 EDA 中人工核对网表后再下单**；
- CLI 不支持 SPICE 仿真，不支持 PCB 电磁/热仿真，3D 光追需手动操作；
- 模型仅输出结构化电路 JSON，布线与落盘由本地确定性校验器与官方源数据 API 完成；校验不通过时直接报错，不用模板静默顶替。
