"""生成 Windows 图标：深色（近黑）圆角方块 + 白色 M，圆角外透明。

做法：
1. 从素材里把白色的「M」抠出来（彩色区域内部的白色像素），存成 alpha 蒙版；
2. 徽章用深色渐变的圆角矩形（4 倍超采样），圆角外 alpha=0，任务栏浅色/深色底
   都不会出现白边或灰块；
3. 每个尺寸单独渲染：M 按 0.47 宽度等比缩放居中，16px 也还能认出方块轮廓。

用法：python tools/make_mijia_icon.py
素材：assets/_mi_src.png（占位素材，形状相同即可，颜色会被替换）
产物：assets/cuktech.ico、assets/cuktech.png（256）、assets/_icon_sheet.png（预览）
"""
from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_icon import _round_rect, sheet, write_ico  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "_mi_src.png"
OUT_DIR = ROOT / "assets"

TOP = (54, 56, 61)            # 徽章渐变色（上）：近黑
BOTTOM = (18, 19, 23)         # 徽章渐变色（下）
SS = 4
SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
MARK_WIDTH_RATIO = 0.47       # M 占图标宽度的比例


def extract_mark(src: Image.Image) -> Image.Image:
    """把绿色区域内部的白色「M」抠成白字 alpha 图。"""
    rgb = src.convert("RGB")
    w, h = rgb.size
    px = rgb.load()

    def is_green(c) -> bool:
        r, g, b = c
        return g > 110 and g - r > 60 and g - b > 25

    green = [[is_green(px[x, y]) for x in range(w)] for y in range(h)]
    # 从四边泛洪，找出"绿色方块外面"的一切（背景灰、投影）
    outside = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not green[y][x] and not outside[y][x]:
                outside[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if not green[y][x] and not outside[y][x]:
                outside[y][x] = True
                q.append((x, y))
    while q:
        x, y = q.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h and not green[ny][nx] and not outside[ny][nx]:
                outside[ny][nx] = True
                q.append((nx, ny))

    mask = Image.new("L", (w, h), 0)
    mp = mask.load()
    for y in range(h):
        for x in range(w):
            if not green[y][x] and not outside[y][x]:
                mp[x, y] = 255
    # 轻微羽化，缩小时边缘更自然
    mask = mask.filter(ImageFilter.GaussianBlur(0.6))
    box = mask.getbbox()
    if not box:
        raise SystemExit("没抠到 M")
    return mask.crop(box)


def badge(size: int) -> Image.Image:
    grad = Image.new("RGB", (1, size))
    for y in range(size):
        t = y / max(1, size - 1)
        grad.putpixel((0, y), tuple(int(TOP[i] + (BOTTOM[i] - TOP[i]) * t) for i in range(3)))
    grad = grad.resize((size, size))
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(grad, (0, 0), _round_rect(size, 0.235))
    return out


def frame(size: int, mark: Image.Image) -> Image.Image:
    img = badge(size)
    target_w = max(4, int(round(size * MARK_WIDTH_RATIO)))
    target_h = max(1, round(mark.height * target_w / mark.width))
    alpha = mark.resize((target_w, target_h), Image.LANCZOS)
    glyph = Image.new("RGBA", (target_w, target_h), (255, 255, 255, 255))
    glyph.putalpha(alpha)
    img.alpha_composite(glyph, ((size - target_w) // 2, (size - target_h) // 2))
    return img


def main() -> int:
    if not SRC.exists():
        raise SystemExit(f"缺少素材 {SRC}")
    mark = extract_mark(Image.open(SRC))
    print(f"M 蒙版尺寸 {mark.size}")

    frames = {s: frame(s, mark) for s in SIZES}
    OUT_DIR.mkdir(exist_ok=True)
    write_ico(frames, OUT_DIR / "cuktech.ico")
    frames[256].save(OUT_DIR / "cuktech.png")
    sheet(frames, OUT_DIR / "_icon_sheet.png")
    print(f"已生成 {OUT_DIR / 'cuktech.ico'}  尺寸 {sorted(frames)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

