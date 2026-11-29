#!/usr/bin/env python3
"""Keep each video's newest version easy to find, and only as many older ones as you want.

In every video project (<home>/Videos/<project>/, library/homes.py):
    Latest/          the newest version of each video, with its side files (.srt, chapters, maps, notes, cover)
    Older Versions/  the versions before it
    Finished/        approved videos (this tool never touches Finished/)
    Style Tests/     where the builders put a new render; tidy moves versioned videos out of it

How many versions are kept is studio.json "keep_versions" (the newest counts): 0 keeps every version (the default),
2 keeps the newest and the one before it, 1 only the newest. A version beyond that goes to the Trash (never deleted
outright; library/homes.py trash()): macOS's Trash, or the home's _To Delete/ folder where there's no `trash`
command. A version is always kept if it has a "<video>.keep" file beside it (`latest.py keep FILE`), or if the
tracker has it as posted, scheduled or ready to post.

    .venv/bin/python -I library/latest.py status [PROJECT ...]     what's latest, what's older, what would go (sizes)
    .venv/bin/python -I library/latest.py tidy PROJECT [...] [--apply] [--keep N]
                                                                    sort the versions; --apply moves (and trashes)
    .venv/bin/python -I library/latest.py place FILE.mp4 "PROJECT/NAME_vN.mp4" [--side FILE ...] [--home KEY]
                                                                    finish.py into PROJECT/Latest/, copy side files,
                                                                    then tidy that project (--apply)
    .venv/bin/python -I library/latest.py keep "PROJECT/Older Versions/NAME_vN.mp4"   never trash this one

PROJECT is a project folder's name ("2026-03-14 Kitchen Remodel"), found in whichever home has it, or its path. A
new project goes in --home (else --brand's home, else the default home).

A "video" is every file named NAME_vN.mp4 (or NAME-vN.mp4) across Style Tests/, Latest/ and Older Versions/; an
unnumbered NAME.mp4 beside them is version 0. Its side files are the files and folders in the same folder whose
names start with "NAME_vN" followed by ".", "-" or "_" (and don't belong to a longer-named video there). Every move
and trash is written to the home's "Footage Log/version-log.csv". The tracker (footage.py index) is refreshed at the
end; its rows follow a moved file by name, so statuses and notes carry over.
"""
import argparse
import csv
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import homes as H  # noqa: E402

VERSIONED = re.compile(r"^(?P<fam>.+?)[-_]v(?P<n>\d+)\.(mp4|mov|m4v)$", re.I)
SCAN = ("Style Tests", "Latest", "Older Versions")
PROTECT = {"posted", "scheduled", "ready to post"}


def log(action, path, size, note=""):
    """A line in the home's Footage Log/version-log.csv. path: where the file is now (or was, for a trash)."""
    h = H.home_of(path) or H.default_home()
    f = h.log / "version-log.csv"
    f.parent.mkdir(parents=True, exist_ok=True)
    new = not f.exists()
    with open(f, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["when", "action", "file", "MB", "note"])
        w.writerow([dt.datetime.now().isoformat(timespec="seconds"), action, H.rel(path), round(size / 1e6, 1), note])


def _stem(p):
    return p.name[: -len(p.suffix)] if p.suffix else p.name


def sides(video):
    """The side files (and folders, like <video>.tracks/) of a video: same folder, name starts with its stem and
    ".", "-" or "_", and no longer-named video in that folder claims them."""
    stem = _stem(video)
    others = [_stem(x) for x in video.parent.iterdir()
              if x != video and x.is_file() and x.suffix.lower() in H.VIDEO_EXT and len(_stem(x)) > len(stem)]
    out = []
    for x in video.parent.iterdir():
        if x == video or x.name.startswith("."):
            continue
        n = x.name
        if not (n.startswith(stem) and len(n) > len(stem) and n[len(stem)] in ".-_"):
            continue
        if x.is_file() and x.suffix.lower() in H.VIDEO_EXT and VERSIONED.match(n):
            continue                                   # another video, not a side file
        if any(n.startswith(o) and (len(n) == len(o) or n[len(o)] in ".-_") for o in others if o.startswith(stem)):
            continue                                   # belongs to a longer-named video ("X_v1-YouTube_v1.mp4")
        out.append(x)
    return sorted(out)


def _size(p):
    if p.is_dir():
        return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    return p.stat().st_size


def tracker_status():
    """{content-relative path or file name: status} from every home's tracker."""
    out = {}
    for h in H.homes():
        try:
            d = json.loads((h.log / "video-tracker.json").read_text())
        except (OSError, ValueError):
            continue
        for v in d.get("videos") or []:
            if v.get("file"):
                out[Path(v["file"]).name] = v.get("status", "")
                out[v["file"]] = v.get("status", "")
    return out


