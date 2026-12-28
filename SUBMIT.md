# 赛事提交清单 — eprj3-doctor

> #嘉立创EDA AI生态热身赛 · 工具生态赛道

本清单对照赛事官方参赛要求，逐条列出交付物与当前状态。**✅ = 已就绪，⬜ = 需你本人操作**。

---

## 一、赛事硬性要求核对

| 要求（官方原文要点） | 交付物 | 状态 |
|---|---|---|
| 原创开发，赛事期间新立项 | 项目从本次开发起始，全新仓库 | ✅ |
| 真实接入嘉立创EDA CLI 或 .eprj3 工程数据 | `cli_bridge.py` 完整 CLI 调用链（**已端到端实测跑通**，产物在 `docs/live_export/`）+ `consistency.py` 一致性校验 + 静态工程扫描 | ✅ |
| 实际可用，可验证应用价值 | 检出工程损坏/BOM缺陷/网表悬空/DRC违规，附修复建议；live 真实导出已检出真实设计问题（2 处 DRC 违规 + 网表不一致） | ✅（93 测试佐证） |
| GitHub 公开仓库 | https://github.com/hongls68/eprj3-doctor （已建仓+连续 commit 推送） | ✅ |
| 中文 README | `README.md` | ✅ |
| 目标验收表 | `验收表.md`（17 项可复现验收，含真实工程解析与 live 真实导出项） | ✅ |
| 至少 3 个可运行测试案例 | `tests/` 共 93 个案例（远超 3 个）+ GitHub Actions CI 三重门禁自动复跑（ruff/mypy + 跨平台矩阵 + 真实工程断言） | ✅ |
| 从启动起连续真实的 Commit 记录 | Git 历史：init → core → test → docs → cli-upgrade → real-data → ci/recording | ✅ |
| 项目演示视频（场景/真实操作/异常处理/完成情况） | `docs/demo-real-terminal.mp4` **高端质感真实终端录屏 + 中文分段标题**（含坏 BOM 异常检出、DeepSeek AI 修复建议、live 真实导出 BOM/网表/DRC 全程）+ `video/eprj3-doctor-demo.mp4` 分镜解说版；`video/录制脚本.md`；`video/视频简介.txt` | ✅ |
| README 与视频简介保留话题 `#嘉立创EDA AI生态热身赛` | README 顶部话题行 + 视频简介 + 本文件 | ✅ |
| 每人仅报名一次、提交一个项目 | 报名时确认 | ⬜ 需你操作 |

---

## 二、建仓推送（✅ 已完成）

仓库已建好并完成推送：

- **地址**：https://github.com/hongls68/eprj3-doctor （公开）
- **提交**：连续 commit（init → core → test → docs → cli-upgrade → real-data → ci/recording → …），持续更新中
- **文件**：含全部源码、测试、文档、视频素材、CI 配置
- **验证**：已通过 GitHub API 核对远端 commit 数与文件树，与本地一致

> 说明：本机 git 协议走代理返回 502、直连超时，因此代码是通过 GitHub REST API（Git Data API）逐段重建历史推送的，完整保留了 8 段连续 commit。本地 `push_to_github.sh` 作为备用脚本保留，供网络环境正常时使用。

后续若要推送新改动，由于本机 git 协议被墙，可用同样 API 方式，或在能直连 GitHub 的网络下用普通 `git push`。

---

## 三、报名立项（⬜ 需你操作）

1. 打开赛事页面：https://oshwhub.com/activities/ai-hardware-tool-ecosystem
2. 点【报名立项】，用本人嘉立创账号登录。
3. 填写：
   - **赛道**：工具生态赛道
   - **项目名称**：eprj3-doctor — 嘉立创EDA工程体检助手
   - **项目目标**（可直接复制）：
     > 面向嘉立创EDA专业版 .eprj3 文件夹工程，开发一款静态+CLI双模式体检工具。静态模式扫描工程结构、校验 BOM 立创编号与位号、检查网表悬空节点；CLI 模式按官方 lceda-pro 契约从真实工程导出 BOM/网表/DRC 并做一致性校验，帮助工程师在下单前自动发现工程数据缺陷，降低贴片与交付事故。
