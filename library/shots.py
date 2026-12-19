#!/opt/homebrew/bin/python3.14
"""Is a shot usable? Sharpness, camera shake and exposure along a clip, every half second (2026-12-18).

Blurry shots, camera jerks and shaky stretches are the commonest complaint about footage Claude picks (POV glasses
and handheld cameras). This measures them, so a shot is picked and checked by numbers instead of by eye on a contact sheet.

    python3.14 -I library/shots.py scan CLIP [A B] [--json]
        every 0.5 s of A..B (default the whole clip): how sharp, steady and well exposed it is; prints the bad
        stretches and the clean ones of 2 s or more. --json gives every half second.
    python3.14 -I library/shots.py best CLIP A B LEN [--n 3] [--json]
        the N steadiest, sharpest LEN-second windows inside A..B (they don't overlap), best first: the B-roll moment.
    python3.14 -I library/shots.py check CLIP A B [--json]
        a stretch already picked for an edit: OK, or each problem (blur, jerk, whip, dark, blown) with its times.
        Exit 0 = OK, 1 = problems, so a builder can check every shot of a spec.
    python3.14 -I library/shots.py selftest

CLIP is a path inside the content folder ("Footage/…"), a full path or a camera file name. A, B and LEN are
seconds. It reads the clip with ffmpeg at 10 frames a second, 240 px wide (hardware decode, four pieces at once), plus
10 s either side of A..B so short stretches are judged against the clip around them. It writes nothing anywhere.

What the numbers mean, per half second (thresholds tuned on 4K gimbal-camera and POV-glasses clips, checked
against their log cards and by looking at the frames):
    sharp  detail (variance of the Laplacian) against the 90th percentile of the clip around it: 1.0 is as crisp as
           this clip gets, so it works across cameras. Under 0.35 is "blur": motion blur, a soft or fogged lens, a hand
           over it. Low-detail frames read low too (an empty counter, the floor, a wall), and a hand filling a steady
           shot reads about 0.4. 240 px is coarse: it catches heavy blur, not a slightly soft 4K focus.
    move   how far the picture slides between frames 0.1 s apart (phase correlation), in % of the frame width.
           Tripod: 0. Glasses held still: up to about 3 (the head never stops). A head turn: 6-15. A whip: 20+.
           It sees sideways and up-down slides only, not walking forward or zooming. On a tripod, something big
           moving across the frame (a hand, a strainer pulled off the lens) reads as move too.
    jerk   the biggest sudden change in that slide (camera speed changing within 0.1 s), in % of the width, after a
           3-frame median so a hand crossing a tripod shot doesn't count. Over 8 is "jerk": a bump, a head snap.
    luma   mean brightness 0-255, with the share of crushed (under 6) and clipped (over 250) pixels. "dark": mean
           under 30 or over half crushed (some cameras' black sits at 7-10, so the mean catches it). "blown": over a
           fifth clipped. HLG clips are measured as stored (flat), so they rarely read dark or blown.
Flags that fail check: blur, jerk, whip (move over 6 for the half second: a head turn, a swing), dark, blown.
"pan" (move 4-6) is reported but doesn't fail: it can be a chosen move.
"""
import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import homes as H  # noqa: E402

FPS, W, BIN = 10, 240, 0.5   # 240 px wide: enough detail for blur, cheap to decode from 4K
CONTEXT = float(os.environ.get("SHOTS_CONTEXT", 10.0))   # seconds read either side of A..B, for the sharpness
                                                         # reference; preflight.py uses 3 to read less from a cloud drive
PIECE = 20.0                 # decode in pieces this long, four at a time (the M4 Max has two media engines)
BLUR, JERK, WHIP, PAN = 0.35, 8.0, 6.0, 4.0
DARK, CRUSHED, CLIPPED = 30.0, 0.5, 0.2
FAILS = ("blur", "jerk", "whip", "dark", "blown")


def clip_path(ref):
    p = H.abspath(ref)
    if not p.exists():
        p = H.find_clip(ref) or p
    if not p.exists():
        sys.exit(f"{ref}: no such clip")
    return p


def probe(path):
    out = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                     "stream=width,height,pix_fmt:format=duration", "-of", "json", str(path)],
                                    capture_output=True, check=True).stdout)
    s = out["streams"][0]
    return s["width"], s["height"], s["pix_fmt"], float(out["format"]["duration"])


