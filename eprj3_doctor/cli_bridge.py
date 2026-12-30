"""lceda-pro CLI 桥接：按官方文档实现完整调用链。

嘉立创EDA专业版 CLI 的权威契约（见 prodocs cli-for-ai.md）：
  - doctor / open / session 是顶层子命令；
  - 网表、BOM、DRC 没有顶层 export 命令，必须通过
    ``invoke --session <id> --code-file <js>`` 在编辑器内执行 eda.* API；
  - 所有命令返回统一 JSON envelope::{ok, value, logs, durationMs}；
    invoke 的 ok:true 只代表 JS 跑起来，业务成功还要看 value；
  - 脚本自己 open 的 session，结束要用 session close --destroy 关掉。

跨版本 API 路由（2026-12 真机实测，国内版 LCEDA Pro 4.1.128）：
  - 海外版 EasyEDA Pro 的 invoke 沙箱直接暴露 ``eda`` 命名空间；
  - 国内版嘉立创EDA专业版的 invoke 沙箱**不注入** API 全局名，
    但渲染进程 ``window._EXTAPI_ROOT_`` 上挂有全部 API
    （dmt_*/sch_*/pcb_*/sys_*/lib_* 共 90+ 命名空间）；
  - 因此所有 JS 模板统一用 ``__EDA__`` 解析根对象，两个版本通吃；
  - 国内版半离线模式（HALF_OFFLINE）**无需登录**即可本地导出
    BOM/网表/DRC——工程树正常加载，导出 API 全部可用；
  - BOM/网表 API 作用于**当前激活的原理图图页**，导出前必须
    openDocument + waitForDocumentReady；PCB DRC 同理要先开 PCB；
  - CLI open 的会话调用 sys_FileSystem.saveFileToFileSystem 不受
    路径白名单限制（官方 doc 明确），但本桥接统一走 invoke 回传
    文本/base64 由 Python 落盘，便于 mock 测试与跨平台。

设计原则：
  1. 只读探测，不修改用户工程文件（导出文件写到独立的 out 目录）；
  2. CLI 不可用时优雅降级，不阻断静态体检；
  3. 所有子进程带超时；session 用 contextmanager 保证异常时也关闭；
  4. 命令名可通过参数注入，便于用 mock CLI 在无 EDA 环境验证。
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class CLIError(RuntimeError):
    """CLI 调用或业务校验失败。"""


@dataclass
class CLIStatus:
    """CLI 可用性探测结果。"""

    available: bool
    executable: str = ""
    version: str = ""
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "executable": self.executable,
            "version": self.version,
            "note": self.note,
        }


@dataclass
class InvokeResult:
    """一次 invoke 的解析结果。"""

    ok: bool
    value: Any
    error: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def business_ok(self) -> bool:
        """invoke 的业务成功判定：顶层 ok 且无 error。"""
        return self.ok and not self.error


# ---------------------------------------------------------------------------
# JS 模板
# 所有模板以 _JS_ROOT 开头解析 API 根对象（跨海外版/国内版），
# 之后一律通过 __EDA__ 访问 API，不依赖裸全局名。
# ---------------------------------------------------------------------------

_JS_ROOT = """\
// eprj3-doctor: 跨版本 API 根解析
// 国内版 LCEDA Pro 沙箱不注入 API 全局名，但 window._EXTAPI_ROOT_ 有全部 API；
// 海外版 EasyEDA Pro 沙箱直接暴露 eda。两者都兜不住时退回 globalThis。
const __EDA__ = (globalThis.window && globalThis.window._EXTAPI_ROOT_)
  || (function () { try { return eda; } catch (e) { return null; } })()
  || globalThis;
"""

# 原理图 DRC：先等文档一致（海外版 API，国内版可能不存在，容错），再严格检查
_JS_DRC = _JS_ROOT + """\
// eprj3-sch-drc: 原理图 DRC 检查（作用于当前激活图页）
try { await __EDA__.sch_Document.waitForAllDocsConsistent(); } catch (e) {}
const verbose = await __EDA__.sch_Drc.check(true, false, true);
const passed = await __EDA__.sch_Drc.check(true, false, false);
return {
  passed: passed,
  violationCount: Array.isArray(verbose) ? verbose.length : -1,
  violations: Array.isArray(verbose)
    ? verbose.map(function(v){ return {rule: v.rule, type: v.type}; })
    : []
};
"""

# PCB DRC：作用于当前激活 PCB 文档（需先 open_pcb）
_JS_DRC_PCB = _JS_ROOT + """\
// eprj3-pcb-drc: PCB DRC 检查（作用于当前激活 PCB）
const verbose = await __EDA__.pcb_Drc.check(true, false, true);
const passed = await __EDA__.pcb_Drc.check(true, false, false);
return {
  passed: passed,
  categoryCount: Array.isArray(verbose) ? verbose.length : -1,
  detail: verbose
};
"""

# BOM CSV：回传文本，不落盘到工程
_JS_BOM = _JS_ROOT + """\
// eprj3-bom-csv: 导出 BOM CSV 文本（作用于当前激活原理图图页）
try { await __EDA__.sch_Document.waitForAllDocsConsistent(); } catch (e) {}
let bom;
try {
  bom = await __EDA__.sch_ManufactureData.getBomFile(@@NAME@@, 'csv');
} catch (e) {
  return { bomText: '', size: 0, error: String(e) };
}
if (!bom) return { bomText: '', size: 0, error: 'empty project: getBomFile returned undefined' };
const text = await bom.text();
return { bomText: text, size: bom.size };
"""

# BOM XLSX：二进制走 base64 回传
_JS_BOM_XLSX = _JS_ROOT + """\
// eprj3-bom-xlsx: 导出 BOM XLSX（base64 回传）
let f;
try {
  f = await __EDA__.sch_ManufactureData.getBomFile(@@NAME@@, 'xlsx');
} catch (e) {
  return { base64: '', size: 0, error: String(e) };
}
if (!f) return { base64: '', size: 0, error: 'empty project: getBomFile(xlsx) returned undefined' };
const buf = await f.arrayBuffer();
const bytes = new Uint8Array(buf);
let bin = '';
for (let i = 0; i < bytes.length; i += 8192) {
  bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
}
return { base64: btoa(bin), size: f.size, name: f.name };
"""

# 网表：默认 JLCEDA 类型（.enet，机器可读 JSON）；文本回传
_JS_NETLIST = _JS_ROOT + """\
// eprj3-netlist: 导出网表（默认 JLCEDA/.enet 格式）
try { await __EDA__.sch_Document.waitForAllDocsConsistent(); } catch (e) {}
let f;
try {
  f = await __EDA__.sch_ManufactureData.getNetlistFile(@@NAME@@);
} catch (e) {
  return { netText: '', name: '', size: 0, error: String(e) };
}
if (!f) return { netText: '', name: '', size: 0,
                 error: 'empty project: getNetlistFile returned undefined' };
