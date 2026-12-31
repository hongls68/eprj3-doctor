<p align="center">
  <a href="https://hongls68.github.io/eprj3-doctor/">
    <img src="https://hongls68.github.io/eprj3-doctor/assets/readme-hero.png" alt="eprj3-doctor — 嘉立创EDA 专业版 .eprj3 工程 · 下单前体检助手：坏 BOM 拦截、位号重复、网表悬空、CLI 真实导出、AI 修复建议" width="100%">
  </a>
</p>

<p align="center">
  <a href="https://github.com/hongls68/eprj3-doctor/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/hongls68/eprj3-doctor/actions/workflows/ci.yml/badge.svg"></a>
  <a href="CHANGELOG.md"><img alt="Version" src="https://hongls68.github.io/eprj3-doctor/assets/badges/version.svg"></a>
  <img alt="Python" src="https://hongls68.github.io/eprj3-doctor/assets/badges/python.svg">
  <a href="LICENSE"><img alt="License" src="https://hongls68.github.io/eprj3-doctor/assets/badges/license.svg"></a>
  <a href="tests/"><img alt="Tests" src="https://hongls68.github.io/eprj3-doctor/assets/badges/tests.svg"></a>
  <a href="https://hongls68.github.io/eprj3-doctor/"><img alt="Demo" src="https://hongls68.github.io/eprj3-doctor/assets/badges/demo.svg"></a>
</p>

> #嘉立创EDA AI生态热身赛

**在线可视化主页**：https://hongls68.github.io/eprj3-doctor/ （GitHub Pages，含真实体检演示、模型兼容性、演示视频）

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
2. **CLI 接入（完整调用链，已实测跑通）**：`cli_bridge` 严格按嘉立创官方 CLI 契约实现——`doctor` 探测端点、`open` 打开工程会话、`invoke --code-file` 在编辑器内执行 `sch_ManufactureData.getBomFile` / `getNetlistFile` / `sch_Drc.check` / `pcb_Drc.check` 导出真实数据、`session close --destroy` 关闭会话。所有命令校验统一的 JSON envelope（顶层 `ok` + 业务 `value`），并用 contextmanager 保证会话异常时也能关闭。CLI 不可用时优雅降级，不阻断静态体检。

   > 跨版本兼容要点（逆向 4.1.128 客户端确认）：国内版专业版（`lceda-pro.exe`）的 invoke 沙箱不注入 `eda` 全局名，完整 API 树挂在渲染进程 `window._EXTAPI_ROOT_` 上；海外版（`easyeda-pro.exe`）则注入 `eda`。桥接代码以 `globalThis.window._EXTAPI_ROOT_ || eda` 双兜底解析 API 根，两个版本通吃。

3. **一致性校验（真实接入的核心证据）**：`live` 命令从真实工程导出 BOM/网表/DRC 后，`ConsistencyChecker` 将其与工程目录里的静态导出文件对比——位号集合差异、网络名差异、DRC 违规都会被检出。数据来自真实运行的 EDA 工程，不是预设结果。

> 说明：嘉立创官方 CLI 没有顶层 `export netlist/bom` 命令，网表/BOM/DRC 必须通过 `invoke` 执行扩展 API 完成。本工具按此契约实现，并用严格遵守官方 JSON envelope 的 mock CLI（`tests/mock_lceda_pro.py`）在无 EDA 环境验证完整调用链，确保装上真客户端后可直接工作。

## 架构与数据流

一张图看清"数据从哪来、经过谁、出什么结果"。左侧是主链路，右侧是 `live` 模式额外挂上去的真实 CLI 调用链。

<p align="center">
  <img src="https://hongls68.github.io/eprj3-doctor/assets/readme-arch.png" alt="eprj3-doctor 架构与数据流：输入真实工程数据 → scanner/schematic_parser/BOM·netlist 解析 → integrity/bom/netlist/schematic/consistency 五类检查器 → 健康分与 text/JSON 报告，可选 ai_explain；右侧为 live 模式 doctor → open → invoke → session close 的真实 CLI 链路" width="100%">
</p>

四层之间没有反向依赖：解析层只产出结构化数据，检查层只消费数据并产出 `Finding`，输出层只负责渲染。所以加一条检查规则 = 在 `checks/` 下加一个类，不用动扫描器和 CLI。`live` 与静态 `check` 共用同一套检查器，区别只在于多了一份来自真实编辑器的导出数据可比对。

## 检查项一览