def decode(path, a, b, h, pix):
    """Grey frames a..b as stored (no autorotate: rotation changes neither sharpness nor shake)."""
    vt = f"fps={FPS},scale_vt=w={W}:h={h},hwdownload,format={'p010le' if '10' in pix else 'nv12'},format=gray"
    # fallback, for formats the GPU scaler can't download: ffmpeg decodes on the GPU if it can, else in software, and
    # scales on the CPU; bilinear gives the same sharpness numbers as scale_vt (lapvar 269 vs 268 on a 4K test clip)
    for hw, vf in ((["-hwaccel", "videotoolbox", "-hwaccel_output_format", "videotoolbox_vld"], vt),
                   (["-hwaccel", "videotoolbox"], f"fps={FPS},scale={W}:{h}:flags=bilinear,format=gray")):
        r = subprocess.run(["ffmpeg", "-v", "error", "-noautorotate", *hw, "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}",
                            "-i", str(path), "-vf", vf, "-f", "rawvideo", "-"], capture_output=True)
        n = len(r.stdout) // (W * h)
        if r.returncode == 0 and n >= (b - a) * FPS - 3:  # a short read (a cloud-drive file still downloading) is a failure
            n = min(n, max(1, int(np.ceil((b - a) * FPS - 1e-6))))  # not the frame at b: the next piece starts there
            return np.frombuffer(r.stdout[:n * W * h], np.uint8).reshape(n, h, W)
    sys.exit(f"ffmpeg couldn't read all of {path} at {a:.1f}-{b:.1f} s (a cloud-drive file still downloading? try again): "
             f"{r.stderr.decode()[-300:]}")


def lapvar(f):
    f = f.astype(np.float32)
    lap = 4 * f[:, 1:-1, 1:-1] - f[:, :-2, 1:-1] - f[:, 2:, 1:-1] - f[:, 1:-1, :-2] - f[:, 1:-1, 2:]
    return lap.reshape(len(f), -1).var(axis=1)


