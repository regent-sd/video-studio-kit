#!/usr/bin/env python3
"""Where the videos live: the homes in the content folder, all laid out alike.

    <content_root>/<home root>/
      Footage/<YYYY>/<YYYY-MM-DD>/<camera>/<file>   camera originals, by the day filmed; never renamed or edited
      Videos/<project>/                              Latest/, Finished/, Style Tests/, Older Versions/ and anything
                                                     else the project keeps (logos, credits)
      Footage Log/                                   this home's log index, video tracker, CSVs, version-log.csv
      Footage Log/Cards/<path under Footage>         each clip's <file>.log.json and <file>.words.txt
      Footage Log/Previews/<path under Footage>      small preview copies some cameras write (.LRF)
      _To Delete/                                    broken or duplicate files for the owner to clear
    <content_root>/Footage Log/                      the studio's own records: builds.jsonl, usage.json,
                                                     usage-added.json, effects-applied.json, moved-paths.json,
                                                     filmed-for.json

A home is a brand's (or a group of brands') place for footage and videos. Most studios have one: with no "homes"
in studio.json the content folder itself is the only home, so the studio's records and that home's log are the same
"Footage Log" folder. Several brands that should stay apart (a business and a personal channel, say) each get their
own home:

    "homes": [
      {"key": "work", "name": "Work", "root": "Work", "brands": ["my-brand"]},
      {"key": "personal", "name": "Personal", "root": "Personal", "brands": ["personal"]}
    ],
    "default_home": "work"

root is relative to content_root ("" is the content folder itself). brands are folder names in brands/; a video
project for a brand goes in the home that lists it, else in default_home (else the first home).

Every file is named everywhere (log index, tracker, notes, specs) by its path relative to content_root, e.g.
"Footage/2026/2026-03-14/Camera/C0041.MP4" or "Work/Videos/2026-03-14 Kitchen Remodel/Latest/Kitchen-Reveal_v2.mp4".
Paths from before the move to homes still find their file through <content_root>/Footage Log/moved-paths.json,
which library/move_to_homes.py writes (abspath()).

    python3 -I library/homes.py               the homes, their folders, and any old-layout shoot folders
    python3 -I library/homes.py make          make every home's Footage, Videos and Footage Log folders
    python3 -I library/homes.py where FILE    which home, project, camera and day a file is in, and its card
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
if str(KIT / "lib") not in sys.path:
    sys.path.insert(0, str(KIT / "lib"))
import studio_config as sc  # noqa: E402

FOOTAGE, VIDEOS, LOG, CARDS, PREVIEWS, TO_DELETE = "Footage", "Videos", "Footage Log", "Cards", "Previews", "_To Delete"
LAYOUT_DIRS = {FOOTAGE, VIDEOS, LOG, TO_DELETE}
VIDEO_EXT = {".mp4", ".mov", ".m4v"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".dng", ".webp", ".tif", ".tiff"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aif", ".aiff", ".flac"}
PREVIEW_EXT = {".lrf"}
OUTPUT_DIRS = {"Finished": "finished", "Latest": "latest", "Style Tests": "style test", "Older Versions": "older version"}
OLD_SHOOT_DIRS = {"Raw", "Finished", "Style Tests", "Older Versions"}   # a folder holding one of these is an old shoot
DAY = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
DATED = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:\b|$)")
CARD_SUFFIXES = (".log.json", ".words.txt")


@dataclass(frozen=True)
class Home:
    key: str
    name: str
    rel: str            # its folder, relative to content_root ("" = the content folder itself)
    brands: tuple
    root: Path

    @property
    def footage(self) -> Path:
        return self.root / FOOTAGE

    @property
    def videos(self) -> Path:
        return self.root / VIDEOS

    @property
    def log(self) -> Path:
        return self.root / LOG

    @property
    def cards(self) -> Path:
        return self.log / CARDS

    @property
    def previews(self) -> Path:
        return self.log / PREVIEWS

    @property
    def to_delete(self) -> Path:
        return self.root / TO_DELETE

    def as_dict(self) -> dict:
        return {"key": self.key, "name": self.name, "root": self.rel, "brands": list(self.brands)}


# ---------------------------------------------------------------- settings

_CACHE: dict = {}


def _stamp():
    f = sc.settings_file()
    ex = KIT / "studio.example.json"
    try:
        a = f.stat().st_mtime_ns
    except OSError:
        a = 0
    try:
        b = ex.stat().st_mtime_ns
    except OSError:
        b = 0
    return (str(f), a, b, os.environ.get("VS_CONTENT_ROOT", ""))


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-") or "home"


def _config() -> dict:
    """{root, homes: [Home], by_key, default, keep}, read from studio.json and cached until it changes."""
    st = _stamp()
    if _CACHE.get("stamp") == st:
        return _CACHE["cfg"]
    cfg = sc.load()
    if os.environ.get("VS_CONTENT_ROOT"):          # tests point every tool at another content folder this way
        cfg["content_root"] = os.environ["VS_CONTENT_ROOT"]
    if not cfg.get("content_root"):
        raise KeyError("studio.json has no content_root. Run the setup (START-HERE.md) or add it.")
    top = Path(cfg["content_root"]).expanduser().resolve()
    raw = cfg.get("homes") or []
    homes_ = []
    if not raw:
        homes_.append(Home("main", (cfg.get("owner") or "").strip() or "Studio", "", (), top))
    for i, h in enumerate(raw):
        if not isinstance(h, dict):
            raise ValueError(f"studio.json homes[{i}] should be an object with key, name, root and brands")
        name = str(h.get("name") or h.get("key") or f"Home {i + 1}").strip()
        key = str(h.get("key") or _slug(name)).strip()
        r = str(h.get("root") if h.get("root") is not None else name).strip()
        p = Path(os.path.expanduser(os.path.expandvars(r)))
        if p.is_absolute():
            p = p.resolve()
            if p != top and top not in p.parents:
                raise ValueError(f"studio.json home '{key}': root {r} isn't inside content_root ({top}). "
                                 "A home's root is a folder inside the content folder.")
            r = p.relative_to(top).as_posix() if p != top else ""
        r = r.strip("/").replace("\\", "/")
        if r in (".",):
            r = ""
        if ".." in Path(r).parts:
            raise ValueError(f"studio.json home '{key}': root {r!r} can't go up out of the content folder")
        brands = tuple(str(b) for b in (h.get("brands") or []) if str(b).strip())
        where = (top / r).resolve() if r else top
        if where != top and top not in where.parents:
            raise ValueError(f"studio.json home '{key}': {top / r} leads outside the content folder (a link to "
                             "another place?). A home's root must be a real folder inside content_root.")
        homes_.append(Home(key, name, r, brands, where))
    keys = [h.key for h in homes_]
    if len(set(keys)) != len(keys):
        raise ValueError(f"studio.json homes: two homes have the same key ({', '.join(keys)})")
    rels = [h.rel for h in homes_]
    if len(set(rels)) != len(rels):
        raise ValueError(f"studio.json homes: two homes have the same root ({', '.join(repr(r) for r in rels)})")
    for a in homes_:
        for b in homes_:
            if a is not b and b.rel and (a.rel == "" or b.rel.startswith(a.rel + "/")):
                inner = b.rel[len(a.rel) + 1:] if a.rel else b.rel
                if inner.split("/")[0] in LAYOUT_DIRS:
                    raise ValueError(f"studio.json homes: '{b.key}' (root {b.rel!r}) is inside '{a.key}''s "
                                     f"{inner.split('/')[0]} folder. Put each home in its own folder.")
    by_key = {h.key: h for h in homes_}
    want = str(cfg.get("default_home") or "").strip()
    if want and want not in by_key:
        raise ValueError(f"studio.json default_home is '{want}', but no home has that key ({', '.join(keys)})")
    try:
        keep = max(0, int(cfg.get("keep_versions") or 0))
    except (TypeError, ValueError):
        keep = 0
    out = {"root": top, "homes": homes_, "by_key": by_key, "default": by_key[want] if want else homes_[0], "keep": keep}
    _CACHE.update(stamp=st, cfg=out)
    return out


def root() -> Path:
    """The content folder (studio.json content_root), resolved. Every path in an index or tracker is relative to it."""
    return _config()["root"]


def homes(keys=None) -> list[Home]:
    """Every home (or the ones named by key), in studio.json order."""
    c = _config()
    if not keys:
        return list(c["homes"])
    return [home(k) for k in keys]


def home(key) -> Home:
    c = _config()
    if key not in c["by_key"]:
        raise KeyError(f"No home '{key}'. Homes: {', '.join(c['by_key'])}")
    return c["by_key"][key]


def default_home() -> Home:
    """Where a new project goes when nothing says which home: studio.json default_home, else the first home."""
    return _config()["default"]


def single() -> bool:
    """True for a studio with one home at the content folder itself (the usual case)."""
    hs = homes()
    return len(hs) == 1 and hs[0].rel == ""


def keep_versions() -> int:
    """studio.json keep_versions: how many versions of a video latest.py keeps (the newest included); 0 = all."""
    return _config()["keep"]


def studio_log() -> Path:
    """<content_root>/Footage Log: the studio's own records (build registry, usage, effects log, moved paths).
    With one home at the content folder it's also that home's Footage Log."""
    return root() / LOG


def home_for_brand(brand) -> Home:
    """The home a brand's projects go in: the one whose brands list it (or whose key or name is it), else the default."""
    b = str(brand or "").strip().lower()
    if b:
        for h in homes():
            if b in (x.lower() for x in h.brands) or b == h.key.lower() or b == h.name.lower():
                return h
    return default_home()


