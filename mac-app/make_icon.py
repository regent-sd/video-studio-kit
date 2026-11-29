#!/usr/bin/env python3
"""Draws the Video Studio app icon and writes AppIcon.icns. Called by build.sh; needs Pillow and macOS's iconutil.

The look follows the editor's dark theme (review/theme/kit.css): a near-black tile with a lilac glow,
a picture in lilac and pink with the player's white play button, and under it the timeline: a filmstrip with the
current shot outlined, a lilac voice waveform, the playhead and a pink note pin. Change the drawing here, then
run build.sh again.

  .venv/bin/python -I mac-app/make_icon.py OUT_DIR
"""
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

S = 2048  # drawn at 2x, scaled down for smooth edges
TILE_TOP, TILE_BOT = (34, 31, 44), (11, 11, 14)
LILAC, LILAC_DEEP, PINK, PEACH = (185, 165, 247), (122, 96, 222), (241, 111, 168), (247, 176, 140)
WHITE, INK = (243, 242, 245), (22, 21, 27)
LANE, CLIP_A, CLIP_B = (30, 29, 36), (52, 49, 62), (64, 60, 78)


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def vertical_gradient(size, top, bottom):
    w, h = size
    g = Image.new("RGB", (1, h))
    for y in range(h):
        g.putpixel((0, y), lerp(top, bottom, y / max(1, h - 1)))
    return g.resize((w, h))


def corner_gradient(size, tl, tr, bl, br):
    """Four corner colours blended across the box (made small, scaled up smooth)."""
    n = 48
    g = Image.new("RGB", (n, n))
    for y in range(n):
        for x in range(n):
            u, v = x / (n - 1), y / (n - 1)
            g.putpixel((x, y), lerp(lerp(tl, tr, u), lerp(bl, br, u), v))
    return g.resize(size, Image.BICUBIC)


def glow(img, center, radius, colour, alpha, blur):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    cx, cy = center
    ImageDraw.Draw(layer).ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=colour + (alpha,))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur)))