def shifts(small):
    """Phase correlation between consecutive frames (as motion_scan.py): slide dx, dy in % of the width."""
    n, h, w = small.shape
    win = np.outer(np.hanning(h), np.hanning(w))
    F = np.fft.fft2((small - small.mean(axis=(1, 2), keepdims=True)) * win)
    r = F[:-1] * np.conj(F[1:])
    c = np.fft.ifft2(r / (np.abs(r) + 1e-9)).real.reshape(n - 1, -1)
    dy, dx = np.unravel_index(c.argmax(axis=1), (h, w))
    dy, dx = np.where(dy < h // 2, dy, dy - h), np.where(dx < w // 2, dx, dx - w)
    return dx * 100.0 / w, dy * 100.0 / w


def piece(path, a, b, h, pix):
    f = decode(path, a, b, h, pix)
    small = f.reshape(len(f), h // 2, 2, W // 2, 2).mean(axis=(2, 4))  # 120 px is plenty for the slide
    dx, dy = shifts(small) if len(f) > 1 else (np.zeros(0), np.zeros(0))
    return {"t": a + np.arange(len(f)) / FPS, "lap": lapvar(f), "dx": np.r_[0.0, dx], "dy": np.r_[0.0, dy],
            "luma": f.mean(axis=(1, 2)), "lo": (f < 6).mean(axis=(1, 2)), "hi": (f > 250).mean(axis=(1, 2)),
            "ends": (small[0], small[-1])}


def measure(path, a, b, w, h, pix):
    h = max(4, round(W * h / w / 4) * 4)  # even after halving
    edges = np.r_[np.arange(a, b, PIECE), b]
    with ThreadPoolExecutor(4) as ex:
        parts = list(ex.map(lambda k: piece(path, edges[k], edges[k + 1], h, pix), range(len(edges) - 1)))
    for prev, cur in zip(parts, parts[1:]):  # the slide across each piece boundary
        dx, dy = shifts(np.stack([prev["ends"][1], cur["ends"][0]]))
        cur["dx"][0], cur["dy"][0] = dx[0], dy[0]
    return {k: np.concatenate([p[k] for p in parts]) for k in ("t", "lap", "dx", "dy", "luma", "lo", "hi")}


def bins(m, a, b):
    """One row per half second of a..b, with its flags and a score for best (1 = crisp, steady, well exposed)."""
    ref = np.percentile(m["lap"], 90) or 1.0
    v = np.stack([m["dx"], m["dy"]], axis=1)
    move = np.hypot(v[:, 0], v[:, 1])
    # median of 3 first: a hand crossing a tripod shot fools one frame pair, a real bump or whip lasts 2+
    vm = np.median(np.stack([np.r_[v[:1], v[:-1]], v, np.r_[v[1:], v[-1:]]]), axis=0)
    jerk = np.r_[0.0, np.hypot(*np.diff(vm, axis=0).T)]
    rows = []
    for s in np.arange(a, b - 0.05, BIN):
        i = (m["t"] >= s - 1e-6) & (m["t"] < min(s + BIN, b) - 1e-6)
        if not i.any():
            continue
        sharp, mv, jk = float(np.median(m["lap"][i]) / ref), float(np.median(move[i])), float(jerk[i].max())
        luma, lo, hi = float(m["luma"][i].mean()), float(m["lo"][i].mean()), float(m["hi"][i].mean())
        flags = [f for f, bad in (("blur", sharp < BLUR), ("jerk", jk > JERK), ("whip", mv > WHIP),
                                  ("pan", PAN < mv <= WHIP), ("dark", luma < DARK or lo > CRUSHED),
                                  ("blown", hi > CLIPPED)) if bad]
        score = min(sharp, 1.0) - mv / 20 - jk / 20 - any(f in ("dark", "blown") for f in flags)
        rows.append({"t": round(float(s), 2), "sharp": round(sharp, 2), "move": round(mv, 1), "jerk": round(jk, 1),
                     "luma": round(luma), "crushed": round(lo, 3), "clipped": round(hi, 3), "flags": flags,
                     "score": round(score, 3)})
    return rows


def stretches(rows, want):
    """Runs of neighbouring half seconds that have any of the flags in want (or none, when want is empty)."""
    out = []
    for r in rows:
        hit = [f for f in r["flags"] if f in want] if want else ([] if r["flags"] else ["clean"])
        if hit and out and abs(out[-1]["b"] - r["t"]) < 1e-6:
            out[-1]["b"] = r["t"] + BIN
            out[-1]["flags"] |= set(hit)
            out[-1]["rows"].append(r)
        elif hit:
            out.append({"a": r["t"], "b": r["t"] + BIN, "flags": set(hit), "rows": [r]})
    return out


def describe(s):
    rs = s["rows"]
    return (f"{s['a']:7.1f}-{s['b']:<7.1f} {', '.join(sorted(s['flags'])):<18} sharp {min(r['sharp'] for r in rs):.2f}"
            f"  move {max(r['move'] for r in rs):4.1f}  jerk {max(r['jerk'] for r in rs):4.1f}"
            f"  luma {min(r['luma'] for r in rs)}-{max(r['luma'] for r in rs)}")


def load(clip, a, b):
    path = clip_path(clip)
    w, h, pix, dur = probe(path)
    b = dur if b is None else min(b, dur)
    if b - a < BIN:
        sys.exit(f"{a}-{b}: too short, or past the end (the clip is {dur:.1f} s)")
    m = measure(path, max(0.0, a - CONTEXT), min(dur, b + CONTEXT), w, h, pix)
    return path, bins(m, a, b), b


def best_windows(rows, length, n):
    k = max(1, round(length / BIN))
    cands = []
    for i in range(len(rows) - k + 1):
        win = rows[i:i + k]
        fails = sorted({f for r in win for f in r["flags"] if f in FAILS})
        cands.append((float(np.mean([r["score"] for r in win])) - 0.5 * bool(fails), win, fails))
    picked = []
    for score, win, fails in sorted(cands, key=lambda c: -c[0]):
        if all(win[-1]["t"] < p[1][0]["t"] or win[0]["t"] > p[1][-1]["t"] for p in picked):
            picked.append((score, win, fails))
        if len(picked) == n:
            break
    return picked


def selftest():
    rng = np.random.default_rng(1)
    sharp = rng.integers(0, 256, (1, 136, W)).astype(np.float32)
    k = np.ones(5) / 5  # a 5-px box blur both ways
    soft = np.apply_along_axis(lambda x: np.convolve(x, k, "same"), 2, np.apply_along_axis(
        lambda x: np.convolve(x, k, "same"), 1, sharp))
    assert lapvar(sharp)[0] > 5 * lapvar(soft)[0], "blur must lower sharpness"
    scene = np.kron(rng.random((17, 30)), np.ones((4, 4)))  # 68 x 120, blocky so the slide is clear
    moved = np.roll(scene, (3, 6), axis=(0, 1))
    dx, dy = shifts(np.stack([scene, scene, moved]))
    assert dx[0] == 0 and dy[0] == 0, "no slide between identical frames"
    assert abs(abs(dx[1]) - 5.0) < 1e-9 and abs(abs(dy[1]) - 2.5) < 1e-9, (dx, dy)  # 6 px and 3 px of 120
    # 1.5 s: sharp and still, then a one-frame glitch (ignored), then blurred with a two-frame bump, then dark
    m = {"t": np.arange(15) / FPS, "lap": np.r_[[100.0] * 5, [10.0] * 10], "dy": np.zeros(15),
         "dx": np.r_[0.0, 0.0, 12.0, [0.0] * 4, 12.0, 12.0, [0.0] * 6], "luma": np.r_[[120.0] * 10, [10.0] * 5],
         "lo": np.zeros(15), "hi": np.zeros(15)}
    rows = bins(m, 0.0, 1.5)
    assert [set(r["flags"]) for r in rows] == [set(), {"blur", "jerk"}, {"blur", "dark"}], rows
    assert rows[0]["score"] > rows[1]["score"] and rows[0]["score"] > rows[2]["score"], rows
    print("selftest OK")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=["scan", "best", "check", "selftest"])
    ap.add_argument("clip", nargs="?")
    ap.add_argument("nums", nargs="*", type=float)
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--json", action="store_true")
    o = ap.parse_args()
    if o.cmd == "selftest":
        return selftest()
    need = {"scan": (0, 2), "best": (3,), "check": (2,)}[o.cmd]
    if not o.clip or len(o.nums) not in need:
        ap.error(f"{o.cmd}: see the usage at the top of library/shots.py")
    a, b = (o.nums[0], o.nums[1]) if len(o.nums) >= 2 else (0.0, None)
    if b is not None and b <= a:
        ap.error("B must be after A")
    path, rows, b = load(o.clip, a, b)
    try:
        name = H.rel(path)
    except ValueError:   # a file outside the content folder
        name = str(path)
    if o.cmd == "scan":
        bad, clean = stretches(rows, FAILS + ("pan",)), [s for s in stretches(rows, ()) if s["b"] - s["a"] >= 2]
        if o.json:
            return print(json.dumps({"clip": name, "a": a, "b": b, "bins": rows}, indent=1))
        ok = sum(not set(r["flags"]) & set(FAILS) for r in rows)
        print(f"{name}  {a:.1f}-{b:.1f} s: {ok * BIN:.1f} of {len(rows) * BIN:.1f} s free of blur, jerks, whips, "
              f"dark and blown")
        print("problems and pans:" if bad else "no problems or pans")
        for s in bad:
            print("  " + describe(s))
        print("clean stretches of 2 s or more:" if clean else "no clean stretch of 2 s or more")
        for s in clean:
            print("  " + describe(s))
    elif o.cmd == "best":
        picked = best_windows(rows, o.nums[2], o.n)
        if o.json:
            return print(json.dumps([{"a": w[0]["t"], "b": w[-1]["t"] + BIN, "score": round(sc, 3), "fails": fl,
                                      "bins": w} for sc, w, fl in picked], indent=1))
        if not picked:
            sys.exit(f"no {o.nums[2]} s window fits in {a}-{b}")
        for sc, w, fl in picked:
            s = {"a": w[0]["t"], "b": w[-1]["t"] + BIN, "rows": w, "flags": set(fl) or {"clean"}}
            print(f"score {sc:5.2f}  " + describe(s))
    else:
        bad = stretches(rows, FAILS)
        if o.json:
            print(json.dumps({"clip": name, "a": a, "b": b, "ok": not bad,
                              "problems": [{"a": s["a"], "b": s["b"], "flags": sorted(s["flags"]), "bins": s["rows"]}
                                           for s in bad]}, indent=1))
        elif not bad:
            s = {"a": a, "b": b, "rows": rows, "flags": {"OK"}}
            print(f"OK  {name}\n  " + describe(s))
        else:
            print(f"PROBLEMS  {name}  {a:.1f}-{b:.1f} s")
            for s in bad:
                print("  " + describe(s))
        sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
