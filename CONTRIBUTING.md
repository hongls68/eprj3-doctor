# 贡献指南 — eprj3-doctor

> #嘉立创EDA AI生态热身赛 · 工具生态赛道

感谢你愿意让 eprj3-doctor 更可靠。本项目以「真实工程数据、可复现、不伪造结果」为第一原则，欢迎 issue、PR、测试样例与文档改进。

## 开发环境

- Python 3.9 / 3.11 / 3.13（与 CI 矩阵一致）
- 核心功能零第三方依赖；XLSX BOM 解析可选 `openpyxl`
- 本地门禁工具：`ruff`、`mypy`（CI 自动安装，本地可用 `.venv-tools` 或任意 venv）

```bash
python -m pip install -e ".[xlsx]" ruff mypy
```

## 提交前必过门禁

CI 每次 push 会自动复跑以下三项，请本地先确认：

```bash
ruff check eprj3_doctor tests
mypy eprj3_doctor
python -m unittest discover -s tests -t .
```

- 代码风格：ruff 规则见 `pyproject.toml`（E/F/W/I/UP/B/SIM/C4/RET，line-length 100，target py39）。
- 类型检查：生产代码 `eprj3_doctor/` 全量通过 mypy。
- 语法下限：必须兼容 Python 3.9（如多上下文 `with` 请用 `contextlib.ExitStack`，勿用 3.10+ 括号语法）。
- 覆盖率：生产代码覆盖率当前约 83%，新增逻辑请补测试。

## 报告 Bug 的姿势

优先用 bug 模板，并附上：

1. 复现命令与最小工程（或脱敏后的 BOM/网表片段）；
2. 期望结果 vs 实际结果（含完整报错/退出码）；
3. Python 版本、操作系统、嘉立创EDA专业版版本；
4. 若为解析崩溃，尽量提供触发输入——本项目欢迎用 fuzz 语料定位边界问题。

## 新增检查规则

- 检查器放在 `eprj3_doctor/checks/`，继承 `BaseChecker`，产出 `Finding`（含 severity/code/location/suggestion）；
- 在 `tests/` 补正面 + 负面用例，避免误报；
- 更新 `README.md` 的「检查项一览」与 `验收表.md`。

## 提交信息

遵循 Conventional Commits 风格：`feat:` / `fix:` / `docs:` / `test:` / `ci:` / `chore:` / `video:`。发布版本见 `CHANGELOG.md`（Keep a Changelog + SemVer）。

## 行为准则

保持真实：不伪造工程数据、不写死假指标、不隐瞒真实 DRC 违规。所有演示与验证材料均须来自真实运行。
