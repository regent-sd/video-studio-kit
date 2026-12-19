"""Video Studio colour grading engine.

One piece of maths turns a set of grade settings into a 3D LUT (.cube). Everything else uses that same LUT, so
what the owner sees on the Grade page is what ffmpeg renders and what Premiere or CapCut apply:

    camera conversion  ->  look  ->  LUT
    (D-Log M, HDR, Apple Log or normal colour to normal colour; then the creative look on top)

- The Grade page (grade/page.html, served by grade/serve.py at /grade) asks for the LUT on every slider move and
  applies it to the frame on the graphics chip.
- grade.py (Claude's command) renders before/after sheets and charts with the same LUT, and saves looks.
- Builders use a saved look by name: look_filter(name, clip) gives the ffmpeg filter chain.

Saved looks live in grade/looks/<slug>/ as look.json plus ready-made .cube files, one for each kind of footage
(made from look.json, so they stay out of git). Frames and renders never go in the kit (they show people):
frames are cached in grade_cache_dir, renders go to grade_renders_dir (studio.json).

Settings (studio.json, all optional):
  grade_cameras      the cameras trims belong to, and how a clip's camera is recognised (DEFAULT_CAMERAS below)
  grade_luts_dir     where the camera conversion LUTs are (default grade/inputs; see grade/inputs/README.md)
  grade_renders_dir  where graded copies go (default ~/Movies/Video Studio Grades)
  grade_cache_dir    frames, LUTs and preview sheets (default ~/.cache/video-review/grade)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
sys.path.insert(0, str(KIT / "lib"))
try:
    import studio_config as sc  # noqa: E402
except Exception:  # the engine still works on its own, with the defaults
    sc = None


def _setting(key, default=None):
    try:
        v = sc.get(key, default) if sc else default
    except Exception:
        v = default
    return default if v in (None, "", {}, []) else v


def _dir(key, default):
    return Path(os.path.expandvars(os.path.expanduser(str(_setting(key, default)))))


INPUTS_DIR = _dir("grade_luts_dir", str(HERE / "inputs"))
LOOKS_DIR = HERE / "looks"
CACHE = _dir("grade_cache_dir", "~/.cache/video-review/grade")
RENDERS = _dir("grade_renders_dir", "~/Movies/Video Studio Grades")
N = 33  # LUT size: 33 points per side, the size every editor reads
ENGINE_VERSION = 4  # bump when the maths changes, so cached LUTs are made again
OWNER = "owner"  # made_by for looks the owner saves; Claude's are "Claude"

# ---------------------------------------------------------------- controls

# key, label, group, min, max, step, default, help
CONTROLS = [
    ("exposure", "Exposure", "Light", -3.0, 3.0, 0.05, 0.0, "Overall brightness, in stops"),
    ("contrast", "Contrast", "Light", -100, 100, 1, 0, "Darker darks and brighter brights, around the middle"),
    ("highlights", "Highlights", "Light", -100, 100, 1, 0, "The bright parts; pull down to save a sky or a window"),
    ("shadows", "Shadows", "Light", -100, 100, 1, 0, "The dark parts; push up to see into them"),
    ("whites", "Whites", "Light", -100, 100, 1, 0, "The very brightest point"),
    ("blacks", "Blacks", "Light", -100, 100, 1, 0, "The very darkest point"),
    ("temperature", "Warmth", "Colour", -100, 100, 1, 0, "Cooler (blue) or warmer (amber)"),
    ("tint", "Tint", "Colour", -100, 100, 1, 0, "Greener or more magenta"),
    ("vibrance", "Vibrance", "Colour", -100, 100, 1, 0, "Saturation that leaves skin and already-strong colours alone"),
    ("saturation", "Saturation", "Colour", -100, 100, 1, 0, "All colour, evenly"),
    ("shadow_hue", "Shadow colour", "Toning", 0, 360, 1, 205, "The colour added to the shadows"),
    ("shadow_tint", "Shadow amount", "Toning", 0, 100, 1, 0, "How much of it"),
    ("highlight_hue", "Highlight colour", "Toning", 0, 360, 1, 38, "The colour added to the highlights"),
    ("highlight_tint", "Highlight amount", "Toning", 0, 100, 1, 0, "How much of it"),
    ("fade", "Fade", "Toning", 0, 100, 1, 0, "Lifts the blacks for a soft, matte, filmic look"),
    ("strength", "Strength", "Mix", 0, 100, 1, 100, "How much of the whole look to use"),
]
SPEC = {c[0]: dict(label=c[1], group=c[2], min=c[3], max=c[4], step=c[5], default=c[6], help=c[7]) for c in CONTROLS}
DEFAULTS = {k: v["default"] for k, v in SPEC.items()}
# A camera trim nudges the look for one camera (the glasses run cooler, say) without changing it for the others.
# Only these controls can be trimmed; they add to the look's values.
TRIM_KEYS = ("exposure", "contrast", "highlights", "shadows", "whites", "blacks",
             "temperature", "tint", "vibrance", "saturation")


def clean_settings(d=None, partial=False):
    """Known keys only, numbers clamped to their range. partial=True keeps only the keys given."""
    out = {} if partial else dict(DEFAULTS)
    for k, v in (d or {}).items():
        if k not in SPEC:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if not np.isfinite(v):
            continue
        s = SPEC[k]
        out[k] = round(min(s["max"], max(s["min"], v)), 3)
    return out


def clean_trims(t=None):
    out = {}
    for cam, d in (t or {}).items():
        if cam in CAMERAS and isinstance(d, dict):
            c = {k: v for k, v in clean_settings({k: d[k] for k in d if k in TRIM_KEYS}, partial=True).items() if v}
            if c:
                out[cam] = c
    return out


def effective(settings, trims, camera=None):
    """The look's settings with that camera's trim added."""
    s = clean_settings(settings)
    for k, v in ((trims or {}).get(camera) or {}).items():
        if k in TRIM_KEYS:
            s[k] = s[k] + v
    return clean_settings(s)


# ---------------------------------------------------------------- cameras and conversions

INPUTS = {
    "rec709": dict(label="Normal colour", cameras="Most cameras and phones in their normal colour mode",
                   matrix="bt709"),
    # HLG files read as-is look flat and washed out; converted, they look like normal-colour clips.
    "hlg": dict(label="HDR (HLG)", cameras="iPhone HDR video, glasses or action cameras that record HLG",
                matrix="bt2020"),
    "dlogm": dict(label="D-Log M", cameras="DJI cameras in D-Log M (Osmo Pocket 3 and others)", matrix="bt709",
                  cube="DJI Osmo Pocket 3 D-Log M to Rec.709 V1.cube", match=r"d[\W_]*log[\W_]*m(?![a-z])"),
    "applelog": dict(label="Apple Log", cameras="iPhone Pro models in Apple Log", matrix="bt2020",
                     cube="AppleLogToRec709-v1.0.cube", match=r"apple[\W_]*log(?![\W_]*2)"),
}

# Which camera filmed a clip: trims belong to a camera. studio.json "grade_cameras" adds to or changes these.
#   label    shown on the page and in the .cube file names
#   folders  camera folder names that mean this camera (Footage/<year>/<day>/<folder>, or an older kit's Raw/<folder>; any case)
#   makers   words in the file name or its make / model / encoder tags (any case)
#   log      the log format it records when set to log ("dlogm", "applelog"): a 10-bit clip from it that isn't
#            marked HDR is guessed to be that log, and each look gets a .cube for it
DEFAULT_CAMERAS = {
    "camera": dict(label="Main camera", folders=["Camera", "Osmo", "DJI"], makers=["DJI"], log="dlogm"),
    "pov": dict(label="Glasses or POV camera", folders=["POV", "Glasses"], makers=["META"]),
    "phone": dict(label="Phone", folders=["Phone", "iPhone"], makers=["APPLE", "IPHONE"], log="applelog"),
}


def _cameras():
    raw = _setting("grade_cameras", None)
    out = {k: dict(v) for k, v in DEFAULT_CAMERAS.items()}
    if isinstance(raw, dict):
        for k, v in raw.items():
            k = re.sub(r"[^a-z0-9_]+", "", str(k).lower())[:20]
            if not k or k == "other" or not isinstance(v, dict):
                continue
            out[k] = {**out.get(k, {}), **{a: b for a, b in v.items() if not str(a).startswith("_")}}
    for k, v in out.items():
        v["label"] = re.sub(r"[/\\:]+", " ", str(v.get("label") or k)).strip()[:40] or k
        v["folders"] = [str(x).lower() for x in (v.get("folders") or [])]
        v["makers"] = [str(x).upper() for x in (v.get("makers") or [])]
        if v.get("log") not in ("dlogm", "applelog"):
            v["log"] = None
    out["other"] = dict(label="Other camera", folders=[], makers=[], log=None)
    return out


CAMERA_RULES = _cameras()
CAMERAS = {k: v["label"] for k, v in CAMERA_RULES.items()}


def _exports():
    """The .cube files saved with a look: (name, conversion, camera trim, only when that camera has a trim).
    Premiere and CapCut convert HDR files themselves, so HDR clips take the normal-colour file there."""
    out = [("normal colour", "rec709", None, False)]
    for cam, r in CAMERA_RULES.items():
        if r["log"]:
            out.append((f"{r['label']} {INPUTS[r['log']]['label']}", r["log"], cam, False))
    for cam, r in CAMERA_RULES.items():
        if cam != "other":
            out.append((f"{r['label']} normal colour", "rec709", cam, True))
    return out


EXPORTS = _exports()

M2020_TO_709 = np.array([[1.6605, -0.5876, -0.0728],
                         [-0.1246, 1.1329, -0.0083],
                         [-0.0182, -0.1006, 1.1187]])
LUMA = np.array([0.2126, 0.7152, 0.0722])
# HDR (HLG) to normal colour: scene light times this, then rolled off so HLG's peak is white. 3.2 keeps the
# middle tones about where an unconverted HLG clip shows them (50% stays about 45%, 75% about 75%, 90% about 89%)
# while the colours come out as the camera meant them.
HLG_GAIN = 3.2
_CUBES = {}


def cube_path(inp):
    """The installed LUT for a log conversion: its usual file name in grade/inputs, else any .cube there whose
    name says which log it is and Rec.709 (so a file renamed by a download still works). None if missing."""
    i = INPUTS[inp]
    if "cube" not in i:
        return None
    exact = INPUTS_DIR / i["cube"]
    if exact.is_file():
        return exact
    if INPUTS_DIR.is_dir():
        for p in sorted(INPUTS_DIR.glob("*.cube"), key=lambda p: p.name.lower()):
            n = p.name.lower()
            if re.search(i["match"], n) and "709" in n:
                return p
    return None


def input_available(inp):
    return "cube" not in INPUTS[inp] or cube_path(inp) is not None


def _where_luts():
    try:
        return INPUTS_DIR.relative_to(KIT).as_posix()
    except ValueError:
        return str(INPUTS_DIR)


def inputs_info():
    return [dict(key=k, label=v["label"], cameras=v["cameras"], available=input_available(k),
                 missing=None if input_available(k) else f"{_where_luts()}/{v['cube']}")
            for k, v in INPUTS.items()]


def oetf709(L):
    L = np.maximum(L, 0)
    return np.where(L < 0.018, 4.5 * L, 1.099 * np.power(L, 0.45) - 0.099)


def soft_top(x, knee=0.82, top=1.0):
    """Values above the knee bend smoothly towards the top instead of clipping."""
    room = top - knee
    over = np.maximum(x - knee, 0)
    return np.where(x > knee, knee + room * np.tanh(over / room), x)


def hlg_to_sdr(e):
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    e = np.clip(e, 0, 1)
    lin = np.where(e <= 0.5, e * e / 3.0, (np.exp((e - c) / a) + b) / 12.0)
    lin = np.maximum(lin @ M2020_TO_709.T, 0) * HLG_GAIN
    y = lin @ LUMA
    # roll off the brightness (not each colour, so highlights keep their hue) with extended Reinhard:
    # HLG's peak lands exactly on white, so nothing clips that the camera didn't clip
    y2 = y * (1 + y / HLG_GAIN ** 2) / (1 + y)
    lin = lin * np.where(y > 1e-6, y2 / np.maximum(y, 1e-6), 1)[..., None]
    return np.clip(oetf709(np.minimum(lin, 1.0)), 0, 1)


def read_cube(path):
    """A .cube file as an array [b][g][r] -> (r, g, b), red changing fastest as the format says."""
    size, rows, lo, hi = None, [], [0.0, 0.0, 0.0], [1.0, 1.0, 1.0]
    for line in Path(path).read_text(errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        up = s.upper()
        if up.startswith("LUT_3D_SIZE"):
            size = int(s.split()[1])
        elif up.startswith("DOMAIN_MIN"):
            lo = [float(x) for x in s.split()[1:4]]
        elif up.startswith("DOMAIN_MAX"):
            hi = [float(x) for x in s.split()[1:4]]
        elif up.startswith(("TITLE", "LUT_1D")):
            if up.startswith("LUT_1D"):
                raise ValueError("1D LUTs aren't supported")
        elif re.match(r"^[-+0-9.]", s):
            rows.append([float(x) for x in s.split()[:3]])
    if not size or len(rows) != size ** 3:
        raise ValueError(f"{Path(path).name}: expected {size}^3 rows, found {len(rows)}")
    if lo != [0.0, 0.0, 0.0] or hi != [1.0, 1.0, 1.0]:
        raise ValueError(f"{Path(path).name}: only 0-1 LUTs are supported")
    return np.array(rows, dtype=np.float64).reshape(size, size, size, 3)


def write_cube(path, lut, title):
    n = lut.shape[0]
    flat = np.clip(lut, 0, 1).reshape(-1, 3)
    lines = [f'TITLE "{title}"', "# Made by Video Studio's grader (grade/engine.py)",
             f"LUT_3D_SIZE {n}", "DOMAIN_MIN 0.0 0.0 0.0", "DOMAIN_MAX 1.0 1.0 1.0"]
    lines += [f"{r:.6f} {g:.6f} {b:.6f}" for r, g, b in flat]
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:6]}")
    tmp.write_text("\n".join(lines) + "\n")
    os.replace(tmp, path)
    return path


def sample_lut(lut, rgb):
    """Trilinear lookup of any colours in a LUT."""
    n = lut.shape[0]
    p = np.clip(rgb, 0, 1) * (n - 1)
    i0 = np.minimum(np.floor(p).astype(int), n - 2)
    f = p - i0
    r0, g0, b0 = i0[..., 0], i0[..., 1], i0[..., 2]
    fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
    out = 0
    for db, wb in ((0, 1 - fb), (1, fb)):
        for dg, wg in ((0, 1 - fg), (1, fg)):
            for dr, wr in ((0, 1 - fr), (1, fr)):
                out = out + lut[b0 + db, g0 + dg, r0 + dr] * (wb * wg * wr)
    return out


def camera_cube(inp):
    if inp not in _CUBES:
        p = cube_path(inp)
        if p is None:
            raise FileNotFoundError(f"The {INPUTS[inp]['label']} conversion LUT isn't installed: put it in "
                                    f"{_where_luts()}/ (grade/inputs/README.md says where to get it)")
        _CUBES[inp] = read_cube(p)
    return _CUBES[inp]


def to_normal(inp, rgb):
    """Camera signal (RGB 0-1) to normal colour (Rec.709 signal 0-1)."""
    if inp == "rec709":
        return np.clip(rgb, 0, 1)
    if inp == "hlg":
        return hlg_to_sdr(rgb)
    if inp in ("dlogm", "applelog"):
        return np.clip(sample_lut(camera_cube(inp), rgb), 0, 1)
    raise ValueError(f"unknown footage type: {inp}")


# ---------------------------------------------------------------- the look

def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def _bump(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return np.sin(np.pi * t) ** 2


def _hue_dir(hue):
    """A colour of that hue with its brightness taken out: what toning adds."""
    h = (hue % 360) / 60.0
    x = 1 - abs(h % 2 - 1)
    r, g, b = [(1, x, 0), (x, 1, 0), (0, 1, x), (0, x, 1), (x, 0, 1), (1, 0, x)][int(h) % 6]
    c = np.array([r, g, b], dtype=float)
    return c - c @ LUMA


def look(x, s):
    """The creative look on normal-colour RGB (Rec.709 signal, 0-1). s = clean settings."""
    x = np.clip(np.asarray(x, dtype=np.float64), 0, 1)
    base = x
    # light and white balance work on linear light
    lin = np.power(x, 2.4)
    t, ti = s["temperature"] / 100.0, s["tint"] / 100.0
    gains = np.array([2 ** (0.55 * t + 0.30 * ti), 2 ** (-0.60 * ti), 2 ** (-0.55 * t + 0.30 * ti)])
    gains /= gains @ LUMA
    lin = lin * gains * (2 ** s["exposure"])
    v = np.power(np.maximum(lin, 0), 1 / 2.4)
    # only when the brightest colour can now go past white, let it bend smoothly instead of clipping
    over = float(np.log2(max(1.0, gains.max() * 2 ** s["exposure"])))
    if over > 0:
        v = soft_top(v, knee=1 - 0.14 * min(1.0, over / 0.6), top=1.0)
    # tone, per channel on the display signal
    c = s["contrast"] / 100.0
    if c:
        g, p = 2 ** (0.85 * c), 0.42
        lo = p * np.power(np.clip(v, 0, p) / p, g)
        hi = 1 - (1 - p) * np.power((1 - np.clip(v, p, 1)) / (1 - p), g)
        v = np.where(v < p, lo, hi)
    v = v + (s["highlights"] / 100.0) * 0.16 * _bump(v, 0.32, 1.0)
    v = v + (s["shadows"] / 100.0) * 0.16 * _bump(v, 0.0, 0.62)
    v = v + (s["whites"] / 100.0) * 0.14 * _smooth(0.5, 1.0, v)
    v = v + (s["blacks"] / 100.0) * 0.09 * (1 - _smooth(0.0, 0.5, v))
    v = np.clip(v, 0, 1)
    f = s["fade"] / 100.0 * 0.16
    if f:
        v = v + f * np.power(1 - v, 4)
    # colour
    y = (v @ LUMA)[..., None]
    sat = 1 + s["saturation"] / 100.0
    vib = s["vibrance"] / 100.0
    if vib:
        chroma = (v.max(-1) - v.min(-1))[..., None]
        sat = sat * (1 + vib * np.clip(1 - chroma * 1.6, 0, 1))
    v = y + (v - y) * sat
    if s["shadow_tint"]:
        v = v + (s["shadow_tint"] / 100.0) * 0.12 * np.power(1 - y, 2) * _hue_dir(s["shadow_hue"])
    if s["highlight_tint"]:
        v = v + (s["highlight_tint"] / 100.0) * 0.12 * np.power(y, 2) * _hue_dir(s["highlight_hue"])
    v = np.clip(v, 0, 1)
    k = s["strength"] / 100.0
    return np.clip(base + (v - base) * k, 0, 1)


# ---------------------------------------------------------------- LUTs

def grid(n=N):
    v = np.linspace(0.0, 1.0, n)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")
    return np.stack([r, g, b], axis=-1)


def build_lut(settings=None, inp="rec709", trims=None, camera=None, neutral=False, n=N):
    """camera conversion, then the look with that camera's trim (unless neutral). Shape (n, n, n, 3), [b][g][r]."""
    x = grid(n)
    if inp in ("dlogm", "applelog") and camera_cube(inp).shape[0] == n:
        x = np.clip(camera_cube(inp), 0, 1)
    else:
        x = to_normal(inp, x)
    if not neutral:
        x = look(x, effective(settings, trims, camera))
    return np.clip(x, 0, 1).astype(np.float32)