# ---------------------------------------------------------------- naming files

def _abs(p) -> Path:
    p = Path(os.path.expanduser(str(p)))
    if not p.is_absolute():
        p = root() / p
    return p.resolve()


def _under(p: Path, top: Path) -> bool:
    return p == top or top in p.parents


def home_of(p) -> Home | None:
    """The home a file or folder is in (the deepest one, when one home's root holds another's), or None."""
    p = _abs(p)
    best = None
    for h in homes():
        if _under(p, h.root) and (best is None or len(h.root.parts) > len(best.root.parts)):
            best = h
    return best


def rel(p) -> str:
    """'Footage/2026/2026-03-14/Camera/C0041.MP4': a file's path relative to the content folder, as every index,
    tracker and note names it. ValueError for a file outside the content folder."""
    return _abs(p).relative_to(root()).as_posix()


drive_path = rel   # another name for rel()


_MOVED: dict = {}


def _moved_map() -> dict:
    f = studio_log() / "moved-paths.json"
    try:
        st = f.stat().st_mtime_ns
    except OSError:
        return {"files": {}, "folders": {}}
    if _MOVED.get("stamp") != (str(f), st):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            d = {}
        _MOVED.update(stamp=(str(f), st), map={"files": d.get("files") or {}, "folders": d.get("folders") or {}})
    return _MOVED["map"]


