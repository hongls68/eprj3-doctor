#!/usr/bin/env python3
"""eprj3-doctor 品牌资产生成器（可复现，无第三方依赖）。

图形语义
    一条 PCB 走线从左侧进入 -> 中段跳起一个心电尖峰（体检波形）
    -> 落入谷点 -> 向右上方收尾成对勾（体检通过）。
    单笔画、圆端圆角，方形徽标内占约 64% 宽度，保证 16px 下仍是清晰剪影。

产物（全部写入 docs/assets/）
    logo.svg / logo-simple.svg / logo-mark.svg   矢量主标、小尺寸简化标、透明单色标
    favicon.svg                                  站点 favicon 源
    logo-512/256/128/64.png                      通用位图
    apple-touch-icon.png (180)                   iOS 添加到主屏
    favicon-32.png / favicon-16.png              浏览器兜底
    favicon.ico                                  16 + 32 + 48 多尺寸
    og-image.png (1280x640)                      社交/仓库预览图

用法
    python tools/make_brand_assets.py            # 需要本机 Chrome 或 Edge 做 SVG 栅格化
    python tools/make_brand_assets.py --check    # 只校验已产出文件的尺寸与透明度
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

# ---------------------------------------------------------------- 品牌参数
NAVY = "#0B1F3A"
BLUE = "#2563EB"
BG_GRADIENT = (
    '<stop offset="0" stop-color="#3E7BFA"/>'
    '<stop offset="0.52" stop-color="#2563EB"/>'
    '<stop offset="1" stop-color="#12336F"/>'
)
MARK_SCALE = 0.92          # 图形相对徽标的占比微调
BADGE_RX = 112             # 480 边长下的圆角，约 23.3%（接近 iOS 连续圆角比例）

# 主标路径：走线起笔 -> 心电尖峰 -> 落入谷点 -> 向右上方收尾成对勾。
# 刻意去掉心电的 Q 波凹陷：实测带凹陷版本在 32px 下会糊成 25% 宽的实心带，
# 去掉后降到 15.6%，剪影依然成立。大小尺寸共用同一条路径，只改描边粗细。
PATH = "M106 256 L152 256 L194 190 L228 306 L254 348 L406 162"
SW_MAIN, SW_GLOW_MAIN = 40, 52          # >=128px
SW_SIMPLE, SW_GLOW_SIMPLE = 52, 66      # <=64px，加粗保证小尺寸不糊

DEFS = """<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">{bg}</linearGradient>
  <radialGradient id="hl" cx="0.30" cy="0.16" r="0.80">
    <stop offset="0" stop-color="#ffffff" stop-opacity="0.26"/>
    <stop offset="1" stop-color="#ffffff" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="sh" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0.55" stop-color="#000000" stop-opacity="0"/>
    <stop offset="1" stop-color="#000814" stop-opacity="0.18"/>
  </linearGradient>
  <linearGradient id="ink" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#ffffff"/>
    <stop offset="1" stop-color="#E9F1FF"/>
  </linearGradient>
  <linearGradient id="rim" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="#ffffff" stop-opacity="0.40"/>
    <stop offset="0.5" stop-color="#ffffff" stop-opacity="0.08"/>
    <stop offset="1" stop-color="#ffffff" stop-opacity="0.20"/>
  </linearGradient>
  <clipPath id="clip"><rect x="16" y="16" width="480" height="480" rx="{rx}"/></clipPath>
  <filter id="glow" x="-40%" y="-40%" width="180%" height="180%">
    <feGaussianBlur stdDeviation="15"/>
  </filter>
