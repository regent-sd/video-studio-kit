"""Where things are: the kit, its settings, projects and their footage, work and cache folders, and output names
that never overwrite a file.

Footage and videos live in the homes in the content folder (settings: content_root, homes; library/homes.py):
    <home>/Footage/<YYYY>/<YYYY-MM-DD>/<camera>/<clip>     camera originals by the day filmed, never edited
    <home>/Videos/<project>/Style Tests/                    where the builders write new videos
A "shoot" here is a video project ("2026-03-14 Kitchen Remodel"). Its footage is the clips whose log card names it
as their shoot, and any clip with no shoot on its card filmed on the day its name starts with. A content folder
still in the old per-shoot layout (<shoot>/Raw/<camera>/) works too until library/move_to_homes.py moves it.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
STYLES = KIT / "styles"
for _p in (KIT / "lib", KIT / "library"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import studio_config as sc  # noqa: E402
import homes as H  # noqa: E402

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".heic", ".webp"}
VERSION_DIRS = ("Style Tests", "Latest", "Older Versions", "Finished")


def is_video(p) -> bool:
    p = Path(p)
    return p.suffix.lower() in VIDEO_EXT and not p.name.startswith(".")


def _base(style: str, kind: str) -> Path:
    """work/ or cache/ for a style: <settings work_dir>/<style>/<kind>, or styles/<style>/<kind> in the kit
    (both are kept out of git)."""
    root = sc.get("work_dir")
    d = (Path(os.path.expanduser(root)) / style / kind) if root else (STYLES / style / kind)
    d.mkdir(parents=True, exist_ok=True)
    return d


def work_dir(style: str, name: str | None = None) -> Path:
    d = _base(style, "work")
    if name:
        d = d / safe_name(name)
        d.mkdir(parents=True, exist_ok=True)
    return d


def cache_dir(style: str = "shared") -> Path:
    return _base(style, "cache")


def safe_name(s: str) -> str:
    keep = "".join(c if c.isalnum() or c in "-_. " else "_" for c in str(s)).strip()
    return keep.replace(" ", "_") or "reel"


def content_root() -> Path:
    return H.root()


def words_path(media) -> Path:
    """Where a file's transcript is: a camera original's beside its log card (Footage Log/Cards/...), anything
    else's beside the file (<file>.words.txt)."""
    return H.words_path(media)


def _old_shoot(p: Path) -> bool:
    return (Path(p) / "Raw").is_dir()


def shoot_dir(shoot) -> Path:
    """A project folder from its name ("2026-03-14 Kitchen Remodel"), its title alone ("Demo Shoot": the newest
    "<date> Demo Shoot"), a day ("2026-03-14": that day's footage folder), a content-relative path, or a path.
    A project no home has yet: where it would go (the default home's Videos/<name>)."""
    s = str(shoot).strip().rstrip("/")
    p = Path(os.path.expanduser(s))
    if p.name == "Raw" and len(p.parts) > 1 and not p.exists() and not (content_root() / p).exists():
        return shoot_dir(str(p.parent))               # "<shoot>/Raw", the old layout's way of naming a shoot's clips
    if p.is_absolute():
        return p.resolve() if p.exists() else H.abspath(p).resolve()
    q = content_root() / p
    if q.exists() and (len(p.parts) > 1 or q in H.old_layout()):
        return q.resolve()                            # a content-relative path, or a shoot not moved to homes yet
    if len(p.parts) > 1 and p.exists():               # a folder relative to where the command runs
        return p.resolve()
    if H.DAY.match(s):
        for h in H.homes():
            d = h.footage / s[:4] / s
            if d.is_dir():
                return d
    found = H.find_project(s)
    if found:
        return found
    m = H.moved(q)
    if m is not None and m.exists():
        return m
    if q.exists():
        return q.resolve()
    if p.exists():
        return p.resolve()
    return H.project_dir(s)


def _rglob_videos(folder: Path) -> list[Path]:
    out = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        out += [Path(dirpath) / f for f in filenames if is_video(f)]
    return out


def _is_project(folder: Path) -> bool:
    h = H.home_of(folder)
    return bool(h) and Path(folder).resolve().parent == h.videos


def raw_clips(folder) -> list[Path]:
    """The video clips of a project (its footage: see the top of this file), of an old-layout shoot (its Raw/), or
    every video under any other folder (a day's footage, a camera folder, a folder of clips), sorted by name."""
    folder = Path(folder)
    if _old_shoot(folder):
        found = _rglob_videos(folder / "Raw")
    elif _is_project(folder):
        found = [c for c in H.project_clips(folder.name) if is_video(c)]
    elif folder.is_dir():
        found = _rglob_videos(folder)
    else:
        found = []
    return sorted(found, key=lambda p: str(p).lower())


def _parse_ref(p: Path):
    """(file name, camera, project) from a clip reference: "clip.mp4", "POV/clip.mp4", "Raw/POV/clip.mp4" or
    "<shoot>/Raw/POV/clip.mp4" (the old layout's names)."""
    parts = p.parts
    camera = project = None
    if "Raw" in parts:
        i = parts.index("Raw")
        if i > 0:
            project = parts[i - 1]
        if len(parts) - i > 2:
            camera = parts[i + 1]
    elif len(parts) >= 2:
        camera = parts[-2]
    return p.name, camera, project