def lut_file(settings=None, inp="rec709", trims=None, camera=None, neutral=False):
    """The LUT written to the cache under a name made from its settings, for ffmpeg."""
    src = cube_path(inp)
    key = json.dumps([effective(settings, trims, camera) if not neutral else None, inp, neutral, N, HLG_GAIN,
                      ENGINE_VERSION, src.name if src else None], sort_keys=True)
    h = hashlib.sha1(key.encode()).hexdigest()[:16]
    f = CACHE / "luts" / f"{inp}-{h}.cube"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.stem}.{uuid.uuid4().hex[:6]}.tmp")   # atomic: parallel extractions read whole LUTs only
        write_cube(tmp, build_lut(settings, inp, trims, camera, neutral), f"Video Studio {inp}")
        os.replace(tmp, f)
    return f


# ---------------------------------------------------------------- clips

# media-engine decode: byte-identical frames, 4-9x faster one-frame grabs on 4K HEVC (measured 2026-12-18);
# ffmpeg falls back to software by itself for anything it can't decode
HW = ["-hwaccel", "videotoolbox"]

def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,pix_fmt,color_space,color_range,color_transfer,color_primaries,"
                        "avg_frame_rate,codec_name:stream_side_data=rotation:stream_tags=rotate:"
                        "format=duration:format_tags", "-of", "json", str(path)],
                       capture_output=True, timeout=120)
    if r.returncode:
        raise RuntimeError(f"ffprobe couldn't read {Path(path).name}")
    j = json.loads(r.stdout or b"{}")
    st = (j.get("streams") or [{}])[0]
    rot = 0
    for sd in st.get("side_data_list") or []:
        if "rotation" in sd:
            rot = int(float(sd["rotation"]))
    if not rot and (st.get("tags") or {}).get("rotate"):
        rot = -int(st["tags"]["rotate"])
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    if abs(rot) % 180 == 90:
        w, h = h, w
    num, _, den = (st.get("avg_frame_rate") or "30/1").partition("/")
    tags = {k.lower(): v for k, v in ((j.get("format") or {}).get("tags") or {}).items()}
    pix = st.get("pix_fmt") or ""
    return dict(width=w, height=h, pix_fmt=pix, bits=10 if ("10" in pix or "12" in pix or "16" in pix) else 8,
                color_space=st.get("color_space"), color_range=st.get("color_range") or "tv",
                transfer=st.get("color_transfer"), primaries=st.get("color_primaries"),
                fps=(float(num) / float(den or 1)) if num else 30.0,
                duration=float((j.get("format") or {}).get("duration") or 0),
                make=tags.get("com.apple.quicktime.make") or tags.get("make") or "",
                model=tags.get("com.apple.quicktime.model") or tags.get("model") or "",
                encoder=tags.get("encoder") or "")


