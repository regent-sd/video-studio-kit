#!/usr/bin/env python3
"""Breakdown: measure a reference video so it can be split into parts.

A classroom reel is saved two ways: one card for the whole reel (classroom/), and its parts (structure, hook,
pacing, shots, grade, transitions, text, graphics, sound, ending), each in parts/ on its own. This tool does the
measuring for the parts a file can be measured for:

  .venv/bin/python classroom/breakdown.py measure VIDEO [--id NAME] [--out DIR] [--fps 30]
      -> classroom/work/<id>/ with
         breakdown.json   every number below
         shots-N.jpg      one frame per shot, with its number, start time and length (structure, shots, text)
         cuts-N.jpg       the frames either side of every cut or blend (transitions)
         colour.jpg       sample frames with brightness and colour charts, the palette and the numbers (grade)
         audio.wav        the sound, for earshot (sound)
  .venv/bin/python classroom/breakdown.py colour FILE[@seconds] [FILE[@seconds] ...]
      -> the same colour numbers for any frame (a video moment or a picture), to compare one of your own graded
         frames with a reference.

classroom/work/ stays out of git: the reference video and its sheets are someone else's work, for study only.

What the numbers are and aren't:
  - Cuts are found from how much the picture changes between frames. Every cut and blend is a first guess
    with a "sure" flag; read the cuts sheet before writing a transitions part.
  - Colour is what ends up on screen: the scene, the light, the camera and the grade together. On-screen text
    and graphics count too. It says where a look sits, not which sliders made it.
  - Words, captions, layouts and sound are not measured here. Read the sheets, and use earshot on audio.wav.
"""
import argparse
import colorsys
import io
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent


def _tool(name):
    """ffmpeg / ffprobe: the one on PATH, else Homebrew's ffmpeg-full."""
    for p in (shutil.which(name), f"/opt/homebrew/opt/ffmpeg-full/bin/{name}", f"/opt/homebrew/bin/{name}"):
        if p and Path(p).exists():
            return p
    sys.exit(f"{name} isn't installed (brew install ffmpeg-full; setup/INSTALL.md)")


FF = _tool("ffmpeg")
FP = _tool("ffprobe")
LUMA = np.array([0.2126, 0.7152, 0.0722])
SMALL_W = 96       # the size cuts are found at
BIG_W = 270        # the size frames are kept at for the sheets and the colour numbers
BG, INK, DIM, ACC = (20, 20, 22), (235, 235, 238), (150, 150, 158), (232, 116, 59)


# ---------------------------------------------------------------- reading the file