</defs>"""

BADGE = """<g clip-path="url(#clip)">
    <rect x="16" y="16" width="480" height="480" fill="url(#bg)"/>
    <rect x="16" y="16" width="480" height="480" fill="url(#hl)"/>
    <rect x="16" y="16" width="480" height="480" fill="url(#sh)"/>
    {mark}
  </g>
  <rect x="17.5" y="17.5" width="477" height="477" rx="{rim_rx}" fill="none"
        stroke="url(#rim)" stroke-width="3"/>"""


def mark_group(path: str, sw: int, sw_glow: int, color: str = "url(#ink)",
               glow: str = "#7FB2FF", glow_alpha: float = 0.5) -> str:
    """一笔走线：底层柔光 + 上层实心描边。"""
    scale = f'transform="translate(256 256) scale({MARK_SCALE}) translate(-256 -256)"'
    return (
        f'<g {scale}>'
        f'<path d="{path}" fill="none" stroke="{glow}" stroke-opacity="{glow_alpha}" '
        f'stroke-width="{sw_glow}" stroke-linecap="round" stroke-linejoin="round" '
        f'filter="url(#glow)"/>'
        f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{sw}" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        f'</g>'
    )


def svg_badge(path: str, sw: int, sw_glow: int, size: int = 512) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 512 512" role="img" aria-label="eprj3-doctor">'
        + DEFS.format(bg=BG_GRADIENT, rx=BADGE_RX)
        + BADGE.format(mark=mark_group(path, sw, sw_glow), rx=BADGE_RX,
                       rim_rx=BADGE_RX - 1.5)
        + "</svg>"
    )


def svg_mark_only(color: str = BLUE) -> str:
    """透明底单色标：用于浅色/深色页面内联，跟随背景。"""
    scale = f'transform="translate(256 256) scale({MARK_SCALE}) translate(-256 -256)"'
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512" '
        'role="img" aria-label="eprj3-doctor">'
        f'<g {scale}><path d="{PATH}" fill="none" stroke="{color}" stroke-width="{SW_MAIN}" '
        'stroke-linecap="round" stroke-linejoin="round"/></g></svg>'
    )


# ---------------------------------------------------------------- 栅格化
def find_browser() -> str:
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    for name in ("chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("未找到 Chrome/Edge，无法栅格化 SVG。请安装任一浏览器后重试。")


def fit_svg(svg_text: str, size: int) -> str:
    """把 SVG 的固有宽高改成目标尺寸，否则 Chrome 只截左上角一块。"""
    return svg_text.replace('width="512" height="512"',
                            f'width="{size}" height="{size}"', 1)


def rasterize(svg_text: str, out_png: Path, size: int, browser: str) -> None:
    with tempfile.TemporaryDirectory() as td:
        svg = Path(td) / "logo.svg"
        svg.write_text(fit_svg(svg_text, size), encoding="utf-8")
        url = "file:///" + str(svg).replace("\\", "/")
        subprocess.run(
            [browser, "--headless", "--disable-gpu", "--no-sandbox",
             "--hide-scrollbars", "--default-background-color=00000000",
             f"--window-size={size},{size}", f"--screenshot={out_png}", url],
            check=True, capture_output=True,
        )
    if not out_png.exists() or out_png.stat().st_size == 0:
        raise SystemExit(f"栅格化失败：{out_png}")


# ---------------------------------------------------------------- 校验
def check_png(png: Path, expect: int) -> list[str]:
    from PIL import Image

    problems = []
    with Image.open(png) as im:
        if im.size != (expect, expect):
            problems.append(f"{png.name} 尺寸 {im.size} != {(expect, expect)}")
        rgba = im.convert("RGBA")
        w, h = rgba.size
        px = rgba.load()
        # 四角必须透明，否则圆角被吃掉
        for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            if px[x, y][3] > 8:
                problems.append(f"{png.name} 角 ({x},{y}) 不透明 alpha={px[x, y][3]}")
        # 中心区域必须有白色笔画
        bright = sum(
            1 for y in range(h // 4, 3 * h // 4) for x in range(w // 4, 3 * w // 4)
            if px[x, y][3] > 200 and sum(px[x, y][:3]) / 3 > 210
        )
        if bright < max(1, (w * h) // 400):
            problems.append(f"{png.name} 中心笔画像素过少（{bright}）")
    return problems


def build_ico(images: list[Path], out: Path) -> None:
    from PIL import Image

    ims = [Image.open(p).convert("RGBA") for p in images]
    ims[0].save(out, format="ICO", sizes=[(im.width, im.height) for im in ims],
                append_images=ims[1:])


def build_og_image(logo_png: Path, out: Path) -> None:
    """1280x640 社交预览图：品牌渐变底 + 图标 + 标题。"""
    from PIL import Image, ImageDraw, ImageFont

    W, H = 1280, 640
    im = Image.new("RGB", (W, H), "#0B1F3A")
    d = ImageDraw.Draw(im, "RGBA")
    # 斜向渐变底
    top = (0x3E, 0x7B, 0xFA)
    bottom = (0x0B, 0x1F, 0x3A)
    for y in range(H):
        t = y / (H - 1)
        d.line([(0, y), (W, y)],
               fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    # 右上角柔光
    for r in range(520, 0, -8):
        a = int(26 * (1 - r / 520))
        d.ellipse([1050 - r, 60 - r, 1050 + r, 60 + r], fill=(255, 255, 255, max(0, a // 6)))

    logo = Image.open(logo_png).convert("RGBA").resize((200, 200), Image.LANCZOS)
    im.paste(logo, (100, 220), logo)

    def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        name = "msyhbd.ttc" if bold else "msyh.ttc"
        p = Path("C:/Windows/Fonts") / name
        return ImageFont.truetype(str(p), size) if p.exists() else ImageFont.load_default()

    d.text((340, 214), "eprj3-doctor", font=font(76, True), fill="#ffffff")
    d.text((342, 316), "嘉立创EDA .eprj3 工程下单前体检助手", font=font(38),
           fill="#C7DAFF")
    d.text((342, 386), "坏 BOM 拦截 · 位号重复 · 网表悬空 · CLI 真实导出 · AI 修复建议",
           font=font(28), fill="#8FB4F5")
    im.save(out, "PNG", optimize=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="生成 eprj3-doctor 品牌资产")
    ap.add_argument("--check", action="store_true", help="只校验已有产物")
    args = ap.parse_args()

    ASSETS.mkdir(parents=True, exist_ok=True)

    master = svg_badge(PATH, SW_MAIN, SW_GLOW_MAIN)
    simple = svg_badge(PATH, SW_SIMPLE, SW_GLOW_SIMPLE)
    (ASSETS / "logo.svg").write_text(master, encoding="utf-8")
    (ASSETS / "logo-simple.svg").write_text(simple, encoding="utf-8")
    (ASSETS / "favicon.svg").write_text(simple, encoding="utf-8")
    (ASSETS / "logo-mark.svg").write_text(svg_mark_only(), encoding="utf-8")
    (ASSETS / "logo-mark-white.svg").write_text(svg_mark_only("#FFFFFF"), encoding="utf-8")

    if args.check:
        bad = []
        for name, size in (("logo-512.png", 512), ("logo-256.png", 256),
                           ("logo-128.png", 128), ("logo-64.png", 64),
                           ("apple-touch-icon.png", 180), ("favicon-32.png", 32),
                           ("favicon-16.png", 16)):
            p = ASSETS / name
            if not p.exists():
                bad.append(f"缺文件 {name}")
            else:
                bad += check_png(p, size)
        for line in bad:
            print("FAIL", line)
        print("OK 全部校验通过" if not bad else f"共 {len(bad)} 处问题")
        return 1 if bad else 0

    browser = find_browser()
    jobs = {
        "logo-512.png": (master, 512),
        "logo-256.png": (master, 256),
        "logo-128.png": (master, 128),
        "logo-64.png": (simple, 64),
        "apple-touch-icon.png": (master, 180),
        "favicon-32.png": (simple, 32),
        "favicon-16.png": (simple, 16),
    }
    for name, (svg_text, size) in jobs.items():
        rasterize(svg_text, ASSETS / name, size, browser)
        print("生成", name, size)

    build_ico([ASSETS / "favicon-16.png", ASSETS / "favicon-32.png",
               ASSETS / "logo-64.png"], ASSETS / "favicon.ico")
    print("生成 favicon.ico (16/32/64)")

    build_og_image(ASSETS / "logo-512.png", ASSETS / "og-image.png")
    print("生成 og-image.png 1280x640")

    bad = []
    for name, (_svg_text, size) in jobs.items():
        bad += check_png(ASSETS / name, size)
    for line in bad:
        print("FAIL", line)
    print("OK 品牌资产已写入 docs/assets/" if not bad else f"共 {len(bad)} 处问题")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

