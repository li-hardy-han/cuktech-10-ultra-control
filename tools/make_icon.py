"""生成 Windows 图标：橙色圆角徽章 + 白色字标（任何任务栏底色都看得清）。

为什么不再直接用官方标志原样缩放：
- 官方标志是「酷态科 / CUKTECH」纯文字，透明底、纯黑字；缩到 16–32px 会糊，
  而且遇到深色任务栏（Win11 默认）黑字直接看不见。
- 所以改成"实心底色徽章 + 白字"，一个尺寸一套字形：
  16–32 用单字「酷」、40–64 用「酷态科」、96 以上用完整两行标志。

用法：python tools/make_icon.py
产物：assets/cuktech.ico、assets/cuktech.png（256）、assets/_icon_sheet.png（预览图）
"""
from __future__ import annotations

import struct
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "_ref" / "cuktech-ble-ha-main" / "ha_integration" / "custom_components"
       / "cuktech_charger" / "brand" / "logo.png")
OUT_DIR = ROOT / "assets"

TOP = (255, 140, 40)          # 徽章渐变色（上）
BOTTOM = (238, 92, 8)         # 徽章渐变色（下）
SS = 4                        # 圆角矩形的超采样倍数（抗锯齿）

SIZES_MARK = [16, 20, 24, 32]         # 单字「酷」
SIZES_CN = [40, 48, 64]              # 「酷态科」
SIZES_FULL = [96, 128, 256]          # 完整两行标志


def split_lines(img: Image.Image) -> tuple[Image.Image, Image.Image]:
    """把两行标志沿"整行最不透明处之外的最小值"切开，返回 (中文行, 英文行)。"""
    box = img.getchannel("A").getbbox()
    content = img.crop(box)
    alpha = content.getchannel("A")
    h = content.height
    rows = [sum(alpha.crop((0, y, content.width, y + 1)).getdata()) for y in range(h)]
    low, high = int(h * 0.25), int(h * 0.65)
    window = rows[low:high]
    if not window:
        raise SystemExit("标志高度异常")
    cut = low + window.index(min(window))
    return content.crop((0, 0, content.width, cut)), content.crop((0, cut, content.width, h))


