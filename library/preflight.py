#!/opt/homebrew/bin/python3.14
"""Check a whole edit before it renders (2026-12-18): every shot through shots.py (blur, jerks, whip pans, dark or
blown) and every voice cut through cuts.py (lands in a real pause, no word cut short), side by side.

    python3.14 -I library/preflight.py SPEC

SPEC is a Hands-On Classic edit (styles/hands-on/SPEC.md): "sources" (or "source") and "segments" with src, a, b, or
"say" (cut by what's said, resolved the way the builder does). A segment's sound is its "audio" ({src, t} or a time)
when it has one. Voice is checked where the segment says "voice". Clips are found the way the builder finds them
(the spec's shoot, then the content folder). Two pieces that follow on in
the same take (one ends where the next starts) are one continuous sound, so that join isn't a cut and isn't checked.
Exit 0 = all OK, 1 = something to look at. A flag is a prompt to look, not a verdict: an empty, low-detail frame reads
as blur, and a planned whip pan reads as a whip. Fast Cut and Talking Head edits are scripts, not specs: check
their shots with shots.py and their cuts with cuts.py.
For a second opinion on a flagged cut, `cuts.py check CLIP a b --hear` transcribes its edges.
"""
import json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

LIB = os.path.dirname(os.path.realpath(__file__))
PY = sys.executable
sys.path.insert(0, LIB)
import cuts  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(LIB), "styles", "hands-on"))


def source_paths(spec, spec_path):
    """Every source's clip, found the way build_reel.py finds it."""
    import build_reel as BR
    shoot = BR.resolve_shoot(spec)

    def clip_path(p):
        if shoot:
            return str(BR.paths.find_clip(p, shoot))
        q = p if os.path.isabs(os.path.expanduser(p)) else os.path.join(os.path.dirname(os.path.abspath(spec_path)), p)
        return str(BR.paths.find_clip(q))
    raw = {k: v["path"] for k, v in spec.get("sources", {}).items()}
    if "source" in spec:
        raw["source"] = spec["source"]
    return {k: clip_path(v) for k, v in raw.items()}


def resolve_say(sg, S):
    """A segment cut by what's said gets its a and b (and its sound's t) the way the builder works them out."""
    aud = sg.get("audio")
    say = sg.get("say") or (aud.get("say") if isinstance(aud, dict) else None)
    if not say:
        return sg
    import build_reel as BR
    apath = S[aud["src"]] if isinstance(aud, dict) and aud.get("src") else S[sg.get("src", "source")]
    sa, sb = BR.said(apath, say)
    if not isinstance(aud, dict):
        return dict(sg, a=sa, b=sb)
    return dict(sg, b=sg.get("a", 0.0) + (sb - sa) * sg.get("speed", 1.0), audio=dict(aud, t=sa))


def plan(spec, S):
    """(index, picture (path, a, b) or None, voice (path, a, b) or None) per segment. S: alias -> clip path."""
    out = []
    for i, sg in enumerate(spec["segments"]):
        sg = dict(sg, src=sg.get("src", "source"))
        if sg["src"] not in S:
            out.append((i, None, None))
            continue
        sg = resolve_say(sg, S)
        if "a" not in sg:
            out.append((i, None, None))
            continue
        pic = (S[sg["src"]], sg["a"], sg["b"])
        aud, voice = sg.get("audio"), sg.get("voice")
        if isinstance(aud, dict):
            vs = (S[aud["src"]], aud["t"], aud["t"] + (sg["b"] - sg["a"]))
        elif aud is not None:
            vs = (pic[0], aud, aud + (sg["b"] - sg["a"]))
        else:
            vs = pic
        out.append((i, pic, vs if voice else None))
    return out


def edges(rows):
    """Voice pieces to check, with the joins inside one continuous take dropped: [(i, path, a, b)] where a or b may be
    None (that edge carries on into the next or previous piece)."""
    v = [(i, *vs) for i, _, vs in rows if vs]
    out = []
    for k, (i, p, a, b) in enumerate(v):
        prev_join = k > 0 and v[k - 1][1] == p and abs(v[k - 1][3] - a) < 0.02
        next_join = k + 1 < len(v) and v[k + 1][1] == p and abs(v[k + 1][2] - b) < 0.02
        out.append((i, p, None if prev_join else a, None if next_join else b))
    return out


