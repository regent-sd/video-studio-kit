#!/opt/homebrew/bin/python3.14
"""Land voice cuts in real pauses, never inside a word (the house rule: tight, filler-free edits, but a word must never
be cut short, and every cut sits in a real pause).

Whisper's word times drift by up to a second, so this reads the sound itself: a 5 ms loudness envelope against the
room's own noise floor (8th percentile over ±3 s); sound is anything more than --margin dB above it. A word ending in a
stop ("dropped") goes quiet for its closure and then releases a short, softer burst: that closure is part of the word,
not a pause. (A cut in the closure turns "it dropped" into "it drop".) A safe cut sits
in a pause at least 30 ms after the word before (its release included) and 40 ms before the word after (a breath
running into it included); in a pause under 140 ms, in its middle half.

    python3.14 -I library/cuts.py snap CLIP T [--side out|in] [--window 0.5] [--fps 30]
        move a planned cut at T seconds to a safe point in a nearby pause, on a frame, and print it with the pause
        and the words either side. --side out: a piece ENDS here, so cut tight after the word before; --side in: a
        piece STARTS here, so cut tight before the word after. A T that's already safe stays unless the tight point
        is within the window. Exit 1 if there's no pause within the window.
    python3.14 -I library/cuts.py pauses CLIP a b [--margin 7] [--min-ms 60]
        list the pauses in a..b with the transcript words either side, and any stop closures (not pauses)
    python3.14 -I library/cuts.py check CLIP a b [a b ...] [--hear] [--fps 30]
        check both edges of each kept piece a..b: OK, or what's wrong and a snapped time. Exit 1 if any edge fails.
        --hear also transcribes the 2 s inside each edge with whisper-cli: read the edge word. It's a second opinion
        only: on pieces this short Whisper sometimes garbles a word, and it can't hear every lost release.
    python3.14 -I library/cuts.py selftest

CLIP is a path inside the content folder ("Footage/…"), a full path or a camera file name. Words come from the
clip's transcript (footage.py where) or --words FILE; without one it works from the sound alone and says so. They are
only labels: the sound decides. --margin and --min-ms work on every command. --margin is the knob for noisy rooms:
raise it if pauses come out too short, but past 7 a soft f, h or th can read as a pause (at 10, a soft "ff" in one test clip did).
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.ndimage import percentile_filter, uniform_filter1d

sys.path.insert(0, str(Path(__file__).resolve().parent))
import homes as H  # noqa: E402

HOP = 0.005                  # 5 ms steps: fine enough to see a stop's release burst
G_OUT, G_IN = 0.030, 0.040   # room a cut leaves after the word before it and before the word after it
CLOSURE, BURST = 0.20, 0.15  # a gap this short, then a sound this short and 6 dB softer: a stop's closure and release
PAD = 3.5                    # seconds read either side of a point, for its local floor
MODEL = Path("~/.cache/whisper.cpp/ggml-base.en.bin").expanduser()


def clip_path(ref):
    p = H.abspath(ref)
    if not p.exists():
        p = H.find_clip(ref) or p
    if not p.exists():
        sys.exit(f"{ref}: no such clip")
    return p


def load_words(clip, override=None):
    f = Path(override) if override else H.words_path(clip)
    if not f.exists():
        return None
    return [(float(m[1]), float(m[2]), m[3]) for m in
            (re.match(r"\s*([\d.]+)-\s*([\d.]+)\s+(.*)", ln) for ln in f.read_text().splitlines()) if m]


def audio(clip, a, b, sr=48000):
    """Mono samples of a..b and where they start. 48 kHz keeps the hiss of a trailing s."""
    a = round(max(0.0, a) / HOP) * HOP  # on the 5 ms grid, so a point reads the same whichever window it's in
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(clip), "-vn",
                        "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True)
    if r.returncode or len(r.stdout) < sr:
        sys.exit(f"{Path(clip).name}: no sound read at {a:.2f}-{b:.2f} s {r.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768, sr, a


def analyse(x, sr, t0, margin=7.0, min_ms=60):
    """Sounds [start, end, peak dB] with short gaps and stop closures folded in; the closures folded (closure start,
    release start, release end); the pauses (start, end); and the envelope and threshold, for printing."""
    k = int(HOP * sr)
    e = 10 * np.log10(uniform_filter1d(x * x, int(0.015 * sr))[k // 2::k] + 1e-12)  # 15 ms smoothing: hiss won't flicker
    # digital silence (a camera's first frames) isn't room noise, so it can't pull the floor down
    lo = percentile_filter(np.where(e < -90, 0, e), 8, size=int(6 / HOP) + 1, mode="reflect") + margin
    ed = np.flatnonzero(np.diff(np.r_[0, e > lo, 0]))
    runs = [[t0 + s * HOP, t0 + t * HOP, float(e[s:t].max())] for s, t in zip(ed[::2], ed[1::2])
            if t - s >= 5 or (e[s:t] > lo[s:t] + 6).any()]  # a blip shorter than 25 ms counts only if it's loud (a burst)
    joined, snd, closures = [], [], []
    for r in runs:  # first join sounds split by less than a pause, so a word's onset isn't mistaken for a burst
        if joined and r[0] - joined[-1][1] < min_ms / 1000:
            joined[-1][1:] = [r[1], max(joined[-1][2], r[2])]
        else:
            joined.append(r)
    for r in joined:  # then fold each stop's closure and release into the word before
        if snd and r[0] - snd[-1][1] <= CLOSURE and r[1] - r[0] <= BURST and r[2] <= snd[-1][2] - 6:
            closures.append((snd[-1][1], r[0], r[1]))
            snd[-1][1] = r[1]
        else:
            snd.append(r)
    end = t0 + len(e) * HOP
    edges = [t0] + [t for s in snd for t in s[:2]] + [end]
    gaps = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a >= min_ms / 1000]
    return snd, closures, gaps, e, lo, end


def zone(s, e):
    """The safe part of a pause: 30 ms clear of the word before, 40 ms of the word after. A pause under 140 ms keeps
    to its middle half, shared the same way."""
    k = min(1.0, (e - s) / (2 * (G_OUT + G_IN)))
    return s + G_OUT * k, e - G_IN * k


def align(p, side, s, e, fps):
    """On a frame, rounded toward the safe side (out: later, in: earlier): inside the safe zone if a frame falls
    there, else inside the pause."""
    up, down = np.ceil(p * fps - 1e-6) / fps, np.floor(p * fps + 1e-6) / fps
    for a, b in (zone(s, e), (s, e)):
        for f in ((up, down) if side == "out" else (down, up)):
            if a - 1e-9 <= f <= b + 1e-9:
                return float(f)
    return p


def judge(t, snd, closures, gaps):
    """None if t is a safe cut, else what's wrong."""
    for s, e in gaps:
        if s <= t <= e:
            lo, hi = zone(s, e)
            if t < lo - 1e-6:
                return f"only {(t - s) * 1000:.0f} ms after the sound ending at {s:.2f} (wants {(lo - s) * 1000:.0f})"
            if t > hi + 1e-6:
                return f"only {(e - t) * 1000:.0f} ms before the sound starting at {e:.2f} (wants {(e - hi) * 1000:.0f})"
            return None
    for c in closures:
        if c[0] <= t <= c[2]:
            return f"inside a stop: closure {c[0]:.2f}-{c[1]:.2f}, release {c[1]:.2f}-{c[2]:.2f} (a clipped word)"
    for s in snd:
        if s[0] <= t <= s[1]:
            return f"inside sound {s[0]:.2f}-{s[1]:.2f} (a word or a pause too short to cut in)"
    return "no pause here"