| 代码 | 级别 | 含义 |
|---|---|---|
| `INT_NO_EPRJ3` | ERROR | 未找到 `.eprj3` 工程入口 |
| `INT_EMPTY_FILE` | ERROR | 工程关键文件为空，可能损坏 |
| `INT_NO_SCHEMATIC` | WARNING | 未识别到原理图数据 |
| `INT_NO_PCB` | WARNING | 未识别到 PCB 数据 |
| `BOM_MISSING_LCSC` | ERROR | 器件缺少合法立创编号（C+数字） |
| `BOM_DUPLICATE_REF` | ERROR | 位号重复 |
| `BOM_BAD_REF_FORMAT` | WARNING | 位号不符合常规格式（字母前缀+数字，如 R1/C23/U1A；兼容逗号合并位号） |
| `NET_EMPTY` | ERROR | 网络无任何引脚 |
| `NET_SINGLE_PIN` | WARNING | 网络仅 1 个引脚，疑似悬空 |
| `NET_UNCONNECTED_PINS` | INFO | 存在未连接引脚（.enet 网表中 net 为空的引脚，NC 脚属正常） |
| `CONS_BOM_STALE_REFS` | ERROR | 静态 BOM 含真实工程已删除的位号 |
| `CONS_BOM_MISSING_REFS` | ERROR | 真实工程新增位号未同步到静态 BOM |
| `CONS_NET_MISMATCH` | WARNING | 静态网表与真实工程网络名不一致 |
| `CONS_DRC_VIOLATIONS` | ERROR | 真实工程 DRC 检查存在违规 |

带 `CONS_` 前缀的检查项仅在 `live` 或 `--cli-export-dir` 模式（真实 CLI 数据可用）时启用。报告同时给出 **ERROR/WARNING/INFO 计数**、**通过与否**与 **0–100 健康分**，支持 text 与 JSON 两种输出。

> 网表解析按**文件内容嗅探**（而非扩展名）分派，支持三种格式：简化 JSON（`[{"net":..., "pins":[...]}]` 或 `{"nets":[...]}` 包装）、**嘉立创EDA专业版 `.enet` 真实格式**（顶层 `components` + `pinInfoMap`，网络归属藏在 `pinInfoMap[pin].net`，据此重建 网络→引脚 映射并汇总未连接引脚）、简化文本（每行 `NET_NAME pin1 pin2 ...`）。`live` 导出的 `netlist.cli.net` 扩展名是 `.net` 但内容是 JSON，内容嗅探保证不会被误判。BOM CSV 兼容 UTF-8（含 BOM）与 GBK/GB18030 回退解码。

### 真实 CLI 验证记录（端到端已跑通）

已在 Windows 11 + 嘉立创EDA专业版 4.1.128 上**端到端实测** `live` 命令：`doctor → open → invoke(getBomFile/getNetlistFile/sch_Drc.check/pcb_Drc.check) → session close` 全链路，从真实 294 器件工程导出：

- `BOM.cli.csv` / `BOM.cli.xlsx` — 真实 BOM（含立创编号 C45783 等）；
- `netlist.cli.net` — 约 1MB 真实 JLCEDA 网表；
- `DRC.cli.json` — 原理图 DRC（检出 2 处真实违规：ATTRMATCHCODE、CHECKFLOATPIN 浮空引脚警告）；
- `PCB-DRC.cli.json` — PCB DRC（检出 1 类真实问题：PCB 与原理图网表不一致）。

工具如实报告"未通过（健康分 82）"——这是**真实设计问题**，不是工具缺陷。产物已随仓库提交在 `docs/live_export/`，可现场复现：

```bash
python -m eprj3_doctor live tests/fixtures/real_project/prompt-badge-4layer.eprj3 -o docs/live_export
```

> 运行模式说明（4.1.128 实测）：**半离线模式（HALF_OFFLINE）下无需登录即可本地导出** BOM/网表/DRC（`sys_Environment.getUserInfo()` 返回占位账号 `LCSC` 即未登录哨兵值）；**完全离线模式（FULL_OFFLINE）下工程树不加载**，导出必空，`live` 会以退出码 3 快速失败并指引切换到半离线/在线模式。CLI 桥接自动识别 `lceda-pro` / `easyeda-pro` 两种可执行文件（`probe` 可验证）。

## 环境要求

- Python 3.9+（CI 覆盖 3.9 / 3.11 / 3.13，本地在 3.13 验证）
- 仅标准库；解析 XLSX 时可选 `pip install openpyxl`（不装则自动跳过并提示）
- 可选：嘉立创EDA专业版桌面客户端 v4.1.70+（用于 CLI 接入）