const txt = await f.text();
return { netText: txt, name: f.name, size: f.size };
"""

# 状态探测：运行模式 + 账号 + 工程加载（国内版实测字段）
_JS_STATE = _JS_ROOT + """\
// eprj3-state-probe: 探测运行模式/账号/工程加载状态
const out = {
  ready: null, hasProject: false, hasWorkspace: false, loaded: false,
  mode: null, loggedIn: null, username: null, projectName: null
};
try {
  const E = __EDA__.sys_Environment;
  if (E) {
    out.mode = E.isOnlineMode() ? 'online'
      : (E.isHalfOfflineMode() ? 'half_offline'
      : (E.isOfflineMode() ? 'offline' : 'unknown'));
    const u = E.getUserInfo();
    out.username = (u && u.username) || null;
    // 未登录时客户端用 "LCSC" 作为占位用户名（app.js 实测）
    out.loggedIn = !!out.username && out.username !== 'LCSC';
  }
} catch (e) { out.envError = String(e); }
try { out.ready = await __EDA__.dmt_Project.getReadyState(); } catch (e) {}
try {
  const p = await __EDA__.dmt_Project.getCurrentProjectInfo();
  out.hasProject = !!(p && p.uuid);
  out.projectName = (p && p.friendlyName) || null;
} catch (e) {}
try {
  const w = await __EDA__.dmt_Workspace.getCurrentWorkspaceInfo();
  out.hasWorkspace = !!(w && Object.keys(w).length);
} catch (e) {}
out.loaded = out.hasProject || out.ready === 'ready';
return out;
"""

# 打开原理图首页：BOM/网表/DRC 的前置条件（API 作用于当前激活图页）
_JS_OPEN_SCH = _JS_ROOT + """\
// eprj3-open-sch: 打开当前工程的第一个原理图图页并等待就绪
try { await __EDA__.dmt_Project.waitForReady(); } catch (e) {}
const proj = await __EDA__.dmt_Project.getCurrentProjectInfo();
if (!proj || !proj.uuid) return { opened: null, error: 'no current project' };
let schUuid = null, pcbUuid = null;
for (const item of (proj.data || [])) {
  if (item && item.itemType === 'Board') {
    if (!schUuid && item.schematic) schUuid = item.schematic.uuid;
    if (!pcbUuid && item.pcb) pcbUuid = item.pcb.uuid;
  }
}
if (!schUuid) return { opened: null, error: 'no schematic in project', pcbUuid: pcbUuid };
const sch = await __EDA__.dmt_Schematic.getSchematicInfo(schUuid);
const pages = (sch && sch.page) || [];
if (!pages.length) return { opened: null, error: 'schematic has no pages', pcbUuid: pcbUuid };
const tabId = await __EDA__.dmt_EditorControl.openDocument(pages[0].uuid);
await __EDA__.dmt_EditorControl.waitForDocumentReady(tabId || pages[0].uuid, 60000);
return { opened: tabId || pages[0].uuid, projectName: proj.friendlyName, pcbUuid: pcbUuid };
"""

# 打开 PCB：PCB DRC 的前置条件
_JS_OPEN_PCB = _JS_ROOT + """\
// eprj3-open-pcb: 打开当前工程的第一个 PCB 文档并等待就绪
const proj = await __EDA__.dmt_Project.getCurrentProjectInfo();
let pcbUuid = null;
for (const item of ((proj && proj.data) || [])) {
  if (item && item.itemType === 'Board' && item.pcb) { pcbUuid = item.pcb.uuid; break; }
}
if (!pcbUuid) return { opened: null, error: 'no pcb in project' };
const tabId = await __EDA__.dmt_EditorControl.openDocument(pcbUuid);
await __EDA__.dmt_EditorControl.waitForDocumentReady(tabId || pcbUuid, 120000);
return { opened: tabId || pcbUuid };
"""

# ---------------------------------------------------------------------------
# draw 写入链路模板（2026-12 真机 LCEDA Pro 4.1.128 逐项验证）
#
# 官方推荐的 CLI 写入路径是源数据 API（sch_Source*，不依赖画布打开）；
# 画布 API（sch_Primitive*）文档标注 notRecommendedFor cli。
# 真机实测踩过的坑，这里全部兜住：
#   - 裸会话 createProject 需给足 invoke 预算（--timeout 300000）；
#   - 新建工程已自带 Board1/Schematic1/P1，不要调 createSchematic（会多出游离图页）；
#   - add 落盘的器件属性为 null，必须 update(properties=清洗后的 otherProperty)，
#     否则 check 报 SCH_MISSING_LCSC；properties 是整表覆盖，保留键出现即
#     PARAM_INVALID（清洗规则见 draw.clean_properties）；
#   - 源数据导线不吸附，端点必须与引脚连接点坐标完全一致；
#     wire.add 传 net 会自动生成 NET 标签并合并同名网络（真机实测）；
#   - 写完必须 waitForPersistReady，否则数据只在 .tmp 文件里、正式 .esch2 不完整。
# ---------------------------------------------------------------------------

# 工程根目录（默认工程存放路径）
_JS_DRAW_PATHS = _JS_ROOT + """\
// eprj3-draw-paths: 取本机工程根目录列表
let projects = [];
try { projects = await __EDA__.sys_FileSystem.getProjectsPaths(); } catch (e) {}
return { projects: Array.isArray(projects) ? projects : [] };
"""

# 新建工程（裸会话；工程名只允许 a-zA-Z0-9-，friendlyName 同值）
_JS_DRAW_CREATE = _JS_ROOT + """\
// eprj3-draw-create: 新建 eprj3 工程
const name = @@NAME@@;
const desc = @@DESC@@;
let created = null, error = null;
try {
  created = await __EDA__.dmt_Project.createProject(name, name, undefined, undefined,
    desc, undefined, 'eprj3');
} catch (e) {
  error = String(e && e.message || e);
}
let projects = [];
try { projects = await __EDA__.sys_FileSystem.getProjectsPaths(); } catch (e) {}
return { created: error === null, uuid: (created || null), error: error,
         projects: Array.isArray(projects) ? projects : [] };