def finished_versions(project_dir):
    """{family: highest version number in Finished/ (any subfolder)}: approved videos, never moved or trashed."""
    out = {}
    f = project_dir / "Finished"
    if f.is_dir():
        for p in f.rglob("*"):
            m = VERSIONED.match(p.name)
            if m and p.is_file():
                out[m["fam"]] = max(out.get(m["fam"], 0), int(m["n"]))
    return out


def families(project_dir):
    fam = {}
    for sub in SCAN:
        d = project_dir / sub
        if not d.is_dir():
            continue
        for p in d.iterdir():
            m = VERSIONED.match(p.name)
            if m and p.is_file():
                fam.setdefault(m["fam"], []).append((int(m["n"]), p))
    # an unnumbered "NAME.mp4" beside numbered "NAME_vN.mp4" files is that video's first export: version 0
    for sub in SCAN:
        d = project_dir / sub
        if not d.is_dir():
            continue
        for p in d.iterdir():
            if p.is_file() and p.suffix.lower() in H.VIDEO_EXT and not VERSIONED.match(p.name) and p.stem in fam:
                fam[p.stem].append((0, p))
    return {k: sorted(v, key=lambda x: (x[0], str(x[1]))) for k, v in fam.items()}


def size_of(p):
    return p.stat().st_size + sum(_size(s) for s in sides(p))


def plan(project_dir, keep=None):
    """[(kind, video)]: kind is latest (to Latest/), older (to Older Versions/), keep (protected, to Older Versions/),
    stay (shelved; left where it is) or extra (beyond keep_versions: to the Trash)."""
    keep = H.keep_versions() if keep is None else max(0, int(keep))
    keep_older = None if keep == 0 else keep - 1          # None: every older version stays
    st = tracker_status()
    fin = finished_versions(project_dir)
    rows = []
    for fam, vers in sorted(families(project_dir).items()):
        newest = vers[-1][1]
        newest_status = st.get(H.rel(newest), st.get(newest.name, ""))
        if fam in fin and fin[fam] >= vers[-1][0]:
            older = vers[::-1]            # the newest is the approved one in Finished/: everything here is older
        elif newest_status == "superseded":
            older = vers[::-1]            # replaced by a video with another name: nothing of this name is current
        elif newest_status == "shelved":
            rows.append(("stay", newest))  # set aside, not replaced: it stays where it is
            older = vers[:-1][::-1]
        else:
            rows.append(("latest", newest))
            older = vers[:-1][::-1]
        for i, (n, p) in enumerate(older):
            kept = (p.parent / (p.name + ".keep")).exists() or st.get(H.rel(p), st.get(p.name, "")) in PROTECT
            if keep_older is None or i < keep_older:
                rows.append(("older", p))
            elif kept:
                rows.append(("keep", p))
            else:
                rows.append(("extra", p))
    return rows


def move_with_sides(p, dest_dir, apply):
    moved = []
    items = [p] + sides(p)
    for f in items:
        if f.parent == dest_dir:
            continue
        t = dest_dir / f.name
        if t.exists():
            sys.exit(f"Refused: {H.rel(t)} already exists; nothing more moved for {p.name}.")
    if apply:
        dest_dir.mkdir(parents=True, exist_ok=True)
    for f in items:
        if f.parent == dest_dir:
            continue
        t = dest_dir / f.name
        if apply:
            sz = _size(f)
            shutil.move(str(f), str(t))
            log("move", t, sz, f"from {f.parent.name}/")
        moved.append(f.name)
    return moved


def trash_with_sides(p, apply):
    gone = []
    for f in [p] + sides(p):
        if apply:
            sz = _size(f)
            where = H.trash(f)
            log("trash", f, sz, f"to {where}")
        gone.append(f.name)
    return gone


def refresh():
    """usage.py, then footage.py index: the tracker follows the moves."""
    for args in (["usage.py"], ["footage.py", "index"]):
        r = subprocess.run([sys.executable, "-I", str(HERE / args[0]), *args[1:]], capture_output=True, text=True)
        if r.returncode:
            tail = (r.stdout + r.stderr).strip().splitlines()
            print(f"  {args[0]}: failed: {tail[-1] if tail else 'no message'}")


