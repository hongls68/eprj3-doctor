# eprj3-doctor — 嘉立创EDA 工程体检助手

[![CI](https://github.com/hongls68/eprj3-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/hongls68/eprj3-doctor/actions/workflows/ci.yml)

> #嘉立创EDA AI生态热身赛

一个面向嘉立创EDA专业版 `.eprj3` 文件夹工程的**静态体检工具**。它真实扫描工程目录结构、解析导出的 BOM 与网表，在下单前自动揪出三类高频工程事故：工程文件损坏/缺失、BOM 缺立创编号与位号重复、网表悬空节点。零第三方依赖，纯 Python 标准库实现，跨平台。

## 为什么做这个

硬件工程师在实际交付/下单前，最容易踩的坑往往不是"电路画错"，而是工程数据层面的低级错误：

- **BOM 里某个器件没填立创编号** → SMT 贴片时缺料，整批板卡停在产线；
- **位号重复**（两个 R1）→ 贴装错件，板子功能异常还难排查；
- **网表里某个网络只有 1 个引脚** → 明显的漏连，DRC 未必能全覆盖；
- **`.eprj3` 入口或 sch/pcb 数据为空/缺失** → 工程已经损坏，交付即翻车。

这些检查人工做又慢又容易漏。eprj3-doctor 把它们固化为可复现、可机读、能接入 CI 的自动化体检流程。

## 它如何"真实接入"EDA 工程

本工具不依赖预设结果，数据全部来自真实工程。内含**嘉立创官方教程的真实四层板参考工程**（294 器件），详见 `REAL_DATA.md`。

0. **真实原理图解析（核心）**：`SchematicParser` 直接解析 7.5MB 的真实 `.esch2` 原理图，通过 COMPONENT/ATTR 三表关联提取出 **294 个真实器件**（位号 R1/C1/U4…）、**294 个合法立创编号**、**756 条真实连线**、141 个引脚。`SchematicChecker` 据此校验位号、立创编号并输出证据。这条路径不依赖 EDA 登录或 CLI 会话，可复现性最强。复核：`python -m eprj3_doctor check tests/fixtures/real_project`。

1. **静态接入**：`ProjectScanner` 递归遍历真实的 `.eprj3` 文件夹工程，发现入口文件、`sch/`、`pcb/` 数据、BOM 与网表文件，并逐文件读取（`stat` 大小、CSV/JSON 内容）进行分析。
2. **CLI 接入（完整调用链）**：`cli_bridge` 严格按嘉立创官方 CLI 契约实现——`doctor` 探测端点、`open` 打开工程会话、`invoke --code-file` 在编辑器内执行 `eda.sch_ManufactureData.getBomFile` / `getNetlistFile` / `eda.sch_Drc.check` 导出真实数据、`session close --destroy` 关闭会话。所有命令校验统一的 JSON envelope（顶层 `ok` + 业务 `value`），并用 contextmanager 保证会话异常时也能关闭。CLI 不可用时优雅降级，不阻断静态体检。

3. **一致性校验（真实接入的核心证据）**：`live` 命令从真实工程导出 BOM/网表/DRC 后，`ConsistencyChecker` 将其与工程目录里的静态导出文件对比——位号集合差异、网络名差异、DRC 违规都会被检出。数据来自真实运行的 EDA 工程，不是预设结果。

> 说明：嘉立创官方 CLI 没有顶层 `export netlist/bom` 命令，网表/BOM/DRC 必须通过 `invoke` 执行扩展 API 完成。本工具按此契约实现，并用严格遵守官方 JSON envelope 的 mock CLI（`tests/mock_lceda_pro.py`）在无 EDA 环境验证完整调用链，确保装上真客户端后可直接工作。

## 检查项一览

| 代码 | 级别 | 含义 |
|---|---|---|
| `INT_NO_EPRJ3` | ERROR | 未找到 `.eprj3` 工程入口 |
| `INT_EMPTY_FILE` | ERROR | 工程关键文件为空，可能损坏 |
| `INT_NO_SCHEMATIC` | WARNING | 未识别到原理图数据 |
| `INT_NO_PCB` | WARNING | 未识别到 PCB 数据 |
| `BOM_MISSING_LCSC` | ERROR | 器件缺少合法立创编号（C+数字） |
| `BOM_DUPLICATE_REF` | ERROR | 位号重复 |
| `NET_EMPTY` | ERROR | 网络无任何引脚 |
| `NET_SINGLE_PIN` | WARNING | 网络仅 1 个引脚，疑似悬空 |
| `CONS_BOM_STALE_REFS` | ERROR | 静态 BOM 含真实工程已删除的位号 |
| `CONS_BOM_MISSING_REFS` | ERROR | 真实工程新增位号未同步到静态 BOM |
| `CONS_NET_MISMATCH` | WARNING | 静态网表与真实工程网络名不一致 |
| `CONS_DRC_VIOLATIONS` | ERROR | 真实工程 DRC 检查存在违规 |

带 `CONS_` 前缀的检查项仅在 `live` 或 `--cli-export-dir` 模式（真实 CLI 数据可用）时启用。报告同时给出 **ERROR/WARNING/INFO 计数**、**通过与否**与 **0–100 健康分**，支持 text 与 JSON 两种输出。

### 真实 CLI 验证记录

已在Windows 11 + 嘉立创EDA专业版 4.1.128（winget 安装，可执行文件 `easyeda-pro.exe`）上实测 `doctor → open → invoke(getBomFile/getNetlistFile/sch_Drc.check) → session close` 完整调用链：`doctor` 返回标准 JSON envelope、`open` 返回 sessionId、`invoke --code-file` 成功进入编辑器 API、session 正常关闭。CLI 桥接会自动识别 `lceda-pro` / `easyeda-pro` 两种可执行文件名及常见安装目录（`probe` 可验证）。空工程或非法 .eprj3 会因无有效原理图数据使 BOM/网表导出为空、DRC 拒绝检查，属预期行为；用真实画出的工程即可导出完整数据。

## 环境要求

- Python 3.9+（CI 覆盖 3.10 / 3.13，本地在 3.13 验证）
- 仅标准库；解析 XLSX 时可选 `pip install openpyxl`（不装则自动跳过并提示）
- 可选：嘉立创EDA专业版桌面客户端 v4.1.70+（用于 CLI 接入）

## 安装

```bash
git clone https://github.com/hongls68/eprj3-doctor.git
cd eprj3-doctor
python -m eprj3_doctor --version
```

无需 `pip install`，直接在仓库根目录运行即可。

## 快速开始

### 1. 自检（验证安装是否正确）

```bash
python -m eprj3_doctor selftest
```

预期输出：

```
good_project  : passed=True, health=100 (期望 passed=True)
broken_project: passed=False (期望 passed=False)
SELFTEST OK
```

### 2. 体检一个真实工程

```bash
# 文本报告，打印到屏幕
python -m eprj3_doctor check D:/work/prompt-badge

# JSON 报告，写入文件（便于 CI 消费）
python -m eprj3_doctor check D:/work/prompt-badge -f json -o report.json

# 严格模式：出现 WARNING 也返回非零退出码
python -m eprj3_doctor check D:/work/prompt-badge --strict
```

退出码语义：`0` = 体检通过；`1` = 存在 ERROR（或 `--strict` 下有 WARNING）；`2` = `probe` 未发现 CLI；`3` = `live`/`loginstate` 检测到编辑器未登录/未加载工程。

### 3. 探测 CLI 与登录态

```bash
# CLI 是否可用
python -m eprj3_doctor probe

# 编辑器登录/工程加载状态（live 的前置条件）
python -m eprj3_doctor loginstate D:/work/prompt-badge/prompt-badge.eprj3

# 等待登录（每 3 秒轮询，最长 180 秒）——适合"先跑命令、再去客户端扫码登录"
python -m eprj3_doctor loginstate D:/work/prompt-badge/prompt-badge.eprj3 --wait 180
```

> 实测结论（4.1.128）：编辑器加载 workspace/工程有两个前置条件——
> **运行模式不能为"完全离线模式"**（齿轮设置 → 运行模式 → 在线），且**需登录嘉立创账号**；
> 不满足时 `dmt_Project.getCurrentProjectInfo` / `dmt_Workspace.getCurrentWorkspaceInfo` 均为空，
> BOM/网表导出必然为空。`live` 命令会先做状态预检，条件不满足时以退出码 3 快速失败并给出指引，
> 不会导出一堆空文件。一键真实导出演示：`video/live_demo.bat`。

### 4. 真实接入 EDA（核心加分项）

安装嘉立创EDA专业版桌面客户端（v4.1.70+）并确保 `lceda-pro` 在 PATH 后：

```bash
# 一条命令：打开真实工程 → 导出 BOM/网表/DRC → 一致性校验 → 出报告
python -m eprj3_doctor live "D:/work/prompt-badge/prompt-badge.eprj3" -f json --report-out live_report.json

# 或：先导出，再对已有静态工程做一致性校验
python -m eprj3_doctor check D:/work/prompt-badge --cli-export-dir <导出目录>
```

`live` 会先预检登录/加载状态（未登录时退出码 3 并给指引；`--wait-login 120` 可等待登录），再按官方 CLI 契约执行 `doctor → open → invoke(getBomFile/getNetlistFile/sch_Drc.check) → session close`，导出的数据与工程静态文件逐项比对。这一步的数据来自真实运行的 EDA 工程。

### 5. 一个真实输出示例

对内置 `bad_bom_project` 体检（节选）：

```
体检结论  : 未通过 ✗
健康分    : 51/100
问题统计  : ERROR=3  WARNING=1  INFO=0
----------------------------------------------------------------
✗ [BOM] BOM_DUPLICATE_REF [BOM.csv :: R1]
    位号 R1 在 BOM 中重复出现 2 次，会导致贴装错误。
    → 建议: 检查重复行，确保每个位号唯一。
! [NETLIST] NET_SINGLE_PIN [netlist.json :: NC_PIN]
    网络 NC_PIN 只有 1 个引脚（U1-PA5），疑似悬空。
```

## 测试

```bash
python -m unittest discover -s tests -t . -v
```

共 **44 个测试案例**，覆盖扫描器、四类检查器、报告渲染、CLI 退出码、完整 CLI bridge 调用链（mock）、一致性校验、`live` 端到端流程与登录态预检（含"未登录快速失败"路径）。当前全部通过，并由 **GitHub Actions CI**（Python 3.10 / 3.13 双版本矩阵）在每次 push 时自动复跑，CI 中还包含对真实工程 fixture 的体检断言。

## 演示视频与证据

- `docs/demo-real-terminal.mp4` — **真实终端录屏**：在 Windows 控制台里真实执行 selftest / 坏 BOM 检出 / 真实工程解析 / 全量测试，无任何后期加工；
- `video/eprj3-doctor-demo.mp4` — 分镜解说版（场景、操作、异常处理、完成情况）；
- `docs/real_project_report.json` — 对官方教程真实四层板工程（294 器件）的体检 JSON 输出，可直接核对；
- `REAL_DATA.md` — 真实工程数据来源与复现步骤。

`tests/mock_lceda_pro.py` 是一个严格遵守官方 JSON envelope 契约的 mock CLI，让完整调用链在没有安装 EDA 的机器上也能被验证。

## 项目结构

```
eprj3-doctor/
├── eprj3_doctor/
│   ├── __init__.py          # 包元信息
│   ├── __main__.py          # python -m 入口
│   ├── cli.py               # 命令行解析与调度
│   ├── cli_bridge.py        # lceda-pro CLI 完整调用链（doctor/open/invoke/close）
│   ├── schematic_parser.py  # 真实 .esch2 原理图解析（三表关联，294 器件）
│   ├── models.py            # 数据模型（Finding/Report/...）
│   ├── scanner.py           # 工程目录扫描
│   ├── report.py            # text/json 报告渲染
│   └── checks/              # 检查器
│       ├── base.py
│       ├── integrity.py     # 完整性检查
│       ├── bom.py           # BOM 立创编号/位号检查
│       ├── netlist.py       # 网表悬空检查
│       ├── schematic.py     # 真实原理图解析检查
│       └── consistency.py   # CLI 真实数据一致性校验
├── tests/
│   ├── test_scanner.py      # 5 例
│   ├── test_checks.py       # 6 例
│   ├── test_cli.py          # 4 例
│   ├── test_cli_bridge.py   # 11 例（mock CLI 完整调用链）
│   ├── test_consistency.py  # 5 例
│   ├── test_live.py         # 2 例（端到端）
│   ├── test_schematic.py    # 5 例（真实工程解析）
│   ├── test_loginstate.py   # 6 例（登录态预检与未登录快速失败）
│   ├── mock_lceda_pro.py    # 官方契约 mock CLI（含未登录模拟开关）
│   └── fixtures/            # good/bad/broken + real_project（真实294器件工程）
├── REAL_DATA.md             # 真实工程数据说明（证据与复现）
├── video/
│   ├── eprj3-doctor-demo.mp4 # 演示成片（真实命令输出渲染，约50秒）
│   ├── 录制脚本.md           # 演示视频分镜+口播稿
│   ├── 视频简介.txt          # 发布文案（含参赛话题）
│   ├── make_video.py         # 成片渲染脚本（PIL+ffmpeg）
│   ├── record_terminal.py    # 真实终端录屏（gdigrab）
│   ├── demo_session.bat      # 录屏演示命令序列
│   ├── live_demo.bat         # 登录后一键真实导出演示
│   ├── capture_outputs.py    # 真实命令输出捕获脚本
│   ├── make_slides.py        # 分镜图生成脚本
│   ├── captures/             # 真实命令输出素材
│   └── slides/               # 7 张分镜图
├── .github/workflows/ci.yml # GitHub Actions CI（3.10/3.13 矩阵 + 真实工程断言）
├── docs/
│   ├── real_project_report.json # 真实工程体检 JSON 样例
│   └── demo-real-terminal.mp4  # 真实终端录屏演示
├── 验收表.md                # 目标验收表
├── SUBMIT.md                # 赛事提交清单
└── README.md
```

## 已知限制

- 不直接执行 SPICE 仿真或电磁/热仿真（CLI 本身也不支持）；
- XLSX BOM 需 `openpyxl`，未安装时跳过（推荐导出 CSV）；
- `.eprj3` 专有内部数据结构随客户端版本演进，本工具以导出数据与目录结构为稳定契约；
- 检查规则以"降低下单事故"为目标，不替代完整的 ERC/DRC。

## License

Apache-2.0
