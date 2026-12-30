#!/usr/bin/env python3
"""生成 README 用的两张位图：品牌 Hero 横幅 + 架构与数据流图。

为什么要有这两个
    README 正文原本一张图都没有，仓库首页看下来全是字，视觉上很"空"。
    Hero 把最硬的几个数字前置到第一屏；架构图让评审不用读完全部代码
    就能看清"数据从哪来、经过谁、出什么结果"。两张图的内容都来自仓库
    真实结构与真实 CLI 输出，不是示意性的假数据。

产物
    docs/assets/readme-hero.png   1280x420，README 顶部
    docs/assets/readme-arch.png   1180x760，"架构与数据流"小节

用法
    python tools/make_readme_visuals.py            # 渲染全部（需要本机 Chrome/Edge）
    python tools/make_readme_visuals.py --check    # 只校验已产出文件的尺寸与引用
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "assets"

# 与 docs/index.html / make_brand_assets.py 保持同一套品牌参数
BLUE = "#2563EB"
NAVY = "#0B1F3A"

# (数值, 单位/后缀, 说明)。数字必须与仓库实测一致，改测试数时同步这里。
METRICS = (
    ("294", "", "真实器件解析"),
    ("97", "/100", "工程健康分"),
    ("125", "", "单元测试"),
    ("0", "", "第三方依赖"),
)

# ---------------------------------------------------------------- Hero 横幅

HERO_W, HERO_H = 1280, 420

HERO_HTML = """<!doctype html><meta charset="utf-8">
<style>
  *{{margin:0;padding:0;box-sizing:border-box}}
  html,body{{width:{w}px;height:{h}px;overflow:hidden}}
  body{{
    font-family:"Microsoft YaHei","PingFang SC","Segoe UI",system-ui,sans-serif;
    background:linear-gradient(118deg,#3E7BFA 0%,{blue} 46%,{navy} 100%);
    color:#fff;position:relative;
  }}
  /* 右上角柔光，和品牌图标的高光一致 */
  .glow{{position:absolute;right:-160px;top:-220px;width:640px;height:640px;border-radius:50%;
    background:radial-gradient(circle,rgba(255,255,255,.20) 0%,rgba(255,255,255,0) 68%)}}
  /* 左栏文字 + 右栏指标，左右都顶到安全边距，把 1280 宽真正用满 */
  .wrap{{position:relative;z-index:2;height:{h}px;display:flex;align-items:center;
    justify-content:space-between;gap:40px;padding:0 56px}}
  .left{{display:flex;align-items:center;gap:22px}}
  /* 图标本身也是品牌蓝，直接贴在蓝色渐变上会糊在一起，
     加一圈半透明白描边把它从背景里分离出来 */
  .logo{{width:96px;height:96px;border-radius:23px;flex:none;
    box-shadow:0 0 0 5px rgba(255,255,255,.22),0 14px 34px rgba(3,14,38,.38)}}
  h1{{font-size:54px;font-weight:800;letter-spacing:-1.4px;line-height:1.05}}
  .sub{{font-size:22px;color:#D6E4FF;margin-top:9px;font-weight:600;white-space:nowrap}}
  .tag{{font-size:15px;color:#A6C4F9;margin-top:10px;letter-spacing:.2px;white-space:nowrap}}
  /* 2x2 指标块：比横排一行更"压得住"画面，右半边不会空 */
  .chips{{display:grid;grid-template-columns:repeat(2,236px);gap:14px;flex:none}}
  .chip{{background:rgba(255,255,255,.13);border:1.5px solid rgba(255,255,255,.30);
    border-radius:14px;padding:12px 20px}}
  .chip b{{display:block;font-size:34px;font-weight:800;line-height:1;letter-spacing:-1px}}
  .chip b i{{font-style:normal;font-size:17px;font-weight:700;opacity:.75;margin-left:2px}}
  .chip span{{display:block;font-size:14px;color:#CBDCFF;margin-top:6px;white-space:nowrap}}
</style>
<body>
  <div class="glow"></div>
  <div class="wrap">
    <div class="left">
      <img class="logo" src="{logo}" alt="">
      <div>
        <h1>eprj3-doctor</h1>
        <div class="sub">嘉立创EDA 专业版 .eprj3 工程 · 下单前体检助手</div>
        <div class="tag">坏 BOM 拦截 · 位号重复 · 网表悬空 · CLI 真实导出 · AI 修复建议</div>
      </div>
    </div>
    <div class="chips">{chips}</div>
  </div>
</body>"""


def hero_html() -> str:
    logo = (ASSETS / "logo-128.png").resolve().as_uri()
    chips = "".join(
        f'<div class="chip"><b>{v}<i>{u}</i></b><span>{label}</span></div>'
        for v, u, label in METRICS
    )
    # 注意：这里给的是 CSS 逻辑尺寸，不能乘 SCALE。
    # SCALE 只交给 --force-device-scale-factor 处理；CSS 再乘一遍等于把
    # 画布做成 2560x840 塞进 1280x420 的视口，内容会被挤到视口外。
    return HERO_HTML.format(
        w=HERO_W, h=HERO_H, blue=BLUE, navy=NAVY, logo=logo, chips=chips
    )


# ---------------------------------------------------------- 架构与数据流图

# ARCH_W 取 1000 而不是更宽：GitHub 正文栏约 890px，1180 宽会被缩到 0.75 倍，
# 13px 的正文就只剩 9px，等于白画。1000 宽缩到 0.89 倍仍在可读区间。
ARCH_W, ARCH_H = 1000, 760   # ARCH_H 只是最小高度，实际按内容自适应后裁切
ARCH_BG = (245, 248, 254)    # 与 CSS 里的 #F5F8FE 对应，裁切时用来找内容底边

# 每个泳道：(标题, 是否主色, [条目...])
LANES = (
    ("输入 · 真实数据源", False, (
        ".eprj3 文件夹工程",
        "sch/*.esch2 原理图（7.5MB 真实四层板）",
        "BOM.csv / BOM.xlsx",
        "netlist .enet / .net / .json",
    )),
    ("解析层 · 纯标准库", False, (
        "scanner.py — 工程结构 / 文件清单",
        "schematic_parser.py — COMPONENT·ATTR 三表关联",
        "bom / netlist 解析 — 内容嗅探分派格式",
    )),
    ("检查层 · 5 类检查器", True, (
        "integrity — 入口 / 空文件 / 缺 sch·pcb",
        "bom — 立创编号缺失 · 位号重复 · 格式",
        "netlist — 空网络 · 悬空引脚 · NC 汇总",
        "schematic — 294 器件 / 756 连线 / 141 引脚",
        "consistency — 静态导出 vs CLI 真实导出",
    )),
    ("输出层", False, (
        "健康分 0–100 · ERROR/WARNING/INFO 计数",
        "text 报告 / JSON 报告 · CI 可用退出码",
        "ai_explain — 可选大模型修复建议（5 家厂商）",
    )),
)

# 侧挂分支：live 模式的真实 CLI 链路。
# 一条 invoke 只写一个 API：合并成一行会顶穿侧栏内边距，拆开反而更好读。
LIVE_STEPS = (
    "doctor 探测端点",
    "open 打开工程会话",
    "invoke getBomFile",
    "invoke getNetlistFile",
    "invoke sch_Drc.check",
    "invoke pcb_Drc.check",
    "session close --destroy",
)

# 侧栏另外两张卡。内容全部来自 docs/live_export/ 的真实产物和 CLI 的实测行为；
# 之前这里只有一张卡，剩下 390px 全是空白——那正是要避免的"空"。
EXPORT_FILES = (
    "<b>BOM.cli.csv / .xlsx</b> — 真实 BOM，含立创编号",
    "<b>netlist.cli.net</b> — 约 1MB 真实 JLCEDA 网表",
    "<b>DRC.cli.json</b> — 原理图 DRC，2 处真实违规",
    "<b>PCB-DRC.cli.json</b> — PCB 与原理图网表不一致",
)

FALLBACKS = (
    "CLI 不可用 → 自动跳过 live，静态体检照常出报告",
    "完全离线（FULL_OFFLINE）→ 退出码 3 + 切换指引",
    "半离线（HALF_OFFLINE）未登录 → 仍可本地导出",
)

ARCH_HTML = """<!doctype html><meta charset="utf-8">
<style>
  *{{margin:0;padding:0;box-sizing:border-box}}
  html,body{{width:{w}px;min-height:{h}px}}
  body{{font-family:"Microsoft YaHei","PingFang SC","Segoe UI",system-ui,sans-serif;
    background:#F5F8FE;color:#142034;position:relative}}
  /* 不锁死高度：内容多一分就长一分，最后由 shoot_auto 按真实底边裁切，
     免得改一条文案就得重算画布尺寸 */
  .wrap{{position:relative;min-height:{h}px;padding:30px 34px 26px;display:flex;
    flex-direction:column;gap:14px}}
  .wrap h1{{font-size:24px;font-weight:800;letter-spacing:-.3px;color:{navy}}}
  h1 em{{font-style:normal;color:{blue};font-weight:700;font-size:16px;margin-left:10px}}
  .body{{flex:1;display:flex;gap:16px;align-items:stretch}}
  .col{{flex:1;display:flex;flex-direction:column;gap:11px;min-width:0}}
  .lane{{background:#fff;border:1.5px solid #D8E3F8;border-radius:14px;padding:12px 16px 13px;
    box-shadow:0 3px 12px rgba(20,45,95,.06)}}
  .lane.hl{{background:linear-gradient(180deg,#EFF5FF,#fff);border-color:#B9D0FA}}
  .lane h2{{font-size:14px;font-weight:800;color:{blue};letter-spacing:.2px;
    display:flex;align-items:center;gap:7px}}
  .lane h2 s{{text-decoration:none;width:7px;height:7px;border-radius:50%;background:{blue};
    display:inline-block;flex:none}}
  .lane ul{{list-style:none;margin-top:8px;display:flex;flex-direction:column;gap:5px}}
  .lane li{{font-size:13.5px;color:#31435F;line-height:1.45;padding-left:12px;position:relative}}
  .lane li::before{{content:"";position:absolute;left:0;top:7px;width:4px;height:4px;
    border-radius:50%;background:#9DB6DE}}
  .lane li b{{color:#0F2444;font-weight:700}}
  /* 侧栏：live 真实 CLI 链路 */
  /* 300px 配合"一条 invoke 只写一个 API"的拆法，最长那条命令仍有 40px 余量 */
  .side{{width:300px;flex:none;display:flex;flex-direction:column;gap:11px}}
  .side .lane{{flex:1}}
  .step{{display:flex;gap:9px;align-items:flex-start;margin-top:7px}}
  .step i{{flex:none;width:19px;height:19px;border-radius:50%;background:{blue};color:#fff;
    font-style:normal;font-size:11.5px;font-weight:800;display:flex;align-items:center;
    justify-content:center;margin-top:1px}}
  .step span{{font-size:13px;color:#31435F;line-height:1.4}}
  .step span code{{font-family:Consolas,"Cascadia Mono",monospace;font-size:12px;
    background:#EEF3FD;padding:0 4px;border-radius:4px;color:#1B3D8F;white-space:nowrap}}
  .note{{margin-top:auto;padding-top:10px;border-top:1px dashed #D3E0F6;font-size:12px;
    color:#61748F;line-height:1.5}}
  /* 连接箭头 */
  .arrow{{text-align:center;color:#9DB6DE;font-size:15px;line-height:1;letter-spacing:2px}}
</style>
<body>
  <div class="wrap">
    <h1>架构与数据流<em>零第三方依赖 · 纯 Python 标准库 · 数据全部来自真实工程</em></h1>
    <div class="body">
      <div class="col">{lanes}</div>
      <div class="side">
        <div class="lane hl">
          <h2><s></s>live 模式 · 真实 CLI 调用链</h2>
          {steps}
        </div>
        <div class="lane">
          <h2><s></s>导出产物 · docs/live_export/</h2>
          <ul>{files}</ul>
        </div>
        <div class="lane">
          <h2><s></s>降级与边界（4.1.128 实测）</h2>
          <ul>{fb}</ul>
        </div>
      </div>
    </div>
  </div>
</body>"""


def arch_html() -> str:
    lanes = []
    for i, (title, hl, items) in enumerate(LANES):
        body = "".join(f"<li>{it}</li>" for it in items)
        lanes.append(
            f'<div class="lane{" hl" if hl else ""}"><h2><s></s>{title}</h2>'
            f"<ul>{body}</ul></div>"
        )
        if i < len(LANES) - 1:
            lanes.append('<div class="arrow">▼</div>')
    steps = "".join(
        f'<div class="step"><i>{n}</i><span><code>{s}</code></span></div>'
        for n, s in enumerate(LIVE_STEPS, 1)
    )
    return ARCH_HTML.format(
        w=ARCH_W, h=ARCH_H, blue=BLUE, navy=NAVY,
        lanes="".join(lanes), steps=steps,
        files="".join(f"<li>{x}</li>" for x in EXPORT_FILES),
        fb="".join(f"<li>{x}</li>" for x in FALLBACKS),
    )


# ------------------------------------------------------------------ 渲染

SCALE = 2  # 先按 2 倍渲染再降采样，文字边缘更干净


def find_browser() -> str | None:
    for name in ("chrome", "msedge"):
        p = shutil.which(name)
        if p:
            return p
    for p in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if p.exists():
            return str(p)
    return None


def _raw_shot(browser: str, html: str, w: int, h: int):
    """按 CSS 逻辑尺寸 w×h 截图，返回 SCALE 倍大的原始位图。"""
    from PIL import Image

    with tempfile.TemporaryDirectory() as td:
        page = Path(td) / "page.html"
        page.write_text(html, encoding="utf-8")
        raw = Path(td) / "shot.png"
        cmd = [
            browser, "--headless", "--disable-gpu", "--no-sandbox",
            "--hide-scrollbars", "--allow-file-access-from-files",
            "--default-background-color=00000000",
            f"--force-device-scale-factor={SCALE}",
            # 注意：--window-size 是 CSS 像素，叠加 device-scale-factor 后
            # 截图尺寸会翻倍。这里必须给逻辑尺寸，否则排版会按放大后的视口走。
            f"--window-size={w},{h}",
            f"--screenshot={raw}",
            page.as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if not raw.exists():
            raise SystemExit(f"渲染失败：{proc.stderr[-800:]}")
        im = Image.open(raw).convert("RGB")

    if im.size != (w * SCALE, h * SCALE):
        im = im.resize((w * SCALE, h * SCALE), Image.LANCZOS)
    return im


def shoot(browser: str, html: str, w: int, h: int):
    """固定画布：直接按 w×h 输出。"""
    from PIL import Image

    return _raw_shot(browser, html, w, h).resize((w, h), Image.LANCZOS)


def shoot_auto(browser: str, html: str, w: int, min_h: int, pad: int = 26):
    """自适应画布：先按一个远超内容的高度截图，再从下往上找到真正的
    内容底边裁掉多余背景。改文案不用重算画布高度。"""
    from PIL import Image

    tall = max(min_h * 3, 2200)
    raw = _raw_shot(browser, html, w, tall)
    px = raw.load()
    rw, rh = raw.size
    bg = ARCH_BG
    bottom = min_h * SCALE
    for y in range(rh - 1, -1, -1):
        row_has_content = False
        for x in range(0, rw, 3):
            p = px[x, y]
            if (abs(p[0] - bg[0]) > 6 or abs(p[1] - bg[1]) > 6
                    or abs(p[2] - bg[2]) > 6):
                row_has_content = True
                break
        if row_has_content:
            bottom = y + 1
            break
    out_h = max(min_h, (bottom + pad * SCALE) // SCALE)
    return raw.crop((0, 0, rw, min(rh, out_h * SCALE))).resize(
        (w, out_h), Image.LANCZOS
    )


SHOTS = (
    # (文件名, 宽, 高, HTML 构造, 自适应?, README 缺失时的报错)
    ("readme-hero.png", HERO_W, HERO_H, hero_html, False,
     "README 未引用 readme-hero.png"),
    ("readme-arch.png", ARCH_W, ARCH_H, arch_html, True,
     "README 未引用 readme-arch.png"),
)


def render() -> int:
    browser = find_browser()
    if browser is None:
        raise SystemExit("没找到 Chrome/Edge，无法渲染 README 配图")
    for name, w, h, build, auto, _ in SHOTS:
        out = ASSETS / name
        out.parent.mkdir(parents=True, exist_ok=True)
        html = build()
        im = (shoot_auto(browser, html, w, h) if auto
              else shoot(browser, html, w, h))
        im.save(out, "PNG", optimize=True)
        print(f"写入 {out.relative_to(ROOT)}  {im.size[0]}x{im.size[1]}")
    print("指标：" + " / ".join(f"{v}{u} {label}" for v, u, label in METRICS))
    return 0


def png_size(path: Path) -> tuple[int, int]:
    """不依赖 Pillow 读 PNG 尺寸。

    CI 的 lint job 只装 ruff/mypy，本仓库又主打"零第三方依赖"，
    自检门禁没理由反过来要求装 Pillow。PNG 头就是
    8 字节签名 + IHDR chunk，宽高是大端 uint32，直接切字节即可。
    """
    import struct

    with path.open("rb") as f:
        head = f.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError(f"{path.name} 不是合法的 PNG")
    w, h = struct.unpack(">II", head[16:24])
    return int(w), int(h)


def check() -> int:
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8") if readme.exists() else ""
    problems = []
    for name, w, h, _, auto, missing in SHOTS:
        p = ASSETS / name
        if not p.exists():
            problems.append(f"{p.relative_to(ROOT)} 不存在，先跑一次生成")
        else:
            iw, ih = png_size(p)
            if iw != w:
                problems.append(f"{name} 宽度应为 {w}，实际 {iw}")
            if not auto and ih != h:
                problems.append(f"{name} 高度应为 {h}，实际 {ih}")
            if auto and ih < h:
                problems.append(f"{name} 高度 {ih} 矮于最小高度 {h}，重新渲染")
        if text and name not in text:
            problems.append(missing)
    if problems:
        print("README 配图自检未通过：")
        for x in problems:
            print("  -", x)
        return 1
    print("README 配图自检通过：" + "、".join(n for n, *_ in SHOTS))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 README 品牌横幅与架构图")
    ap.add_argument("--check", action="store_true", help="只校验，不渲染")
    args = ap.parse_args()
    return check() if args.check else render()


if __name__ == "__main__":
    sys.exit(main())
