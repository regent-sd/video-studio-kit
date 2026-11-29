#!/usr/bin/env python3
"""A palette of real soft taps for the sounds a video repeats: a tag, label, pin or panel appearing, a tracker step.

Real SFX's interface set (uisfx) gives every "pop" its studio "Select" sound and every "tick" its "Progress-step".
Earshot hears both as synthesized blips, and one blip on every tag gives the pack away. This tool cuts single real
hits (keystrokes, soft clicks, a cup or block set down) out of recordings in your sound library, and swaps them
into a Real SFX cue sheet in a rotation, so no one sound carries a video.

    .venv/bin/python sound/palette.py cut RECORDING [RECORDING ...] [--out DIR] [--max 14]
        single hits, each 8 ms before its onset to at most 180 ms after (or up to the next hit), a 25 ms fade-out,
        peak -6 dBFS, 48 kHz mono, written as DIR/<recording>_<nn>.wav (default DIR: <palette>/candidates)
    .venv/bin/python sound/palette.py list [--palette DIR]
    .venv/bin/python sound/palette.py swap IN_cues.json OUT_cues.json [--palette DIR] [--seed N]
        uisfx studio "select" cues -> tap_* and knock_* files in a rotation that never repeats back to back;
        "progress-step" cues -> tick_* files. Times, labels and gains stay; each new cue gets role "ui".

The palette is a folder of short WAVs named by use (default <sound_library>/palette/soft-taps, from studio.json):
    tap_*.wav     soft keystrokes and key-release clicks, for anything appearing (about six)
    knock_*.wav   one or two soft knocks (a cup or block set down), mixed into the same rotation for weight
    tick_*.wav    two or three quiet clicks, for tracker or checklist steps
Pick them from the cut candidates by listening with earshot (rank, then describe; keep the ones that read as real,
soft and short), and rename the keepers. sound/README.md has the steps.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import studio_config as sc  # noqa: E402

SR = 48000
PRE, POST, FADE, GAP = 0.008, 0.18, 0.025, 0.12     # seconds: before the onset, longest hit, fade-out, between hits
PEAK_DB = -6.0


def default_palette() -> Path:
    lib = sc.get("sound_library") or "~/Music/Sound Effects"
    return Path(lib).expanduser() / "palette" / "soft-taps"


def load(path: Path) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-ac", "1", "-ar", str(SR),
                        "-f", "f32le", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        sys.exit(f"Can't read {path}: {r.stderr.decode(errors='replace').strip()[:200]}")
    return np.frombuffer(r.stdout[: len(r.stdout) // 4 * 4], np.float32).astype(float)


def write_wav(path: Path, y: np.ndarray):
    from scipy.io import wavfile
    wavfile.write(str(path), SR, (np.clip(y, -1, 1) * 32767).astype(np.int16))


def hits(x: np.ndarray, most: int):
    """(start, end) samples of the separate hits in a recording, loudest-relative onsets at least GAP apart."""
    from scipy.ndimage import uniform_filter1d
    env = uniform_filter1d(np.abs(x), 96)
    if env.max() <= 0:
        return []
    thr = max(0.08 * env.max(), 10 ** (-40 / 20))
    on = np.flatnonzero((env[1:] > thr) & (env[:-1] <= thr))
    keep = []
    for o in on:
        if not keep or o - keep[-1] > int(GAP * SR):
            keep.append(int(o))
    out = []
    for o in keep[:most]:
        nxt = next((q for q in keep if q > o), len(x))
        a = max(0, o - int(PRE * SR))
        b = min(len(x), o + int(POST * SR), nxt - int(0.01 * SR))
        if b - a >= int(0.04 * SR):
            out.append((a, b))
    return out


def cmd_cut(a):
    out = Path(a.out).expanduser() if a.out else default_palette() / "candidates"
    out.mkdir(parents=True, exist_ok=True)
    made = 0
    for rec in a.recordings:
        p = Path(rec).expanduser()
        x = load(p)
        tag = "".join(ch if ch.isalnum() else "-" for ch in p.stem.lower()).strip("-")[:40] or "hit"
        for k, (s, e) in enumerate(hits(x, a.max)):
            y = x[s:e].copy()
            f = min(len(y) // 3, int(FADE * SR))
            y[-f:] *= np.linspace(1, 0, f)
            pk = np.abs(y).max()
            if pk < 1e-3:
                continue
            y *= 10 ** (PEAK_DB / 20) / pk
            f_out = out / f"{tag}_{k:02d}.wav"
            if f_out.exists():
                print(f"  kept the existing {f_out.name}")
                continue
            write_wav(f_out, y)
            made += 1
    print(f"{made} hits cut into {out}. Listen with earshot (rank, then describe), keep the real, soft, short ones, "
          f"and name them tap_*, knock_* or tick_* in {default_palette() if not a.out else out.parent}.")


def palette_files(d: Path):
    taps = sorted(d.glob("tap_*.wav"))
    knocks = sorted(d.glob("knock_*.wav"))
    ticks = sorted(d.glob("tick_*.wav"))
    return taps, knocks, ticks


def rotation(taps, knocks):
    """Taps with a knock after every third one, so the weight comes back now and then."""
    rot, k = [], 0
    for i, t in enumerate(taps):
        rot.append(t)
        if knocks and (i + 1) % 3 == 0:
            rot.append(knocks[k % len(knocks)])
            k += 1
    return rot or list(knocks)


def cmd_list(a):
    d = Path(a.palette).expanduser() if a.palette else default_palette()
    taps, knocks, ticks = palette_files(d)
    print(f"{d}: {len(taps)} taps, {len(knocks)} knocks, {len(ticks)} ticks")
    for f in taps + knocks + ticks:
        print("  " + f.name)
    if not taps and not knocks:
        print("No palette yet: cut candidates with 'palette.py cut' and pick the keepers (sound/README.md).")


def cmd_swap(a):
    d = Path(a.palette).expanduser() if a.palette else default_palette()
    taps, knocks, ticks = palette_files(d)
    rot = rotation(taps, knocks)
    if not rot:
        sys.exit(f"No tap_ or knock_ files in {d}. Make the palette first (sound/README.md, 'Soft taps').")
    doc = json.loads(Path(a.cues).read_text())
    cues = sorted(doc.get("cues") or [], key=lambda c: c.get("t", 0))
    i, j, last, n_pop, n_tick, left_ticks = a.seed % len(rot), a.seed, None, 0, 0, 0
    for c in cues:
        name, pack = c.get("uisfx"), c.get("pack", "studio")
        if name == "select" and pack in ("studio", None):
            f = rot[i % len(rot)]
            i += 1
            if f == last and len(rot) > 1:
                f = rot[i % len(rot)]
                i += 1
            n_pop += 1
        elif name == "progress-step" and pack in ("studio", None):
            if not ticks:
                left_ticks += 1
                continue
            f = ticks[j % len(ticks)]
            j += 1
            n_tick += 1
        else:
            continue
        for k in ("uisfx", "pack"):
            c.pop(k, None)
        c["file"] = str(f)
        c["role"] = "ui"
        c["label"] = (str(c.get("label", "")) + " (soft tap)").strip()
        last = f
    doc["cues"] = cues
    out = Path(a.out)
    if out.resolve() == Path(a.cues).resolve():
        sys.exit("Write to a new cue sheet (OUT_cues.json), so the original stays for comparison.")
    out.write_text(json.dumps(doc, indent=1) + "\n")
    used = {}
    for c in cues:
        if str(c.get("file", "")).startswith(str(d)):
            used[Path(c["file"]).name] = used.get(Path(c["file"]).name, 0) + 1
    print(f"{n_pop} pops and {n_tick} ticks swapped into {out.name}"
          + (f"; {left_ticks} ticks kept as uisfx (no tick_ files)" if left_ticks else "")
          + (f". Uses: {', '.join(f'{k} x{v}' for k, v in sorted(used.items()))}" if used else ""))


def main():
    ap = argparse.ArgumentParser(description="Real soft taps for repeated pops and ticks", epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("cut", help="cut single hits out of recordings, as candidates")
    p.add_argument("recordings", nargs="+")
    p.add_argument("--out", help="where the candidates go (default <palette>/candidates)")
    p.add_argument("--max", type=int, default=14, help="hits per recording (default 14)")
    p.set_defaults(fn=cmd_cut)
    p = sub.add_parser("list", help="what the palette holds")
    p.add_argument("--palette")
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser("swap", help="swap uisfx Select pops and Progress-step ticks in a cue sheet for the palette")
    p.add_argument("cues")
    p.add_argument("out")
    p.add_argument("--palette")
    p.add_argument("--seed", type=int, default=0, help="where the rotation starts (give each video its own)")
    p.set_defaults(fn=cmd_swap)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