def snap(t, side, gaps, window, fps):
    """The cut nearest t that's tight to the protected word (out: the word before, in: the word after) of a pause in
    reach; t itself if it's already safe and the tight point is out of reach. None if no pause is in reach."""
    best = None
    for s, e in gaps:
        lo, hi = zone(s, e)
        tight = lo if side == "out" else hi
        p = tight if abs(tight - t) <= window else float(np.clip(t, lo, hi))
        if abs(p - t) <= window + 1e-9:
            p = align(p, side, s, e, fps)
            if best is None or abs(p - t) < abs(best[0] - t):
                best = (p, s, e)
    return best


def around(words, s, e):
    if words is None:
        return "(words unknown: no transcript)"
    m = (s + e) / 2  # by start time: Whisper stretches a word's end across the pause after it
    return (" ".join(w[2] for w in words if w[0] < m)[-28:].rjust(28) + " | "
            + " ".join(w[2] for w in words if w[0] >= m)[:28])


def at(clip, t, margin, min_ms):
    x, sr, t0 = audio(clip, t - PAD, t + PAD)
    return analyse(x, sr, t0, margin, min_ms)


def hear(clip, a, b):
    """What Whisper hears in a..b with silence after it. Not hear.py's way: its -ml 1 heard a whole "dropped" as
    "drop", and its leading silence made Whisper say short pieces twice."""
    with tempfile.TemporaryDirectory() as tmp:
        w = f"{tmp}/x.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(clip), "-vn",
                        "-ac", "1", "-ar", "16000", "-af", "apad=pad_dur=0.8", "-c:a", "pcm_s16le", w],
                       check=True)
        out = subprocess.run(["whisper-cli", "-m", str(MODEL), "-f", w, "-l", "en", "-np", "-nt", "-sns"],
                             capture_output=True)  # -sns: without it Whisper dropped a short piece's first word
        return " ".join(out.stdout.decode(errors="replace").split())


def cmd_snap(o, clip, words):
    snd, closures, gaps, *_ = at(clip, o.t, o.margin, o.min_ms)
    why = judge(o.t, snd, closures, gaps)
    best = snap(o.t, o.side, gaps, o.window, o.fps)
    if best is None:
        print(f"{o.t:.3f}: no pause within {o.window} s ({why})")
        return 1
    p, s, e = best
    note = judge(p, snd, closures, gaps)
    print(f"{p:.3f}  ({o.side}; was {o.t:.3f}, {p - o.t:+.3f})  pause {s:.2f}-{e:.2f} ({(e - s) * 1000:.0f} ms)  "
          f"{around(words, s, e)}" + (f"\n  was: {why}" if why else "") + (f"\n  tight: {note}" if note else ""))
    return 0