def _maker_text(path, info):
    i = info or {}
    return " ".join([Path(path).name, i.get("make", ""), i.get("model", ""), i.get("encoder", "")]).upper()


def camera_of(path, info=None):
    """The camera key for a clip: its Raw/<folder> name first, then words in its name and tags."""
    parts = list(Path(path).parts[:-1])
    for top in ("Raw", "Footage"):  # only the folders inside a shoot's Raw/ (or a Footage/ folder) name a camera
        if top in parts:
            parts = parts[len(parts) - parts[::-1].index(top):]
            break
    else:
        parts = parts[-1:]
    folders = [p.lower() for p in parts]
    for cam, r in CAMERA_RULES.items():
        if any(f in r["folders"] for f in folders):
            return cam
    text = _maker_text(path, info)
    for cam, r in CAMERA_RULES.items():
        if any(m and m in text for m in r["makers"]):
            return cam
    return "other"


def detect(path, info=None):
    """Which camera filmed a clip and which conversion it needs: {camera, input, sure ("sure" or "guess"), why}."""
    i = info or probe(path)
    cam = camera_of(path, i)
    if i["transfer"] == "arib-std-b67":
        return dict(camera=cam, input="hlg", sure="sure", why="the file is marked HDR (HLG)")
    if i["transfer"] == "smpte2084":
        return dict(camera=cam, input="rec709", sure="guess",
                    why="the file is HDR10 (PQ), which the grader doesn't convert yet")
    if i["bits"] >= 10:
        log = CAMERA_RULES.get(cam, {}).get("log")
        text = _maker_text(path, i)
        if not log:  # a camera with no log set: go by who made the file
            log = "dlogm" if "DJI" in text else ("applelog" if ("APPLE" in text or "IPHONE" in text) else None)
        if log == "dlogm":
            return dict(camera=cam, input="dlogm", sure="guess",
                        why="a 10-bit clip from a camera that records D-Log M, so probably D-Log M (it could be 10-bit normal colour)")
        if log == "applelog":
            return dict(camera=cam, input="applelog", sure="guess",
                        why="a 10-bit clip from a camera that records Apple Log and it isn't marked HDR, so probably Apple Log")
    return dict(camera=cam, input="rec709", sure="sure" if i["bits"] == 8 else "guess", why="normal colour")