def moved(ref) -> Path | None:
    """Where a file named the old way (before library/move_to_homes.py) is now, or None if it didn't move."""
    try:
        s = rel(ref)
    except ValueError:
        return None
    m = _moved_map()
    if s in m["files"]:
        return root() / m["files"][s]
    best = None
    for old, new in m["folders"].items():
        if (s == old or s.startswith(old + "/")) and (best is None or len(old) > len(best[0])):
            best = (old, new)
    if best:
        return root() / (best[1] + s[len(best[0]):])
    return None


def abspath(ref) -> Path:
    """A file from its content-relative path or a full path, following moved-paths.json for paths from before the
    move to homes. Returns the path it should be at even if it isn't there."""
    p = Path(os.path.expanduser(str(ref).strip()))
    q = p if p.is_absolute() else root() / p
    if q.exists():
        return q
    m = moved(q)
    if m is not None and m.exists():
        return m
    return q


# ---------------------------------------------------------------- the layout

def day_dir(h: Home, date: str, camera: str) -> Path:
    """Footage/<YYYY>/<YYYY-MM-DD>/<camera>: where a clip filmed that day goes."""
    date = str(date)[:10]
    if not DAY.match(date):
        raise ValueError(f"not a date: {date!r} (YYYY-MM-DD)")
    return h.footage / date[:4] / date / camera


def _under_footage(p):
    p = _abs(p)
    h = home_of(p)
    if h and h.footage in p.parents:
        return h, p.relative_to(h.footage)
    return None, None


def is_footage(p) -> bool:
    return _under_footage(p)[0] is not None


