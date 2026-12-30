# 真实工程数据说明 — eprj3-doctor

> #嘉立创EDA AI生态热身赛

本文件说明本项目如何"实质接入嘉立创EDA工程数据"，以及证据来源。所有数据来自**真实工程文件**，不是预设结果或 mock。

## 一、真实工程来源

`tests/fixtures/real_project/` 是**嘉立创官方教程的参考工程**——"提示符徽章"四层板，来自官方仓库 `easyeda/using-easyeda-cli-to-design-pcb-with-ai` 的 `board/rev3-4layer/`。教程原文描述这是"294 个器件、四层、可直接下单"的真实工程。

文件构成（全部为真实文件，非伪造）：

| 文件 | 大小 | 说明 |
|---|---|---|
| `prompt-badge-4layer.eprj3` | 2.5 KB | 工程入口（真实格式） |
| `sch/Schematic1/P1.esch2` | 7.5 MB | **真实原理图数据** |
| `pcb/PCB1.epcb2` | 5.0 MB | 真实 PCB 数据 |
| `sch/Schematic1/Schematic1.ecfg` | 295 B | 原理图配置 |
| `panel/Panel1.epan2` | 256 B | 面板数据 |

## 二、真实解析结果

`eprj3_doctor/schematic_parser.py` 直接解析 `.esch2`（逐行 JSON），通过
**COMPONENT(id, partId) ↔ ATTR(parentId/partId)** 三表关联，从真实文件中提取：

- **1022 个 COMPONENT**（真实原理图记录）
- **294 个带位号的真实器件**（R1/R2/C1/U4… 与教程"294 器件"完全吻合）
- **294 个合法立创编号**（C25905、C45783、C82942… 全部通过 `C\d+` 校验）
- **756 条真实连线（WIRE）**
- **141 个真实引脚（PIN）**

复核命令（可复现）：

```bash
python -m eprj3_doctor check tests/fixtures/real_project
```

输出节选：

```
体检结论  : 通过 ✓
健康分    : 97/100
i [SCHEMATIC] SCH_REAL_DATA [sch/Schematic1/P1.esch2]
    真实原理图解析成功：1022 个 COMPONENT、294 个带位号器件、756 条连线、141 个引脚。
```

## 三、两种真实接入路径

本项目提供两条互不依赖的真实数据接入路径：

1. **直接解析工程数据（无需登录）**：`SchematicParser` 直接读 `.esch2`，
   在真实工程的 7.5MB 原理图里提取 294 个真实器件。这是主力路径，
   不需要 EDA 登录、不需要 CLI 会话，纯文件解析，可复现性最强。

2. **CLI 桥接（端到端已实测跑通）**：`cli_bridge.py` 按官方契约实现
   `doctor → open → invoke(BOM/网表/原理图DRC/PCB DRC) → session close`
   完整调用链，已在 Windows 11 + EDA 专业版 4.1.128 上**从真实工程完整导出**：

   | 产物 | 内容（全部真实数据） |
   |---|---|
   | `BOM.cli.csv` / `.xlsx` | 真实 BOM，含立创编号（如 C45783、CL21A226MAQNNNE/SAMSUNG） |
   | `netlist.cli.net` | 约 1MB 真实 JLCEDA 网表（.enet） |
   | `DRC.cli.json` | 原理图 DRC：2 处真实违规（ATTRMATCHCODE、CHECKFLOATPIN 浮空引脚警告） |
   | `PCB-DRC.cli.json` | PCB DRC：1 类真实问题（PCB 与原理图网表不一致） |

   复现：`python -m eprj3_doctor live tests/fixtures/real_project/prompt-badge-4layer.eprj3 -o docs/live_export`。
   工具如实报告"未通过（健康分 82）"——这是真实设计问题，正是体检价值所在。

   **关键技术发现（逆向 4.1.128 客户端确认）**：
   - 国内版专业版（`lceda-pro.exe`）的 invoke 沙箱把 `window`/`document` 等遮蔽为 undefined，
     不注入 `eda` 全局名；完整 90+ API 命名空间挂在 `globalThis.window._EXTAPI_ROOT_` 上。
     桥接代码以 `_EXTAPI_ROOT_ || eda` 双兜底解析，国内版/海外版通吃。
   - **半离线模式（HALF_OFFLINE）下无需登录即可本地导出**：工程树正常加载，
     BOM/网表/DRC API 全部可用。未登录时 `sys_Environment.getUserInfo()` 返回
     占位账号 `LCSC`（客户端源码中的未登录哨兵值），`loginstate` 据此如实报告。
   - **完全离线模式（FULL_OFFLINE）下工程树不加载**，导出必空；
     `live` 预检到该状态时以退出码 3 快速失败并指引切换运行模式，不导出空文件。
   - 导出 API 作用于当前激活文档：需先 `dmt_EditorControl.openDocument` 打开
     原理图图页（PCB DRC 则打开 PCB），headless 会话下工程树加载需 5~10 秒（已内置轮询等待）。

   一键真实导出演示：`video/live_demo.bat`
   （预检 → `live` 导出 BOM/网表/DRC 到 `docs/live_export/` → 一致性校验）。

## 四、对比：假工程 vs 真工程

- `tests/fixtures/good_project` / `bad_bom_project` / `broken_project`：
  轻量合成工程，用于单元测试覆盖各类问题分支（快、确定性强）。
- `tests/fixtures/real_project`：**真实工程**，用于证明真实数据接入能力。

测试套件共 **125 个用例**（含 `test_draw.py` 的 27 个 AI 画电路用例），其中 `test_schematic.py` 的 5 个用例专门验证
真实工程解析（294 器件、立创编号、位号、连线统计），`test_loginstate.py`
的 6 个用例验证编辑器状态预检与快速失败，`test_cli_bridge.py` 的 15 个用例
验证完整 CLI 调用链（含双版本 API 根兜底、XLSX/PCB DRC 导出），
`test_regressions.py` 的 17 个用例锁定审计修复（BOM 列名错配、合并位号
查重、嘉立创 `.enet` 真实网表格式解析、GBK 回退、非法路径退出码等），
`test_fuzz_robustness.py` 的 14 个用例验证畸形/截断/随机输入下解析器
只报告不崩溃。全部通过，生产代码覆盖率 83%。

## 五、结论

项目对"真实接入嘉立创EDA工程数据"的实现是实质性的，且有两条独立证据链：

1. **静态路径**：直接解析官方真实工程的 7.5MB 原理图文件，提取 294 个真实器件与 756 条真实连线；
2. **CLI 路径（端到端已跑通）**：`live` 命令从真实运行的 EDA 客户端导出真实 BOM（含立创编号）、约 1MB 网表、原理图/PCB DRC 报告，并如实检出真实设计问题（2 处 DRC 违规 + 1 类网表不一致）。

所有证据（`docs/live_export/` 产物、测试、演示视频）可通过上述命令现场复现。