def matrix_of(info, inp):
    cs = (info or {}).get("color_space") or ""
    if cs.startswith("bt2020"):
        return "bt2020"
    if cs in ("bt470bg", "smpte170m"):
        return "bt601"
    if cs == "bt709":
        return "bt709"
    return INPUTS[inp]["matrix"]


def _range(info):
    return "pc" if (info or {}).get("color_range") in ("pc", "jpeg") else "tv"


def frame_size(info, width):
    w = int(min(max(64, width), info["width"] or width))
    w -= w % 2
    h = int(round(w * info["height"] / max(1, info["width"]) / 2)) * 2
    return w, max(2, h)


def frame(path, t, width, info=None, inp=None):
    """One frame as camera RGB, 16-bit (h, w, 3) uint16: no colour conversion beyond YUV to RGB, so every grade
    starts from the same numbers ffmpeg's render does. Cached."""
    path = Path(path)
    info = info or probe(path)
    inp = inp or detect(path, info)["input"]
    w, h = frame_size(info, width)
    t = max(0.0, min(float(t), max(0.0, info["duration"] - 0.05)))
    st = path.stat()
    m, rng = matrix_of(info, inp), _range(info)
    key = hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime_ns}|{t:.3f}|{w}x{h}|{m}|{rng}".encode()).hexdigest()[:20]
    f = CACHE / "frames" / f"{key}.rgb48"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        vf = (f"scale={w}:{h}:in_color_matrix={m}:in_range={rng}:flags=bicubic+accurate_rnd+full_chroma_int,"
              "format=rgb48le")
        r = subprocess.run(["ffmpeg", "-v", "error", *HW, "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
                            "-vf", vf, "-f", "rawvideo", "-"], capture_output=True, timeout=180)
        if r.returncode or len(r.stdout) != w * h * 6:
            err = r.stderr.decode(errors="replace").strip().splitlines()
            raise RuntimeError(err[-1] if err else f"couldn't read a frame at {t:.2f}s")
        tmp = f.with_name(f"{key}.{uuid.uuid4().hex[:6]}")
        tmp.write_bytes(r.stdout)
        os.replace(tmp, f)
    return np.frombuffer(f.read_bytes(), dtype="<u2").reshape(h, w, 3)


