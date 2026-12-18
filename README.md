# eprj3-doctor — 嘉立创EDA 工程体检助手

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

本工具不依赖预设结果，数据全部来自真实工程：

1. **静态接入**：`ProjectScanner` 递归遍历真实的 `.eprj3` 文件夹工程，发现入口文件、`sch/`、`pcb/` 数据、BOM 与网表文件，并逐文件读取（`stat` 大小、CSV/JSON 内容）进行分析。
2. **CLI 接入（可选）**：`cli_bridge` 通过子进程探测并调用嘉立创EDA专业版内置的 `lceda-pro` CLI（`--version` / `--help`），在真实客户端可用时用于从工程导出 BOM/网表；CLI 不可用时优雅降级，不阻断静态体检。

> 说明：`.eprj3` 内部二进制/专有数据结构的解析依赖具体客户端版本，本工具以"文件夹工程 + 标准导出数据（BOM CSV/网表 JSON）"为稳定契约，符合"实质接入嘉立创EDA工程数据、以真实运行为准"的赛事要求。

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

报告同时给出 **ERROR/WARNING/INFO 计数**、**通过与否**与 **0–100 健康分**，支持 text 与 JSON 两种输出。

## 环境要求

- Python 3.9+（本仓库在 Python 3.13 验证）
- 仅标准库；解析 XLSX 时可选 `pip install openpyxl`（不装则自动跳过并提示）
- 可选：嘉立创EDA专业版桌面客户端 v4.1.70+（用于 CLI 接入）

## 安装

```bash
git clone <your-repo-url> eprj3-doctor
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

退出码语义：`0` = 体检通过；`1` = 存在 ERROR（或 `--strict` 下有 WARNING）；`2` = `probe` 未发现 CLI。

### 3. 探测 CLI

```bash
python -m eprj3_doctor probe
```

### 4. 一个真实输出示例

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

共 **14 个测试案例**，覆盖扫描器、三类检查器、报告渲染与 CLI 退出码。当前全部通过。

## 项目结构

```
eprj3-doctor/
├── eprj3_doctor/
│   ├── __init__.py          # 包元信息
│   ├── __main__.py          # python -m 入口
│   ├── cli.py               # 命令行解析与调度
│   ├── cli_bridge.py        # lceda-pro CLI 探测/调用
│   ├── models.py            # 数据模型（Finding/Report/...）
│   ├── scanner.py           # 工程目录扫描
│   ├── report.py            # text/json 报告渲染
│   └── checks/              # 检查器
│       ├── base.py
│       ├── integrity.py     # 完整性检查
│       ├── bom.py           # BOM 立创编号/位号检查
│       └── netlist.py       # 网表悬空检查
├── tests/
│   ├── test_scanner.py      # 4 例
│   ├── test_checks.py       # 6 例
│   ├── test_cli.py          # 4 例
│   └── fixtures/            # good/bad/broken 三个示例工程
├── 验收表.md                # 目标验收表
└── README.md
```

## 已知限制

- 不直接执行 SPICE 仿真或电磁/热仿真（CLI 本身也不支持）；
- XLSX BOM 需 `openpyxl`，未安装时跳过（推荐导出 CSV）；
- `.eprj3` 专有内部数据结构随客户端版本演进，本工具以导出数据与目录结构为稳定契约；
- 检查规则以"降低下单事故"为目标，不替代完整的 ERC/DRC。

## License

Apache-2.0
