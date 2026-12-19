#!/opt/homebrew/bin/python3.14
"""Auto balance: any saved look, with each stretch of each clip white-balanced from its own neutral surfaces and
exposed to a common middle (2026-12-18).

A fixed LUT can't fix mixed light: window daylight on one side, fluorescent panels on the other, and two cameras
seeing them differently. This was first built for one such shoot, where it worked; it takes any saved look, so every
builder can use it. Per 20 s stretch of a clip it solves:
  1. temperature and tint, so neutral surfaces (stainless counters, white cups, walls, ceilings) come out neutral with
     a slight daylight warmth; skin and food are never used to judge colour. Only 60% of the shift is kept, because a
     full correction made skin cool and ruddy under mixed light (checked by eye);
  2. exposure nudged toward a common middle grey, so cuts between cameras and rooms don't jump;
  3. saturation pulled down only where the camera went loud.
Shots inside one 20 s stretch share a balance, so cuts between nearby moments of one clip don't change colour.

For builders (the output is Rec.709 yuv420p: tag it bt709):
    sys.path.insert(0, "<kit>/grade"); import auto
    vf = auto.filter_at(clip, t, look="clean-natural")     # the stretch the shot starting at t falls in
    vf = auto.filter_for(clip, a, b, look=...)              # judged on a..b
    styles/hands-on/build_reel.py: "grade": "auto:<look>" on a source, or as the spec's grade
inp: the camera conversion, detected from the file when left out. A 10-bit DJI file can be D-Log M or 10-bit Normal
and nothing in the file says which (both are tagged bt709, and their pictures overlap too): pass inp="rec709" or
"dlogm" for that shoot rather than trusting the guess.

    python3 -I grade/auto.py sheet CLIP@t [CLIP@t ...] [--look NAME] [--input rec709] [--out sheet.jpg]
        before / after sheet with the settings each stretch got
"""
import json, os, sys, threading
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine as E  # noqa: E402

sys.path.insert(0, str(HERE.parent / "library"))
import homes as H  # noqa: E402
CACHE = E.CACHE / "auto_cache.json"
_lock = threading.Lock()

# What a neutral surface should read after the grade (display signal, 0-1): a hair warm, like daylight.
WANT_RG = 0.006      # red minus green on neutrals (a hair magenta of green: no fluorescent green)
WANT_YB = 0.028      # (red+green)/2 minus blue on neutrals: warm-white walls stay warm-white (0.014 read cold)
WANT_MID = 0.47      # median brightness
DAMP = 0.6
COLOUR_CAP = 0.150   # mean chroma above this gets its saturation pulled back
J = np.array([[0.00070, 0.00115],    # d(rg)/d(temperature), d(rg)/d(tint), measured on the engine
              [0.00104, -0.00058]])  # d(yb)/d(temperature), d(yb)/d(tint)


def drive(p):
    """A path inside the content folder, or a full path."""
    return H.abspath(p)


def base_settings(look):
    return E.clean_settings(E.load_look(look)["settings"])


