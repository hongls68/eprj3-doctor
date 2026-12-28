# -*- coding: utf-8 -*-
"""产品发布片风格重制：亮色产品风 + 固定顶栏 + 章节胶囊 + neural 口播 + 底部字幕。

视觉语言对齐同赛道高赞作品（BV1B22nzsEwn）：白底 + 品牌蓝 + 深海军蓝，
固定顶栏显示品牌图标 / 当前章节 / 阶段胶囊，底部深蓝口播字幕条。
真实终端内容取自已录好的 terminal_embedded.mp4，按口播节奏卡点分段；
配音用 edge-tts 微软神经网络语音（zh-CN-YunxiNeural），非机械音。

用法: python video/make_launch_video.py
"""
import asyncio
import glob
import os
import subprocess
import sys

import edge_tts
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIDEO = os.path.join(ROOT, "video")
DOCS = os.path.join(ROOT, "docs")
OUT = os.path.join(DOCS, "demo-real-terminal.mp4")
EMBEDDED = os.path.join(VIDEO, "terminal_embedded.mp4")
VOICE = "zh-CN-YunxiNeural"

_candidates = glob.glob(
    os.path.expandvars(
        r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"
        r"\Gyan.FFmpeg*\ffmpeg-*\bin\ffmpeg.exe"
    )
)
FFMPEG = _candidates[0] if _candidates else os.path.expandvars(
    r"%APPDATA%\bilibili\ffmpeg\ffmpeg.exe"
)
FFPROBE = FFMPEG.replace("ffmpeg.exe", "ffprobe.exe")

W, H = 1920, 1080
TOPBAR_H = 88
SUBBAR_H = 110
F_BD = r"C:\Windows\Fonts\msyhbd.ttc"
F_RG = r"C:\Windows\Fonts\msyh.ttc"
F_LIGHT = r"C:\Windows\Fonts\segoeuil.ttf"
F_MONO = r"C:\Windows\Fonts\consola.ttf"

# 品牌配色（对齐参照：白底 + 嘉立创蓝 + 深海军蓝）
BLUE = (37, 99, 235)
NAVY = (11, 31, 58)
WHITE = (255, 255, 255)
INK = (20, 32, 52)
GRAY = (108, 124, 145)
PALE = (244, 247, 252)
LINE = (222, 230, 242)

# 分镜：(章节名, 顶栏胶囊, 口播稿, 终端段起始秒, 终端段时长秒)
# 终端段起点按 terminal_embedded.mp4 里的真实阶段时间轴设定
SCENES = [
    ("开场 · 下单前的工程体检", "项目介绍",
     "我做了一个能在嘉立创EDA里给工程做体检的开源工具，eprj3-doctor。下单前，它帮你把工程数据层的低级错误自动揪出来。",
     0, 0),
    ("痛点 · 三类高频事故", "使用场景",
     "硬件工程师下单前最容易踩的坑，往往不是电路画错，而是BOM缺立创编号、位号重复、网表悬空。人工核查又慢又容易漏。",
     0, 0),
    ("① 安装自检", "实战演示",
     "零第三方依赖，纯Python标准库。一条selftest命令，好工程通过、坏工程拦截，确认安装正确。",
     6, 12),
    ("② 异常处理 · 坏BOM工程", "异常处理",
     "体检一个故意埋了问题的工程：它真实检出三个错误和一个警告，C1、U1缺立创编号，R1位号重复，NC_PIN悬空，健康分51，退出码1。",
     17, 12),
    ("③ AI解读 · DeepSeek修复清单", "AI增强",
     "把真实体检事实交给DeepSeek，直接输出可执行的下单前修复清单。目前已实测通过DeepSeek、通义千问、Kimi三家厂商。",
     22, 14),
    ("④ 真实工程 · 官方四层板294器件", "真实数据",
     "面对官方教程的真实四层板，静态解析出294个器件、756条连线，不靠mock、不靠预设结果。",
     42, 10),
    ("⑤ CLI真实导出 · BOM/网表/DRC", "真实导出",
     "再通过官方CLI从真实运行的编辑器导出BOM、约1兆网表和DRC，如实检出真实违规，不伪造绿灯。",
     93, 16),
    # 最后一镜单独用 terminal_93.mp4：原素材录于 89 例时期，画面里写 89。
    # 2026-12-28 重录了 93 例版本（video/record_terminal_93.py），这里换源。
    ("⑥ 测试与开源交付", "完成情况",
     "93个测试全部通过，GitHub Actions多版本矩阵自动复跑。开源、中文文档、连续开发记录，欢迎复现。",
     0, 11, "terminal_93.mp4"),
    # 片尾独立一条：早先这条文案就挂在 SCENES[-1] 上，而渲染循环是
    # range(1, len(SCENES)-1)，永远不会跑到最后一个元素 —— 结果 ⑥ 那一镜
    # 只当了片尾文案，终端画面从来没渲染出来过。拆开就能各归各位。
    ("片尾 · 开源交付", "欢迎复现",
     "这就是 eprj3-doctor，让硬件工程下单前的体检自动化。欢迎复现。",
     0, 0),
]