def first_glyph(top: Image.Image) -> Image.Image:
    """裁出第一个字「酷」（三个字等宽）。"""
    box = top.getchannel("A").getbbox()
    if box:
        top = top.crop(box)
    return top.crop((0, 0, top.width // 3, top.height))


def _round_rect(size: int, radius: float) -> Image.Image:
    """4 倍超采样的圆角矩形遮罩。"""
    big = Image.new("L", (size * SS, size * SS), 0)
    d = ImageDraw.Draw(big)
    r = int(size * SS * radius)
    d.rounded_rectangle((0, 0, size * SS - 1, size * SS - 1), radius=r, fill=255)
    return big.resize((size, size), Image.LANCZOS)


def badge(size: int) -> Image.Image:
    """橙色渐变圆角方块。"""
    grad = Image.new("RGB", (1, size))
    for y in range(size):
        t = y / max(1, size - 1)
        grad.putpixel((0, y), tuple(int(TOP[i] + (BOTTOM[i] - TOP[i]) * t) for i in range(3)))
    grad = grad.resize((size, size))
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(grad, (0, 0), _round_rect(size, 0.235))
    return out


def white_mark(src: Image.Image, size: int, width_ratio: float) -> Image.Image:
    """把标志（按 alpha）填成白色，缩放到徽章内的一半大小。"""
    box = src.getchannel("A").getbbox()
    if box:
        src = src.crop(box)
    target_w = max(1, int(size * width_ratio))
    scale = target_w / src.width
    target_h = max(1, round(src.height * scale))
    alpha = src.getchannel("A").resize((target_w, target_h), Image.LANCZOS)
    mark = Image.new("RGBA", (target_w, target_h), (255, 255, 255, 255))
    mark.putalpha(alpha)
    return mark


# 小尺寸用的闪电（16px 下汉字必糊，闪电一眼能认出来）
_BOLT = [(0.58, 0.02), (0.16, 0.60), (0.45, 0.60), (0.36, 0.98), (0.84, 0.40), (0.53, 0.40)]


def bolt(size: int, height_ratio: float = 0.58) -> Image.Image:
    """白色闪电（4 倍超采样抗锯齿）。"""
    h = int(size * height_ratio)
    w = int(h * 0.72)
    big = Image.new("L", (w * SS, h * SS), 0)
    d = ImageDraw.Draw(big)
    d.polygon([(x * w * SS, y * h * SS) for x, y in _BOLT], fill=255)
    alpha = big.resize((w, h), Image.LANCZOS)
    mark = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    mark.putalpha(alpha)
    return mark


def frame(size: int, glyph: Image.Image, width_ratio: float) -> Image.Image:
    img = badge(size)
    mark = white_mark(glyph, size, width_ratio)
    x = (size - mark.width) // 2
    y = (size - mark.height) // 2
    img.alpha_composite(mark, (x, y))
    return img


def frame_bolt(size: int) -> Image.Image:
    img = badge(size)
    mark = bolt(size)
    img.alpha_composite(mark, ((size - mark.width) // 2, (size - mark.height) // 2))
    return img


def write_ico(frames: dict[int, Image.Image], path: Path) -> None:
    """手写 ICO（每帧独立 PNG，允许不同尺寸用不同图案）。"""
    entries, blobs = [], []
    offset = 6 + 16 * len(frames)
    for size in sorted(frames):
        tmp = Path(f"{path}.{size}.png")
        frames[size].save(tmp, format="PNG")
        data = tmp.read_bytes()
        tmp.unlink()
        entries.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32,
                                   len(data), offset))
        blobs.append(data)
        offset += len(data)
    with path.open("wb") as fh:
        fh.write(struct.pack("<HHH", 0, 1, len(frames)))
        for entry in entries:
            fh.write(entry)
        for blob in blobs:
            fh.write(blob)


def sheet(frames: dict[int, Image.Image], path: Path) -> None:
    """预览图：浅底 / 深底各排一行。"""
    sizes = [16, 24, 32, 48, 64, 96]
    gap, pad = 18, 16
    w = pad * 2 + sum(sizes) + gap * (len(sizes) - 1)
    h = pad * 2 + 96 * 2 + gap
    out = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(out)
    d.rectangle((0, pad + 96 + gap // 2, w, h), fill=(32, 32, 34))
    for row, y0 in enumerate((pad, pad + 96 + gap)):
        x = pad
        for s in sizes:
            icon = frames.get(s) or frames[min(frames, key=lambda k: abs(k - s))]
            icon = icon.resize((s, s), Image.LANCZOS) if icon.width != s else icon
            out.paste(icon, (x, y0 + (96 - s) // 2), icon)
            x += s + gap
    out.save(path)


def main() -> int:
    src = Image.open(SRC).convert("RGBA")
    top, _bottom = split_lines(src)
    OUT_DIR.mkdir(exist_ok=True)

    mark = first_glyph(top)

    frames: dict[int, Image.Image] = {}
    for s in SIZES_MARK:
        frames[s] = frame_bolt(s)
    for s in SIZES_CN:
        frames[s] = frame(s, top, 0.84 if s <= 48 else 0.76)
    for s in SIZES_FULL:
        frames[s] = frame(s, src, 0.70)

    write_ico(frames, OUT_DIR / "cuktech.ico")
    frames[256].save(OUT_DIR / "cuktech.png")
    sheet(frames, OUT_DIR / "_icon_sheet.png")
    print(f"已生成 {OUT_DIR / 'cuktech.ico'}  尺寸 {sorted(frames)}")
    print(f"已生成 {OUT_DIR / 'cuktech.png'} / {OUT_DIR / '_icon_sheet.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