"""

# 当前工程信息：uuid + 原理图名 + 页名（BOM/网表写入需要三段寻址）
# 2026-12 真机实测：新建工程刚打开时 getSchematicInfo(uuid).page 恒为 []（工程树异步），
# 必须改用 dmt_Schematic.getAllSchematicPagesInfo() / getAllSchematicsInfo() 取快照；
# 两者都拿不到页名时，才尝试直接 openDocument 打开首个图页后再读一次。
_JS_DRAW_INFO = _JS_ROOT + """\
// eprj3-draw-info: 等待工程就绪并返回 uuid / schematicName / pageName / pageUuid
const out = { ready: null, uuid: null, friendlyName: null,
              schematicName: null, pageName: null, pageUuid: null, complete: false };
try { await __EDA__.dmt_Project.waitForReady(); } catch (e) {}
try { out.ready = await __EDA__.dmt_Project.getReadyState(); } catch (e) {}
async function scan() {
  let pages = [];
  try { pages = await __EDA__.dmt_Schematic.getAllSchematicPagesInfo() || []; } catch (e) {}
  if (Array.isArray(pages) && pages.length) {
    out.pageName = pages[0].name || pages[0].title || null;
    out.pageUuid = pages[0].uuid || null;
    out.schematicName = pages[0].parentSchematicName || out.schematicName;
  }
  let schs = [];
  try { schs = await __EDA__.dmt_Schematic.getAllSchematicsInfo() || []; } catch (e) {}
  if (Array.isArray(schs) && schs.length) {
    out.schematicName = out.schematicName || schs[0].name || null;
    if (!out.pageName && schs[0].page && schs[0].page.length) {
      out.pageName = schs[0].page[0].name || schs[0].page[0].title || null;
      out.pageUuid = out.pageUuid || schs[0].page[0].uuid || null;
    }
  }
}
try {
  const p = await __EDA__.dmt_Project.getCurrentProjectInfo();
  if (p && p.uuid) {
    out.uuid = p.uuid;
    out.friendlyName = p.friendlyName || null;
    for (const item of (p.data || [])) {
      if (!item || item.itemType !== 'Board' || !item.schematic) continue;
      out.schematicName = item.schematic.name || null;
      break;
    }
    await scan();
    if (!out.pageName && out.schematicName) {
      // 兜底：工程树快照可能滞后，再等一次就绪后重读
      try { await __EDA__.dmt_Project.waitForReady(); } catch (e) {}
      await scan();
    }
  }
} catch (e) {}
out.complete = !!(out.uuid && out.schematicName && out.pageName);
return out;
"""

# 解析立创器件：getByLcscIds（器件元数据 + otherProperty）+ lib_Symbol.getGeometry（引脚几何）
_JS_DRAW_DEVICES = _JS_ROOT + """\
// eprj3-draw-devices: 按立创编号解析器件与引脚几何
const ids = @@LCSCS@@;
const devices = {}, geometry = {};
for (const id of ids) {
  try {
    const d = await __EDA__.lib_Device.getByLcscIds(id);
    if (!d) { devices[id] = { found: false }; continue; }
    devices[id] = {
      found: true, name: d.name, uuid: d.uuid, libraryUuid: d.libraryUuid,
      symbol: d.symbol || null, footprintName: d.footprintName || null,
      otherProperty: d.otherProperty || {}
    };
    if (d.symbol) {
      try {
        const g = await __EDA__.lib_Symbol.getGeometry(d.symbol.uuid, d.symbol.libraryUuid);
        geometry[id] = {
          pins: ((g && g.pins) || []).map(function (p) {
            return { n: String(p.pinNumber), nm: String(p.pinName || ''),
                     x: p.x, y: p.y, side: p.side || '' };
          }),
          bodyBBox: (g && g.bodyBBox) || null,
          fullBBox: (g && g.fullBBox) || null
        };
      } catch (e) { geometry[id] = { error: String(e && e.message || e) }; }
    }
  } catch (e) {
    devices[id] = { found: false, error: String(e && e.message || e) };
  }
}
return { devices: devices, geometry: geometry };
"""

# 源数据写入：逐个器件 add → update(properties 补齐) → 导线 wire.add(line, net)
# → waitForPersistReady。返回逐步结果与错误列表（业务 ok 以 errors 为空为准）。
_JS_DRAW_WRITE = _JS_ROOT + """\
// eprj3-draw-write: 源数据写入器件/属性/导线并等待落盘
const P = @@PAYLOAD@@;
const base = { projectId: P.projectId, schematicName: P.schematicName, pageName: P.pageName };
const steps = { components: [], wires: [], persist: null };
const errors = [];