def _small(a, n=160):
    h, w = a.shape[:2]
    sy, sx = max(1, h // n), max(1, w // n)
    return a[::sy, ::sx].reshape(-1, 3)


def _frames(clip, start, end, inp, info, k=5):
    ts = np.linspace(start + 0.15 * (end - start), end - 0.15 * (end - start), k) if end - start > 0.6 else [start]
    out = []
    for t in ts:
        f = E.frame(clip, float(t), 320, info, inp).astype(np.float64) / 65535.0
        out.append(E.to_normal(inp, _small(f)))
    return np.concatenate(out)


def _neutral(rgb, loose):
    y = rgb @ E.LUMA
    ch = rgb.max(-1) - rgb.min(-1)
    m = (ch < (0.16 if loose else 0.09)) & (y > 0.18) & (y < 0.92)
    return m if m.sum() >= 120 else None


def solve(clip, start, end, look, inp=None):
    info = E.probe(clip)
    d = E.detect(clip, info)
    inp, camera = inp or d["input"], d["camera"]
    base = _frames(clip, start, end, inp, info)
    s = base_settings(look)
    # white balance: a first pass with a loose idea of "neutral" so a strong cast still counts
    for loose in (True, False, False, False):
        g = E.look(base, s)
        m = _neutral(g, loose)
        if m is None:
            break
        n = g[m]
        rg = float((n[:, 0] - n[:, 1]).mean())
        yb = float(((n[:, 0] + n[:, 1]) / 2 - n[:, 2]).mean())
        dd = np.linalg.solve(J, np.array([WANT_RG - rg, WANT_YB - yb]))
        s["temperature"] = float(np.clip(s["temperature"] + dd[0], -22, 38))
        s["tint"] = float(np.clip(s["tint"] + dd[1], -20, 20))
    b0 = base_settings(look)
    for k in ("temperature", "tint"):
        s[k] = b0[k] + DAMP * (s[k] - b0[k])
    g = E.look(base, s)
    mid = float(np.median(g @ E.LUMA))
    if mid > 0.05:
        s["exposure"] = float(np.clip(s["exposure"] + np.log2(WANT_MID / mid) * 0.6, -0.45, 0.5))
    g = E.look(base, s)
    col = float((g.max(-1) - g.min(-1)).mean())
    if col > COLOUR_CAP:
        s["saturation"] = float(np.clip(s["saturation"] + (COLOUR_CAP / col - 1) * 100, -30, 0))
    s = {k: (round(v, 2) if k == "exposure" else round(v, 1)) if isinstance(v, float) else v for k, v in s.items()}
    return dict(input=inp, camera=camera, settings=s)


def settings_for(clip, start, end, look="clean-natural", inp=None, cache=None):
    """The balanced settings for clip over start..end (cached; cache: a json file, default in the grade cache)."""
    clip, cache = str(clip), Path(cache or CACHE)
    st = Path(clip).stat()
    k = (f"{Path(clip).name}|{st.st_size}|{start:.2f}|{end:.2f}|{inp or 'auto'}|"
         f"{json.dumps(E.load_look(look)['settings'], sort_keys=True)}")
    with _lock:
        c = json.loads(cache.read_text()) if cache.exists() else {}
    if k in c:
        return c[k]
    r = solve(clip, float(start), float(end), look, inp)
    with _lock:
        c = json.loads(cache.read_text()) if cache.exists() else {}
        c[k] = r
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(c, indent=1))
        os.replace(tmp, cache)
    return r


def scene(t, step=20.0):
    """The 20 s stretch of a clip a moment falls in."""
    a = float(np.floor(t / step) * step)
    return a, a + step


def filter_for(clip, start, end, look="clean-natural", inp=None, ten_bit=False, cache=None):
    r = settings_for(clip, start, end, look, inp, cache)
    return E.ffmpeg_filter(E.lut_file(r["settings"], r["input"], None, r["camera"]), E.probe(clip), r["input"], ten_bit)


def filter_at(clip, t, look="clean-natural", inp=None, ten_bit=False, cache=None):
    """The filter for a shot that starts at t, judged on its 20 s stretch (use this in builders)."""
    a, b = scene(t)
    return filter_for(clip, a, min(b, float(E.probe(clip)["duration"])), look, inp, ten_bit, cache)


def sheet(specs, out, look="clean-natural", inp=None, cache=None):
    import math
    from PIL import Image, ImageDraw
    rows = []
    for sp in specs:
        clip, t = sp.rsplit("@", 1)
        t, clip = float(t), str(drive(clip))
        r = settings_for(clip, max(0, t - 1.5), t + 1.5, look, inp, cache)
        f = E.frame(clip, t, 300, E.probe(clip), r["input"]).astype(np.float64) / 65535.0
        h, w = f.shape[:2]
        before = E.to_normal(r["input"], f.reshape(-1, 3))
        ims = [Image.fromarray((np.clip(a.reshape(h, w, 3), 0, 1) * 255).astype(np.uint8))
               for a in (before, E.look(before, r["settings"]))]
        row = Image.new("RGB", (w * 2 + 10, h + 30), (244, 243, 234))
        row.paste(ims[0], (0, 30)); row.paste(ims[1], (w + 10, 30))
        s = r["settings"]
        ImageDraw.Draw(row).text((4, 4), f"{Path(clip).name[:26]} @{t:g}  temp {s['temperature']:+.0f} tint "
                                 f"{s['tint']:+.0f} exp {s['exposure']:+.2f} sat {s['saturation']:+.0f}", fill=(0, 0, 0))
        rows.append(row)
    W, Hh, cols = max(r.width for r in rows), max(r.height for r in rows), 3
    S = Image.new("RGB", (W * cols, Hh * math.ceil(len(rows) / cols)), (244, 243, 234))
    for i, r in enumerate(rows):
        S.paste(r, ((i % cols) * W, (i // cols) * Hh))
    S.save(out, quality=88)
    print(out)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["sheet"]:
        opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
        sheet([x for x in a if "@" in x], opt("--out", "auto-sheet.jpg"), opt("--look", "clean-natural"), opt("--input"))
    else:
        print(__doc__)