## 安装 / 体验

**方式一：pip 一行安装（推荐，30 秒体验，无需克隆仓库）**

```bash
pip install git+https://github.com/hongls68/eprj3-doctor.git

eprj3-doctor selftest                          # 内置示例工程自检，验证安装
eprj3-doctor check D:/work/你的工程目录          # 体检任意 .eprj3 工程
```

安装后 `eprj3-doctor` 命令全局可用；自检使用**包内自带示例工程**（`eprj3_doctor/samples/`），不依赖仓库目录结构。

**方式二：源码直接运行（零安装）**

```bash
git clone https://github.com/hongls68/eprj3-doctor.git
cd eprj3-doctor
python -m eprj3_doctor --version
```

无需 `pip install`，直接在仓库根目录运行即可（`python -m eprj3_doctor` 与 `eprj3-doctor` 命令完全等价）。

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

> 实测结论（4.1.128）：`loginstate` 会报告运行模式（半离线/完全离线）、账号状态（未登录时显示占位账号 LCSC）、
> 工程加载情况。**半离线模式下未登录也能本地导出 BOM/网表/DRC**；完全离线模式下工程树不加载、导出必空。
> `live` 命令会先做状态预检，条件不满足时以退出码 3 快速失败并给出指引，不会导出一堆空文件。
> 一键真实导出演示：`video/live_demo.bat`。

### 4. 真实接入 EDA（核心加分项）

安装嘉立创EDA专业版桌面客户端（v4.1.70+）并确保 `lceda-pro` 在 PATH 后：

```bash
# 一条命令：打开真实工程 → 导出 BOM/网表/DRC → 一致性校验 → 出报告
python -m eprj3_doctor live "D:/work/prompt-badge/prompt-badge.eprj3" -f json --report-out live_report.json

# 或：先导出，再对已有静态工程做一致性校验
python -m eprj3_doctor check D:/work/prompt-badge --cli-export-dir <导出目录>
```

`live` 会先预检编辑器运行模式/工程加载状态（完全离线模式下退出码 3 并给指引），再按官方 CLI 契约执行 `doctor → open → invoke(BOM/网表/原理图DRC/PCB DRC) → session close`，导出的数据与工程静态文件逐项比对。这一步的数据来自真实运行的 EDA 工程，`docs/live_export/` 里就是真实导出产物。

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

### 6. AI 解读与多厂商兼容性验证（可选增强）

用大模型把结构化体检事实解读成修复优先级与下单风险，支持 5 家国内主流厂商，零第三方依赖：

```bash
# 单厂商（key 从环境变量读取，也可 --api-key 传入；绝不落盘）
export DEEPSEEK_API_KEY=sk-...
python -m eprj3_doctor ai tests/fixtures/bad_bom_project --provider deepseek

# 一键批量实测所有已配置 key 的厂商，生成符合赛事官方字段要求的验证记录
export DASHSCOPE_API_KEY=sk-...   # 通义千问（可选，配哪家测哪家）
export MOONSHOT_API_KEY=sk-...    # Kimi
export ZHIPU_API_KEY=sk-...       # 智谱 GLM
export ARK_API_KEY=sk-...         # 豆包
python -m eprj3_doctor ai tests/fixtures/bad_bom_project --provider all \
    --out docs/model_compatibility.json
```

`--out` 生成的记录含赛事「模型接入与兼容性」要求的全部字段（模型名称及版本、测试样例、预期结果、运行命令、是否通过），且**复现命令不含 API key**。同一作品版本 + 同一组样例实测通过的厂商越多，兼容性加分越多（只统计实测通过者，未配置 key 的厂商不写入）。多厂商实测通过的兼容性汇总见 `docs/model_compatibility.md` / `docs/model_compatibility.json`（任务 A 解读已实测通过 DeepSeek、通义千问、Kimi 3 家；任务 B 画板已实测通过 DeepSeek、通义千问、Kimi 3 家），DeepSeek 单家原始记录见 `docs/ai_validation.json`。

### 7. AI 在嘉立创 EDA 中绘制电路（`draw` 子命令）

把「用 AI 在嘉立创 EDA 软件里绘制电路」补成**读 + 写双向闭环**：模型只输出结构化电路 JSON（器件立创编号/位号/坐标/旋转 + 网络表），**布线与写入完全由本地确定性校验器和官方源数据 API 完成**，不把坐标与连接关系交给模型猜。