function errOf(r) {
  if (!r) return 'empty result';
  if (r.error) return JSON.stringify(r.error);
  return JSON.stringify(r).slice(0, 300);
}

let compFailed = false;
for (const c of P.components) {
  let addRes;
  try {
    addRes = await __EDA__.sch_SourcePrimitiveComponent.add(Object.assign({}, base, {
      libraryUuid: c.libraryUuid, name: c.name, x: c.x, y: c.y,
      designator: c.designator, rotation: c.rotation, mirror: false
    }));
  } catch (e) {
    addRes = { ok: false, error: { code: 'THROWN', message: String(e && e.message || e) } };
  }
  if (!addRes || addRes.ok !== true || !addRes.value || !addRes.value.primitiveId) {
    errors.push('add ' + c.designator + ': ' + errOf(addRes));
    compFailed = true;
    steps.components.push({
      designator: c.designator, added: false, error: (addRes && addRes.error) || null
    });
    continue;
  }
  const pid = addRes.value.primitiveId;
  let updRes;
  try {
    updRes = await __EDA__.sch_SourcePrimitiveComponent.update(Object.assign({}, base, {
      primitiveId: pid, properties: c.properties
    }));
  } catch (e) {
    updRes = { ok: false, error: { code: 'THROWN', message: String(e && e.message || e) } };
  }
  if (!updRes || updRes.ok !== true) {
    errors.push('update ' + c.designator + ': ' + errOf(updRes));
    compFailed = true;
  }
  steps.components.push({
    designator: c.designator, primitiveId: pid, added: true,
    updated: !!(updRes && updRes.ok === true), error: (updRes && updRes.error) || null
  });
}

if (!compFailed) {
  for (const w of P.wires) {
    let wRes;
    try {
      wRes = await __EDA__.sch_SourcePrimitiveWire.add(Object.assign({}, base, {
        line: w.line, net: w.net
      }));
    } catch (e) {
      wRes = { ok: false, error: { code: 'THROWN', message: String(e && e.message || e) } };
    }
    if (!wRes || wRes.ok !== true) {
      errors.push('wire ' + w.net + ' ' + JSON.stringify(w.line) + ': ' + errOf(wRes));
      steps.wires.push({ net: w.net, ok: false, error: (wRes && wRes.error) || null });
      continue;
    }
    steps.wires.push({
      net: w.net, ok: true,
      primitiveId: (wRes.value && wRes.value.primitiveId) || null,
      returnedNet: (wRes.value && wRes.value.net) || null
    });
  }
} else {
  errors.push('器件写入失败，已跳过导线写入（避免导线端点悬空）');
}

try {
  const pr = await __EDA__.sch_SourceDocument.waitForPersistReady({
    projectId: P.projectId, timeoutMs: P.persistTimeoutMs || 60000
  });
  steps.persist = (pr && pr.ok === true)
    ? pr.value : { ok: false, error: (pr && pr.error) || null };
  if (!pr || pr.ok !== true) errors.push('persist: ' + errOf(pr));
} catch (e) {
  steps.persist = { ok: false, error: String(e && e.message || e) };
  errors.push('persist thrown: ' + String(e && e.message || e));
}

