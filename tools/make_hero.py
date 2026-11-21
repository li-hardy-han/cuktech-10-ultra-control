"""把官方产品照处理成带透明背景的 hero 图（去白底 + 羽化 + 裁紧 + 缩放）。

用法：python tools/make_hero.py
输入：assets/_hero_src.png   输出：app/ui/charger.png
"""
from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "_hero_src.png"
DST = ROOT / "app" / "ui" / "charger.png"

WHITE_MIN = 246          # 三通道都 >= 这个值才算"白"
WHITE_SPREAD = 6         # 且 max-min <= 这个值才算"中性白"（避免吃掉浅蓝高光）
OUT_WIDTH = 420          # 输出宽度（150% DPI 下显示约 190 CSS px，够清晰）
PAD = 2


def is_bg(px) -> bool:
    r, g, b = px[0], px[1], px[2]
    return r >= WHITE_MIN and g >= WHITE_MIN and b >= WHITE_MIN and (max(r, g, b) - min(r, g, b)) <= WHITE_SPREAD


def flood_transparent(img: Image.Image) -> Image.Image:
    """从四边向内洪泛，把连通的近白像素设成全透明（内部高光不会被误伤）。"""
    img = img.convert("RGBA")
    w, h = img.size
    px = img.load()

    seen = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    def push(x: int, y: int) -> None:
        i = y * w + x
        if seen[i]:
            return
        seen[i] = 1
        q.append((x, y))

    for x in range(w):
        push(x, 0)
        push(x, h - 1)
    for y in range(h):
        push(0, y)
        push(w - 1, y)

    bg = bytearray(w * h)
    while q:
        x, y = q.popleft()
        if not is_bg(px[x, y]):
            continue
        bg[y * w + x] = 1
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < w and 0 <= ny < h:
                push(nx, ny)

    alpha = Image.new("L", (w, h), 255)
    ap = alpha.load()
    for y in range(h):
        row = y * w
        for x in range(w):
            if bg[row + x]:
                ap[x, y] = 0

    # 边缘羽化：紧贴透明区域的像素给半透明，去掉白边
    soft = alpha.filter(ImageFilter.GaussianBlur(1.1))
    hard = alpha.load()
    sp = soft.load()
    for y in range(h):
        for x in range(w):
            if hard[x, y] == 255 and sp[x, y] < 250:
                ap[x, y] = max(120, sp[x, y])

    img.putalpha(alpha)
    return img


def main() -> int:
    if not SRC.exists():
        print(f"缺少输入图：{SRC}")
        return 1
    img = flood_transparent(Image.open(SRC))

    bbox = img.getbbox()
    if bbox:
        x0, y0, x1, y1 = bbox
        img = img.crop((max(0, x0 - PAD), max(0, y0 - PAD), min(img.width, x1 + PAD), min(img.height, y1 + PAD)))

    scale = OUT_WIDTH / img.width
    img = img.resize((OUT_WIDTH, max(1, round(img.height * scale))), Image.LANCZOS)

    DST.parent.mkdir(parents=True, exist_ok=True)
    img.save(DST, "PNG", optimize=True)
    print(f"已生成 {DST}  {img.width}x{img.height}  {DST.stat().st_size} 字节")
    return 0


if __name__ == "__main__":
    sys.exit(main())
