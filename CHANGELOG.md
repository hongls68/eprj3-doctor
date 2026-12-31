# Changelog

本项目所有重要变更都记录在此文件。

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### 新增

- **任务 B（AI 画板）补跑通义千问 `qwen-plus` 真机实测**：同一句需求、同一校验器、
  同一写入链路——6.15s 生成合法电路 JSON，写入真实 `.eprj3`（3 器件 D1/J1/R1、
  6 导线、6 网络标签），网表逐引脚核对 0 不一致，健康分 97/100。
  任务 B 实测通过厂商 2 家 → 3 家（DeepSeek / 通义千问 / Kimi），
  产物 `docs/ai_draw_validation_qwen.json` + `docs/ai_draw_sample_qwen/`；
  README / SUBMIT / 投稿文案 / 验收表 A20 / 站点同步口径。

## [0.3.0] - 2026-12-30

按赛事官方评分项逐条补齐：AI 在嘉立创 EDA 中真实绘制电路（读+写双向闭环）、
官方口径多厂商同任务验证记录、可视化 AI 电路工作台与 v0.3.0 可视化发布片；
测试规模 93 → 125。

### 新增

- **可视化 AI 电路工作台**（`eprj3_doctor/webui.py` + `webui_static/index.html`，`python -m eprj3_doctor webui`）：
  零第三方依赖的本地 HTTP 服务 + 单页前端。浏览器里切换 DeepSeek / 通义千问 / Kimi / 智谱 / 豆包，
  输入一句需求即真实调用 `draw.generate_and_validate`，用 SVG 按真实布局画出器件/引脚/连线/网络标签，
  并一键调用 `draw.write_to_eda` 写入真实 `.eprj3`，展示逐步日志、磁盘核验与网表逐引脚核对结果；
  新增 5 个接口层单测（`tests/test_webui.py`），测试规模 120 → 125，验收表新增 A22。
  页面右上角「⚙ 模型设置」：用户可为 5 家厂商分别填写自己的 API Key 与模型名（留空用环境变量 / 默认模型），
  Key 只存浏览器 `localStorage`、仅随 `/api/draw` 请求发给本机工作台，不写入仓库/日志/验证记录，可一键清除；
  未配置 Key 时点击生成自动弹出设置窗并聚焦对应厂商。
  工作台静态页已加入 `pyproject.toml` 的 package-data，pip 安装后同样可用。
- **v0.3.0 可视化发布片**（`video/make_visual_video.py` + `video/record_ui_demo.py`）：
  成片 `docs/demo-real-terminal.mp4` 重制为 1920×1080 / 105 秒 / 9 场景，主体是真实运行的工作台录屏
  （选模型 → 生成并本地校验 → 实时原理图 → 一键写入真实工程并核对网表），其余为痛点、真实导出、
  多厂商兼容、现有限制与 30 秒复现方法信息卡；配音 edge-tts，字幕条不遮挡界面关键证据。

- **`draw` 子命令**（`eprj3_doctor/draw.py` + `cli_bridge.py` 写入模板 + `cli.py`）：
  模型只输出结构化电路 JSON（立创编号 / 位号 / 坐标 / 旋转 + 网络表），本地确定性校验器
  负责目录范围、位号唯一、旋转引脚坐标（0/90/180/270 真机实测公式）、A4 边界、
  器件外框重叠、引线穿体与不同网络短路检查；校验不通过直接报错，不用模板静默顶替。
  内置 19 个真机实测引脚几何的立创器件目录，`--catalog` 可查；`--dry-run` 只校验不落盘。
- **源数据 API 真实写入链路**：`dmt_Project.createProject` → `lib_Device.getByLcscIds`
  + `lib_Symbol.getGeometry` 实时核对引脚几何 → `sch_SourcePrimitiveComponent.add + update`
  （清洗 `properties` 保留键，避免 `PARAM_INVALID`）→ `sch_SourcePrimitiveWire.add(line, net)`
  （自动生成 NET 标签）→ `waitForPersistReady` → 重开导出 `.enet` 逐引脚核对。
  真机实测通过：4 器件 C1/D1/J1/R1、8 导线、8 NET 标签、8 引脚 0 不一致，
  `eprj3-doctor check` 健康分 97/100；产物在 `docs/ai_draw_sample/` 与
  `docs/ai_draw_validation.json`。
