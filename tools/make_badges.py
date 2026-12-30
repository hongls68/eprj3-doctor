#!/usr/bin/env python3
"""eprj3-doctor README 徽章生成器（自托管，替代 shields.io）。

为什么要有这个脚本
    README 头部原本用 5 个 img.shields.io 徽章，受第三方图床的可用性与限流影响。
    本脚本把徽章做成仓库内自带的 SVG，与代码同源：版本号、测试数改一个字重跑即可，
    不会悄悄过期，也不依赖任何外部图床。

    一个容易想错的前提：GitHub 渲染 README 时会把所有"不是 github.com 自己发出"的图片
    改写成 camo.githubusercontent.com 代理（实测 hongls68.github.io 同样被代理，
    /raw/ 路径也会 302 到 raw.githubusercontent）。所以自托管解决的是第三方依赖问题，
    不是"绕开代理"。

产物（写入 docs/assets/badges/）
    version.svg / python.svg / license.svg / tests.svg / demo.svg

用法
    python tools/make_badges.py            # 重新生成全部徽章
    python tools/make_badges.py --check    # 校验已产出文件与 README 引用是否一致
"""
from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "assets" / "badges"
README = ROOT / "README.md"
SITE_INDEX = ROOT / "docs" / "index.html"
PKG_INIT = ROOT / "eprj3_doctor" / "__init__.py"

# 徽章走 GitHub Pages 直出：避开 raw.githubusercontent 的国内可达性问题。
# 注意 github.io 同样会被 GitHub 改写成 camo 代理——自托管的价值是去掉
# shields.io 这类第三方依赖，不是"绕开代理"。
PAGES_BASE = "https://hongls68.github.io/eprj3-doctor/assets/badges"

# 与 eprj3_doctor.__version__ / CI 实测保持一致；改动后同步此处与 README。
VERSION = "v0.3.0"
PYTHON = "3.9 | 3.11 | 3.13"
LICENSE = "Apache-2.0"
TESTS = "125 passed"
DEMO = "在线主页"

LABEL_BG = "#555555"
BLUE = "#2563EB"
BLUE_D = "#1D4ED8"
GREEN = "#059669"

# (文件名, 左段文字, 右段文字, 右段颜色)
BADGES = (
    ("version", "version", VERSION, BLUE),
    ("python", "python", PYTHON, BLUE_D),
    ("license", "license", LICENSE, GREEN),
    ("tests", "tests", TESTS, GREEN),
    ("demo", "demo", DEMO, BLUE),
)

H = 20          # 徽章高度
RX = 3          # 圆角
FONT_SIZE = 11  # px
PAD = 8         # 左右内边距
# 量宽用 Arial，浏览器实际可能落到 Verdana / DejaVu / Segoe UI，实测偏差可达 +20%。
# 标签是常规字重、值段是粗体，两者偏差不同，分别给安全系数，
# 保证任何字体回退下文字都不会顶到圆角边缘。
LABEL_SAFETY = 1.08
VALUE_SAFETY = 1.24
FONT_STACK = "Verdana,'DejaVu Sans','Segoe UI',Arial,sans-serif"

# 文本量取字体：ASCII 走 Arial，CJK 走微软雅黑，逐字累加宽度。
LATIN_FONT = {"regular": "arial.ttf", "bold": "arialbd.ttf"}
CJK_FONT = {
    "regular": r"C:\Windows\Fonts\msyh.ttc",
    "bold": r"C:\Windows\Fonts\msyhbd.ttc",
}
FALLBACK_W = {"regular": 0.55, "bold": 0.60}   # 找不到字体时的每字符宽度系数


def _load_font(path: str):
    try:
        from PIL import ImageFont
    except ImportError:  # pragma: no cover - 没有 Pillow 时退化为估算
        return None
    try:
        return ImageFont.truetype(path, FONT_SIZE)
    except OSError:
        return None


_FONTS = {}


def _font(bold: bool, cjk: bool):
    key = (bold, cjk)
    if key not in _FONTS:
        table = CJK_FONT if cjk else LATIN_FONT
        _FONTS[key] = _load_font(table["bold" if bold else "regular"])
    return _FONTS[key]


def text_width(text: str, bold: bool) -> float:
    """逐字量宽：ASCII 用 Arial，CJK 用微软雅黑，量不到就按系数估算。"""
    total = 0.0
    buf = ""
    buf_cjk = None
    for ch in text:
        cjk = ord(ch) > 0x2E7F
        if buf and cjk != buf_cjk:
            total += _measure(buf, buf_cjk, bold)
            buf = ""
        buf_cjk = cjk
        buf += ch
    if buf:
        total += _measure(buf, bool(buf_cjk), bold)
    return total


def _measure(s: str, cjk: bool, bold: bool) -> float:
    f = _font(bold, cjk)
    if f is None:
        return len(s) * FONT_SIZE * FALLBACK_W["bold" if bold else "regular"]
    try:
        return float(f.getlength(s))
    except AttributeError:  # pragma: no cover - 老版 Pillow
        return float(f.getsize(s)[0])