```bash
export DEEPSEEK_API_KEY=sk-...
# 先看已验证的立创器件目录（19 个真机实测引脚几何）
python -m eprj3_doctor draw --catalog

# 只生成并校验 JSON，不写入 EDA（CI / 无 EDA 环境也能验证）
python -m eprj3_doctor draw "5V 电源经限流电阻驱动一个红色 LED 指示灯，用 2 脚 XH-2A 接口供电（1 脚 VCC、2 脚 GND）" --dry-run

# 端到端：生成 → 本地校验 → 真实新建 .eprj3 工程 → 放器件/连线/网络标签 → 落盘 → 网表逐引脚核对
python -m eprj3_doctor draw "5V 电源经限流电阻驱动一个红色 LED 指示灯，用 2 脚 XH-2A 接口供电（1 脚 VCC、2 脚 GND）" \
    --provider deepseek --project docs/ai_draw_sample --out docs/ai_draw_validation.json --force

# 对 AI 生成的工程做体检
python -m eprj3_doctor check docs/ai_draw_sample
```

- **本地确定性校验**：编号必须在真机实测目录内、位号唯一、旋转角与引脚坐标按真机公式换算、A4 边界、器件外框不重叠、引线不穿入其它器件、不同网络引线不短路（T 型连接拆段、交叉默认不连通）；校验失败直接报错，不用模板静默顶替。
- **真实写入链路**：`dmt_Project.createProject` → `lib_Device.getByLcscIds` / `lib_Symbol.getGeometry` 实时对照引脚几何 → `sch_SourcePrimitiveComponent.add + update(properties)` → `sch_SourcePrimitiveWire.add(line, net)` → `waitForPersistReady` → 重新打开导出 `.enet` 逐引脚核对。
- **真机实测产物**：`docs/ai_draw_sample/`（4 器件 C1/D1/J1/R1、8 导线、8 个 NET 标签，无 `.tmp` 残留）、`docs/ai_draw_validation.json`（模型版本 `deepseek-flash`、命令、耗时/tokens、落盘与网表证据、check 健康分 97/100）；同任务 Kimi 实测见 `docs/ai_draw_sample_kimi/`（3 器件 D1/J1/R1、6 导线、6 个 NET 标签）与 `docs/ai_draw_validation_kimi.json`（`kimi-k3`，网表 0 不一致，健康分 97/100）。
- 换模型只需 `--provider qwen|kimi|glm|doubao`；模型输出统一 JSON 协议，不绑定某家厂商。

### 8. 可视化工作台（`webui` 子命令，浏览器里选模型 → 画电路 → 真实落图）

命令行不够直观时，用自带的本地可视化工作台，**零第三方依赖**（仅 Python 标准库 HTTP 服务）：

```bash
export DEEPSEEK_API_KEY=sk-...          # 也可启动后在页面「⚙ 模型设置」里填（仅存浏览器 localStorage）
python -m eprj3_doctor webui            # 默认 http://127.0.0.1:8765
```

界面能力（与 CLI 共用同一套 `draw` / `check` 真实实现，不是另一份假逻辑）：

- **选模型 + 自定义 Key**：DeepSeek / 通义千问 / Kimi / 智谱 GLM / 豆包 五家切换，卡片上直接标注是否已配置 Key；右上角「⚙ 模型设置」可为每家分别填写自己的 API Key 与模型名（留空则用环境变量 / 默认模型），未配置时点生成会自动弹出设置窗。Key 只保存在当前浏览器 localStorage，只随生成请求发给本机工作台，不写入仓库、日志或验证记录，也可一键清除；
- **写需求 → 生成**：输入自然语言电路需求，真实调用模型输出结构化 JSON，本地确定性校验器逐项守门（坐标、重叠、短路、引脚几何），校验不通过会如实报错；
- **实时原理图**：用 SVG 按真实布局坐标把器件、引脚、连线和网络标签画出来，同时列出器件清单（位号 / 立创编号 / 引脚）；
- **一键真实落图**：点击「通过官方源数据 API 写入真实 .eprj3 工程」，展示逐步执行日志，以及落盘核验（器件/导线/网络标签）和网表逐引脚核对结果；
- **可复现**：`http://127.0.0.1:8765/?demo=1` 是录屏演示模式（平滑光标自动操作、调的是同一套真接口），`video/record_ui_demo.py` 是录制脚本。