def card_path(clip) -> Path:
    """A clip's log card: <home>/Footage Log/Cards/<path under Footage>.log.json (beside the file outside Footage)."""
    h, r = _under_footage(clip)
    return (h.cards / r).with_name(r.name + ".log.json") if h else Path(str(_abs(clip)) + ".log.json")


def words_path(media) -> Path:
    """A file's transcript ("start-end word" per line). For a camera original it's beside its log card in
    Footage Log/Cards; for anything else (a finished video, a voiceover in a work folder) it's beside the file."""
    h, r = _under_footage(media)
    return (h.cards / r).with_name(r.name + ".words.txt") if h else Path(str(_abs(media)) + ".words.txt")


def preview_dir(clip) -> Path | None:
    """The folder a clip's preview copy goes in (Footage Log/Previews on the clip's path), or None outside Footage."""
    h, r = _under_footage(clip)
    return (h.previews / r).parent if h else None


def preview_path(clip) -> Path | None:
    """The clip's small preview copy if there is one (some cameras write an .LRF beside each clip)."""
    h, r = _under_footage(clip)
    if not h:
        return None
    for cand in (r.with_suffix(".LRF"), r.with_suffix(".lrf"), r.with_suffix(".preview.mp4")):
        if (h.previews / cand).exists():
            return h.previews / cand
    return None


def day_of(p) -> str:
    """The day a footage file was filmed, from its folder (Footage/<YYYY>/<YYYY-MM-DD>/...), or ""."""
    h, r = _under_footage(p)
    if h and len(r.parts) >= 3 and DAY.match(r.parts[1]):
        return r.parts[1]
    return ""


def camera_of(p) -> str:
    """The camera folder a footage file is in (Footage/<YYYY>/<day>/<camera>/...), or "" if it has none."""
    h, r = _under_footage(p)
    if not h:
        return ""
    parts = r.parts
    if len(parts) >= 4 and DAY.match(parts[1]):
        return parts[2]
    if len(parts) >= 2 and not DAY.match(parts[-2]) and not re.match(r"^\d{4}$", parts[-2]):
        return parts[-2]
    return ""


def _walk(top: Path, skip=()):
    if not top.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(top):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in skip)
        for f in sorted(filenames):
            if not f.startswith("."):
                yield Path(dirpath) / f


def footage_files(keys=None) -> list[Path]:
    """Every file in the homes' Footage folders: videos, photos, sound."""
    return [p for h in homes(keys) for p in _walk(h.footage)]


def raw_clips(keys=None) -> list[Path]:
    """Every camera original video in the homes' Footage folders."""
    return [p for p in footage_files(keys) if p.suffix.lower() in VIDEO_EXT]


def output_kind(p) -> str | None:
    """'finished', 'latest', 'style test' or 'older version' for a video in a project's folder of that name."""
    p = _abs(p)
    h = home_of(p)
    if not h or h.videos not in p.parents:
        return None
    for part in p.relative_to(h.videos).parts[1:-1]:
        if part in OUTPUT_DIRS:
            return OUTPUT_DIRS[part]
    return None


def outputs(keys=None, ext=VIDEO_EXT) -> list[Path]:
    """Every finished video, latest version, older version and style test in the homes' Videos folders."""
    ext = {e.lower() for e in ext}
    return [p for h in homes(keys) for p in _walk(h.videos) if p.suffix.lower() in ext and output_kind(p)]


def project_of(p) -> str:
    """The video project (Videos/<name>) a file is in; for footage, the day it was filmed. "" outside the homes."""
    p = _abs(p)
    h = home_of(p)
    if not h:
        return ""
    if h.videos in p.parents:
        return p.relative_to(h.videos).parts[0]
    if h.footage in p.parents:
        return day_of(p) or p.relative_to(h.footage).parts[0]
    return ""


def is_project_dir(p) -> bool:
    p = _abs(p)
    h = home_of(p)
    return bool(h) and p.parent == h.videos


def projects(keys=None) -> list[Path]:
    """Every video project folder (<home>/Videos/<name>), by name."""
    out = []
    for h in homes(keys):
        try:
            out += [d for d in h.videos.iterdir() if d.is_dir() and not d.name.startswith(".")]
        except OSError:
            pass
    return sorted(out, key=lambda d: (d.name, str(d)))