def ffmpeg_filter(lut_path, info, inp, ten_bit=False):
    """The ffmpeg filter chain that grades a clip with a LUT, from YUV in to Rec.709 YUV out. Tag the output bt709
    (-color_primaries bt709 -color_trc bt709 -colorspace bt709)."""
    m, rng = matrix_of(info, inp), _range(info)
    safe = CACHE / "luts" / f"use-{hashlib.sha1(str(lut_path).encode()).hexdigest()[:12]}.cube"
    if not safe.exists() or safe.stat().st_mtime < Path(lut_path).stat().st_mtime:
        safe.parent.mkdir(parents=True, exist_ok=True)
        tmp = safe.with_name(f"{safe.stem}.{uuid.uuid4().hex[:6]}.tmp")
        shutil.copyfile(lut_path, tmp)
        os.replace(tmp, safe)
    # the filter string needs a path with no spaces, colons or quotes
    if re.search(r"[\s:'\\,;\[\]]", str(safe)):
        raise RuntimeError(f"grade_cache_dir ({CACHE}) has a space or colon in it, which ffmpeg's filter can't take: "
                           "pick a plainer folder in studio.json")
    return (f"scale=in_color_matrix={m}:in_range={rng}:flags=bicubic+accurate_rnd+full_chroma_int,format=gbrp16le,"
            f"lut3d=file={safe}:interp=tetrahedral,"
            f"scale=out_color_matrix=bt709:out_range=tv:flags=bicubic+accurate_rnd,"
            f"format={'yuv420p10le' if ten_bit else 'yuv420p'},"
            "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv")