- **多厂商同任务记录** `docs/model_compatibility.md` + 扩展 `docs/model_compatibility.json`：
  任务 A（解读）实测通过 3 家（DeepSeek `deepseek-chat` / 通义千问 `qwen-plus` /
  Kimi `kimi-k3`），任务 B（画板）实测通过 DeepSeek `deepseek-flash` 与 Kimi `kimi-k3`；
  每家注明模型名称及版本、测试样例、预期结果、运行命令，未配置 key 标未实测不编造。
  任务 B 真机产物：`docs/ai_draw_sample_kimi/` + `docs/ai_draw_validation_kimi.json`。
- `ai_explain.py` 记录 API 响应 `model` 字段到 `api_model` / `model_version`；
  `tests/test_draw.py` 新增 26 个用例（JSON 容错、几何、短路、写入链路、mock 隔离、CLI 端到端）。

### 修复

- 可视化主页页脚补版本号；`tools/make_badges.py --check` 增加「包版本 / 徽章常量 /
  站点页脚」三处版本号同源校验——0.2.2 期间版本号曾悄悄落后 23 个提交，
  以后这种漂移会直接让 CI 变红。
- `tests/mock_lceda_pro.py` 未设 `MOCK_DRAW_DIR` 时会把假工程写进用户真实的
  `Documents/LCEDA-Pro/projects/`，导致真机工程被覆盖、图页解析失败；改为严格隔离，
  仅隔离目录允许落盘，并补测试。
- `draw.inspect_esch2` 曾把库符号定义里的占位 ATTR（无 `parentId` 的 `R?/CN?/U?`）
  计入落盘位号，导致真机磁盘核验误报；改为只统计挂在实例上的属性。
- `_JS_DRAW_INFO` 改用 `dmt_Schematic.getAllSchematicPagesInfo()` 获取图页，
  避免新建工程 `getSchematicInfo(uuid).page` 短暂为空。
- `draw.write_to_eda`：同名旧工程存在时先递归清空目录再新建，避免 EDA 复用旧工程造成位号重复；
  清空改为移除只读位后逐文件 `os.remove` 再 `os.rmdir`，不依赖 `shutil.rmtree` 的权限行为。
- `draw.inspect_esch2`：位号统计从「ATTR 有 parentId」收紧为「parentId 是工程内 COMPONENT 实例 id」。
- `schematic_parser.SchematicParser`：只有 `parentId` 的库符号占位位号（如 `LED?`，其 `parentId == partId == KT-0603R.1`）曾被误算成工程器件，导致 `check` 对真实生成的工程误报 `SCH_MISSING_LCSC` / `SCH_UNANNOTATED`；改为排除 `symbol_ids` 后，`docs/ai_draw_sample*` 均通过、健康分 97/100，并补测试覆盖。
  真机 .esch2 的器件库符号定义里，`LED?` 这类占位位号也可能带 parentId（指向符号 partId，如 `KT-0603R.1`），
  旧逻辑会把它误判为落盘位号导致核验假失败；补了对应回归断言。
- `webui` 生成接口为 `outcome` 标注可选类型并在重试后判空，避免 mypy 可选类型报错。

### 文档

- README 新增「AI 在嘉立创 EDA 中绘制电路」「可视化工作台」「现有限制（对照官方教程已知问题）」「复现方法」；
  验收表 A1–A22；版本号升 0.3.0，徽章 `v0.3.0` / `125 passed`，横幅指标同步 125。

## [0.2.3] - 2026-12-30

品牌视觉与演示升级版：品牌图标体系、自托管 README 徽章、README 配图与 94 秒
产品发布片风格演示视频落地，补齐多厂商 AI 验证记录，测试规模扩至 93 个。

### 新增

- **品牌图标体系**（`docs/assets/` + `tools/make_brand_assets.py`）：语义为「PCB 走线起笔 →
  心电尖峰 → 收尾成对勾」的单笔画标识，方形徽标内占 65% 宽度、四边留白误差 ≤2px。
  一次生成 SVG 主标/小尺寸加粗标/透明单色标 + 512/256/128/64 PNG + apple-touch-icon +
  多尺寸 `favicon.ico` + 1280×640 OG 预览图；脚本自带 `--check` 自检（尺寸、圆角透明、
  中心笔画像素）。路径刻意去掉心电 Q 波：实测带 Q 波版本 32px 下会糊成 25% 宽实心带，
  去掉后降到 15.6%。
