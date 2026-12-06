"""生成新的 app.ico（多尺寸）。

设计：品牌蓝圆角方 + 白色日历页 + 绿色对勾（"已自动签到"）。
先画 1024 再 LANCZOS 降采样，保证 16/24/32 这些小尺寸也干净。
"""
import math
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 1024
BLUE_TOP = (60, 130, 246)
BLUE_BOT = (29, 78, 216)
GREEN = (34, 197, 94)
INK = (219, 234, 254)


def rrect(draw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def main():
    # 背景：垂直渐变 + 圆角，用 mask 裁出来
    grad = Image.new("RGB", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        gd.line([(0, y), (S, y)], fill=lerp(BLUE_TOP, BLUE_BOT, y / (S - 1)))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1), radius=int(S * 0.22), fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)

    # 日历页
    card = (196, 250, 828, 822)
    d.rounded_rectangle(card, radius=64, fill=(255, 255, 255, 255))
    # 顶部蓝带（只覆盖页面上沿，用圆角矩形再切一刀）
    band = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    bd.rounded_rectangle((196, 250, 828, 470), radius=64, fill=BLUE_BOT + (255,))
    bd.rectangle((196, 400, 828, 470), fill=BLUE_BOT + (255,))
    band.putalpha(band.getchannel("A").point(lambda v: v))
    img.alpha_composite(band)
    d = ImageDraw.Draw(img)

    # 两个装订环
    for x in (330, 694):
        d.rounded_rectangle((x - 30, 176, x + 30, 336), radius=30, fill=(255, 255, 255, 255))
        d.rounded_rectangle((x - 30, 176, x + 30, 268), radius=30, fill=BLUE_BOT + (255,))

    # 日期点（两行三列，浅蓝）
    for row in range(2):
        for col in range(3):
            cx = 300 + col * 128
            cy = 540 + row * 108
            d.rounded_rectangle((cx - 26, cy - 26, cx + 26, cy + 26), radius=26, fill=INK + (255,))

    # 绿色对勾，压在右下角
    cx, cy, r = 700, 760, 168
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=GREEN + (255,))
    pts = [(cx - 82, cy + 2), (cx - 18, cy + 64), (cx + 92, cy - 56)]
    d.line(pts, fill=(255, 255, 255, 255), width=54, joint="curve")
    for p in (pts[0], pts[-1]):
        d.ellipse((p[0] - 27, p[1] - 27, p[0] + 27, p[1] + 27), fill=(255, 255, 255, 255))

    out = os.path.join(ROOT, "app.ico")
    sizes = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(out, format="ICO", sizes=sizes)
    img.resize((256, 256), Image.LANCZOS).save(os.path.join(ROOT, "tmp", "icon-preview-256.png"))

    # 小尺寸自检预览（拼一张放大图，方便看 16/24/32 是否还认得出）
    sheet = Image.new("RGB", (16 + 32 + 48 + 64 + 4 * 24, 96), (245, 247, 250))
    x = 12
    for sz in (16, 32, 48, 64):
        small = img.resize((sz, sz), Image.LANCZOS)
        sheet.paste(small, (x, (96 - sz) // 2), small)
        x += sz + 24
    sheet = sheet.resize((sheet.width * 3, sheet.height * 3), Image.NEAREST)
    sheet.save(os.path.join(ROOT, "tmp", "icon-sizes.png"))
    print("ok ->", out, os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