def probe(path):
    out = subprocess.run([FP, "-v", "error", "-show_entries",
                          "stream=codec_type,width,height,avg_frame_rate,color_transfer:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True)
    if out.returncode:
        sys.exit(f"Can't read {path}: {out.stderr.strip()[:300]}")
    d = json.loads(out.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        sys.exit(f"No picture in {path}")
    try:
        a, b = v.get("avg_frame_rate", "30/1").split("/")
        fps = float(a) / float(b)
    except (ValueError, ZeroDivisionError):
        fps = 30.0
    return {"seconds": round(float(d.get("format", {}).get("duration") or 0), 3), "fps": round(fps, 3),
            "has_sound": any(s.get("codec_type") == "audio" for s in d.get("streams", [])),
            "transfer": v.get("color_transfer") or ""}


def shown_size(path, w):
    """The size ffmpeg really gives at width w (it turns rotated phone video the right way up)."""
    out = subprocess.run([FF, "-v", "error", "-i", str(path), "-map", "0:v:0", "-vf", f"scale={w}:-2",
                          "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    if out.returncode or not out.stdout:
        sys.exit(f"Can't decode {path}: {out.stderr.decode(errors='replace').strip()[:300]}")
    return Image.open(io.BytesIO(out.stdout)).size


def frames(path, fps, w, h):
    cmd = [FF, "-v", "error", "-i", str(path), "-map", "0:v:0", "-vf", f"fps={fps},scale={w}:{h}:flags=area",
           "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n = w * h * 3
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.wait()


def one_frame(path, t, w=BIG_W):
    """One frame of a video at t seconds, or a picture, as floats 0..1."""
    if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".heic"):
        im = Image.open(path).convert("RGB")
        im.thumbnail((w * 2, w * 4))
        return np.asarray(im, float) / 255
    out = subprocess.run([FF, "-v", "error", "-ss", f"{t or 0:.3f}", "-i", str(path), "-map", "0:v:0",
                          "-vf", f"scale={w}:-2:flags=area", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
                         capture_output=True)
    if out.returncode or not out.stdout:
        sys.exit(f"No frame at {t} s in {path}")
    return np.asarray(Image.open(io.BytesIO(out.stdout)).convert("RGB"), float) / 255


# ---------------------------------------------------------------- finding the cuts

def features(path, fps, w, h):
    """Per frame: 4x4 blocks of brightness histograms, a colour histogram, the mean brightness, a tiny picture."""
    bh, ch, ym, tiny = [], [], [], []
    gh = gw = 4
    hh, ww = h // gh * gh, w // gw * gw
    for fr in frames(path, fps, w, h):
        y = fr @ LUMA
        blocks = y[:hh, :ww].reshape(gh, hh // gh, gw, ww // gw).transpose(0, 2, 1, 3).reshape(gh * gw, -1)
        bins = np.minimum((blocks / 32).astype(int), 7)
        b = np.stack([np.bincount(r, minlength=8) for r in bins]).astype(np.float32)
        bh.append((b / b.sum(1, keepdims=True)).ravel())
        c = np.concatenate([np.bincount(fr[..., k].ravel() >> 4, minlength=16) for k in range(3)]).astype(np.float32)
        ch.append(c / (h * w))
        ym.append(y.mean() / 255)
        th, tw = h // 3 * 3, w // 3 * 3
        tiny.append(y[:th, :tw].reshape(th // 3, 3, tw // 3, 3).mean((1, 3)).astype(np.float32) / 255)
    if not bh:
        sys.exit("No frames decoded")
    return np.array(bh), np.array(ch), np.array(ym), np.array(tiny)


def dist(bh, ch, i, j):
    """How different two frames are, 0..1: (layout, colour)."""
    return float(np.abs(bh[i] - bh[j]).sum() / 32), float(np.abs(ch[i] - ch[j]).sum() / 6)


def find_boundaries(bh, ch, ym, tiny, fps):
    n = len(ym)
    bd = np.zeros(n)
    cd = np.zeros(n)
    bd[1:] = np.abs(bh[1:] - bh[:-1]).sum(1) / 32
    cd[1:] = np.abs(ch[1:] - ch[:-1]).sum(1) / 6
    s = 0.5 * bd + 0.5 * cd
    pd = np.zeros(n)
    pd[1:] = np.abs(tiny[1:] - tiny[:-1]).mean((1, 2))
    out = []

    # fades through black and flashes through white: the brightness dips (or peaks) and comes back
    taken = np.zeros(n, bool)
    reach = max(4, round(fps))
    for lo_is_black in (True, False):
        v = ym if lo_is_black else 1 - ym
        limit, edge = (0.05, 0.12) if lo_is_black else (0.07, 0.20)
        i = 1
        while i < n - 1:
            if v[i] < limit and not taken[i]:
                j = i
                while j + 1 < n and v[j + 1] < limit:
                    j += 1
                a = i
                while a > 0 and i - a < reach and v[a - 1] - v[a] > 0.008:
                    a -= 1
                b = j
                while b < n - 1 and b - j < reach and v[b + 1] - v[b] > 0.008:
                    b += 1
                brief = (j - i + 1) <= max(2, round(0.4 * fps))   # longer than that is a dark (or white) shot, not a fade
                if brief and a > 0 and b < n - 1 and v[a] > edge and v[b] > edge and not taken[a:b + 1].any():
                    quick = (b - a) <= 3
                    kind = ("fade through black" if lo_is_black else "flash or fade through white")
                    if quick:
                        kind = "black frame" if lo_is_black else "white flash"
                    out.append({"frame": (i + j + 1) // 2, "kind": kind, "sure": True, "seconds": round((b - a) / fps, 2),
                                "strength": round(float(1 - v[i:j + 1].min()), 3), "from_frame": a, "to_frame": b})
                    taken[a:b + 1] = True
                i = j + 1
            else:
                i += 1

    # hard cuts: one frame that changes far more than the frames around it
    last = -9
    for i in range(1, n):
        if s[i] < 0.10 or taken[i]:
            continue
        near = np.concatenate([s[max(1, i - 8):i], s[i + 1:i + 9]])
        base = float(np.median(near)) if len(near) else 0.0
        if s[i] < 3.5 * base + 0.04 or s[i] < s[max(1, i - 2):i + 3].max():
            continue
        if i - last < 2:
            continue
        last = i
        same_scene = cd[i] < 0.08
        out.append({"frame": i, "kind": "cut, same scene (jump cut or punch-in)" if same_scene else "cut",
                    "sure": bool(s[i] >= 0.22 and s[i] >= 6 * base + 0.06), "seconds": 0.0,
                    "strength": round(float(s[i]), 3)})
    cuts = np.array([b["frame"] for b in out if b["kind"].startswith("cut")], int)

    # blends: the picture changes over several frames with no single jump
    k = max(3, round(0.2 * fps))
    long = np.zeros(n)
    for i in range(k, n - k):
        a, b = dist(bh, ch, i - k, i + k)
        long[i] = 0.5 * a + 0.5 * b
    near_cut = taken.copy()
    for c in cuts:
        near_cut[max(0, c - k - 1):c + k + 1] = True
    i = k
    while i < n - k:
        if long[i] > 0.30 and not near_cut[i]:
            j = i
            while j < n - k and long[j] > 0.30 and not near_cut[j]:
                j += 1
            if j - i >= max(3, k // 2):
                mid = i + int(np.argmax(long[i:j]))
                a_i, b_i = max(0, i - k), min(n - 1, j - 1 + k)
                kind = blend_kind(tiny, ym, a_i, b_i)
                if not kind and (b_i - a_i) <= fps:
                    # the scene is different afterwards, it took a few frames of strong movement, and it isn't
                    # a mix of the two ends
                    calm = float(np.median(pd[1:])) if n > 2 else 0.0
                    if pd[i:j].max() > max(0.06, 4 * calm) and np.sort(pd[i:j])[-3:].mean() > max(0.05, 3 * calm):
                        kind = "slide, wipe, whip or a fast pan"
                maybe = kind.startswith("slide")
                prev = out[-1] if out else None
                if maybe and prev and prev.get("maybe") and a_i - prev["to_frame"] < fps * 0.5:
                    prev["to_frame"] = b_i                      # one long move, not three
                    prev["seconds"] = round((b_i - prev["from_frame"]) / fps, 2)
                elif kind:
                    out.append({"frame": mid, "kind": kind, "sure": False, "maybe": maybe,
                                "seconds": round((b_i - a_i) / fps, 2), "strength": round(float(long[mid]), 3),
                                "from_frame": a_i, "to_frame": b_i})
            i = j
        else:
            i += 1
    out.sort(key=lambda b: b["frame"])

    # a fast move (whip, zoom, shake) right before or after a cut
    edges = [0] + [b["frame"] for b in out if not b.get("maybe")] + [n]
    for b in out:
        if not b["kind"].startswith("cut"):
            continue
        c = b["frame"]
        prev_start = max(e for e in edges if e < c)
        next_end = min(e for e in edges if e > c)
        before, after = pd[max(prev_start + 1, c - 4):c], pd[c + 1:min(next_end, c + 5)]
        calm_b = float(np.median(pd[prev_start + 1:c])) if c - prev_start > 6 else 0.0
        calm_a = float(np.median(pd[c + 1:next_end])) if next_end - c > 6 else 0.0
        b["fast_move_before"] = bool(len(before) >= 3 and before.mean() > max(0.05, 3 * calm_b))
        b["fast_move_after"] = bool(len(after) >= 3 and after.mean() > max(0.05, 3 * calm_a))
    return out, pd


def blend_kind(tiny, ym, a, b):
    """A dissolve (the middle frame is a mix of both ends), or nothing (something moving)."""
    A, B, M = tiny[a].ravel(), tiny[b].ravel(), tiny[(a + b) // 2].ravel()
    spread = float(np.sqrt(((A - B) ** 2).mean()))
    if spread < 0.04:
        return ""
    X = np.stack([A, B, np.ones_like(A)], 1)
    coef, *_ = np.linalg.lstsq(X, M, rcond=None)
    resid = float(np.sqrt(((X @ coef - M) ** 2).mean()))
    if resid / spread < 0.35 and 0.15 < coef[0] < 0.85 and 0.15 < coef[1] < 0.85:
        return "dissolve"
    return ""


# ---------------------------------------------------------------- colour

def colour_numbers(rgb):
    y = rgb @ LUMA
    p1, p10, p50, p90, p99 = (float(v) for v in np.percentile(y, [1, 10, 50, 90, 99]))
    mx, mn = rgb.max(-1), rgb.min(-1)
    mid, sh, hi = (y > 0.25) & (y < 0.75), y < 0.2, y > 0.8

    def mean_of(mask):
        return rgb[mask].mean(0) if mask.sum() > 50 else None

    def tint(mask):
        m = mean_of(mask)
        if m is None:
            return None
        amount = float(m.max() - m.min())
        hue = colorsys.rgb_to_hsv(*[float(v) for v in m])[0] * 360
        return {"hue": round(hue), "name": hue_name(hue) if amount >= 0.02 else "neutral", "amount": round(amount, 3)}

    m = mean_of(mid)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    return {
        "black_point": round(p1, 3), "white_point": round(p99, 3), "middle": round(p50, 3),
        "contrast": round(p90 - p10, 3),
        "saturation": round(float(sat[mid].mean()) if mid.sum() > 50 else float(sat.mean()), 3),
        "warmth": round(float(m[0] - m[2]), 3) if m is not None else 0.0,
        "green_magenta": round(float(m[1] - (m[0] + m[2]) / 2), 3) if m is not None else 0.0,
        "shadows": tint(sh), "highlights": tint(hi),
        "crushed": round(float((y < 0.015).mean()), 4), "blown": round(float((mx > 0.985).mean()), 4),
    }


def hue_name(h):
    for top, name in ((15, "red"), (45, "orange"), (70, "yellow"), (160, "green"), (200, "teal"), (260, "blue"),
                      (330, "magenta"), (361, "red")):
        if h < top:
            return name
    return "red"


def reading(c):
    """A first read of the numbers in plain words. Thresholds are rough; look at the frames too."""
    out = []
    out.append("dark and moody" if c["middle"] < 0.30 else "bright and airy" if c["middle"] > 0.55 else "middle brightness")
    out.append("lifted, matte blacks" if c["black_point"] > 0.06 else "deep blacks" if c["black_point"] < 0.02 else "normal blacks")
    if c["blown"] > 0.02:
        out.append("some blown-out highlights")
    elif c["white_point"] < 0.90:
        out.append("soft, held-back highlights")
    out.append("high contrast" if c["contrast"] > 0.60 else "low contrast" if c["contrast"] < 0.40 else "medium contrast")
    out.append("rich colour" if c["saturation"] > 0.45 else "muted colour" if c["saturation"] < 0.25 else "natural colour")
    out.append("warm" if c["warmth"] > 0.08 else "cool" if c["warmth"] < -0.03 else "neutral warmth")
    for where in ("shadows", "highlights"):
        t = c.get(where)
        if t and t["name"] != "neutral" and t["amount"] >= 0.05:
            out.append(f"{t['name']} in the {where}")
    return out


def median_numbers(rows):
    keys = ["black_point", "white_point", "middle", "contrast", "saturation", "warmth", "green_magenta", "crushed", "blown"]
    out = {k: round(float(np.median([r[k] for r in rows])), 4) for k in keys}
    for where in ("shadows", "highlights"):
        ts = [r[where] for r in rows if r.get(where)]
        if not ts:
            out[where] = None
            continue
        ang = np.deg2rad([t["hue"] for t in ts])
        wts = np.array([t["amount"] for t in ts]) + 1e-6
        hue = float(np.rad2deg(np.arctan2((np.sin(ang) * wts).sum(), (np.cos(ang) * wts).sum())) % 360)
        amount = float(np.median([t["amount"] for t in ts]))
        out[where] = {"hue": round(hue), "name": hue_name(hue) if amount >= 0.02 else "neutral", "amount": round(amount, 3)}
    return out


def palette(pics, n=6):
    strip = np.concatenate([np.asarray(Image.fromarray((p * 255).astype(np.uint8)).resize((48, 48))) for p in pics], 1)
    q = Image.fromarray(strip).quantize(n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:n * 3]
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts)
    return [{"hex": "#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]), "share": round(c / total, 3)} for c, i in counts]


# ---------------------------------------------------------------- sheets

def font(n=14):
    for f in ("/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(f, n)
        except Exception:
            continue
    return ImageFont.load_default()


def clock(t):
    return f"{int(t // 60)}:{t % 60:04.1f}"


def thumb(arr, w):
    im = Image.fromarray(arr)
    return im.resize((w, round(im.height * w / im.width)))


def shot_sheets(shots, kept, out, per=48, cols=8, w=180):
    files = []
    for page, k in enumerate(range(0, len(shots), per), 1):
        part = shots[k:k + per]
        th = thumb(kept[part[0]["frame"]], w).height
        rows = -(-len(part) // cols)
        im = Image.new("RGB", (cols * (w + 8) + 8, rows * (th + 40) + 8), BG)
        d = ImageDraw.Draw(im)
        for i, s in enumerate(part):
            x, y = 8 + (i % cols) * (w + 8), 8 + (i // cols) * (th + 40)
            im.paste(thumb(kept[s["frame"]], w), (x, y))
            d.text((x, y + th + 3), f"#{s['n']}  {clock(s['start'])}", fill=INK, font=font(13))
            d.text((x, y + th + 20), f"{s['seconds']:.1f} s · in: {s['in']}"[:30], fill=DIM, font=font(11))
        f = out / f"shots-{page}.jpg"
        im.save(f, quality=88)
        files.append(f.name)
    return files


def cut_sheets(bounds, kept, out, fps, per=24, w=110):
    files = []
    for page, k in enumerate(range(0, len(bounds), per), 1):
        part = bounds[k:k + per]
        th = thumb(kept[part[0]["strip"][0]], w).height
        cols = max(len(b["strip"]) for b in part)
        im = Image.new("RGB", (190 + cols * (w + 4) + 8, len(part) * (th + 10) + 8), BG)
        d = ImageDraw.Draw(im)
        for r, b in enumerate(part):
            y = 8 + r * (th + 10)
            d.text((8, y + 2), f"{clock(b['frame'] / fps)}  {'inside' if b.get('maybe') else 'into'} #{b['into']}", fill=INK, font=font(13))
            d.text((8, y + 22), ("maybe a slide, wipe or whip" if b.get("maybe") else b["kind"])[:30], fill=ACC if not b["sure"] else INK, font=font(11))
            notes = [t for t, on in (("fast move before", b.get("fast_move_before")), ("fast move after", b.get("fast_move_after")),
                                     ("or only movement: look" if b.get("maybe") else "check this one", not b["sure"])) if on]
            for q, t in enumerate(notes):
                d.text((8, y + 38 + q * 14), t, fill=DIM, font=font(11))
            for c, fi in enumerate(b["strip"]):
                x = 190 + c * (w + 4)
                im.paste(thumb(kept[fi], w), (x, y))
                if fi == b["frame"]:
                    d.rectangle([x, y, x + w - 1, y + th - 1], outline=ACC, width=2)
        f = out / f"cuts-{page}.jpg"
        im.save(f, quality=86)
        files.append(f.name)
    return files


def waveform(rgb, h=220):
    """A brightness waveform: across = across the frame, up = brighter. Red lines at black and white."""
    y = rgb @ LUMA
    hh, ww = y.shape
    cols = min(ww, 360)
    xs = np.arange(ww) * cols // ww
    bins = np.clip((y * (h - 1)).astype(int), 0, h - 1)
    acc = np.zeros((h, cols))
    np.add.at(acc, (bins.ravel(), np.broadcast_to(xs, (hh, ww)).ravel()), 1)
    acc = np.log1p(acc) / max(1e-6, np.log1p(acc).max())
    img = np.zeros((h, cols, 3))
    img[:] = (0.09, 0.09, 0.1)
    img += acc[..., None] * np.array([0.55, 0.95, 0.6])
    im = Image.fromarray((np.clip(img[::-1], 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    for lvl in (0, 0.25, 0.5, 0.75, 1.0):
        yy = int((1 - lvl) * (h - 1))
        d.line([(0, yy), (cols, yy)], fill=(70, 70, 76) if 0 < lvl < 1 else (150, 60, 50))
    return im


def vectorscope(rgb, size=220):
    """Where the colours sit (BT.709 Cb/Cr): the centre is grey, further out is stronger colour. The orange line
    is where skin tones fall."""
    m = np.array([[-0.1146, -0.3854, 0.5], [0.5, -0.4542, -0.0458]])
    cbcr = rgb.reshape(-1, 3) @ m.T
    px = ((cbcr[:, 0] * 1.6 + 0.5) * (size - 1)).astype(int)
    py = ((0.5 - cbcr[:, 1] * 1.6) * (size - 1)).astype(int)
    ok = (px >= 0) & (px < size) & (py >= 0) & (py < size)
    acc = np.zeros((size, size))
    np.add.at(acc, (py[ok], px[ok]), 1)
    acc = np.log1p(acc) / max(1e-6, np.log1p(acc).max())
    img = np.zeros((size, size, 3))
    img[:] = (0.09, 0.09, 0.1)
    img += acc[..., None] * np.array([0.95, 0.9, 0.75])
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    c = size // 2
    d.ellipse([c - size * 0.4, c - size * 0.4, c + size * 0.4, c + size * 0.4], outline=(70, 70, 76))
    skin = np.array([0.87, 0.65, 0.52]) @ m.T
    ang = np.arctan2(skin[1], skin[0])
    d.line([(c, c), (c + np.cos(ang) * size * 0.45, c - np.sin(ang) * size * 0.45)], fill=(200, 120, 80))
    for col, lab in (((1, 0, 0), "R"), ((1, 1, 0), "Yl"), ((0, 1, 0), "G"), ((0, 1, 1), "Cy"), ((0, 0, 1), "B"),
                     ((1, 0, 1), "Mg")):
        v = np.array(col, float) @ m.T * 0.75
        d.text((c + v[0] * 1.6 * size - 6, c - v[1] * 1.6 * size - 6), lab, fill=(120, 120, 128))
    return im


def colour_sheet(samples, summary, pal, words, out, title):
    w = 200
    cols = len(samples)
    th = thumb((samples[0][1] * 255).astype(np.uint8), w).height
    im = Image.new("RGB", (max(cols * (w + 8) + 8, 900), th + 150 + 236), BG)
    d = ImageDraw.Draw(im)
    for i, (label, rgb) in enumerate(samples):
        x = 8 + i * (w + 8)
        im.paste(thumb((rgb * 255).astype(np.uint8), w), (x, 8))
        d.text((x, th + 10), label, fill=DIM, font=font(11))
        im.paste(waveform(rgb, h=110).resize((w, 110)), (x, th + 28))
    y0 = th + 150
    allpix = np.concatenate([rgb.reshape(-1, 3)[::7] for _, rgb in samples])
    im.paste(vectorscope(allpix.reshape(1, -1, 3), size=220), (8, y0))
    x = 244
    for p in pal:
        sw = max(18, round(p["share"] * 420))
        d.rectangle([x, y0, x + sw, y0 + 46], fill=p["hex"])
        d.text((x + 2, y0 + 50), p["hex"], fill=DIM, font=font(10))
        x += sw + 4
    lines = [title, "First read: " + ", ".join(words),
             f"Blacks {summary['black_point']:.2f}   middle {summary['middle']:.2f}   whites {summary['white_point']:.2f}   "
             f"contrast {summary['contrast']:.2f}   colour {summary['saturation']:.2f}   warmth {summary['warmth']:+.2f}   "
             f"green/magenta {summary['green_magenta']:+.2f}",
             "Shadows: " + tint_words(summary["shadows"]) + "   Highlights: " + tint_words(summary["highlights"]) +
             f"   crushed {summary['crushed'] * 100:.1f}%   blown {summary['blown'] * 100:.1f}%",
             "This is what's on screen: scene, light, camera and grade together. Text and graphics count too."]
    for i, t in enumerate(lines):
        d.text((244, y0 + 74 + i * 22), t, fill=INK if i < 2 else DIM, font=font(14 if i < 2 else 12))
    f = out / "colour.jpg"
    im.save(f, quality=90)
    return f.name


def tint_words(t):
    return "not enough to read" if not t else f"{t['name']} ({t['amount']:.2f})"


# ---------------------------------------------------------------- commands

def cmd_measure(a):
    src = Path(a.video).expanduser().resolve()
    if not src.is_file():
        sys.exit(f"Not found: {src}")
    rid = a.id or src.stem
    out = Path(a.out).expanduser() if a.out else HERE / "work" / rid
    out.mkdir(parents=True, exist_ok=True)
    info = probe(src)
    if info["transfer"] in ("arib-std-b67", "smpte2084"):
        print("Note: this file is HDR. The colour numbers are read without converting it, so treat them as rough.")
    fps = min(float(a.fps), info["fps"] or 30.0)
    sw, sh = shown_size(src, SMALL_W)
    bw, bh_ = shown_size(src, BIG_W)
    info["shape"] = "tall (9:16)" if bh_ > bw * 1.5 else "wide (16:9)" if bw > bh_ * 1.5 else \
        "square-ish" if abs(bw - bh_) < bw * 0.15 else "other"

    bh, ch, ym, tiny = features(src, fps, sw, sh)
    n = len(ym)
    bounds, pd = find_boundaries(bh, ch, ym, tiny, fps)

    # shots
    # a "slide, wipe, whip or a fast pan" is only a maybe: it could be the camera or a hand moving inside one
    # shot, so it never splits a shot or counts in the pacing until someone has looked at it on the cuts sheet
    real = [b for b in bounds if not b.get("maybe")]
    edges = [0] + [b["frame"] for b in real] + [n]
    shots = []
    for i in range(len(edges) - 1):
        s, e = edges[i], edges[i + 1]
        shots.append({"n": i + 1, "start": round(s / fps, 2), "end": round(e / fps, 2), "seconds": round((e - s) / fps, 2),
                      "frame": (s + e) // 2, "in": "start" if i == 0 else real[i - 1]["kind"],
                      "movement": round(float(np.median(pd[s + 1:e])) if e - s > 2 else 0.0, 4)})
    for b in bounds:
        b["into"] = next((s["n"] for s in shots if round(s["start"] * fps) >= b["frame"]), len(shots)) if not b.get("maybe") \
            else next((s["n"] for s in shots if s["start"] * fps <= b["frame"] < s["end"] * fps), len(shots))
        if b["kind"].startswith("cut"):
            b["strip"] = [f for f in range(b["frame"] - 3, b["frame"] + 3) if 0 <= f < n]
        else:
            lo, hi = b.get("from_frame", b["frame"] - 4), b.get("to_frame", b["frame"] + 4)
            b["strip"] = sorted({int(round(v)) for v in np.linspace(max(0, lo), min(n - 1, hi), 6)} | {b["frame"]})

    # second pass: keep the frames the sheets and the colour numbers need
    want = {s["frame"] for s in shots} | {f for b in bounds for f in b["strip"]}
    kept = {}
    for i, fr in enumerate(frames(src, fps, bw, bh_)):
        if i in want:
            kept[i] = fr.copy()
    for s in shots:
        if s["frame"] not in kept:
            s["frame"] = min(kept, key=lambda k: abs(k - s["frame"]))
    for b in bounds:
        b["strip"] = [f for f in b["strip"] if f in kept]

    # colour: every shot that lasts, read at its middle
    lasting = [s for s in shots if s["seconds"] >= 0.25] or shots
    for s in lasting:
        s["colour"] = colour_numbers(kept[s["frame"]].astype(float) / 255)
    summary = median_numbers([s["colour"] for s in lasting])
    words = reading(summary)
    spread = sorted(lasting, key=lambda s: -s["seconds"])[:8]
    spread.sort(key=lambda s: s["n"])
    samples = [(f"#{s['n']}  {clock(s['start'])}", kept[s["frame"]].astype(float) / 255) for s in spread]
    pal = palette([kept[s["frame"]].astype(float) / 255 for s in lasting])

    # pacing
    lens = np.array([s["seconds"] for s in shots])
    dur = n / fps
    thirds = []
    for k in range(3):
        lo, hi = dur * k / 3, dur * (k + 1) / 3
        part = [s["seconds"] for s in shots if lo <= (s["start"] + s["end"]) / 2 < hi]
        thirds.append(round(float(np.median(part)), 2) if part else None)
    kinds = {}
    for b in real:
        kinds[b["kind"]] = kinds.get(b["kind"], 0) + 1
    maybes = [b for b in bounds if b.get("maybe")]
    pacing = {"shots": len(shots), "median_seconds": round(float(np.median(lens)), 2), "mean_seconds": round(float(lens.mean()), 2),
              "shortest_seconds": round(float(lens.min()), 2), "longest_seconds": round(float(lens.max()), 2),
              "cuts_per_10_seconds": round(len(real) / max(dur, 0.1) * 10, 1),
              "median_by_third": thirds, "shots_in_first_3_seconds": sum(1 for s in shots if s["start"] < 3.0),
              "first_shot_seconds": shots[0]["seconds"]}

    sheets = {"shots": shot_sheets(shots, kept, out), "cuts": cut_sheets(bounds, kept, out, fps) if bounds else [],
              "colour": colour_sheet(samples, summary, pal, words, out, f"{rid}: colour as it ends up on screen")}
    audio = ""
    if info["has_sound"]:
        r = subprocess.run([FF, "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "2", "-ar", "48000", str(out / "audio.wav")])
        audio = "audio.wav" if r.returncode == 0 else ""

    for s in shots:
        s["frame_time"] = round(s.pop("frame") / fps, 2)
    for b in bounds:
        b["at"] = round(b.pop("frame") / fps, 2)
        b.pop("strip", None), b.pop("from_frame", None), b.pop("to_frame", None)
    data = {"about": "A measured breakdown of a reference video (classroom/breakdown.py). Cuts and blends are first guesses: "
                     "check the cuts sheets. Colour is what's on screen (scene, light, camera, grade, text), not slider settings.",
            "id": rid, "source": str(src), "made": datetime.now().isoformat(timespec="seconds"), "read_at_fps": fps,
            "video": info, "pacing": pacing,
            "transitions": {"count": len(real), "kinds": kinds, "unsure": sum(1 for b in real if not b["sure"]),
                            "maybe_moves": len(maybes),
                            "about_maybes": "A 'maybe' is a short burst of movement that ends on a different picture: a slide, "
                                            "wipe or whip between shots, or just the camera or a hand moving inside one shot. "
                                            "It isn't counted as a change until it has been looked at on the cuts sheet.",
                            "list": bounds},
            "colour": {"summary": summary, "first_read": words, "palette": pal},
            "shots": shots, "sheets": sheets, "audio": audio}
    (out / "breakdown.json").write_text(json.dumps(data, indent=1) + "\n")

    print(f"{rid}: {dur:.1f} s, {info['shape']}, {len(shots)} shots")
    print(f"Pacing: a shot lasts {pacing['median_seconds']} s in the middle of the range (shortest {pacing['shortest_seconds']}, "
          f"longest {pacing['longest_seconds']}); {pacing['cuts_per_10_seconds']} changes every 10 s; "
          f"by third {thirds}; {pacing['shots_in_first_3_seconds']} shots in the first 3 s")
    print("Transitions: " + (", ".join(f"{v} x {k}" for k, v in sorted(kinds.items(), key=lambda x: -x[1])) or "none found") +
          (f" ({data['transitions']['unsure']} to check on the cuts sheet)" if real else "") +
          (f"; plus {len(maybes)} bursts of movement that may be a slide, wipe or whip (or just the camera moving): look at them" if maybes else ""))
    print("Colour, first read: " + ", ".join(words))
    print(f"Sheets and numbers: {out}")


def cmd_colour(a):
    rows = []
    for item in a.frames:
        t = None
        if "@" in item:
            p, q = item.rsplit("@", 1)
            try:
                t, item = float(q), p
            except ValueError:
                pass
        path = Path(item).expanduser()
        if not path.is_file():
            sys.exit(f"Not found: {path}")
        c = colour_numbers(one_frame(path, t))
        rows.append((f"{path.name}{'' if t is None else f' @ {t:g} s'}", c))
    keys = [("black_point", "blacks"), ("middle", "middle"), ("white_point", "whites"), ("contrast", "contrast"),
            ("saturation", "colour"), ("warmth", "warmth"), ("green_magenta", "grn/mag")]
    print(f"{'':44}" + "".join(f"{lab:>9}" for _, lab in keys) + "   shadows / highlights")
    for name, c in rows:
        print(f"{name[:43]:44}" + "".join(f"{c[k]:>9.3f}" for k, _ in keys) +
              f"   {tint_words(c['shadows'])} / {tint_words(c['highlights'])}")
        print(f"{'':44}{', '.join(reading(c))}")


def main():
    ap = argparse.ArgumentParser(description="Measure a reference video for its parts", epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("measure")
    p.add_argument("video")
    p.add_argument("--id", help="the reel's classroom card name (the work folder is named after it)")
    p.add_argument("--out", help="where to put the sheets (default classroom/work/<id>)")
    p.add_argument("--fps", default=30, help="frames a second to read at (default 30, or the file's if lower)")
    p.set_defaults(fn=cmd_measure)
    p = sub.add_parser("colour")
    p.add_argument("frames", nargs="+", help="a video with @seconds, or a picture")
    p.set_defaults(fn=cmd_colour)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