def draw_icon():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # macOS icon grid: the tile is 824/1024 of the canvas, corner radius about 185/1024
    m = round(S * 100 / 1024)
    box = (m, m, S - m, S - m)
    r = round(S * 185 / 1024)

    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((box[0], box[1] + 24, box[2], box[3] + 24), r, fill=(0, 0, 0, 110))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(28)))

    # the tile, with a soft lilac glow from the top left, like the editor's stage
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, r, fill=255)
    tile = vertical_gradient((S, S), TILE_TOP, TILE_BOT).convert("RGBA")
    glow(tile, (round(S * 0.30), round(S * 0.22)), round(S * 0.30), LILAC, 58, 300)
    glow(tile, (round(S * 0.78), round(S * 0.62)), round(S * 0.22), PINK, 30, 260)
    img.paste(tile, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(box, r, outline=(255, 255, 255, 30), width=6)

    # the picture: lilac into pink, rounded like the player's frame
    pw, ph = round(S * 0.58), round(S * 0.37)
    px, py = (S - pw) // 2, round(S * 0.215)
    pr = round(S * 0.05)
    pic = corner_gradient((pw, ph), (205, 190, 255), LILAC_DEEP, PINK, PEACH).convert("RGBA")
    glow(pic, (round(pw * 0.28), round(ph * 0.25)), round(pw * 0.30), (255, 255, 255), 60, 70)
    pmask = Image.new("L", (pw, ph), 0)
    ImageDraw.Draw(pmask).rounded_rectangle((0, 0, pw - 1, ph - 1), pr, fill=255)
    halo = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(halo).rounded_rectangle((px, py + 30, px + pw, py + ph + 30), pr, fill=(0, 0, 0, 140))
    img.alpha_composite(halo.filter(ImageFilter.GaussianBlur(36)))
    img.paste(pic, (px, py), pmask)
    d.rounded_rectangle((px, py, px + pw, py + ph), pr, outline=(255, 255, 255, 46), width=5)

    # the player's play button: a white circle with a dark triangle
    cx, cy, br = S // 2, py + ph // 2, round(S * 0.088)
    shade = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shade).ellipse((cx - br, cy - br + 18, cx + br, cy + br + 18), fill=(40, 20, 70, 110))
    img.alpha_composite(shade.filter(ImageFilter.GaussianBlur(22)))
    d.ellipse((cx - br, cy - br, cx + br, cy + br), fill=WHITE)
    tr = round(br * 0.46)
    ox = round(tr * 0.18)
    d.polygon([(cx - tr * 0.62 + ox, cy - tr), (cx - tr * 0.62 + ox, cy + tr), (cx + tr * 0.95 + ox, cy)], fill=INK)

    # the timeline: a filmstrip with the current shot outlined, then a lilac waveform
    tx0, tx1 = px, px + pw
    sy, sh = py + ph + round(S * 0.075), round(S * 0.062)
    d.rounded_rectangle((tx0, sy, tx1, sy + sh), round(sh * 0.30), fill=LANE)
    cuts = [0.0, 0.17, 0.31, 0.52, 0.66, 0.83, 1.0]
    for i in range(len(cuts) - 1):
        a = round(tx0 + (tx1 - tx0) * cuts[i]) + (0 if i == 0 else 5)
        b = round(tx0 + (tx1 - tx0) * cuts[i + 1]) - (0 if i == len(cuts) - 2 else 5)
        d.rounded_rectangle((a, sy, b, sy + sh), round(sh * 0.26), fill=CLIP_B if i % 2 else CLIP_A)
    a, b = round(tx0 + (tx1 - tx0) * 0.31) + 5, round(tx0 + (tx1 - tx0) * 0.52) - 5
    d.rounded_rectangle((a - 2, sy - 2, b + 2, sy + sh + 2), round(sh * 0.30), outline=WHITE, width=9)

    wy, wh = sy + sh + round(S * 0.032), round(S * 0.07)
    mid = wy + wh // 2
    bars, bw = 34, round((tx1 - tx0) / 34 * 0.52)
    for i in range(bars):
        x = round(tx0 + (tx1 - tx0) * (i + 0.5) / bars)
        speech = 0.25 + 0.75 * abs(math.sin(i * 0.9)) * (0.55 + 0.45 * math.sin(i * 0.37 + 1.1) ** 2)
        hh = max(6, round(wh / 2 * (0.18 if 13 <= i <= 15 else speech)))
        col = LILAC if i < 16 else lerp(LILAC, LANE, 0.55)
        d.rounded_rectangle((x - bw // 2, mid - hh, x + bw // 2, mid + hh), bw // 2, fill=col)

    # the pink note pin and the lilac playhead with its handle
    nx = round(tx0 + (tx1 - tx0) * 0.76)
    d.rounded_rectangle((nx - 5, sy - round(S * 0.036), nx + 5, wy + wh), 5, fill=PINK + (200,))
    pw2, ph2 = round(S * 0.052), round(S * 0.034)
    d.rounded_rectangle((nx - pw2 // 2, sy - round(S * 0.036) - ph2, nx + pw2 // 2, sy - round(S * 0.036)), ph2 // 2, fill=PINK)
    hx = round(tx0 + (tx1 - tx0) * 0.465)
    top = sy - round(S * 0.05)
    d.rounded_rectangle((hx - 8, top, hx + 8, wy + wh + round(S * 0.012)), 8, fill=LILAC)
    d.rounded_rectangle((hx - 26, top - 30, hx + 26, top + 20), 14, fill=LILAC)

    return img.resize((1024, 1024), Image.LANCZOS)


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    out.mkdir(parents=True, exist_ok=True)
    icon = draw_icon()
    icon.save(out / "AppIcon-1024.png")
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "AppIcon.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            icon.resize((size, size), Image.LANCZOS).save(iconset / f"icon_{size}x{size}.png")
            icon.resize((size * 2, size * 2), Image.LANCZOS).save(iconset / f"icon_{size}x{size}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out / "AppIcon.icns")], check=True)
    print(out / "AppIcon.icns")


if __name__ == "__main__":
    if not shutil.which("iconutil"):
        sys.exit("iconutil not found (it comes with macOS)")
    main()
