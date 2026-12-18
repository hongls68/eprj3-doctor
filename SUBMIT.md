# 赛事提交清单 — eprj3-doctor

> #嘉立创EDA AI生态热身赛 · 工具生态赛道

本清单对照赛事官方参赛要求，逐条列出交付物与当前状态。**✅ = 已就绪，⬜ = 需你本人操作**。

---

## 一、赛事硬性要求核对

| 要求（官方原文要点） | 交付物 | 状态 |
|---|---|---|
| 原创开发，赛事期间新立项 | 项目从本次开发起始，全新仓库 | ✅ |
| 真实接入嘉立创EDA CLI 或 .eprj3 工程数据 | `cli_bridge.py` 完整 CLI 调用链 + `consistency.py` 一致性校验 + 静态工程扫描 | ✅ |
| 实际可用，可验证应用价值 | 检出工程损坏/BOM缺陷/网表悬空/DRC违规，附修复建议 | ✅（30 测试佐证） |
| GitHub 公开仓库 | 需你建仓并 push（见下方"建仓推送"） | ⬜ |
| 中文 README | `README.md` | ✅ |
| 目标验收表 | `验收表.md`（12 项可复现验收） | ✅ |
| 至少 3 个可运行测试案例 | `tests/` 共 30 个案例（远超 3 个） | ✅ |
| 从启动起连续真实的 Commit 记录 | Git 历史：init → core → test → docs → cli-upgrade | ✅ |
| 项目演示视频（场景/真实操作/异常处理/完成情况） | `video/录制脚本.md` 分镜+口播稿；`video/视频简介.txt` | ⬜ 待录制 |
| README 与视频简介保留话题 `#嘉立创EDA AI生态热身赛` | README 第 3 行 + 视频简介 + 本文件 | ✅ |
| 每人仅报名一次、提交一个项目 | 报名时确认 | ⬜ 需你操作 |

---

## 二、建仓推送（⬜ 需你操作，海鸥已备好一键脚本）

本机没有 GitHub token，也没装 gh CLI，建仓必须你本人登录授权。两种方式：

### 方式 A：一键脚本（推荐）

1. 打开 https://github.com/new 登录你的 GitHub 账号。
2. 仓库名填 `eprj3-doctor`，**不要**勾选 README/license（本地已有），点 Create repository。
3. 拿到仓库地址，比如 `https://github.com/<你的用户名>/eprj3-doctor.git`。
4. 在项目目录运行：

```bash
bash push_to_github.sh https://github.com/<你的用户名>/eprj3-doctor.git
```

脚本会自动设置 remote、推送所有 commit、并验证推送结果。

### 方式 B：手动三条命令

```bash
cd eprj3-doctor
git remote add origin https://github.com/<你的用户名>/eprj3-doctor.git
git branch -M main
git push -u origin main
```

> 推送时 Git Credential Manager 会弹窗让你登录 GitHub，按提示完成即可。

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

## 四、录制并提交演示视频（⬜ 需你操作）

1. 照 `video/录制脚本.md` 的 7 个分镜录制（2–4 分钟，不用露脸/专业剪辑）。
2. 视频必须包含四要素：**使用场景、真实操作过程、异常处理、完成情况**——脚本已逐段覆盖。
3. 发布到 B站/抖音等平台，简介复制 `video/视频简介.txt`，务必保留 `#嘉立创EDA AI生态热身赛`。
4. 把视频链接填进赛事提交表单。

> 分镜 5（真实接入 EDA）是加分核心。没装 EDA 客户端时按脚本里的"降级方案"讲 mock CLI 验证，同样能证明调用链正确。

---

## 五、最终提交（⬜ 需你操作）

- 提交 GitHub 仓库链接
- 提交演示视频链接
- 确认 README 话题完整
- 报名+提交截止：**2027-02-12**（现在动手时间充裕）

---

## 六、顺手薅的支线

赛事"全民传播有礼"：分享赛事页面领 50 元 PCB 彩色券——虽然你不要彩色券，但转发零成本，随手点一下不亏（也可留给有需要的朋友）。