def tidy(project_dirs, apply=False, keep=None, quiet=False):
    keep = H.keep_versions() if keep is None else max(0, int(keep))
    freed = 0.0
    for base in project_dirs:
        if not quiet:
            print(f"== {H.rel(base)}")
        for kind, p in plan(base, keep):
            mb = size_of(p) / 1e6
            if kind == "stay":
                if not quiet:
                    print(f"  stay   {p.parent.name + '/':16s} {p.name}  (shelved; left where it is)")
                continue
            where = base / "Latest" if kind == "latest" else (base / "Older Versions" if kind in ("older", "keep") else None)
            if where is not None:
                if p.parent != where:
                    move_with_sides(p, where, apply)
                if not quiet:
                    print(f"  {kind:6s} {where.name + '/':16s} {p.name}  ({mb:.0f} MB)" + (
                        "  (kept: .keep or posted/scheduled/ready)" if kind == "keep" else ""))
            else:
                trash_with_sides(p, apply)
                freed += mb
                if not quiet:
                    print(f"  {'TRASH' if apply else 'extra':6s} {p.parent.name + '/':16s} {p.name}  ({mb:.0f} MB)")
        st = base / "Style Tests"
        if apply and st.is_dir() and not any(x for x in st.iterdir() if x.name != ".DS_Store"):
            for x in st.iterdir():
                x.unlink()
            st.rmdir()
    if not quiet:
        rule = f"keep_versions {keep}" if keep else "keep_versions 0: every version is kept"
        if freed:
            verb = "moved to the Trash" if apply else "would move to the Trash"
            print(f"\n{verb}: about {freed / 1000:.2f} GB ({rule})" + ("" if apply else "  (dry run: add --apply)"))
        else:
            print(f"\nnothing to trash ({rule})" + ("" if apply else "  (dry run: add --apply to sort the folders)"))
    if apply:
        refresh()
    return freed


def project_dir_of(name, home_key=None):
    d = H.root() / H.project_ref(name, home_key)
    if not d.is_dir():
        sys.exit(f"No project '{name}' ({H.rel(d)} isn't there).")
    return d


def place(src, dest, side_files, home_key=None, brand=None):
    if len(Path(str(dest)).parts) < 2:
        sys.exit(f"Refused: say which project it's for: \"<project>/{Path(str(dest)).name}\" "
                 "(e.g. \"2026-03-14 Kitchen Remodel/Kitchen-Reveal_v3.mp4\").")
    dest_rel = Path(H.dest_ref(dest, home_key, brand))
    name = dest_rel.name
    if not VERSIONED.match(name):
        sys.exit("Refused: the name should end in _vN.mp4 (a version number), e.g. Kitchen-Reveal_v3.mp4")
    project = dest_rel.parent
    if project.name in H.OUTPUT_DIRS:                  # "<project>/Latest/NAME_v3.mp4" given: the project is above it
        project = project.parent
    target = f"{project.as_posix()}/Latest/{name}"
    r = subprocess.run([sys.executable, "-I", str(HERE / "finish.py"), str(src), target, "--no-tracker"])
    if r.returncode:
        sys.exit(r.returncode)
    stem = name[: -len(Path(name).suffix)]
    latest = H.root() / project / "Latest"
    for s in side_files:
        s = Path(s)
        suffix = s.name[s.name.index("."):] if "." in s.name else s.suffix
        # .srt / .chapters.txt / cover.jpg keep their kind, renamed to this version's stem
        new = f"{stem}-cover{s.suffix}" if "cover" in s.name.lower() else f"{stem}{suffix}"
        t = latest / new
        if not t.exists():
            shutil.copyfile(s, t)
            print(f"  side file: {new}")
    tidy([H.root() / project], apply=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("status")
    a.add_argument("projects", nargs="*")
    a.add_argument("--keep", type=int, help="pretend keep_versions is this")
    b = sub.add_parser("tidy")
    b.add_argument("projects", nargs="+")
    b.add_argument("--apply", action="store_true")
    b.add_argument("--keep", type=int, help="keep this many versions this time (0 = all), instead of keep_versions")
    c = sub.add_parser("place")
    c.add_argument("file")
    c.add_argument("dest")
    c.add_argument("--side", nargs="*", default=[])
    c.add_argument("--home", help="for a new project: the key of the home it goes in")
    c.add_argument("--brand", help="for a new project: the brand it's for (its home)")
    k = sub.add_parser("keep")
    k.add_argument("file")
    x = ap.parse_args()
    try:
        if x.cmd == "status":
            dirs = [project_dir_of(s) for s in x.projects] or H.projects()
            tidy(dirs, apply=False, keep=x.keep)
        elif x.cmd == "tidy":
            tidy([project_dir_of(s) for s in x.projects], apply=x.apply, keep=x.keep)
        elif x.cmd == "place":
            place(x.file, x.dest, x.side, x.home, x.brand)
        elif x.cmd == "keep":
            p = H.root() / H.dest_ref(x.file)
            if not p.is_file():
                sys.exit(f"No video at {H.rel(p)}.")
            (p.parent / (p.name + ".keep")).write_text("Keep this version (latest.py keep)\n")
            print(f"kept: {H.rel(p)}")
    except (KeyError, ValueError) as e:
        sys.exit(str(e).strip("'\""))


if __name__ == "__main__":
    main()
