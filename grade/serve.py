"""The Grade page's routes. review/review.py hands /grade and /api/grade/ here:

    _GRADE.handle(h, method, u, resolve=resolve, footage_log=footage_log, root=ROOT)

resolve(rel) turns a path the page sends into a file inside the content folder (and refuses anything outside it);
footage_log() returns the Footage Log ({"clips": [...]}); root is the content folder (default: studio.json's).

GET  /grade                          the page (grade/page.html)
GET  /api/grade/state                controls, cameras, conversions, saved looks
GET  /api/grade/clips                the Footage Log's clips, plus camera originals not logged yet, for the picker
GET  /api/grade/probe?path=          camera, conversion and size of one clip
GET  /api/grade/frame?path=&t=&w=&input=   one frame as raw 16-bit RGB (X-Width, X-Height headers)
POST /api/grade/lut                  {settings, trims, input, camera, neutral} -> float32 LUT (X-Lut-Size)
GET  /api/grade/look?slug=           one saved look
GET  /api/grade/looks                every saved look
POST /api/grade/look                 {name, settings, trims, notes, status} -> saved, with its .cube files
POST /api/grade/match                {ref: {path, t, input, camera}, target: {...}, settings, trims} -> trim
POST /api/grade/render               {path, start, dur, settings, trims, input, camera, label} -> job id
GET  /api/grade/job?id=              render progress
GET  /api/grade/render.mp4?file=     a finished render (from grade_renders_dir)
POST /api/grade/reveal               {what: "render"|"look", file|slug}: show it in Finder
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import numpy as np  # noqa: E402

import engine as E  # noqa: E402

JOBS, JOBS_LOCK = {}, threading.Lock()
RENDER_SEM = threading.Semaphore(1)
VIDEO_EXT = {".mp4", ".mov", ".m4v"}
SKIP_DIRS = {"_To Delete", "Footage Log", "Finished", "Style Tests", "Older Versions", "Latest", "node_modules"}


def _body(h):
    n = int(h.headers.get("Content-Length") or 0)
    return json.loads(h.rfile.read(n) or b"{}")


def _shot(d, resolve):
    p = resolve(d.get("path"))
    info = E.probe(p)
    det = E.detect(p, info)
    inp = d.get("input") or det["input"]
    cam = d.get("camera") or det["camera"]
    if inp not in E.INPUTS or cam not in E.CAMERAS:
        raise ValueError("unknown conversion or camera")
    return p, info, inp, cam


def _job(fn):
    jid = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[jid] = {"status": "waiting", "started": time.time()}

    def run():
        with RENDER_SEM:
            JOBS[jid]["status"] = "rendering"
            try:
                JOBS[jid].update(status="done", **fn())
            except Exception as e:  # reported on the page
                JOBS[jid].update(status="error", error=str(e) or e.__class__.__name__)
    threading.Thread(target=run, daemon=True).start()
    return jid


def _root(root):
    if root:
        return Path(root)
    try:
        return E.sc.content_root().expanduser().resolve()
    except Exception:
        return None


def raw_clips(root):
    """Camera originals under the content folder: any video inside a Raw/ folder (a shoot's Raw/<camera>/) or a
    Footage/ folder (a home's Footage/<YYYY>/<date>/<camera>/, when the kit has library/homes.py), skipping finished
    videos, tests and the Footage Log. Plain walking, so it works with either layout and needs nothing else."""
    out = []
    if not root or not Path(root).is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS
                             and not d.endswith(".nosync"))
        parts = Path(dirpath).relative_to(root).parts
        if not ({"Raw", "Footage"} & set(parts)):
            continue
        for f in sorted(filenames):
            if Path(f).suffix.lower() in VIDEO_EXT and not f.startswith("."):
                out.append(Path(dirpath) / f)
    return out


def unlogged(root, logged):
    """Camera originals the Footage Log doesn't list yet, so a new or test clip can be graded before
    "log new footage"."""
    root = _root(root)
    out = []
    for f in raw_clips(root):
        rel = f.relative_to(root).as_posix()
        if rel in logged:
            continue
        parts = Path(rel).parts
        shoot = "/".join(parts[:parts.index("Raw")]) if "Raw" in parts else f.parent.parent.name
        out.append({"path": rel, "camera": f.parent.name, "shoot": shoot or f.parent.name, "duration": None,
                    "summary": "Not in the Footage Log yet", "t": 1.0, "unlogged": True})
    return out


def clips(footage_log, root=None):
    out = []
    for c in (footage_log() or {}).get("clips", []):
        if not c.get("path"):
            continue
        m = next((x for x in c.get("moments") or [] if isinstance(x, dict)), {})
        t = m.get("best_still")
        if t is None:
            t = (float(m.get("start") or 0) + float(m.get("end") or m.get("start") or 0)) / 2
        out.append({"path": c["path"], "camera": c.get("camera"), "shoot": c.get("shoot"),
                    "duration": c.get("duration"), "summary": (c.get("summary") or "")[:220],
                    "t": float(t or 0), "location": c.get("location"), "recorded": c.get("recorded")})
    return out + unlogged(root, {c["path"] for c in out})


def _look_folder(slug):
    try:
        return (E.LOOKS_DIR / slug).relative_to(E.KIT).as_posix() + "/"
    except ValueError:
        return str(E.LOOKS_DIR / slug) + "/"


def _with_folder(lk):
    return dict(lk, folder=_look_folder(lk["slug"]))


def handle(h, method, u, resolve, footage_log, root=None):
    path = u.path
    q = parse_qs(u.query)
    one = lambda k, d="": (q.get(k) or [d])[0]  # noqa: E731
    if path == "/grade":
        return h.send_bytes((HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
    api = path[len("/api/grade/"):]

    if api == "state":
        return h.send_json({
            "controls": [dict(key=k, **v) for k, v in E.SPEC.items()],
            "trim_keys": list(E.TRIM_KEYS), "cameras": E.CAMERAS, "inputs": E.inputs_info(),
            "looks": [_with_folder(x) for x in E.list_looks()], "lut_size": E.N, "renders": str(E.RENDERS),
        })
    if api == "clips":
        return h.send_json({"clips": clips(footage_log, root)})
    if api == "probe":
        p = resolve(one("path"))
        info = E.probe(p)
        return h.send_json(dict(info, **E.detect(p, info), name=p.name))
    if api == "frame":
        p, info, inp, cam = _shot({"path": one("path"), "input": one("input") or None}, resolve)
        w = max(160, min(1440, int(float(one("w", "720")))))
        a = E.frame(p, float(one("t", "0")), w, info, inp)
        h.send_response(200)
        h.send_header("Content-Type", "application/octet-stream")
        h.send_header("X-Width", str(a.shape[1]))
        h.send_header("X-Height", str(a.shape[0]))
        h.send_header("Cache-Control", "max-age=3600")
        b = a.tobytes()
        h.send_header("Content-Length", str(len(b)))
        h.end_headers()
        h.wfile.write(b)
        return
    if api == "lut":
        if method != "POST":
            raise ValueError("use POST")
        d = _body(h)
        inp, cam = d.get("input") or "rec709", d.get("camera") or "other"
        if inp not in E.INPUTS or cam not in E.CAMERAS:
            raise ValueError("unknown conversion or camera")
        lut = E.build_lut(d.get("settings"), inp, E.clean_trims(d.get("trims")), cam, bool(d.get("neutral")))
        b = np.ascontiguousarray(lut, dtype="<f4").tobytes()
        h.send_response(200)
        h.send_header("Content-Type", "application/octet-stream")
        h.send_header("X-Lut-Size", str(lut.shape[0]))
        h.send_header("Content-Length", str(len(b)))
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        h.wfile.write(b)
        return
    if api == "look":
        if method == "POST":
            d = _body(h)
            status = d.get("status") if d.get("status") in ("approved", "in review") else None
            lk = E.save_look(d.get("name"), d.get("settings"), d.get("trims"), d.get("notes") or "",
                             made_by=E.OWNER, status=status)
            return h.send_json(_with_folder(lk))
        return h.send_json(_with_folder(E.load_look(one("slug"))))
    if api == "looks":
        return h.send_json({"looks": [_with_folder(x) for x in E.list_looks()]})
    if api == "match":
        if method != "POST":
            raise ValueError("use POST")
        d = _body(h)
        settings, trims = E.clean_settings(d.get("settings")), E.clean_trims(d.get("trims"))
        rp, ri, rin, rcam = _shot(d.get("ref") or {}, resolve)
        tp, ti, tin, tcam = _shot(d.get("target") or {}, resolve)
        if rcam == tcam:
            raise ValueError(f"both clips are from the {E.CAMERAS[tcam]}, so a camera trim would change both")
        ref = E.sample_lut(E.build_lut(settings, rin, trims, rcam).astype(float),
                           E.frame(rp, float(d["ref"].get("t") or 0), 480, ri, rin).astype(float) / 65535)
        tgt = E.frame(tp, float(d["target"].get("t") or 0), 480, ti, tin).astype(float) / 65535
        return h.send_json({"camera": tcam, "trim": E.match(ref, tgt, tin, tcam, settings, trims)})
    if api == "render":
        if method != "POST":
            raise ValueError("use POST")
        d = _body(h)
        p, info, inp, cam = _shot(d, resolve)
        settings, trims = E.clean_settings(d.get("settings")), E.clean_trims(d.get("trims"))
        start = max(0.0, float(d.get("start") or 0))
        dur = float(d["dur"]) if d.get("dur") else None
        label = E.slugify(d.get("label") or "graded")
        out = E.RENDERS / f"{p.stem}_{label}_{int(start)}s{'_' + str(int(dur)) + 's' if dur else ''}.mp4"

        def work():
            E.render(p, out, settings, inp, trims, cam, start=start, dur=dur)
            return {"file": out.name, "path": str(out)}
        return h.send_json({"job": _job(work), "file": out.name})
    if api == "job":
        j = JOBS.get(one("id"))
        if not j:
            raise FileNotFoundError("job")
        return h.send_json(dict(j, seconds=round(time.time() - j["started"])))
    if api == "render.mp4":
        f = (E.RENDERS / one("file")).resolve()
        if f.parent != E.RENDERS.resolve() or not f.is_file():
            raise FileNotFoundError(one("file"))
        return h.send_media(f)
    if api == "reveal":
        if method != "POST":
            raise ValueError("use POST")
        d = _body(h)
        if d.get("what") == "look":
            f = E.load_look(d.get("slug"))
            target = E.LOOKS_DIR / f["slug"] / "look.json"
        else:
            target = (E.RENDERS / str(d.get("file") or "")).resolve()
            if target.parent != E.RENDERS.resolve():
                raise PermissionError("only renders and looks")
        if not target.exists():
            raise FileNotFoundError(target.name)
        subprocess.run(["open", "-R", str(target)], timeout=10)
        return h.send_json({"ok": True})
    raise FileNotFoundError(path)