- 站点接入品牌资产：`docs/index.html` 补 favicon（svg/ico/apple-touch-icon）、`theme-color`、
  Open Graph 标签，顶栏与 Hero 改用真实图标（Hero 右侧蓝区叠白色单色标）。
- README 顶部改为居中标识 + 一句话定位 + 徽章行；补「品牌图标」章节与 `tools/` 目录说明。
- **自托管 README 徽章**（`docs/assets/badges/` + `tools/make_badges.py`）：原来 5 个徽章依赖
  `img.shields.io`，受第三方图床的可用性、限流和排队影响。现在改为仓库自带 SVG，
  由脚本生成、与代码同源，版本号/测试数不会悄悄过期。
  需要说明的是：GitHub 会把所有非 github.com 自发的图片改写成 `camo.githubusercontent.com`
  代理（实测 `hongls68.github.io` 同样被代理，`/raw/` 路径也会 302 到 raw.githubusercontent），
  因此自托管的价值是**去掉第三方依赖**，不是绕开代理。
  脚本按 Arial/微软雅黑逐字量宽，标签段与值段分别留字体回退余量（1.08 / 1.24），
  实测渲染宽高与声明值完全一致、最小内边距 4px；`--check` 校验 SVG 合法性与 README 引用一致性，
  已接入 CI 门禁。
- **README 配图**（`docs/assets/readme-hero.png`、`readme-arch.png` + `tools/make_readme_visuals.py`）：
  此前 README 正文一张图都没有，383 行全是文字，仓库首页看下来很空。现在补两张脚本生成的位图：
  ① 顶部 1280×420 品牌横幅，左侧图标+名称+定位，右侧 2×2 指标块（294 真实器件解析 / 97 健康分 /
  93 单元测试 / 0 第三方依赖）；② 「架构与数据流」小节新增一张 1180×777 的四层链路图，
  左侧主链路（输入 → 解析 → 五类检查器 → 输出），右侧 `live` 模式的真实 CLI 调用链。
  两张图都由本机 Chrome/Edge 渲染，指标数字与 `make_badges.py` 同源。
  渲染过程修掉两个坑并写进注释：`--window-size` 是 CSS 像素、与 `--force-device-scale-factor`
  相乘，两个都按 2 倍给会把版面压扁；架构图改为「超高视口截图 + 按真实内容底边裁切」，
  不再手算画布高度。`--check` 已接入 CI 门禁，且**不依赖 Pillow**——
  直接读 PNG 的 IHDR 头拿宽高，因为 lint job 只装 ruff/mypy，
  一个主打"零第三方依赖"的仓库没理由让自检门禁反过来要求装第三方库。

- **产品发布片风格演示视频**（`video/make_launch_video.py`）：对齐同赛道高赞作品的视觉语言——
  白底 + 品牌蓝 + 固定顶栏/章节胶囊 + 产品窗口嵌入式真实终端 + 底部口播字幕，
  8 个快切镜头、约 94 秒，配 edge-tts 神经网络中文口播（`zh-CN-YunxiNeural`），
  替换旧版 3 分半静音录屏。同步更新 README / SUBMIT / 投稿文案 / 视频简介。
- **重录「全量测试」那一镜，把 89 换成仓库当前的 93**（`video/record_terminal_93.py` +
  `video/demo_test93.bat` + `video/terminal_93.mp4`）：顺带揪出并修掉一个隐藏的编排 bug——
  `make_launch_video.py` 的分镜循环是 `range(1, len(SCENES)-1)`，最后一条「⑥ 测试与开源交付」
  既当片尾文案又被循环跳过，**那条终端画面从来没被渲染出来过**。补了一条独立的片尾条目
  （「片尾 · 开源交付」）后，⑥ 才真正成镜；同时给配音加了按文案 SHA-1 的缓存
  （`launch_v*.mp3.key`），改一句台词不会让其余 7 句的时长跟着抖动、把已对好的卡点带偏。
- **推理模型自动兼容**：`explain()` 遇到「temperature 不被允许」的 400 时自动去掉该参数重试，
  实测打通 Kimi `kimi-k3`（推理模型，只允许固定 temperature）；新增 1 个回归测试。