def project_names(keys=None) -> list[str]:
    """The video projects' names, newest first (what a project card's "shoots" names)."""
    return sorted({d.name for d in projects(keys)}, reverse=True)


def find_project(name, home_key=None) -> Path | None:
    """A project folder by its name ("2026-03-14 Kitchen Remodel"), or by its title alone ("Demo Shoot": the newest
    "<date> Demo Shoot"). None if no home has it; ValueError if the name is in two homes and home_key doesn't say."""
    s = str(name).strip().strip("/")
    if not s:
        return None
    keys = [home_key] if home_key else None
    hits = [h.videos / s for h in homes(keys) if (h.videos / s).is_dir()]
    if len(hits) > 1:
        raise ValueError(f"'{s}' is a project in more than one home ({', '.join(home_of(x).key for x in hits)}): "
                         "say which with --home")
    if hits:
        return hits[0]
    titled = [d for d in projects(keys) if re.match(r"^\d{4}-\d{2}-\d{2} ", d.name) and d.name[11:] == s]
    if titled:
        return sorted(titled, key=lambda d: d.name)[-1]
    return None


def project_dir(name, home_key=None, brand=None) -> Path:
    """A project's folder: the one a home already has, else where a new one goes (home_key's, else the brand's home,
    else the default home). Doesn't make it."""
    found = find_project(name, home_key)
    if found:
        return found
    h = home(home_key) if home_key else (home_for_brand(brand) if brand else default_home())
    return h.videos / str(name).strip().strip("/")


def project_ref(name, home_key=None, brand=None) -> str:
    """A project folder's content-relative path, from its name, its path or its folder."""
    s = str(name).strip().rstrip("/")
    p = Path(os.path.expanduser(s))
    if p.is_absolute() or (root() / s).is_dir():
        q = _abs(p)
        if is_project_dir(q):
            return rel(q)
    return rel(project_dir(s, home_key, brand))


def dest_ref(dest, home_key=None, brand=None) -> str:
    """Where an export goes, as a content-relative path. Takes "<project>/Latest/NAME_v3.mp4" (a project's name
    first: an existing project in whichever home has it, a new one in home_key's / the brand's / the default home),
    a content-relative path ("Videos/<project>/..." or "<home root>/Videos/<project>/..."), or a full path."""
    s = str(dest).strip()
    p = Path(os.path.expanduser(s))
    if p.is_absolute():
        return rel(p)
    for h in sorted(homes(), key=lambda x: -len(x.rel)):
        pre = (h.rel + "/") if h.rel else ""
        if s.startswith(pre) and s[len(pre):].split("/")[0] in LAYOUT_DIRS:
            return s
    first, _, rest = s.partition("/")
    return project_ref(first, home_key, brand) + ("/" + rest if rest else "")


def describe(p) -> dict:
    """What the pages need to group and label a file: {home, home_name, area ("videos", "footage" or ""), project,
    folder (Latest, Finished/YouTube...), day, camera, kind (output_kind), label}. label is "Work › 2026-03-14
    Kitchen Remodel › Latest" for a video, "Work › Footage › 2026-03-14 › Camera" for footage (the home's name left
    out when there's only one home)."""
    a = _abs(p)
    h = home_of(a)
    out = {"home": h.key if h else "", "home_name": h.name if h else "", "area": "", "project": "", "folder": "",
           "day": "", "camera": "", "kind": None, "label": ""}
    if not h:
        return out
    head = [] if single() else [h.name]
    if h.videos in a.parents:
        parts = a.relative_to(h.videos).parts
        out.update(area="videos", project=parts[0], folder="/".join(parts[1:-1]), kind=output_kind(a))
        out["label"] = " › ".join(head + list(parts[:-1]))
    elif h.footage in a.parents:
        out.update(area="footage", project=project_of(a), day=day_of(a), camera=camera_of(a))
        parts = a.relative_to(h.footage).parts
        mid = list(parts[1:-1]) if day_of(a) else list(parts[:-1])
        out["label"] = " › ".join(head + ["Footage"] + mid)
    else:
        out["label"] = " › ".join(head + list(a.relative_to(h.root).parts[:-1]))
    return out


def card_of(clip) -> dict:
    """A clip's log card, or {} if it has none (or it can't be read)."""
    try:
        return json.loads(card_path(clip).read_text())
    except (OSError, ValueError):
        return {}


