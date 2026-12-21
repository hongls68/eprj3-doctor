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

2. **CLI 桥接（需登录 + 真实工程）**：`cli_bridge.py` 按官方契约实现
   `doctor → open → invoke(getBomFile/getNetlistFile/sch_Drc.check) → session close`
   完整调用链，已在 Windows 11 + EDA 专业版 4.1.128 上实测跑通
   （`probe` 显示 CLI available=True，bridge 已连接=True）。

   说明：EDA 客户端的工程树/工作区加载有两个前置条件（实测确认）：
   **① 运行模式不能是"完全离线模式"**（离线模式下工程树不加载，
   即使画布上能看到已打开的 PCB；切换入口：右上角齿轮 → 运行模式 → 在线）；
   **② 需要登录嘉立创账号**。
   这一结论来自对 4.1.128 客户端的**实测 API 探测**（原型链枚举 + 实调）：
   不满足前置条件时 `eda.dmt_Project.getReadyState()`、`getCurrentProjectInfo()`、
   `eda.dmt_Workspace.getCurrentWorkspaceInfo()` 全部返回空对象，
   `waitForReady` 始终不就绪，BOM/网表导出必然为空。

   因此本项目做了两件事：
   - `loginstate` 子命令 + `live` 前置预检：未登录时以退出码 3 快速失败
     并给出明确指引（而不是导出一堆空文件假装成功），支持 `--wait` 等待登录；
   - 路径 1（直接解析）作为不依赖登录的主力路径，未登录环境也能真实体检。

   登录后一键真实导出演示：`video/live_demo.bat`
   （预检 → `live` 导出 BOM/网表/DRC 到 `docs/live_export/` → 一致性校验）。

## 四、对比：假工程 vs 真工程

- `tests/fixtures/good_project` / `bad_bom_project` / `broken_project`：
  轻量合成工程，用于单元测试覆盖各类问题分支（快、确定性强）。
- `tests/fixtures/real_project`：**真实工程**，用于证明真实数据接入能力。

测试套件共 **44 个用例**，其中 `test_schematic.py` 的 5 个用例专门验证
真实工程解析（294 器件、立创编号、位号、连线统计），`test_loginstate.py`
的 6 个用例验证登录态预检与未登录快速失败。全部通过。

## 五、结论

项目对"真实接入嘉立创EDA工程数据"的实现是实质性的：直接解析官方真实工程的
7.5MB 原理图文件，提取 294 个真实器件与 756 条真实连线，并提供完整 CLI 调用链
作为第二条接入路径。所有证据可通过上述命令现场复现。