return { ok: errors.length === 0, errors: errors, steps: steps, persist: steps.persist };
"""


class LCedaBridge:
    """封装 lceda-pro CLI 的会话与 invoke 调用。

    国内发行版可执行文件叫 ``lceda-pro``，国际/通用发行版叫 ``easyeda-pro``，
    二者 CLI 契约一致。resolve_executable() 会依次尝试这些名字及常见安装目录。

    Args:
        executable: CLI 可执行文件名或绝对路径。默认自动解析。
        timeout: 单个子进程超时（秒）。
    """

    # PATH 中的候选命令名
    CANDIDATE_NAMES = ("lceda-pro", "easyeda-pro")
    # Windows 下 winget / Inno / 机器级安装的常见绝对路径
    EXTRA_PATHS = (
        r"C:\Users\{user}\AppData\Local\Programs\easyeda-pro\easyeda-pro.exe",
        r"C:\Users\{user}\AppData\Local\Programs\lceda-pro\lceda-pro.exe",
        r"C:\Program Files\lceda-pro\lceda-pro.exe",
        r"C:\Program Files\EasyEDA-Pro\easyeda-pro.exe",
    )

    def __init__(self, executable: str | list[str] | None = None, timeout: int = 180) -> None:
        # 允许传命令列表（如 [sys.executable, mock_script.py]），便于用 mock CLI 验证调用链
        self.executable = executable or self.resolve_executable() or "lceda-pro"
        self.timeout = timeout

    def _cmd(self, args: list[str]) -> list[str]:
        base = self.executable if isinstance(self.executable, list) else [self.executable]
        return [*base, *args]

    # ---------- 解析 ----------
    @staticmethod
    def resolve_executable() -> str | None:
        """在 PATH 和常见安装目录中解析 CLI 可执行文件。"""
        for name in LCedaBridge.CANDIDATE_NAMES:
            found = shutil.which(name)
            if found:
                return found
        # 查常见安装目录（展开 {user}）
        user = os.environ.get("USERNAME", "") or os.environ.get("USER", "")
        for tmpl in LCedaBridge.EXTRA_PATHS:
            path = tmpl.format(user=user)
            if os.path.isfile(path):
                return path
        return None

    # ---------- 探测 ----------
    @classmethod
    def detect(cls, name: str | None = None, timeout: int = 15) -> CLIStatus:
        exe = cls.resolve_executable() if name is None else shutil.which(name)
        if not exe:
            return CLIStatus(
                available=False,
                note=(
                    "未在 PATH 或常见安装目录中找到 lceda-pro/easyeda-pro。"
                    "安装嘉立创EDA专业版桌面客户端 v4.1.70+ 后可启用真实工程导出。"
                ),
            )
        status = CLIStatus(available=True, executable=exe)
        probe = cls(exe, timeout=timeout)
        try:
            env = probe.doctor()
            value = env.get("value", {}) or {}
            status.version = str(value.get("bridgeVersion") or value.get("version") or "")
            connected = value.get("connected")
            status.note = (
                f"CLI 可用；bridge 已连接={connected}。"
                if connected else
                "CLI 可用；当前无运行中的 editor，invoke 前需 open 会话。"
            )
        except CLIError as exc:
            status.note = f"找到可执行文件，但 doctor 探测失败: {exc}"
        return status

    # ---------- 底层执行 ----------
    def _run(self, args: list[str]) -> dict[str, Any]:
        cmd = self._cmd(args)
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, timeout=self.timeout,
                encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            raise CLIError(f"命令超时（{self.timeout}s）: {' '.join(args)}") from exc
        except OSError as exc:
            raise CLIError(f"无法执行 CLI: {exc}") from exc

        out = (proc.stdout or "").strip()
        if not out:
            raise CLIError(
                f"命令无 JSON 输出（returncode={proc.returncode}）: "
                f"{(proc.stderr or '').strip()[:200]}"
            )
        try:
            env = json.loads(out)
        except json.JSONDecodeError as exc:
            raise CLIError(f"CLI 输出不是合法 JSON: {out[:200]}") from exc
        if not isinstance(env, dict):
            raise CLIError(f"CLI 输出不是 JSON 对象: {type(env).__name__}")
        return env

    # ---------- 顶层子命令 ----------
    def doctor(self) -> dict[str, Any]:
        env = self._run(["doctor"])
        if not env.get("ok"):
            err = env.get("error", {})
            raise CLIError(f"doctor 失败: {err.get('message', env)}")
        return env

    def open_project(self, eprj3_path: str | os.PathLike[str] | None = None,
                     headless: bool = True) -> str:
        """打开会话，返回 sessionId。

        路径必须绝对化 + 正斜杠：headless 渲染进程的工作目录与 CLI 不同，
        相对路径会静默加载失败（工程树永远 notLoaded，真机实测踩坑）。
        """
        args = ["open"]
        if eprj3_path is not None:
            absolute = Path(eprj3_path).expanduser().resolve()
            normalized = str(absolute).replace("\\", "/")
            args += ["--path", normalized]
        if headless:
            args += ["--headless", "true"]
        env = self._run(args)
        if not env.get("ok"):
            raise CLIError(f"open 失败: {env.get('error', env)}")
        value = env.get("value") or {}
        sid = value.get("sessionId")
        if not sid:
            raise CLIError(f"open 成功但未返回 sessionId: {value}")
        return str(sid)

    def list_sessions(self) -> list[dict[str, Any]]:
        env = self._run(["session", "list"])
        if not env.get("ok"):
            raise CLIError(f"session list 失败: {env.get('error', env)}")
        value = env.get("value") or []
        return value if isinstance(value, list) else []

    def close_session(self, session_id: str) -> bool:
        env = self._run(["session", "close", "--session", session_id, "--destroy"])
        return bool(env.get("ok"))

    @contextmanager
    def session(self, eprj3_path: str | os.PathLike[str] | None = None,
                headless: bool = True) -> Iterator[str]:
        """上下文管理器：进入时 open，退出时确保 close --destroy。"""
        sid = self.open_project(eprj3_path, headless=headless)
        try:
            yield sid
        finally:
            # 关闭失败不掩盖主体异常
            with suppress(CLIError):
                self.close_session(sid)

    # ---------- invoke ----------
    def invoke_code(self, session_id: str, code: str,
                    args: dict[str, Any] | None = None,
                    timeout_ms: int | None = None) -> InvokeResult:
        """用 --code 执行短脚本。长脚本请用 invoke_file。"""
        cmd_args = ["invoke", "--session", session_id, "--code", code]
        if args is not None:
            cmd_args += ["--args", json.dumps(args, ensure_ascii=False)]
        if timeout_ms is not None:
            cmd_args += ["--timeout", str(timeout_ms)]
        env = self._run(cmd_args)
        return self._parse_invoke(env)

    def invoke_file(self, session_id: str, code: str,
                    args: dict[str, Any] | None = None,
                    timeout_ms: int | None = None) -> InvokeResult:
        """用 --code-file - 从 stdin 传 JS，规避 Windows 32KB 命令行限制。"""
        cmd = self._cmd(["invoke", "--session", session_id, "--code-file", "-"])
        if args is not None:
            cmd += ["--args", json.dumps(args, ensure_ascii=False)]
        if timeout_ms is not None:
            cmd += ["--timeout", str(timeout_ms)]
        try:
            proc = subprocess.run(
                cmd, input=code, capture_output=True, text=True, timeout=self.timeout,
                encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            raise CLIError(f"invoke 超时（{self.timeout}s）") from exc
        except OSError as exc:
            raise CLIError(f"无法执行 CLI: {exc}") from exc
        out = (proc.stdout or "").strip()
        if not out:
            raise CLIError(f"invoke 无输出: {(proc.stderr or '').strip()[:200]}")
        try:
            env = json.loads(out)
        except json.JSONDecodeError as exc:
            raise CLIError(f"invoke 输出非 JSON: {out[:200]}") from exc
        return self._parse_invoke(env)

    @staticmethod
    def _parse_invoke(env: dict[str, Any]) -> InvokeResult:
        ok = bool(env.get("ok"))
        error = env.get("error") or {}
        value = env.get("value")
        return InvokeResult(ok=ok, value=value, error=error, raw=env)

    # ---------- 高层：文档打开 ----------
    def open_schematic(self, session_id: str) -> dict[str, Any]:
        """打开工程第一个原理图图页（BOM/网表/原理图 DRC 的前置条件）。"""
        result = self.invoke_file(session_id, _JS_OPEN_SCH, timeout_ms=90000)
        if not result.business_ok:
            raise CLIError(f"打开原理图失败: {result.error or result.raw}")
        value = result.value
        if not isinstance(value, dict):
            raise CLIError(f"打开原理图 value 非对象: {value}")
        if not value.get("opened"):
            raise CLIError(f"打开原理图失败: {value.get('error', value)}")
        return value

    def open_pcb(self, session_id: str) -> dict[str, Any]:
        """打开工程第一个 PCB 文档（PCB DRC 的前置条件）。"""
        result = self.invoke_file(session_id, _JS_OPEN_PCB, timeout_ms=150000)
        if not result.business_ok:
            raise CLIError(f"打开 PCB 失败: {result.error or result.raw}")
        value = result.value
        if not isinstance(value, dict):
            raise CLIError(f"打开 PCB value 非对象: {value}")
        if not value.get("opened"):
            raise CLIError(f"打开 PCB 失败: {value.get('error', value)}")
        return value

    # ---------- 高层：真实导出 ----------
    def export_bom(self, session_id: str, bom_name: str = "BOM") -> str:
        """导出 BOM CSV 文本。业务失败（ok:true 但 value 缺失）会抛错。"""
        code = _JS_BOM.replace('@@NAME@@', json.dumps(bom_name))
        result = self.invoke_file(session_id, code)
        if not result.business_ok:
            raise CLIError(f"导出 BOM 失败: {result.error or result.raw}")
        value = result.value or {}
        if value.get("error"):
            raise CLIError(f"导出 BOM 业务失败: {value['error']}")
        text = value.get("bomText")
        if not isinstance(text, str):
            raise CLIError(f"导出 BOM 业务成功但无 bomText: {value}")
        return text

    def export_bom_xlsx(self, session_id: str, bom_name: str = "BOM") -> bytes:
        """导出 BOM XLSX 二进制（base64 回传后解码）。"""
        code = _JS_BOM_XLSX.replace('@@NAME@@', json.dumps(bom_name))
        result = self.invoke_file(session_id, code)
        if not result.business_ok:
            raise CLIError(f"导出 BOM xlsx 失败: {result.error or result.raw}")
        value = result.value or {}
        if value.get("error"):
            raise CLIError(f"导出 BOM xlsx 业务失败: {value['error']}")
        b64 = value.get("base64")
        if not isinstance(b64, str) or not b64:
            raise CLIError(f"导出 BOM xlsx 业务成功但无 base64: {value}")
        return base64.b64decode(b64)

    def export_netlist(self, session_id: str, net_name: str = "NET") -> str:
        code = _JS_NETLIST.replace('@@NAME@@', json.dumps(net_name))
        result = self.invoke_file(session_id, code)
        if not result.business_ok:
            raise CLIError(f"导出网表失败: {result.error or result.raw}")
        value = result.value or {}
        if value.get("error"):
            raise CLIError(f"导出网表业务失败: {value['error']}")
        text = value.get("netText")
        if not isinstance(text, str):
            raise CLIError(f"导出网表业务成功但无 netText: {value}")
        return text

    def check_drc(self, session_id: str) -> dict[str, Any]:
        result = self.invoke_file(session_id, _JS_DRC)
        if not result.business_ok:
            raise CLIError(f"DRC 检查失败: {result.error or result.raw}")
        value = result.value
        if not isinstance(value, dict):
            raise CLIError(f"DRC 业务成功但 value 非对象: {value}")
        return value

    def check_pcb_drc(self, session_id: str) -> dict[str, Any]:
        result = self.invoke_file(session_id, _JS_DRC_PCB, timeout_ms=180000)
        if not result.business_ok:
            raise CLIError(f"PCB DRC 检查失败: {result.error or result.raw}")
        value = result.value
        if not isinstance(value, dict):
            raise CLIError(f"PCB DRC value 非对象: {value}")
        return value

    # ---------- 高层：登录/加载状态预检 ----------
    def check_state(self, session_id: str) -> dict[str, Any]:
        """探测会话中编辑器的运行模式/账号/工程加载状态。

        返回 {ready, hasProject, hasWorkspace, loaded, mode, loggedIn,
        username, projectName}。

        - ``loaded=False``：工程树未加载（典型原因：完全离线模式），
          BOM/网表导出必然为空；
        - ``loggedIn=False``：未登录嘉立创账号（用户名为占位 "LCSC"）。
          国内版半离线模式下未登录也可本地导出，但在线协作/下单不可用。
        """
        result = self.invoke_file(session_id, _JS_STATE)
        if not result.business_ok:
            raise CLIError(f"状态探测失败: {result.error or result.raw}")
        value = result.value
        if not isinstance(value, dict):
            raise CLIError(f"状态探测 value 非对象: {value}")
        return value

    def preflight(self, eprj3_path: str | os.PathLike[str] | None = None,
                  wait_seconds: int = 0,
                  headless: bool = True,
                  grace_seconds: int = 30) -> dict[str, Any]:
        """打开会话探测登录/加载状态。

        open 之后工程树加载需要数秒（headless 实测 5~10s），因此先内置
        ``grace_seconds``（默认 30s）宽限轮询；仍未加载再按
        ``wait_seconds`` 继续等（覆盖用户切模式/登录的人工操作时间）。

        用于 ``live`` 命令的前置检查：未加载时快速失败并给出明确指引，
        而不是导出一堆空文件。
        """
        with self.session(eprj3_path, headless=headless) as sid:
            state = self.check_state(sid)
            waited = 0
            budget = max(grace_seconds, 0) + max(wait_seconds, 0)
            while not state.get("loaded") and waited < budget:
                time.sleep(3)
                waited += 3
                state = self.check_state(sid)
            state["waitedSeconds"] = waited
            return state

    # ---------- 高层：一次跑完 ----------
    def export_all(self, eprj3_path: str | os.PathLike[str] | None = None,
                   out_dir: str | os.PathLike[str] | None = None,
                   headless: bool = True) -> dict[str, Any]:
        """打开会话 → 开图页 → 导出 BOM(csv+xlsx)/网表/原理图 DRC/PCB DRC
        → 落盘到 out_dir → 关闭会话。

        返回 {bom_path, bom_xlsx_path, netlist_path, drc_path,
        pcb_drc_path, drc, pcb_drc, skipped}，均为真实 CLI 产物。
        xlsx 与 PCB DRC 属增强项：失败时记入 skipped 而不阻断主流程
        （mock 环境/老版本客户端下自动降级）。
        """
        outdir = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="eprj3-doctor-"))
        outdir.mkdir(parents=True, exist_ok=True)

        bom_path = outdir / "BOM.cli.csv"
        bom_xlsx_path = outdir / "BOM.cli.xlsx"
        net_path = outdir / "netlist.cli.net"
        drc_path = outdir / "DRC.cli.json"
        pcb_drc_path = outdir / "PCB-DRC.cli.json"

        skipped: list[str] = []
        drc: dict[str, Any] = {}
        pcb_drc: dict[str, Any] | None = None

        with self.session(eprj3_path, headless=headless) as sid:
            # 前置 1：等工程树加载（open 后需数秒，真机实测 headless 5~10s；
            # 不等就跑，openDocument 会静默失败，后续 DRC 报 doctype(-1)）
            state = self.check_state(sid)
            waited = 0
            while not state.get("loaded") and waited < 45:
                time.sleep(3)
                waited += 3
                state = self.check_state(sid)
            if not state.get("loaded"):
                raise CLIError("工程树未加载（等待 45s 超时）——检查客户端运行模式是否为完全离线")

            # 前置 2：打开原理图图页（API 作用于当前激活图页）
            try:
                self.open_schematic(sid)
            except CLIError as exc:
                skipped.append(f"open_schematic: {exc}")

            bom_text = self.export_bom(sid)

            net_text = self.export_netlist(sid)

            drc = self.check_drc(sid)

            # 增强项 1：BOM xlsx
            bom_xlsx: bytes | None = None
            try:
                bom_xlsx = self.export_bom_xlsx(sid)
            except CLIError as exc:
                skipped.append(f"bom_xlsx: {exc}")

            # 增强项 2：PCB DRC（开 PCB → 检查）
            try:
                self.open_pcb(sid)
                pcb_drc = self.check_pcb_drc(sid)
            except CLIError as exc:
                skipped.append(f"pcb_drc: {exc}")

        bom_path.write_text(bom_text, encoding="utf-8")
        net_path.write_text(net_text, encoding="utf-8")
        drc_path.write_text(json.dumps(drc, ensure_ascii=False, indent=2), encoding="utf-8")
        if bom_xlsx is not None:
            bom_xlsx_path.write_bytes(bom_xlsx)
        if pcb_drc is not None:
            pcb_drc_path.write_text(
                json.dumps(pcb_drc, ensure_ascii=False, indent=2), encoding="utf-8")

        result: dict[str, Any] = {
            "bom_path": str(bom_path),
            "netlist_path": str(net_path),
            "drc_path": str(drc_path),
            "drc": drc,
            "skipped": skipped,
        }
        if bom_xlsx is not None:
            result["bom_xlsx_path"] = str(bom_xlsx_path)
        if pcb_drc is not None:
            result["pcb_drc_path"] = str(pcb_drc_path)
            result["pcb_drc"] = pcb_drc
        return result

    # ---------- 高层：draw 写入链路（新建工程 → 源数据写入 → 落盘） ----------
    def projects_paths(self, session_id: str) -> list[str]:
        """取本机工程根目录列表（真机返回 e.g. [.../Documents/LCEDA-Pro/projects]）。"""
        result = self.invoke_file(session_id, _JS_DRAW_PATHS, timeout_ms=30000)
        if not result.business_ok:
            raise CLIError(f"取工程目录失败: {result.error or result.raw}")
        value = result.value or {}
        paths = value.get("projects") if isinstance(value, dict) else None
        return [str(p) for p in paths] if isinstance(paths, list) else []

    def create_draw_project(self, name: str, description: str = "") -> str:
        """在裸会话里新建 eprj3 工程，返回工程目录（绝对路径，正斜杠无关）。

        createProject 是重活（要初始化磁盘工程文件），invoke 预算给 300s；
        工程名只允许字母/数字/中划线（官方文档），调用方保证 name 合法。
        """
        code = _JS_DRAW_CREATE.replace("@@NAME@@", json.dumps(name)).replace(
            "@@DESC@@", json.dumps(description, ensure_ascii=False))
        with self.session(None, headless=True) as sid:
            result = self.invoke_file(sid, code, timeout_ms=300000)
            if not result.business_ok:
                raise CLIError(f"新建工程失败: {result.error or result.raw}")
            value = result.value or {}
            if not value.get("created"):
                raise CLIError(f"新建工程失败: {value.get('error', value)}")
            roots = value.get("projects") or []
            for root in roots:
                candidate = Path(str(root)) / name
                if (candidate / f"{name}.eprj3").is_file():
                    return str(candidate)
        # 兜底：按官方默认路径找
        default = Path.home() / "Documents" / "LCEDA-Pro" / "projects" / name
        if (default / f"{name}.eprj3").is_file():
            return str(default)
        raise CLIError(f"工程已创建但找不到目录: {name}（工程根目录: {roots}）")

    def project_info(self, session_id: str) -> dict[str, Any]:
        """当前工程 uuid + 原理图名 + 页名（源数据写入的三段寻址）。"""
        result = self.invoke_file(session_id, _JS_DRAW_INFO, timeout_ms=60000)
        if not result.business_ok:
            raise CLIError(f"读取工程信息失败: {result.error or result.raw}")
        value = result.value
        return value if isinstance(value, dict) else {}

    def fetch_devices(self, session_id: str, lcscs: list[str]) -> dict[str, Any]:
        """按立创编号批量解析器件元数据与引脚几何（真机实时库）。"""
        code = _JS_DRAW_DEVICES.replace("@@LCSCS@@", json.dumps(list(lcscs)))
        result = self.invoke_file(session_id, code, timeout_ms=180000)
        if not result.business_ok:
            raise CLIError(f"解析立创器件失败: {result.error or result.raw}")
        value = result.value
        return value if isinstance(value, dict) else {}

    def write_schematic(self, session_id: str, project_id: str, schematic_name: str,
                        page_name: str, components: list[dict[str, Any]],
                        wires: list[dict[str, Any]],
                        persist_timeout_ms: int = 60000) -> dict[str, Any]:
        """源数据写入器件（add+update 属性）与导线（wire.add 带 net），并等待落盘。

        返回 {ok, errors, steps, persist}；业务失败以 errors 为准（ok 仅代表 JS 跑完）。
        """
        payload = {
            "projectId": project_id, "schematicName": schematic_name,
            "pageName": page_name, "components": components, "wires": wires,
            "persistTimeoutMs": persist_timeout_ms,
        }
        code = _JS_DRAW_WRITE.replace("@@PAYLOAD@@", json.dumps(payload, ensure_ascii=False))
        result = self.invoke_file(session_id, code, timeout_ms=300000)
        if not result.business_ok:
            raise CLIError(f"写入原理图失败: {result.error or result.raw}")
        value = result.value
        if not isinstance(value, dict):
            raise CLIError(f"写入原理图 value 非对象: {value}")
        return value


def probe_help(name: str = "lceda-pro", timeout: int = 20) -> tuple[bool, str]:
    """读取 CLI --help，用于运行时发现可用命令（不靠记忆）。"""
    exe = shutil.which(name)
    if not exe:
        return False, "CLI 不可用"
    try:
        proc = subprocess.run([exe, "--help"], capture_output=True, text=True, timeout=timeout)
        return True, (proc.stdout or proc.stderr)
    except (subprocess.SubprocessError, OSError) as exc:
        return False, str(exc)