def look_filter(look_name, clip, inp=None, camera=None, ten_bit=False):
    """For builders: the filter chain that puts a saved look on one clip, camera conversion and camera trim
    included. inp / camera None: detected from the file. Tag the output bt709."""
    lk = load_look(look_name)
    info = probe(clip)
    d = detect(clip, info)
    inp, camera = inp or d["input"], camera or d["camera"]
    return ffmpeg_filter(lut_file(lk["settings"], inp, lk.get("trims"), camera), info, inp, ten_bit)


def render(clip, out, settings=None, inp=None, trims=None, camera=None, start=None, dur=None, width=None,
           ten_bit=True, neutral=False, timeout=7200):
    """A graded copy of a clip (HEVC, 10-bit by default, tagged Rec.709)."""
    info = probe(clip)
    d = detect(clip, info)
    inp, camera = inp or d["input"], camera or d["camera"]
    vf = ffmpeg_filter(lut_file(settings, inp, trims, camera, neutral), info, inp, ten_bit)
    if width:
        w, h = frame_size(info, width)
        vf = vf.replace("scale=in_color_matrix", f"scale={w}:{h}:in_color_matrix", 1)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.{uuid.uuid4().hex[:6]}{out.suffix}")
    cmd = ["ffmpeg", "-v", "error", "-y", *HW]
    if start:
        cmd += ["-ss", f"{float(start):.3f}"]
    cmd += ["-i", str(clip)]
    if dur:
        cmd += ["-t", f"{float(dur):.3f}"]
    cmd += ["-map", "0:v:0", "-map", "0:a:0?", "-vf", vf,
            "-c:v", "libx265", "-preset", "medium", "-crf", "18", "-tag:v", "hvc1",
            "-x265-params", "log-level=error",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if r.returncode:
        tmp.unlink(missing_ok=True)
        err = r.stderr.decode(errors="replace").strip().splitlines()
        raise RuntimeError(err[-1] if err else "ffmpeg failed")
    os.replace(tmp, out)
    return out


# ---------------------------------------------------------------- matching

def _neutral(rgb):
    """Pixels that are probably white, grey or steel: what white balance should be judged on."""
    y = rgb @ LUMA
    ch = rgb.max(-1) - rgb.min(-1)
    m = (ch < 0.09) & (y > 0.12) & (y < 0.93)
    return m if m.sum() >= 150 else None


def _feats(rgb, neutral):
    y = rgb @ LUMA
    f = list(np.percentile(y, [10, 50, 90]))
    if neutral is not None:
        n = rgb[neutral]
        f += [float((n[:, 0] - n[:, 1]).mean()), float(((n[:, 0] + n[:, 1]) / 2 - n[:, 2]).mean())]
    return np.array(f)


def match(ref_rgb, tgt_cam, tgt_inp, tgt_camera, settings, trims=None):
    """Trim values for the target's camera that bring its graded frame close to the reference's: brightness and
    contrast from the spread of tones, warmth and tint from the neutral surfaces (whites, greys, steel) only, so skin
    and food don't pull it. Saturation is left to the eye. ref_rgb is the reference after its full grade; tgt_cam is
    the target's camera RGB (0-1). Works best when both show the same place and light."""
    from scipy.optimize import minimize

    def small(a, n=140):
        h, w = a.shape[:2]
        sy, sx = max(1, h // n), max(1, w // n)
        return a[::sy, ::sx].reshape(-1, 3)

    ref = small(ref_rgb)
    base = to_normal(tgt_inp, small(tgt_cam))
    start = dict((trims or {}).get(tgt_camera) or {})
    rn = _neutral(ref)
    tn = _neutral(look(base, effective(settings, trims, tgt_camera)))
    use_wb = rn is not None and tn is not None
    want = _feats(ref, rn if use_wb else None)
    keys = ("exposure", "contrast") + (("temperature", "tint") if use_wb else ())
    w = np.array([3.0, 6.0, 3.0] + ([14.0, 14.0] if use_wb else []))

    def cost(p):
        tr = dict(start)
        tr.update(zip(keys, p))
        got = _feats(look(base, effective(settings, {tgt_camera: tr}, tgt_camera)), tn if use_wb else None)
        return float(np.sum(w * (got - want) ** 2)) + 2e-7 * float(np.sum(np.asarray(p) ** 2))

    x0 = np.array([start.get(k, 0.0) for k in keys])
    res = minimize(cost, x0, method="Powell", bounds=[(-0.7, 0.7), (-30, 30), (-60, 60), (-60, 60)][:len(keys)],
                   options=dict(xtol=0.02, ftol=1e-6, maxfev=400))
    out = dict(start)
    for k, v in zip(keys, res.x):
        out[k] = round(float(v), 2 if k == "exposure" else 0)
    return {k: v for k, v in clean_settings(out, partial=True).items() if v}


# ---------------------------------------------------------------- saved looks

def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")
    return s[:60] or "look"


def _look_dir(slug):
    if not re.fullmatch(r"[a-z0-9-]{1,60}", slug or ""):
        raise ValueError("bad look name")
    return LOOKS_DIR / slug


def _cube_names(look_d):
    """{file name: (conversion, camera)} for the .cube files a look should have."""
    out = {}
    for label, inp, cam, only_if_trim in EXPORTS:
        if input_available(inp) and not (only_if_trim and not (look_d.get("trims") or {}).get(cam)):
            out[f"{look_d['name']} - {label}.cube"] = (inp, cam)
    return out


def ensure_cubes(folder, look_d, force=False):
    """The .cube files are made from look.json and stay out of git (.gitignore), so each Mac makes them when
    they're missing or older than look.json. Stray ones (a camera renamed, a trim removed) go."""
    want = _cube_names(look_d)
    stamp = (folder / "look.json").stat().st_mtime if (folder / "look.json").exists() else 0
    for p in folder.glob("*.cube"):
        if p.name not in want:
            p.unlink()
    for fname, (inp, cam) in want.items():
        p = folder / fname
        if force or not p.exists() or p.stat().st_mtime < stamp:
            write_cube(p, build_lut(look_d["settings"], inp, look_d.get("trims"), cam),
                       fname[:-5].replace(" - ", " (", 1) + ")")
    return sorted(want)


def list_looks():
    out = []
    for f in sorted(LOOKS_DIR.glob("*/look.json")):
        try:
            d = json.loads(f.read_text())
            d["slug"] = f.parent.name
            d["trims"] = clean_trims(d.get("trims"))
            d["files"] = ensure_cubes(f.parent, d)
        except Exception:
            continue
        out.append(d)
    out.sort(key=lambda d: d.get("updated") or "", reverse=True)
    return out


def load_look(name_or_slug):
    slug = slugify(name_or_slug)
    f = _look_dir(slug) / "look.json"
    if not f.is_file():
        for d in list_looks():
            if d.get("name", "").lower() == str(name_or_slug).lower():
                return d
        raise FileNotFoundError(f"no saved look called {name_or_slug}")
    d = json.loads(f.read_text())
    d["slug"] = slug
    d["trims"] = clean_trims(d.get("trims"))
    d["files"] = ensure_cubes(f.parent, d)
    return d


def save_look(name, settings, trims=None, notes="", made_by=OWNER, status=None, replace=True):
    """look.json plus one .cube per kind of footage (for Premiere, CapCut and the builders). A look the owner
    saves is approved; one Claude saves is "in review" until the owner approves it."""
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:60]
    if not name:
        raise ValueError("give the look a name")
    d = _look_dir(slugify(name))
    old = {}
    if (d / "look.json").exists():
        if not replace:
            raise FileExistsError(f"there's already a look called {name}")
        old = json.loads((d / "look.json").read_text())
    d.mkdir(parents=True, exist_ok=True)
    now = datetime.now().isoformat(timespec="seconds")
    look_d = {
        "name": name,
        "about": "A Video Studio look: the settings, and a .cube for each kind of footage. Edit it on the Grade page.",
        "status": status or old.get("status") or ("approved" if made_by == OWNER else "in review"),
        "made_by": old.get("made_by") or made_by,
        "notes": str(notes or old.get("notes") or "")[:2000],
        "settings": clean_settings(settings),
        "trims": clean_trims(trims),
        "created": old.get("created") or now,
        "updated": now,
        "engine": ENGINE_VERSION,
    }
    tmp = d / f".look.json.{uuid.uuid4().hex[:6]}"
    tmp.write_text(json.dumps(look_d, indent=1, ensure_ascii=False))
    os.replace(tmp, d / "look.json")
    ensure_cubes(d, look_d, force=True)
    return load_look(name)