4. 提交后等待官方审核。

---

## 四、提交演示视频（⬜ 发布需你操作，素材已就绪）

已备好的视频素材（二选一或都传）：

1. **`docs/demo-real-terminal.mp4`（推荐主投）**——产品发布片风格演示 + 中文口播配音（1920×1080，约 94 秒，白底品牌蓝 + 固定顶栏/章节胶囊 + 产品窗口嵌入式真实终端 + 底部口播字幕）：Windows 控制台里真实执行
   版本自检 → selftest → 坏 BOM 工程检出（异常处理演示）→ **DeepSeek AI 修复建议**（真实 API 调用）→
   官方教程真实工程 294 器件解析 → EDA 编辑器状态诊断（半离线免登录）→
   **live 真实导出 BOM/网表/DRC**（真实立创编号 + 真实 DRC 违规检出）→ 全量测试全过（**画面里就是当前仓库的 `93 cases`，与 README 一致**）。
   8 个快切镜头，配音用 edge-tts 神经网络语音，画面全部来自真实运行、所有数字均来自真实产物。
   渲染方式：`python video/make_launch_video.py`。
   一键复现真实导出：`video/live_demo.bat`。
2. `video/eprj3-doctor-demo.mp4`——分镜解说版（场景/操作/异常/完成四要素齐全），`video/录制脚本.md` 为口播稿。

发布步骤：
1. 上传到 B站，简介复制 `video/视频简介.txt`，务必保留 `#嘉立创EDA AI生态热身赛`。
2. 把视频链接填进赛事提交表单。

> **关于视频里的测试数字**：此前版本里第 6 镜写的是 `89 cases`，与当时仓库的 93 项对不上，
> 原因是渲染循环 `range(1, len(SCENES)-1)` 跳过了最后一个场景，那条"测试与交付"
> 只被当成片尾文案、终端画面从未真正渲染。2026-12-28 已修：补了独立的片尾条目，
> 并用 `video/record_terminal_93.py` 在真实控制台重录了全量测试段
> （`93 cases` 标题 + `Ran 93 tests ... OK` 汇总），成片与仓库口径现已一致。

---

## 五、最终提交（⬜ 需你操作）

- 提交 GitHub 仓库链接
- 提交演示视频链接
- 确认 README 话题完整
- **（可选，30 秒）上传仓库社交预览图**：GitHub 仓库 → Settings → General →
  拉到 Social preview → Upload an image → 传 `docs/assets/og-image.png`（1280×640，已备好）。
  这样仓库链接分享到微信/QQ/B站动态时会带品牌卡片，而不是干巴巴一条链接。
- 报名+提交截止：**2027-02-12**（现在动手时间充裕）

### 体验门槛（对应官方须知"作品须能按照提交说明进行体验、测试或验证"）

评委/任何人 30 秒体验路径，已实测验证：

```bash
pip install git+https://github.com/hongls68/eprj3-doctor.git
eprj3-doctor selftest        # 包内自带示例工程自检，输出 SELFTEST OK
```

- 已提供 `pyproject.toml`，pip 安装后 `eprj3-doctor` 命令全局可用；
- selftest 使用包内 `eprj3_doctor/samples/` 示例，**不依赖克隆仓库**；
- 零安装路径（克隆后 `python -m eprj3_doctor`）同样保留，两条路径等价；
- 临时 venv 实测：安装 → `--version` → `selftest` 全通过。

---

## 六、顺手薅的支线

赛事"全民传播有礼"：分享赛事页面领 50 元 PCB 彩色券——虽然你不要彩色券，但转发零成本，随手点一下不亏（也可留给有需要的朋友）。