技术说明：`eprj3_doctor/webui.py` 提供 `/api/meta`、`/api/draw`、`/api/write`、`/api/check` 四个接口，`eprj3_doctor/webui_static/index.html` 是单页前端（无构建步骤），打包时随 wheel 一起分发。

## 测试

### 三个可复现验收案例（对照赛事「至少 3 个可运行测试案例」要求）

安装步骤见上文「安装 / 体验」，三条命令在仓库根目录直接运行，预期结果均来自真实执行：

| # | 运行命令 | 预期结果 | 退出码 |
|---|---|---|---|
| 1 | `python -m eprj3_doctor selftest` | 输出 `good_project: passed=True, health=100`、`broken_project: passed=False`、`SELFTEST OK` | `0` |
| 2 | `python -m eprj3_doctor check tests/fixtures/bad_bom_project` | 结论「未通过 ✗」，健康分 `51/100`，`ERROR=3`（`BOM_MISSING_LCSC`×2、`BOM_DUPLICATE_REF`×1）+ `WARNING=1`（`NET_SINGLE_PIN`） | `1` |
| 3 | `python -m eprj3_doctor check tests/fixtures/real_project` | 结论「通过 ✓」，健康分 `97/100`，`SCH_REAL_DATA` 解析真实 `.esch2`：294 个带位号器件、756 条连线、141 个引脚 | `0` |

> 案例 2 演示异常检出（条件变化/异常输入如何处理），案例 3 证明真实工程数据接入，案例 1 验证安装正确。更多用例见 `验收表.md`（A1–A22）与 `tests/`（125 例）。

### 全量单元测试

```bash
python -m unittest discover -s tests -t . -v
```

共 **125 个测试案例**，覆盖扫描器、四类检查器、报告渲染、CLI 退出码、完整 CLI bridge 调用链（mock，含 XLSX/PCB DRC/双版本 API 根兜底）、一致性校验、`live` 端到端流程与编辑器状态预检；另有 9 个 AI 解释器案例（`tests/test_ai_explain.py`，覆盖 5 家厂商可切换、HTTP/格式异常降级、推理模型 temperature 自动兼容、官方字段验证记录）、27 个 AI 画板案例（`tests/test_draw.py`，覆盖 JSON 容错、旋转几何、越界/重叠/短路校验、写入链路磁盘与网表核验、mock 隔离、CLI 端到端）、20 个专项回归案例（`tests/test_regressions.py`）锁定列名错配、合并位号查重、`.enet` 解析、网表括号格式、GBK 回退、非法路径退出码、非 UTF-8 控制台、NUL 字节 BOM 等已修复问题，以及 14 个 **fuzz 鲁棒性案例**（`tests/test_fuzz_robustness.py`）验证畸形/截断/随机输入下解析器只报告不崩溃。另有 5 个工作台接口案例（`tests/test_webui.py`，覆盖多厂商/器件目录接口、未知厂商拒绝、未校验禁止写入、静态页关键控件）校验 `webui` 子命令；当前全部通过（Python 3.9 与 3.13 双版本实测），生产代码测试覆盖率达 **83%**。

质量由 **GitHub Actions CI** 三重门禁保障：① ruff + mypy 静态检查；② ubuntu/windows × Python 3.9/3.11/3.13 测试矩阵（真实 `pip install` 路径 + console script 验证）；③ 真实工程 fixture 体检断言。每次 push 自动复跑，详见 [.github/workflows/ci.yml](.github/workflows/ci.yml) 与 [CHANGELOG.md](CHANGELOG.md)。

## 演示视频与证据

- `docs/demo-real-terminal.mp4` — **v0.3.0 可视化发布片（中文口播配音）**（1920×1080，105 秒，9 个场景，白底 + 品牌蓝 + 固定顶栏/章节胶囊 + 底部口播字幕）：开场 → 下单前三类高频坑 → **可视化工作台真实操作**（切换 DeepSeek 模型 → 生成电路 JSON 与本地校验 → 实时原理图 → 一键写入真实 `.eprj3` 并展示磁盘/网表逐引脚核验 0 不一致）→ 真实四层板工程体检与真实导出 → 多厂商兼容实测与任务 B 画板 → **现有限制与 30 秒复现方法** → 片尾（话题与仓库）。画面主体为真实运行的工作台录屏（无 mock、无预设结果），配音为 edge-tts 神经网络语音，渲染脚本 `video/make_visual_video.py`，素材录制脚本 `video/record_ui_demo.py`；
- `video/eprj3-doctor-demo.mp4` — 分镜解说版（场景、操作、异常处理、完成情况）；
- `docs/live_export/` — **`live` 命令从真实 EDA 工程导出的 BOM/网表/DRC 产物**（含真实立创编号与真实 DRC 违规记录）；
- `docs/real_project_report.json` — 对官方教程真实四层板工程（294 器件）的体检 JSON 输出，可直接核对；
- `docs/ai_draw_sample/` + `docs/ai_draw_validation.json` — **AI 在嘉立创 EDA 中真实绘制电路的示例工程与可复现验证记录**；
- `docs/model_compatibility.md` / `docs/model_compatibility.json` — 官方字段口径的多厂商同任务实测汇总；
- `REAL_DATA.md` — 真实工程数据来源与复现步骤。