- `ai_explain.build_validation_record()`：`ai --provider all --out` 一键生成符合赛事
  「模型接入与兼容性」官方字段要求的验证记录（模型名称及版本、测试样例、预期结果、
  运行命令、是否通过），复现命令不含 API key；新增 3 个测试覆盖 5 家厂商可切换、
  HTTP/格式异常降级与官方字段合规性，测试规模 89 → 92，`ai_explain.py` 覆盖率 84% → 94%。

### 文档

- README 补「AI 解读与多厂商兼容性验证」用法与「三个可复现验收案例」速查表；
  对齐主赛原文与传播活动规则的区分，补齐 `docs/ai_validation.json` 官方字段。
- 新增 `docs/model_compatibility.json`：同一作品版本 + 同一组样例实测通过 3 家厂商
  （DeepSeek `deepseek-chat`、通义千问 `qwen-plus`、Kimi `kimi-k3`），含官方要求的全部字段。
- 测试规模 92 → 93。

## [0.2.2] - 2026-12-25

AI 报告解读与演示视频增强版：在 v0.2.1 稳定基线上恢复可选的大模型自然语言解读，
并重做真实终端录屏演示，测试规模扩至 89 个。

### 新增

- **AI 报告解释器**（`eprj3_doctor/ai_explain.py`）：通过 OpenAI 兼容
  `/chat/completions` 接口对体检报告做自然语言解读，支持 DeepSeek / 通义千问 /
  Kimi / 智谱 GLM / 豆包 五家国产模型；API key 仅从参数或环境变量读取，
  绝不写入日志或报告。网络不可用时不影响核心体检功能。配套 5 个单元测试
  （`tests/test_ai_explain.py`），CLI 新增可选入口。
- **演示视频重做**：`docs/demo-real-terminal.mp4` 升级为 1080p 真实终端录屏 +
  中文章节说明，含坏 BOM 异常检出、DeepSeek AI 修复建议、live 真实导出
  BOM/网表/DRC 全程；新增 `video/make_final_video.py` 分镜生成脚本。

### 文档

- 测试规模、验收表与提交清单同步至 89 个用例；新增《抱佛脚一次性修复.md》。

## [0.2.1] - 2026-12-24

跨平台/跨版本兼容加固版：CI 六格矩阵（ubuntu/windows × Python 3.9/3.11/3.13）
全绿，过程中实测挖出并修复 2 个真实崩溃 bug。

### 修复

- **Bug #15（Python 3.9 便携版实测挖出）**：Python 3.9/3.10 的 csv 模块遇
  NUL 字节直接抛 `_csv.Error: line contains NUL`（3.11+ 才放开该限制），
  损坏/二进制污染的 BOM 会让工具在 3.9/3.10 用户上崩溃。`_read_csv`
  现在把 csv.Error 降级为 `BOM_READ_FAILED` Finding。fuzz 语料在 3.9
  上实测：修复前 21 个崩溃，修复后全过。
- **Bug #14（CI Windows 矩阵实测挖出）**：非 UTF-8 控制台（西文系统 cp1252
  等）下 print 中文抛 `UnicodeEncodeError` 崩溃。`cli._harden_stdio()` 在
  入口处把 stdout/stderr 错误策略改为 `replace`——中文 Windows（GBK）行为
  不变，西文环境不可编码字符降级为 `?`，绝不崩溃。含 2 个回归测试
  （cp1252 子进程端到端 + 非 reconfigure 流容忍）。
- 测试兼容性：`test_loginstate.py` 括号多上下文 `with`（Python 3.10+ 语法）
  改为 `contextlib.ExitStack`，保证 Python 3.9（requires-python 下限）可跑。

### CI

- test job 全 job 注入 `PYTHONIOENCODING=utf-8` + `PYTHONUTF8=1`，
  Windows runner（西文 locale）日志中文不乱码。
- ubuntu 矩阵钉 `ubuntu-24.04`：新 ubuntu 镜像暂无 Python 3.9 artifact，
  `ubuntu-latest` 上 setup-python 3.9 失败。
- 测试规模 81 → 84（新增 Bug #14/#15 回归测试）。

## [0.2.0] - 2026-12-24

### 新增