def font(path, size):
    return ImageFont.truetype(path, size)


async def synth(text: str, out: str):
    await edge_tts.Communicate(text, VOICE, rate="+8%").save(out)


def synth_cached(text: str, out: str) -> None:
    """按文案哈希缓存配音。

    edge-tts 是网络服务，同一句话两次合成的音素时长并不保证逐帧一致；
    这里只改了一句台词，没改的 7 句必须复用上次的 mp3，
    否则整片的段落时长会一起抖动，前面已经对好的卡点全废。
    """
    import hashlib

    key = hashlib.sha1(f"{VOICE}|+8%|{text}".encode()).hexdigest()[:16]
    stamp = out + ".key"
    ok = os.path.exists(out) and os.path.exists(stamp)
    if ok and open(stamp, encoding="utf-8").read().strip() == key:
        print(f"复用配音 {os.path.basename(out)}", flush=True)
        return
    asyncio.run(synth(text, out))
    with open(stamp, "w", encoding="utf-8") as fh:
        fh.write(key)


def probe_duration(path: str) -> float:
    r = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


LOGO_PNG = os.path.join(DOCS, "assets", "logo-128.png")
LOGO_BOX = (36, 18, 88, 70)   # 顶栏图标位置，52x52


def draw_logo(img, box=LOGO_BOX):
    """贴品牌图标。图标自带圆角与透明底，按 alpha 直接粘贴即可。"""
    size = box[2] - box[0]
    logo = Image.open(LOGO_PNG).convert("RGBA").resize((size, size), Image.LANCZOS)
    img.paste(logo, (box[0], box[1]), logo)


def _sub_lines(d, text, max_w=W - 140, size=38):
    """按像素宽度把口播稿折成最多两行，绝不超出画面。"""
    f = font(F_BD, size)
    if d.textlength(text, font=f) <= max_w:
        return [text], size
    # 二分找合适字号，保证两行内放下
    for sz in range(size, 23, -2):
        f = font(F_BD, sz)
        if d.textlength(text, font=f) <= max_w * 2:
            break
    # 在中点附近按标点断行
    mid = len(text) // 2
    cut = max(text.rfind("，", 0, mid + 8), text.rfind("。", 0, mid + 8),
              text.rfind("、", 0, mid + 8), text.rfind(" ", 0, mid + 8))
    if cut < mid - 12:
        cut = mid
    else:
        cut += 1
    return [text[:cut].strip(), text[cut:].strip()], sz


def draw_subbar(d, text):
    y = H - SUBBAR_H
    d.rectangle([0, y, W, H], fill=NAVY)
    d.rectangle([0, y, W, y + 4], fill=BLUE)
    lines, sz = _sub_lines(d, text)
    f = font(F_BD, sz)
    if len(lines) == 1:
        d.text(((W - d.textlength(lines[0], font=f)) / 2, y + (SUBBAR_H - sz) / 2 - 4),
               lines[0], font=f, fill=WHITE)
    else:
        d.text(((W - d.textlength(lines[0], font=f)) / 2, y + 12), lines[0], font=f, fill=WHITE)
        d.text(((W - d.textlength(lines[1], font=f)) / 2, y + 60), lines[1], font=f, fill=WHITE)


def make_intro(path, cue_text):
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.polygon([(1180, 0), (W, 0), (W, H), (960, H)], fill=BLUE)
    draw_logo(img)
    d.text((104, 26), "eprj3-doctor", font=font(F_BD, 30), fill=INK)
    d.text((110, 250), "我做了个", font=font(F_BD, 108), fill=INK)
    d.text((110, 390), "工程体检助手", font=font(F_BD, 108), fill=BLUE)
    d.rounded_rectangle([110, 570, 560, 638], radius=34, fill=PALE, outline=BLUE, width=2)
    d.text((142, 584), "嘉立创 EDA 实测", font=font(F_BD, 32), fill=BLUE)
    d.rounded_rectangle([110, 662, 600, 730], radius=34, fill=NAVY)
    d.text((142, 676), "开源项目  /  CLI 真实导出", font=font(F_BD, 30), fill=WHITE)
    d.text((110, 810), "#嘉立创EDA AI生态热身赛  ·  工具生态赛道",
           font=font(F_RG, 28), fill=GRAY)
    for i in range(6):
        y = 180 + i * 110
        d.line([(1320, y), (1560, y), (1600, y + 40), (1820, y + 40)],
               fill=(120, 170, 255), width=3)
        d.ellipse([1312, y - 8, 1328, y + 8], fill=WHITE)
    draw_subbar(d, cue_text)
    img.save(path)