def cmd_pauses(o, clip, words):
    x, sr, t0 = audio(clip, o.a - 3, o.b + 3)
    snd, closures, gaps, e, lo, _ = analyse(x, sr, t0, o.margin, o.min_ms)
    for s, t in gaps:
        if t > o.a and s < o.b:
            i, j = int((s - t0) / HOP), max(int((t - t0) / HOP), int((s - t0) / HOP) + 1)
            print(f"{s:7.2f}-{t:7.2f} ({(t - s) * 1000:4.0f} ms, floor {lo[i] - o.margin:5.1f}, min {e[i:j].min():5.1f})  "
                  f"{around(words, s, t)}")
    for c in closures:
        if o.a < c[1] < o.b:
            print(f"{c[0]:7.2f}-{c[1]:7.2f}  stop closure, not a pause: its release runs to {c[2]:.2f}")
    return 0


def cmd_check(o, clip, words):
    if len(o.pieces) % 2:
        sys.exit("check takes pairs: a b [a b ...]")
    bad = 0
    for n, (a, b) in enumerate(zip(o.pieces[::2], o.pieces[1::2]), 1):
        print(f"piece {n}  {a:.3f}-{b:.3f}")
        for t, side in ((a, "in"), (b, "out")):
            snd, closures, gaps, _, _, end = at(clip, t, o.margin, o.min_ms)
            why = None if t <= 0.001 or t >= end - HOP else judge(t, snd, closures, gaps)
            line = f"  {side:3} {t:8.3f}  "
            if why is None:
                line += "OK"
            else:
                bad += 1
                best = snap(t, side, gaps, o.window, o.fps)
                line += f"FAIL {why}; " + (f"snap {best[0]:.3f}" if best else f"no pause within {o.window} s")
            print(line)
        if o.hear:  # the 2 s inside each edge; one window when the piece is that short
            for w in sorted({(a, min(b, a + 2)), (max(a, b - 2), b)}):
                print(f'  hears {w[0]:.2f}-{w[1]:.2f}: "{hear(clip, *w)}"')
    return 1 if bad else 0


def selftest():
    sr, rng = 48000, np.random.default_rng(1)
    t = np.arange(int(3 * sr)) / sr
    x = 10 ** (-50 / 20) * rng.standard_normal(len(t))                          # room hiss
    vowel = lambda a, b, db: ((t >= a) & (t < b)) * 10 ** (db / 20) * np.sin(2 * np.pi * 180 * t) * 1.4
    x += vowel(0.5, 0.9, -15) + vowel(1.6, 2.0, -15) + vowel(2.5, 2.9, -15)      # three words
    x += ((t >= 1.0) & (t < 1.05)) * 10 ** (-28 / 20) * rng.standard_normal(len(t))  # release burst after a closure
    snd, closures, gaps, *_ = analyse(x.astype(np.float32), sr, 0.0)
    assert len(closures) == 1 and abs(closures[0][1] - 1.0) < 0.02, closures
    assert not any(s < 0.95 < e for s, e in gaps), gaps                          # the closure is not a pause
    assert judge(0.95, snd, closures, gaps) and judge(1.02, snd, closures, gaps)
    p = snap(0.95, "out", gaps, 0.5, 30)[0]
    assert 1.05 + G_OUT <= p < 1.6 and judge(p, snd, closures, gaps) is None, p   # after the burst, in the gap
    p = snap(1.3, "in", gaps, 0.5, 30)[0]
    assert 1.05 < p <= 1.6 - G_IN and judge(p, snd, closures, gaps) is None, p     # before the next word
    p = snap(1.9, "out", gaps, 0.5, 30)[0]
    assert 2.0 + G_OUT <= p < 2.1 and abs(p * 30 - round(p * 30)) < 1e-6, p           # tight, on a frame
    assert snap(1.3, "out", gaps, 0.1, 30)[0] == 1.3                             # already safe, tight point out of reach
    assert snap(1.3, "out", [], 0.5, 30) is None
    print("selftest OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest")
    for name, args in (("snap", ("t",)), ("pauses", ("a", "b")), ("check", ("pieces",))):
        p = sub.add_parser(name)
        p.add_argument("clip")
        for a in args:
            p.add_argument(a, type=float, nargs="+" if a == "pieces" else None)
        p.add_argument("--margin", type=float, default=7.0)
        p.add_argument("--min-ms", type=float, default=60)
        p.add_argument("--words")
        if name != "pauses":
            p.add_argument("--window", type=float, default=0.5)
            p.add_argument("--fps", type=float, default=30)
    sub.choices["snap"].add_argument("--side", choices=("out", "in"), default="out")
    sub.choices["check"].add_argument("--hear", action="store_true")
    o = ap.parse_args()
    if o.cmd == "selftest":
        return selftest()
    clip = clip_path(o.clip)
    return {"snap": cmd_snap, "pauses": cmd_pauses, "check": cmd_check}[o.cmd](o, clip, load_words(clip, o.words))


if __name__ == "__main__":
    sys.exit(main())