- **pip 一键安装体验路径**：`pyproject.toml`（setuptools 构建、零运行时依赖），
  评委/用户可 `pip install git+https://github.com/hongls68/eprj3-doctor.git`
  30 秒上手；安装后提供 `eprj3-doctor` 命令行入口。
- **包内示例工程** `eprj3_doctor/samples/`：`pip install` 后
  `eprj3-doctor selftest` 不再依赖源码仓库的 `tests/fixtures/`。
- **fuzz 鲁棒性门禁** `tests/test_fuzz_robustness.py`（14 测试）：
  手工边界语料 26 条 + 固定种子伪随机语料 + 逐字节截断扫描；
  断言任何畸形 BOM/网表/原理图输入只产出 Finding，不抛未捕获异常。
- **CI 工业级门禁**：新增 lint job（ruff + mypy 双门禁）；测试矩阵扩为
  ubuntu/windows × Python 3.9/3.11/3.13；CI 改走真实 `pip install -e ".[xlsx]"`
  路径并检查 console script；coverage 度量生产代码（当前 83.4%）。
- **可选 XLSX 支持**：`pip install eprj3-doctor[xlsx]` 安装 openpyxl 后可直接
  体检 XLSX 格式 BOM。

### 修复

- **Bug #12（fuzz 挖出）**：`.enet` 网表 `components[id].props` 为字符串时
  `AttributeError` 崩溃 → 类型防御，畸形结构降级为 Finding。
- **Bug #13（fuzz 挖出）**：畸形 `.esch2` 中 ATTR 记录 `key` 为 list/dict 时
  unhashable `TypeError` 崩溃 → key 强制 `str()` 归一化。
- **Bug #10/#11**：网表检查器 `_looks_protel_bracket` 用 `fullmatch` 导致
  Protel 内联格式 `[NETNAME] pin1 pin2` 被误判为非法 JSON，报
  `NET_READ_FAILED`；改为 `re.match` 前缀匹配，并补齐括号格式解析
  （声明行 + 归属引脚行、内联引脚两种变体），修复 `NET_EMPTY` 误报。
- `bom.py` 闭包捕获循环变量的 B023 隐患（默认参数绑定，2 处）。
- `cli.py` 运行模式字段 `Any | None` 类型歧义（`str()` 归一化）。
- `schematic.py` `refs` 变量 str→list 类型冲突（重命名 `all_refs`）。

### 工程化

- **ruff 全量清零**：规则集 E/F/W/I/UP/B/SIM/C4/RET，line-length=100，
  target py39；修复 E501×20、F401×8、B023×2、SIM 系列×4 等，输出逐字节不变。
- **mypy 生产代码全绿**：15 个源文件零错误；`[tool.mypy]` 门禁配置入
  `pyproject.toml`。
- 仓库卫生：移除误提交的 `build/` 产物，`.gitignore` 补 `build/`、`dist/`、
  `docs/live_proof/`。
- 测试规模 62 → 81（67 回归 + 14 fuzz），全量约 85 秒。

## [0.1.0] - 2026-12-18

### 新增

- 首个公开版本：`.eprj3` 工程静态体检（BOM 立创编号/位号唯一性、网表悬空
  网络、工程完整性、真实 `.esch2` 原理图三表关联解析）。
- `check` / `live` / `loginstate` / `selftest` 四个 CLI 命令；文本与 JSON
  双格式报告；健康分模型。
- 通过 lceda-pro CLI 桥接真实嘉立创EDA专业版会话，导出真实 BOM/网表/DRC
  后体检（live 模式），含未登录快速失败预检。
- 真实工程验证：官方教程"提示符徽章"四层板（294 器件、74 网络、1MB .enet），
  检出 2 处真实 DRC 违规。

[Unreleased]: https://github.com/hongls68/eprj3-doctor/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/hongls68/eprj3-doctor/releases/tag/v0.3.0
[0.2.3]: https://github.com/hongls68/eprj3-doctor/releases/tag/v0.2.3
[0.2.2]: https://github.com/hongls68/eprj3-doctor/releases/tag/v0.2.2
[0.2.1]: https://github.com/hongls68/eprj3-doctor/releases/tag/v0.2.1
[0.2.0]: https://github.com/hongls68/eprj3-doctor/releases/tag/v0.2.0
[0.1.0]: https://github.com/hongls68/eprj3-doctor/releases/tag/v0.1.0