`tests/mock_lceda_pro.py` 是一个严格遵守官方 JSON envelope 契约的 mock CLI，让完整调用链在没有安装 EDA 的机器上也能被验证。

## 项目结构

```
eprj3-doctor/
├── eprj3_doctor/
│   ├── __init__.py          # 包元信息（__version__ = 0.3.0）
│   ├── __main__.py          # python -m 入口
│   ├── cli.py               # 命令行解析与调度（含 ai / draw 入口、控制台编码加固）
│   ├── cli_bridge.py        # lceda-pro CLI 完整调用链（doctor/open/invoke/close + draw 写入模板）
│   ├── ai_explain.py        # 可选大模型报告解读（DeepSeek/通义/Kimi/GLM/豆包）
│   ├── draw.py              # AI 画电路：结构化 JSON 校验 + 几何/短路检查 + 落盘/网表核验
│   ├── webui.py             # 本地可视化工作台服务（标准库 HTTP：/api/meta|draw|write|check）
│   ├── webui_static/        # 工作台单页前端 index.html（SVG 原理图，无构建步骤）
│   ├── schematic_parser.py  # 真实 .esch2 原理图解析（三表关联，294 器件）
│   ├── models.py            # 数据模型（Finding/Report/...）
│   ├── scanner.py           # 工程目录扫描
│   ├── report.py            # text/json 报告渲染
│   ├── samples/             # 包内自带示例工程（pip 安装后 selftest 可用）
│   └── checks/              # 检查器
│       ├── base.py
│       ├── integrity.py     # 完整性检查
│       ├── bom.py           # BOM 立创编号/位号检查
│       ├── netlist.py       # 网表悬空检查
│       ├── schematic.py     # 真实原理图解析检查
│       └── consistency.py   # CLI 真实数据一致性校验
├── pyproject.toml           # pip 安装配置（console script: eprj3-doctor）+ ruff/mypy 门禁
├── tests/
│   ├── test_scanner.py      # 5 例
│   ├── test_checks.py       # 6 例
│   ├── test_cli.py          # 4 例
│   ├── test_cli_bridge.py   # 15 例（mock CLI 完整调用链 + 双版本 API 根）
│   ├── test_consistency.py  # 5 例
│   ├── test_live.py         # 2 例（端到端）
│   ├── test_schematic.py    # 5 例（真实工程解析）
│   ├── test_loginstate.py   # 6 例（编辑器状态预检与快速失败）
│   ├── test_ai_explain.py   # 5 例（AI 报告解释器）
│   ├── test_draw.py         # 27 例（AI 画电路：校验/写入/网表核验/CLI）
│   ├── test_webui.py        # 5 例（可视化工作台接口）
│   ├── test_regressions.py  # 20 例（已修复 bug 回归锁定）
│   ├── test_fuzz_robustness.py # 14 例（畸形/截断/随机输入鲁棒性）
│   ├── mock_lceda_pro.py    # 官方契约 mock CLI（含未登录模拟开关）
│   └── fixtures/            # good/bad/broken + real_project（真实294器件工程）
├── REAL_DATA.md             # 真实工程数据说明（证据与复现）
├── video/
│   ├── eprj3-doctor-demo.mp4 # 早期分镜成片（约50秒）
│   ├── 录制脚本.md           # 演示视频分镜+口播稿
│   ├── 视频简介.txt          # 发布文案（含参赛话题）
│   ├── make_visual_video.py  # v0.3.0 可视化发布片渲染脚本（工作台实录+信息卡+口播，产出 docs/demo-real-terminal.mp4）
│   ├── record_ui_demo.py     # 工作台真实操作录屏（浏览器 + gdigrab）
│   ├── make_launch_video.py  # 早期终端版发布片脚本（保留可复跑）
│   ├── make_premium_video.py # 高端质感版渲染脚本（深炭黑+香槟金+思源宋体）
│   ├── make_minimal_video.py # 极简/裸奔版渲染脚本
│   ├── make_final_video.py   # 早期模板版渲染脚本
│   ├── record_terminal.py    # 真实终端录屏（gdigrab）
│   ├── demo_session.bat      # 录屏演示命令序列
│   ├── live_demo.bat         # 登录后一键真实导出演示
│   ├── capture_outputs.py    # 真实命令输出捕获脚本
│   ├── make_slides.py        # 分镜图生成脚本
│   ├── captures/             # 真实命令输出素材
│   └── slides/               # 7 张分镜图
├── tools/
│   ├── make_brand_assets.py  # 品牌图标生成器（SVG 源 → PNG/ICO/OG 图，含产物自检）
│   ├── make_badges.py        # README 徽章生成器（自托管 SVG，替代 shields.io）
│   └── make_readme_visuals.py # README 配图生成器（Hero 横幅 + 架构数据流图，含尺寸自检）
├── .github/
│   ├── workflows/ci.yml    # GitHub Actions CI（ruff/mypy + ubuntu-24.04/windows × 3.9/3.11/3.13 + 真实工程断言）
│   ├── ISSUE_TEMPLATE/     # bug_report / feature_request
│   └── PULL_REQUEST_TEMPLATE.md
├── docs/
│   ├── index.html             # GitHub Pages 可视化主页（在线站点入口）
│   ├── assets/                # 品牌图标资产（SVG 源 + 多尺寸 PNG/ICO + OG 预览图）
│   │   ├── badges/            # 自托管 README 徽章（version/python/license/tests/demo）
│   │   ├── readme-hero.png    # README 顶部品牌横幅（1280x420）
│   │   └── readme-arch.png    # README 架构与数据流图
│   ├── ai_validation.json     # DeepSeek 真实调用验证记录
│   ├── model_compatibility.json # 多厂商同任务实测记录（任务 A 3 家 / 任务 B 3 家）
│   ├── model_compatibility.md   # 同上，可读表格版
│   ├── ai_draw_sample/        # AI 真实落图生成的 .eprj3 示例工程（4 器件/8 导线）
│   ├── ai_draw_validation.json # AI 画板真机验证记录（DeepSeek；模型/命令/网表核对/健康分）
│   ├── ai_draw_sample_kimi/   # Kimi kimi-k3 同任务真实落图工程（3 器件/6 导线）
│   ├── ai_draw_validation_kimi.json # Kimi 画板真机验证记录（模型/命令/网表核对/健康分）
│   ├── real_project_report.json # 真实工程体检 JSON 样例
│   ├── live_export/           # live 命令真实导出产物（BOM/网表/DRC）
│   └── demo-real-terminal.mp4 # 可视化发布片（工作台真实操作实录，正式提交成片）
├── 验收表.md                # 目标验收表
├── SUBMIT.md                # 赛事提交清单
├── 投稿一键复制.md          # 赛事投稿文案
├── CHANGELOG.md             # 版本变更日志（Keep a Changelog）
├── LICENSE                  # Apache-2.0
└── README.md
```