def run(job):
    if job[0] == "edge":   # cuts.py's own judge, one edge at a time (its check command always judges both)
        _, clip, t, side = job
        snd, closures, gaps, _, _, end = cuts.at(clip, t, 7.0, 60)
        why = None if t <= 0.001 or t >= end - cuts.HOP else cuts.judge(t, snd, closures, gaps)
        if why is None:
            return 0, ""
        best = cuts.snap(t, side, gaps, 0.5, 30)
        return 1, f"FAIL {side} {t:.3f}: {why}; " + (f"snap {best[0]:.3f}" if best else "no pause within 0.5 s")
    r = subprocess.run([PY, "-I", *job], capture_output=True, text=True, env={**os.environ, "SHOTS_CONTEXT": "3"})
    return r.returncode, (r.stdout + r.stderr).strip()


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__); return 2
    spec = json.load(open(argv[0]))
    rows = plan(spec, source_paths(spec, argv[0]))
    jobs = {}
    short = 0
    for i, pic, _ in rows:
        if pic and pic[2] - pic[1] < 0.5:   # a held frame or a flash: too short to judge sharpness or shake
            short += 1
        elif pic:
            jobs[("shot", i)] = [os.path.join(LIB, "shots.py"), "check", pic[0], f"{pic[1]:.3f}", f"{pic[2]:.3f}"]
    for i, p, a, b in edges(rows):
        for t, side in ((a, "in"), (b, "out")):
            if t is not None:
                jobs[("voice", i, side)] = ("edge", p, t, side)
    with ThreadPoolExecutor(6) as ex:
        res = dict(zip(jobs, ex.map(run, jobs.values())))
    bad = 0
    for i, pic, vs in rows:
        name = spec["segments"][i].get("_n") or spec["segments"][i].get("src", "source")
        lines = []
        for key in (("shot", i), ("voice", i, "in"), ("voice", i, "out")):
            if key in res:
                kind = key[0]
                code, text = res[key]
                if code:
                    bad += 1
                    if "Traceback" in text:   # the checker itself broke: its last line says why
                        keep = text.splitlines()[-1:]
                    else:
                        keep = [ln for ln in text.splitlines() if "FAIL" in ln or ln.startswith("  ") and kind == "shot"]
                    lines += [f"    {kind}: {ln.strip()}" for ln in (keep or text.splitlines()[-3:])]
        if lines:
            print(f"seg {i:2d}  {str(name)[:60]}")
            print("\n".join(lines))
    print(f"\n{len(rows)} segments, {sum(1 for k in res if k[0] == 'shot')} shots and "
          f"{sum(1 for k in res if k[0] == 'voice')} voice cuts checked" + (f" ({short} under 0.5 s not judged)" if short else "")
          + ": " + ("all OK" if not bad else f"{bad} to look at"))
    return 1 if bad else 0


def _selftest():
    sp = {"segments": [
        {"src": "x", "a": 1.0, "b": 2.0, "voice": True},
        {"src": "x", "a": 2.0, "b": 3.0, "voice": True},          # carries on from the one before: no cut between
        {"src": "y", "a": 5.0, "b": 6.0, "voice": True, "audio": {"src": "x", "t": 9.0}},
        {"src": "y", "a": 7.0, "b": 8.0},                         # picture only
        {"src": "card", "dur": 2}]}
    rows = plan(sp, {"x": "/a.mp4", "y": "/b.mp4"})
    assert [r[0] for r in rows if r[1]] == [0, 1, 2, 3] and rows[4][1] is None and rows[3][2] is None
    assert rows[2][2] == ("/a.mp4", 9.0, 10.0)
    e = edges(rows)
    assert e[0] == (0, "/a.mp4", 1.0, None) and e[1] == (1, "/a.mp4", None, 3.0) and e[2] == (2, "/a.mp4", 9.0, 10.0)
    print("preflight selftest ok")


if __name__ == "__main__":
    sys.exit(_selftest() if sys.argv[1:] == ["selftest"] else main(sys.argv[1:]))