def make_outro(path, cue_text):
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.polygon([(1180, 0), (W, 0), (W, H), (960, H)], fill=BLUE)
    draw_logo(img)
    d.text((104, 26), "eprj3-doctor", font=font(F_BD, 30), fill=INK)
    d.text((110, 290), "实测完成 · 开源交付", font=font(F_BD, 88), fill=INK)
    d.text((110, 420), "静态体检 → CLI 真实导出 → AI 修复闭环",
           font=font(F_RG, 38), fill=BLUE)
    d.text((110, 510), "全程真实运行，无 mock、无预设结果",
           font=font(F_RG, 32), fill=GRAY)
    d.rounded_rectangle([110, 610, 760, 690], radius=40, fill=NAVY)
    d.text((140, 628), "github.com/hongls68/eprj3-doctor",
           font=font(F_MONO, 30), fill=WHITE)
    d.text((110, 810), "#嘉立创EDA AI生态热身赛  ·  欢迎 Star 与复现",
           font=font(F_RG, 28), fill=GRAY)
    draw_subbar(d, cue_text)
    img.save(path)


def make_overlay(path, chapter, tag, cue_text):
    """白底产品窗口框架：顶栏 + 居中软件窗口（中间透明露终端）+ 底部字幕。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 全局浅底
    d.rectangle([0, 0, W, H], fill=(*PALE, 255))
    # 顶栏
    d.rectangle([0, 0, W, TOPBAR_H], fill=(*WHITE, 255))
    d.line([(0, TOPBAR_H - 2), (W, TOPBAR_H - 2)], fill=(*LINE, 255), width=2)
    draw_logo(img)
    d.text((104, 26), "eprj3-doctor", font=font(F_BD, 30), fill=(*INK, 255))
    d.text((470, 28), chapter, font=font(F_RG, 27), fill=(*GRAY, 255))
    f = font(F_BD, 24)
    tw = int(d.textlength(tag, font=f)) + 56
    x = W - 36 - tw
    d.rounded_rectangle([x, 20, W - 36, 68], radius=24, fill=(*BLUE, 255))
    d.text((x + 28, 27), tag, font=f, fill=(*WHITE, 255))
    # 产品窗口边框（中间 x=90..1830, y=130..950 留给终端，这里只画外框和标题栏）
    wx0, wy0, wx1, wy1 = 90, 130, 1830, 950
    d.rounded_rectangle([wx0, wy0, wx1, wy1], radius=16, fill=(*WHITE, 255),
                        outline=(*LINE, 255), width=2)
    d.rounded_rectangle([wx0 + 2, wy0 + 2, wx1 - 2, wy0 + 60], radius=14, fill=(*NAVY, 255))
    d.rectangle([wx0 + 2, wy0 + 40, wx1 - 2, wy0 + 60], fill=(*NAVY, 255))
    for i, c in enumerate(((232, 96, 92), (244, 190, 78), (88, 198, 118))):
        d.ellipse([wx0 + 24 + i * 28, wy0 + 22, wx0 + 40 + i * 28, wy0 + 38], fill=(*c, 255))
    d.text((wx0 + 130, wy0 + 16), "eprj3-doctor  ·  真实终端实录（Windows 控制台）",
           font=font(F_RG, 24), fill=(*WHITE, 255))
    # 底部字幕条
    y = H - SUBBAR_H
    d.rectangle([0, y, W, H], fill=(*NAVY, 255))
    d.rectangle([0, y, W, y + 4], fill=(*BLUE, 255))
    lines, sz = _sub_lines(d, cue_text)
    f2 = font(F_BD, sz)
    if len(lines) == 1:
        d.text(((W - d.textlength(lines[0], font=f2)) / 2, y + (SUBBAR_H - sz) / 2 - 4),
               lines[0], font=f2, fill=(*WHITE, 255))
    else:
        d.text(((W - d.textlength(lines[0], font=f2)) / 2, y + 12), lines[0], font=f2, fill=(*WHITE, 255))
        d.text(((W - d.textlength(lines[1], font=f2)) / 2, y + 60), lines[1], font=f2, fill=(*WHITE, 255))
    img.save(path)


def run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main():
    # 1) 逐镜合成语音，测时长
    clips = []
    for i, sc in enumerate(SCENES):
        cue = sc[2]
        mp3 = os.path.join(VIDEO, f"launch_v{i}.mp3")
        synth_cached(cue, mp3)
        dur = probe_duration(mp3)
        clips.append((mp3, dur))
        print(f"voice {i}: {dur:.2f}s | {cue[:24]}", flush=True)

    # 2) 生成片头/片尾/各镜叠加层
    intro = os.path.join(VIDEO, "launch_intro.png")
    outro = os.path.join(VIDEO, "launch_outro.png")
    make_intro(intro, SCENES[0][2])
    make_outro(outro, SCENES[-1][2])

    # 片头/片尾各取对应配音时长
    intro_mp4 = os.path.join(VIDEO, "launch_intro.mp4")
    outro_mp4 = os.path.join(VIDEO, "launch_outro.mp4")
    base_in = [FFMPEG, "-y", "-loop", "1", "-framerate", "12"]
    base_out = ["-vf", "format=yuv420p", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    run(base_in + ["-t", f"{clips[0][1]:.2f}", "-i", intro] + base_out + [intro_mp4])
    run(base_in + ["-t", f"{clips[-1][1]:.2f}", "-i", outro] + base_out + [outro_mp4])

    # 3) 把终端素材按分镜时间点切段，每段叠对应顶栏+字幕
    #    场景 2..7 对应真实终端段；最后一个场景可自带素材源（terminal_93.mp4）
    seg_files = []
    t_cursor = 0.0
    for i in range(1, len(SCENES) - 1):
        chapter, tag, cue, src_start, src_dur = SCENES[i][:5]
        src = SCENES[i][5] if len(SCENES[i]) > 5 else "terminal_embedded.mp4"
        seg_dur = clips[i][1] + 0.6  # 语音后留 0.6s 呼吸
        ov = os.path.join(VIDEO, f"launch_ov_{i}.png")
        make_overlay(ov, chapter, tag, cue)
        seg = os.path.join(VIDEO, f"launch_seg_{i}.mp4")
        # 窗口内部区域：x=92..1828, y=190..948 -> 1736x758
        # 先铺白底产品框架，再把裁掉顶部156px旧模板条的终端叠进窗口
        run([FFMPEG, "-y", "-loop", "1", "-framerate", "12", "-i", ov,
             "-stream_loop", "-1", "-ss", str(src_start), "-t", str(src_dur),
             "-i", os.path.join(VIDEO, src),
             "-filter_complex",
             "[1:v]crop=1920:924:0:156,"
             "scale=1736:758:force_original_aspect_ratio=increase,crop=1736:758[t];"
             "[0:v][t]overlay=92:190[v]",
             "-map", "[v]", "-t", f"{seg_dur:.2f}", "-r", "12",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
             "-pix_fmt", "yuv420p", seg])
        seg_files.append(seg)
        t_cursor += seg_dur

    # 4) 拼接视频 + 拼接音频
    all_v = [intro_mp4] + seg_files + [outro_mp4]
    concat = os.path.join(VIDEO, "launch_concat.txt")
    with open(concat, "w", encoding="utf-8") as fh:
        for p in all_v:
            fh.write(f"file '{p.replace(chr(92), '/')}'\n")
    silent = os.path.join(VIDEO, "launch_silent.mp4")
    run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", concat,
         "-c", "copy", silent])

    # 音频：每段语音 + 对应静音间隔，拼成与视频等长的音轨
    audio_list = os.path.join(VIDEO, "launch_audio.txt")
    with open(audio_list, "w", encoding="utf-8") as fh:
        for idx, (mp3, dur) in enumerate(clips):
            fh.write(f"file '{mp3.replace(chr(92), '/')}'\n")
            pad = 0.6 if 0 < idx < len(clips) - 1 else 0.0
            if pad > 0:
                silence = os.path.join(VIDEO, "launch_pad.mp3")
                run([FFMPEG, "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                     "-t", str(pad), "-c:a", "libmp3lame", silence])
                fh.write(f"file '{silence.replace(chr(92), '/')}'\n")
    merged_audio = os.path.join(VIDEO, "launch_audio.mp3")
    run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", audio_list,
         "-c", "copy", merged_audio])

    run([FFMPEG, "-y", "-i", silent, "-i", merged_audio,
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
         "-shortest", "-movflags", "+faststart", OUT])
    print("发布片成片:", OUT, os.path.getsize(OUT), "bytes",
          probe_duration(OUT), "s", flush=True)


if __name__ == "__main__":
    main()