## 品牌图标

图标语义：**一条 PCB 走线从左侧进入 → 中段跳起心电尖峰（体检波形）→ 落入谷点 → 向右上方收尾成对勾（体检通过）**。单笔画、圆端圆角，方形徽标内占 65% 宽度，16px 下仍是清晰剪影。

- 矢量源：[`docs/assets/logo.svg`](docs/assets/logo.svg)（主标）、[`logo-simple.svg`](docs/assets/logo-simple.svg)（小尺寸加粗版）、[`logo-mark.svg`](docs/assets/logo-mark.svg)（透明底单色标）
- 位图与 favicon：`logo-512/256/128/64.png`、`apple-touch-icon.png`、`favicon.ico`（16/32/64）、`og-image.png`
- 重新生成：`python tools/make_brand_assets.py`（需本机 Chrome/Edge 做 SVG 栅格化）
- 自检：`python tools/make_brand_assets.py --check`（校验尺寸、圆角透明、中心笔画像素）

## README 配图（Hero 横幅 + 架构图）

顶部横幅和「架构与数据流」那两张图都是脚本生成的，不是手绘后贴进来的位图——
改一个数字重跑一次就行，不会出现"图上是 93 个测试、仓库里已经 125 个"这种漂移。

- 生成：`python tools/make_readme_visuals.py`（需本机 Chrome/Edge 做渲染）
- 自检：`python tools/make_readme_visuals.py --check`（校验尺寸、自适应图不低于最小高度、README 引用未断）

