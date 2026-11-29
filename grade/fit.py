#!/usr/bin/env python3
"""Turn an existing ffmpeg grade into a Grade look.

The builders grade with fixed ffmpeg filter chains (styles/stylekit/media.py: "punchy" for Talking Head Classic
and the Fast Cut Dark skin, a brand's "warm", "neutral" or "cool" for Hands-On Classic). This finds the Grade page
settings that come closest to one of those chains on real frames, so a grade the owner already likes can be used
as a look, on log footage too. hands-on-bright and talking-head-punch were made this way.

    .venv/bin/python grade/fit.py --chain "eq=contrast=1.08:saturation=1.14:gamma=1.03" \
        --clips "Footage/2026/2026-03-14/Camera/clip.mp4@40" "Footage/2026/2026-03-14/Camera/other.mp4@12" [--save "My Look"]
    .venv/bin/python grade/fit.py --chain "..." --clips "Footage/2026/2026-03-14/POV/clip.mp4@8" --base "My Look" --trim pov

How: each frame is decoded once the way the builders see it, run through the chain by ffmpeg, and the look's
sliders are searched (scipy, Powell) until look(frame) matches chain(frame) pixel for pixel. It prints how far off
the fit is, in steps out of 255. Spatial filters (unsharp) and frame-adaptive ones (normalize) can't be a LUT: the
fit averages what they do on the frames given, so give it typical frames from real footage. --save keeps the
result as a look "in review" (with --trim, it saves the trim into --base).
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import numpy as np  # noqa: E402

import engine as E  # noqa: E402
from grade import clip_arg  # noqa: E402

FIT_KEYS = ("exposure", "contrast", "highlights", "shadows", "whites", "blacks", "temperature", "tint",
            "vibrance", "saturation", "fade")
WIDTH = 320


def pair(path, t, chain):
    """(camera RGB, chain RGB, camera) for one frame, both 0-1 float, same size."""
    info = E.probe(path)
    det = E.detect(path, info)
    inp = det["input"]
    cam = E.frame(path, t, WIDTH, info, inp).astype(np.float64) / 65535
    h, w = cam.shape[:2]
    m, rng = E.matrix_of(info, inp), E._range(info)
    vf = (f"scale={w}:{h}:flags=bicubic+accurate_rnd+full_chroma_int,{chain},"
          f"scale=in_color_matrix={m}:in_range={rng}:flags=bicubic+accurate_rnd+full_chroma_int,format=rgb48le")
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-vf", vf,
                        "-f", "rawvideo", "-"], capture_output=True, timeout=180)
    if r.returncode or len(r.stdout) != w * h * 6:
        raise RuntimeError(r.stderr.decode(errors="replace")[-300:] or "ffmpeg failed")
    tgt = np.frombuffer(r.stdout, "<u2").reshape(h, w, 3).astype(np.float64) / 65535
    return E.to_normal(inp, cam), tgt, det["camera"]


def fit(pairs, base=None, trims=None, trim_for=None, keys=FIT_KEYS, simple=4e-5):
    """Settings (or, with trim_for, that camera's trim) that make the look match the chain. `simple` prefers small
    slider values, so the fit doesn't use two sliders fighting each other (blacks down, fade up) to win a fraction
    of a step: a look the owner can still adjust by hand."""
    from scipy.optimize import minimize
    base = E.clean_settings(base)
    keys = [k for k in keys if not trim_for or k in E.TRIM_KEYS]
    cams = np.concatenate([c[::2, ::2].reshape(-1, 3) for c, _, _ in pairs])
    tgts = np.concatenate([t[::2, ::2].reshape(-1, 3) for _, t, _ in pairs])

    def settings_of(p):
        if trim_for:
            tr = dict(trims or {})
            tr[trim_for] = dict(zip(keys, p))
            return E.effective(base, tr, trim_for)
        s = dict(base)
        s.update(zip(keys, p))
        return E.clean_settings(s)

    norm = np.array([1.5 if k == "exposure" else 100.0 for k in keys])

    def err(p):
        return float(np.mean((E.look(cams, settings_of(p)) - tgts) ** 2))

    def cost(p):
        return err(p) + simple * float(np.sum((np.asarray(p) / norm) ** 2))

    x0 = np.array([0.0 if trim_for else base[k] for k in keys])
    lo = [-1.5 if k == "exposure" else (0 if k == "fade" else -80) for k in keys]
    hi = [1.5 if k == "exposure" else 80 for k in keys]
    res = minimize(cost, x0, method="Powell", bounds=list(zip(lo, hi)),
                   options=dict(xtol=0.05, ftol=1e-9, maxfev=6000))
    vals = {k: round(float(v), 2 if k == "exposure" else 0) for k, v in zip(keys, res.x)}
    vals = {k: v for k, v in vals.items() if v}
    before = float(np.sqrt(np.mean((cams - tgts) ** 2))) * 255
    after = float(np.sqrt(err(res.x))) * 255
    return vals, before, after


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chain", required=True, help="the ffmpeg filter chain to copy")
    ap.add_argument("--clips", nargs="+", required=True, help="CLIP@seconds, typical frames for that grade")
    ap.add_argument("--base", help="a saved look to start from (with --trim)")
    ap.add_argument("--trim", choices=list(E.CAMERAS), help="fit only this camera's trim on top of --base")
    ap.add_argument("--save", metavar="NAME", help="save the fit as a look (in review); with --trim, into --base")
    a = ap.parse_args()
    if a.trim and not a.base:
        ap.error("--trim needs --base, the look the trim goes on")
    pairs = []
    for c in a.clips:
        p, t = clip_arg(c)
        pairs.append(pair(p, 3.0 if t is None else t, a.chain))
    lk = E.load_look(a.base) if a.base else {"settings": {}, "trims": {}}
    vals, before, after = fit(pairs, lk["settings"], lk.get("trims"), a.trim)
    print(f"{'trim for ' + a.trim if a.trim else 'look'}: {vals}\n"
          f"RMS difference: {before:.1f}/255 untouched -> {after:.1f}/255 fitted")
    if a.save:
        note = f"Fitted to the ffmpeg chain {a.chain!r} on {len(pairs)} frame(s), {after:.1f}/255 RMS."
        if a.trim:
            tr = dict(lk.get("trims") or {})
            tr[a.trim] = vals
            d = E.save_look(lk["name"], lk["settings"], tr, lk.get("notes"), made_by=lk.get("made_by", "Claude"))
        else:
            s = E.clean_settings(lk["settings"])
            s.update({k: vals.get(k, 0) for k in FIT_KEYS})
            d = E.save_look(a.save, s, lk.get("trims"), note, made_by="Claude", status="in review")
        print(f"Saved {d['name']} ({d['status']}) in grade/looks/{d['slug']}/")


if __name__ == "__main__":
    main()