def find_clip(name, shoot=None) -> Path:
    """A clip by path, content-relative path, or file name (or "<camera>/<file>", the way specs name clips): in the
    shoot's footage first, then anywhere in the homes. Paths from the old layout ("<shoot>/Raw/POV/clip.mp4") still
    work."""
    p = Path(os.path.expanduser(str(name)))
    if p.is_absolute():
        if p.exists():
            return p
        m = H.abspath(p)
        if m.exists():
            return m
    sd = shoot_dir(shoot) if shoot is not None else None
    if sd is not None and not p.is_absolute():
        for base in (sd, sd / "Raw"):                    # the old layout: a path inside the shoot
            if (base / p).is_file():
                return (base / p).resolve()
    if not p.is_absolute():
        q = H.abspath(p)
        if q.is_file():
            return q
    fname, camera, project = _parse_ref(p)
    if sd is not None:
        cands = [c for c in raw_clips(sd) if c.name == fname]
        if len(cands) > 1 and camera:
            cands = [c for c in cands if H.camera_of(c).lower() == camera.lower() or c.parent.name == camera] or cands
        if cands:
            return cands[0]
    hit = H.find_clip(fname, camera=camera, project=project or (sd.name if sd is not None else None))
    if hit:
        return hit
    if p.exists():
        return p.resolve()
    where = f" in {sd}" if sd is not None else ""
    same = [c for c in H.raw_clips() if c.name == fname]
    if len(same) > 1:
        raise FileNotFoundError(f"'{name}': {len(same)} clips have that name ({', '.join(H.rel(c) for c in same[:4])}). "
                                "Name the project (the spec's shoot), the camera folder (\"Camera/<file>\") or the path.")
    raise FileNotFoundError(f"No clip '{name}'{where} (or anywhere in the Footage folders).")


def shoot_of(path) -> Path | None:
    """The project a file belongs to: for a video in a project, that project; for footage, the project its log card
    names, else the one project named for its day, else a project named by the day itself; for the old layout, the
    folder holding its Raw/. None outside the content folder."""
    p = Path(path).resolve()
    for parent in p.parents:
        if parent.name == "Raw" and parent.parent != parent:
            return parent.parent
    h = H.home_of(p)
    if not h:
        return None
    if h.videos in p.parents:
        return h.videos / H.project_of(p)
    if h.footage in p.parents:
        name = H.suggest_project(p) or H.day_of(p)
        if name:
            return H.find_project(name) or (h.videos / name)
    return None


def project_folder(sd) -> Path:
    """Where a project's videos go for a folder the builders were given: a project, or an old-layout shoot, as it
    is; a folder inside a project, that project; a footage folder (a day or a camera), the one project named for
    that day, else a project named by the day itself."""
    sd = Path(sd)
    if _old_shoot(sd):
        return sd
    h = H.home_of(sd)
    if not h:
        return sd
    if sd == h.footage or h.footage in sd.parents:
        day = next((x for x in sd.relative_to(h.footage).parts if H.DAY.match(x)), "")
        names = sorted({d.name for d in H.projects() if day and d.name.startswith(day)})
        if len(names) == 1:
            return H.find_project(names[0])
        return h.videos / (day or "Footage")
    if h.videos in sd.parents and sd.parent != h.videos:
        return h.videos / H.project_of(sd)
    return sd


def clip_ref(clip) -> str:
    """How a spec names a clip: "<camera>/<file>" (find_clip finds it by that in the project or anywhere)."""
    p = Path(clip)
    for parent in p.parents:                         # the old layout: the path under Raw/
        if parent.name == "Raw":
            return str(p.relative_to(parent))
    return H.clip_ref(p)


def _versions(folder: Path, stem: str, ext: str) -> int:
    """The highest N of <stem>_vN<ext> in the folder or, when it's one of a project's version folders, in any of
    them (Finished/ with its subfolders)."""
    pat = re.compile(rf"^{re.escape(stem)}[_-]v(\d+){re.escape(ext)}$", re.I)
    dirs = [folder]
    proj = None
    if folder.name in VERSION_DIRS:
        proj = folder.parent
    elif folder.parent.name in VERSION_DIRS:          # e.g. Finished/YouTube
        proj = folder.parent.parent
    if proj is not None:
        dirs += [proj / d for d in VERSION_DIRS]
    hi = 0
    for d in dirs:
        if not d.is_dir():
            continue
        for f in (d.rglob("*") if d.name == "Finished" else d.iterdir()):
            m = pat.match(f.name)
            if m:
                hi = max(hi, int(m.group(1)))
    return hi


def next_version(folder, stem: str, ext: str = ".mp4") -> Path:
    """<folder>/<stem>_v1.mp4, or the next _vN: one more than the highest version of that name in the folder or, in
    a project, in any of its Style Tests/, Latest/, Older Versions/ and Finished/ folders (latest.py moves them)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    v = _versions(folder, stem, ext) + 1
    while (folder / f"{stem}_v{v}{ext}").exists():
        v += 1
    return folder / f"{stem}_v{v}{ext}"


def output_for(name: str, shoot=None, out=None, near=None, folder: str = "Style Tests") -> Path:
    """Where a builder writes its video. --out is used as given but never overwrites; otherwise the project's
    Style Tests/<name>_vN.mp4 (the project from `shoot`, or the one the clip `near` belongs to), or the work folder."""
    if out:
        o = Path(os.path.expanduser(str(out))).resolve()
        if o.exists():
            raise SystemExit(f"{o} already exists. Builders never overwrite a file: pick a new name (v2, v3...).")
        o.parent.mkdir(parents=True, exist_ok=True)
        return o
    sd = shoot_dir(shoot) if shoot is not None else (shoot_of(near) if near else None)
    if sd is None:
        return next_version(work_dir("renders"), safe_name(name))
    return next_version(project_folder(sd) / folder, safe_name(name))