_FILMED: dict = {}


def filmed_for_file() -> Path:
    """<content>/Footage Log/filmed-for.json: which project a clip with no log card yet was filmed for
    ({content-relative path: project name}). move_to_homes.py writes it from the old shoot folders."""
    return studio_log() / "filmed-for.json"


def _filmed_for() -> dict:
    f = filmed_for_file()
    try:
        st = f.stat().st_mtime_ns
    except OSError:
        return {}
    if _FILMED.get("stamp") != (str(f), st):
        try:
            d = json.loads(f.read_text()).get("clips") or {}
        except (OSError, ValueError, AttributeError):
            d = {}
        _FILMED.update(stamp=(str(f), st), map=d)
    return _FILMED["map"]


def note_filmed_for(entries: dict, forget=()) -> None:
    """Add {content-relative path: project} to filmed-for.json (and drop the paths in forget)."""
    f = filmed_for_file()
    try:
        d = json.loads(f.read_text())
    except (OSError, ValueError):
        d = {}
    clips = dict(d.get("clips") or {})
    clips.update({str(k): str(v) for k, v in entries.items() if v})
    for k in forget:
        clips.pop(str(k), None)
    doc = {"about": "Which video project each clip was filmed for, for clips whose log card doesn't say yet (a card's "
                    "\"shoot\" wins). Paths are relative to the content folder. Written by library/move_to_homes.py.",
           "clips": dict(sorted(clips.items()))}
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    os.replace(tmp, f)


def clip_shoot(clip) -> str:
    """The project a clip was filmed for, as recorded: its log card's "shoot", else filmed-for.json, else ""."""
    s = str(card_of(clip).get("shoot") or "").strip()
    if s:
        return s
    try:
        return str(_filmed_for().get(rel(clip)) or "").strip()
    except ValueError:
        return ""


def suggest_project(clip) -> str:
    """The project a clip was filmed for: its card's "shoot" (or filmed-for.json), else the one project named for
    its day, else ""."""
    s = clip_shoot(clip)
    if s:
        return s
    day = day_of(clip)
    if day:
        names = sorted({d.name for d in projects() if d.name.startswith(day)})
        if len(names) == 1:
            return names[0]
    return ""


def project_clips(project) -> list[Path]:
    """The camera originals a project uses: clips filmed for it (their log card's "shoot", or filmed-for.json), and
    clips filmed for nothing recorded yet on the day the project's name starts with."""
    name = Path(str(project)).name if (Path(str(project)).is_absolute() or os.sep in str(project)) else str(project)
    m = DATED.match(name)
    day = m.group(1) if m else ""
    out = []
    for c in raw_clips():
        s = clip_shoot(c)
        if s == name or (not s and day and day_of(c) == day):
            out.append(c)
    return sorted(out, key=lambda p: str(p).lower())


def find_clip(name, keys=None, camera=None, project=None) -> Path | None:
    """A camera original by file name, anywhere in the homes. When two clips share a name, camera (the folder) and
    project (the card's shoot, or the project's day) narrow it down. None if there's no clip, or still two."""
    n = Path(str(name)).name
    hits = [p for p in raw_clips(keys) if p.name == n] or [p for p in footage_files(keys) if p.name == n]
    if len(hits) > 1 and camera:
        hits = [p for p in hits if camera_of(p).lower() == str(camera).lower()] or hits
    if len(hits) > 1 and project:
        pn = Path(str(project)).name
        mine = [p for p in hits if clip_shoot(p) == pn]
        m = DATED.match(pn)
        hits = mine or ([p for p in hits if m and day_of(p) == m.group(1)] or hits)
    return hits[0] if len(hits) == 1 else None


def clip_ref(clip) -> str:
    """How a spec names a clip: "<camera>/<file>" for footage (find_clip and the builders find it by that), else
    its content-relative path, else its full path."""
    cam = camera_of(clip)
    if cam:
        return f"{cam}/{Path(clip).name}"
    try:
        return rel(clip)
    except ValueError:
        return str(clip)