def build_svg(label: str, value: str, color: str) -> str:
    lw = text_width(label, False) * LABEL_SAFETY + 2 * PAD
    vw = text_width(value, True) * VALUE_SAFETY + 2 * PAD
    w = round(lw + vw)
    lw = round(lw)
    title = escape(f"{label}: {value}")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{H}" '
        f'viewBox="0 0 {w} {H}" role="img" aria-label="{title}">\n'
        f"  <title>{title}</title>\n"
        f'  <clipPath id="c"><rect width="{w}" height="{H}" rx="{RX}"/></clipPath>\n'
        f'  <g clip-path="url(#c)">\n'
        f'    <rect width="{lw}" height="{H}" fill="{LABEL_BG}"/>\n'
        f'    <rect x="{lw}" width="{w - lw}" height="{H}" fill="{color}"/>\n'
        f"  </g>\n"
        f'  <g fill="#fff" font-family="{FONT_STACK}" font-size="{FONT_SIZE}" '
        f'text-rendering="geometricPrecision">\n'
        f'    <text x="{lw / 2:.1f}" y="14" text-anchor="middle" '
        f'opacity=".92">{escape(label)}</text>\n'
        f'    <text x="{lw + (w - lw) / 2:.1f}" y="14" text-anchor="middle" '
        f'font-weight="bold">{escape(value)}</text>\n'
        f"  </g>\n"
        f"</svg>\n"
    )


def generate() -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    written = []
    for name, label, value, color in BADGES:
        p = OUT / f"{name}.svg"
        p.write_text(build_svg(label, value, color), encoding="utf-8")
        written.append(p)
    return written


def _check_version_sync(problems: list[str]) -> None:
    """版本号在包元数据 / 徽章常量 / 站点页脚三处各写了一份，必须同源。

    0.2.2 -> 0.2.3 那次发版前，这三处各自漂了很久没人发现（代码早就不是
    0.2.2 了，徽章和站点还停在旧版本）。这条校验把漂移变成 CI 红灯。
    """
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', PKG_INIT.read_text(encoding="utf-8"), re.M)
    if not m:
        problems.append(f"{PKG_INIT.relative_to(ROOT)} 里找不到 __version__")
        return
    pkg = m.group(1)
    if f"v{pkg}" != VERSION:
        problems.append(f"徽章 VERSION 是 {VERSION}，但包版本是 {pkg}，两处要一起改")
    if SITE_INDEX.exists() and f"v{pkg}" not in SITE_INDEX.read_text(encoding="utf-8"):
        problems.append(f"{SITE_INDEX.relative_to(ROOT)} 页脚没有标版本 v{pkg}")


def check() -> int:
    """校验：文件存在、SVG 可解析、README 引用与磁盘文件一一对应、版本号三处同源。"""
    problems: list[str] = []
    if not README.exists():
        return 1

    text = README.read_text(encoding="utf-8")
    refs = re.findall(rf'{re.escape(PAGES_BASE)}/([A-Za-z0-9_.-]+\.svg)', text)
    if not refs:
        problems.append("README 里没有找到任何自托管徽章引用")

    expected = {f"{n}.svg" for n, *_ in BADGES}
    for name in sorted(set(refs)):
        p = OUT / name
        if not p.exists():
            problems.append(f"README 引用了 {name}，但 {p.relative_to(ROOT)} 不存在")
            continue
        try:
            ET.fromstring(p.read_text(encoding="utf-8"))
        except ET.ParseError as exc:
            problems.append(f"{name} 不是合法 SVG：{exc}")
            continue
        head = p.read_text(encoding="utf-8").split("\n", 1)[0]
        m = re.search(r'width="(\d+)"', head)
        if not m or int(m.group(1)) <= 0:
            problems.append(f"{name} 宽度非法")

    for name in sorted(expected - set(refs)):
        problems.append(f"{name} 已生成但 README 未引用")

    for p in sorted(OUT.glob("*.svg")):
        if p.name not in expected:
            problems.append(f"{p.relative_to(ROOT)} 不在徽章清单里，属于残留文件")

    _check_version_sync(problems)

    if problems:
        print("徽章自检未通过：")
        for x in problems:
            print("  -", x)
        return 1
    print(
        f"徽章自检通过：{len(set(refs))} 个徽章，README 引用与磁盘文件一致，"
        f"版本号 {VERSION} 三处同源。"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="生成/校验自托管 README 徽章")
    ap.add_argument("--check", action="store_true", help="只校验，不写文件")
    args = ap.parse_args()

    if args.check:
        return check()

    for p in generate():
        print("写入", p.relative_to(ROOT))
    print("\nREADME 头部应引用：")
    for name, *_ in BADGES:
        print(f"  {PAGES_BASE}/{name}.svg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