两个实现上的坑，踩过的都写在注释里了：

- `--window-size` 给的是 **CSS 像素**，和 `--force-device-scale-factor` 是相乘关系。
  两个都按 2 倍给，等于把 2560×840 的版面塞进 1280×420 的视口，成品会被压扁；
- 架构图不锁死高度，先按超高视口截图，再从下往上找到真实内容底边裁掉多余背景。
  这样增删一条文案不用重算画布尺寸，也不会悄悄把最后一行裁掉。

横幅里的四个数字（294 / 97 / 125 / 0）集中在 `tools/make_readme_visuals.py` 的 `METRICS` 常量里，
和 `tools/make_badges.py`、CI 门禁是同一份事实来源。

## README 徽章（自托管）

顶部徽章不用 `img.shields.io`，改成仓库自带的 SVG。

先说清楚一个容易想错的前提：GitHub 渲染 README 时，会把**所有不是 github.com 自己发出的图片**
改写成 `camo.githubusercontent.com` 代理——实测 `hongls68.github.io` 同样会被代理，
`github.com/<repo>/raw/<path>` 也会 302 到 `raw.githubusercontent.com`。也就是说，
README 里不存在"纯 github.com 直出"的图片路径（Actions 状态徽章是 GitHub 自己生成的例外）。

所以自托管解决的不是"绕开代理"，而是**去掉第三方依赖**：

- 不再受 `img.shields.io` 的可用性、限流和排队影响；
- 图片由本仓库自己控制，改一个字重跑脚本即可，不用求人；
- 徽章内容（版本号、测试数）和代码同源，不会悄悄过期；
- CI 有一条门禁盯着，徽章和 README 不会各自漂移。

用法：

- 生成：`python tools/make_badges.py`
- 自检：`python tools/make_badges.py --check`（校验 SVG 合法性、宽度、残留文件、README 引用与磁盘文件是否一一对应，以及版本号在 `__init__.py` / 徽章常量 / 站点页脚三处是否同源）

版本号、测试数等字面值集中在 `tools/make_badges.py` 顶部常量里，改动后重跑一次即可。
量宽用 Arial / 微软雅黑，标签段与值段分别留了字体回退余量（1.08 / 1.24），
实测 Chrome 渲染宽高与 SVG 声明值完全一致、最小内边距 4px，文字不会顶到圆角。

## 已知限制（对照官方教程已知问题如实说明）

- **AI 生成的原理图仍需在嘉立创 EDA 中人工核对网表后再下单**；`draw` 只覆盖已实测的 19 个立创器件目录，校验不通过直接报错，不使用模板静默顶替；
- 官方 CLI 不支持 SPICE 仿真，不支持 PCB 电磁/热仿真，3D 光追需手动操作，本工具不宣称具备这些能力；
- `draw` 目前只做原理图级的器件放置与导线/网络标签写入，**不包含 PCB 自动布局布线与 Gerber 导出**；
- XLSX BOM 需 `openpyxl`，未安装时跳过（推荐导出 CSV）；
- `.eprj3` 专有内部数据结构随客户端版本演进，本工具以导出数据与目录结构为稳定契约；
- 检查规则以"降低下单事故"为目标，不替代完整的 ERC/DRC。

## 复现方法（评委 30 秒快速验证）

```bash
python -m eprj3_doctor --version && python -m eprj3_doctor selftest
python -m eprj3_doctor check tests/fixtures/bad_bom_project   # 异常检出
python -m eprj3_doctor check tests/fixtures/real_project      # 真实四层板 294 器件
python -m unittest discover -s tests -t .                     # 125 例全通过
# 有 EDA 客户端与 DeepSeek key 时，可继续复现真实导出与 AI 画板：
python -m eprj3_doctor live tests/fixtures/real_project/prompt-badge-4layer.eprj3 -o docs/live_export
python -m eprj3_doctor draw --catalog
```

## 贡献与反馈

欢迎提 issue 报告误报/漏报、提交新检查规则或改进解析兼容性。请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，提交前本地跑一遍门禁：

```bash
ruff check eprj3_doctor tests && mypy eprj3_doctor
python -m unittest discover -s tests -t .
```

## License

[Apache-2.0](LICENSE)