def old_layout(top=None) -> list[Path]:
    """Folders still in the old per-shoot layout (a "<date> Title" folder whose Raw/, Finished/, Style Tests/ or
    Older Versions/ holds a file) in the content folder or a home's folder. library/move_to_homes.py moves them.
    Until it has, footage.py index won't rewrite the trackers (their statuses would be dropped)."""
    tops = [Path(top)] if top else [root()] + [h.root for h in homes() if h.rel]
    skip = LAYOUT_DIRS | {h.rel.split("/")[0] for h in homes() if h.rel}
    out = []
    for t in tops:
        try:
            kids = sorted(t.iterdir())
        except OSError:
            continue
        for d in kids:
            if not d.is_dir() or d.name.startswith((".", "_")) or (t == root() and d.name in skip) or d.name in LAYOUT_DIRS:
                continue
            if any(_has_files(d / x) for x in OLD_SHOOT_DIRS):
                out.append(d)
    return out


def _has_files(d: Path) -> bool:
    """True if a folder holds a file that isn't hidden (in it or any folder below that isn't hidden)."""
    if not d.is_dir():
        return False
    for _ in _walk(d):
        return True
    return False


def make(keys=None) -> list[Path]:
    """Make each home's Footage, Videos and Footage Log folders and the studio's Footage Log. Returns what it made."""
    made = []
    for d in [studio_log()] + [x for h in homes(keys) for x in (h.footage, h.videos, h.log)]:
        if not d.is_dir():
            d.mkdir(parents=True, exist_ok=True)
            made.append(d)
    return made


# ---------------------------------------------------------------- the trash

def trash(p) -> str:
    """Move a file or folder to the Trash, never deleting it: macOS's `trash` command (macOS 15 and later, or
    Homebrew's), which uses the right trash for the drive it's on; without one, the home's _To Delete folder on the
    same path. Returns where it went, in words."""
    p = Path(p)
    tool = None if os.environ.get("VS_NO_SYSTEM_TRASH") else shutil.which("trash")
    if tool:
        r = subprocess.run([tool, str(p)], capture_output=True, text=True)
        if r.returncode == 0 and not p.exists():
            return "the Trash"
    h = home_of(p)
    base = h.root if h else root()
    try:
        sub = _abs(p).relative_to(base)
    except ValueError:
        sub = Path(p.name)
    dest = base / TO_DELETE / sub
    stem, dot, rest = sub.name.partition(".")
    k = 2
    while dest.exists():
        dest = dest.with_name(f"{stem} ({k}){dot}{rest}")
        k += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), str(dest))
    return rel(dest)


# ---------------------------------------------------------------- the command line

def _show():
    c = _config()
    print(f"content folder: {c['root']}")
    print(f"studio records: {studio_log()}")
    for h in homes():
        tag = " (default)" if h is default_home() else ""
        print(f"\n{h.name} [{h.key}]{tag}: {h.root}" + (f"  brands: {', '.join(h.brands)}" if h.brands else ""))
        for label, d in (("Footage", h.footage), ("Videos", h.videos), ("Footage Log", h.log)):
            print(f"  {label + ':':13s} {'ok' if d.is_dir() else 'not made yet'}")
        if h.videos.is_dir():
            n = len([d for d in h.videos.iterdir() if d.is_dir()])
            print(f"  projects:     {n}")
    print(f"\nkeep_versions: {keep_versions() or 'all'}")
    old = old_layout()
    if old:
        print(f"\n{len(old)} folder(s) still in the old per-shoot layout: run library/move_to_homes.py plan")
        for d in old[:10]:
            print(f"  {d}")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "show"
    if cmd == "show":
        _show()
    elif cmd == "make":
        made = make()
        print("\n".join(f"made {d}" for d in made) or "every home's folders are there")
    elif cmd == "where":
        for a in argv[2:]:
            p = abspath(a)
            h = home_of(p)
            print(f"{a}\n  file:     {p}{'' if p.exists() else '  (not there)'}\n  home:     {h.name if h else '(none)'}")
            if h:
                print(f"  project:  {project_of(p)}\n  kind:     {'footage' if is_footage(p) else output_kind(p) or '-'}")
                if is_footage(p):
                    print(f"  day:      {day_of(p)}\n  camera:   {camera_of(p)}\n  card:     {card_path(p)}\n"
                          f"  words:    {words_path(p)}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except (KeyError, ValueError) as e:
        sys.exit(str(e).strip("'\""))
