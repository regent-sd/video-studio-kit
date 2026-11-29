#!/usr/bin/env python3
"""Move a content folder from the old per-shoot layout into the homes layout (library/homes.py). Nothing is deleted.

The old layout (the kit before the homes) had one folder per shoot:
    <content>/<YYYY-MM-DD Title>/Raw/<camera>/<clip>   with <clip>.log.json and <clip>.words.txt beside it
    <content>/<YYYY-MM-DD Title>/Finished/, Style Tests/, Older Versions/, and anything else
    <content>/Footage Log/
The homes layout files footage by the day it was filmed and videos by project:
    <home>/Footage/<YYYY>/<YYYY-MM-DD>/<camera>/<clip>
    <home>/Footage Log/Cards/<YYYY>/<YYYY-MM-DD>/<camera>/<clip>.log.json and .words.txt
    <home>/Videos/<YYYY-MM-DD Title>/Finished/, Style Tests/, Older Versions/, ...

    .venv/bin/python -I library/move_to_homes.py plan [--home KEY] [--shoot-home "SHOOT=KEY" ...]
                     write the move list and print every move (nothing moves yet)
    .venv/bin/python -I library/move_to_homes.py apply     do the moves in the list, logging each one, then refresh
                                                           the Footage Log (usage.py, footage.py index)
    .venv/bin/python -I library/move_to_homes.py verify    every move is where the list says, same size; nothing is
                                                           left in the old layout
    .venv/bin/python -I library/move_to_homes.py undo      put everything back, newest move first, and the trackers
                                                           as they were before apply

What goes where:
  - Each camera original goes to Footage/<YYYY>/<YYYY-MM-DD>/<camera>/ in its home, by the day it was filmed: its log
    card's "recorded", else the date the file itself carries (the camera's creation date, a date and time in the file
    name, a photo's EXIF date), else the shoot folder's date, else the file's modified date. Its camera folder keeps
    its name (Raw/POV/... goes to .../POV/...). A file straight in Raw/ goes to the camera its card names, else Other.
    Two files that would land on the same name get a subfolder named after their shoot; nothing is renamed.
  - Its log card and transcript go to Footage Log/Cards/ on the same path; .LRF preview copies to Footage Log/Previews/;
    any other file named after it (its review notes, <clip>.notes.json) stays beside it.
  - Everything else in a shoot folder (Finished/, Style Tests/, Older Versions/, notes, maps, transcripts, credits)
    goes, folder by folder, to Videos/<shoot>/ in its home, so every video keeps its side files.
  - A shoot's home: --shoot-home, else --home, else the home of the brand most of its log cards (or tracked videos)
    name, else default_home. With one home (no "homes" in studio.json) that's the content folder itself.
  - The studio's Footage Log stays where it is. With several homes and none at the content folder, its old index,
    tracker and CSVs go to "Footage Log/Before homes/" (footage.py still reads that tracker for the statuses).
The list, the log of moves done and a copy of each tracker are in <content>/Footage Log/move-to-homes/.
<content>/Footage Log/moved-paths.json maps every old path to its new one, so specs, notes and build records that
name a file the old way still find it (homes.abspath()), and filmed-for.json keeps which shoot each clip came from
(a clip with no log card yet would otherwise lose it; footage.py prep puts it on the card).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import homes as H  # noqa: E402

SIDECAR = re.compile(r"^(?P<file>.+?\.[A-Za-z0-9]{2,5})\.(?P<kind>log\.json|words(?:\.[\w-]+)?\.txt)$", re.I)
GENERATED = ("footage-log.json", "Footage Log.csv", "Video Tracker.csv", "video-tracker.json")
BEFORE = "Before homes"


def mig_dir() -> Path:
    return H.studio_log() / "move-to-homes"


def plan_file() -> Path:
    return mig_dir() / "plan.json"


def done_file() -> Path:
    return mig_dir() / "done.csv"


def moved_file() -> Path:
    return H.studio_log() / "moved-paths.json"


def say(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- dates

def _tz():
    name = ""
    try:
        import studio_config as sc
        name = (sc.get("timezone") or "").strip()
    except Exception:
        pass
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:
            pass
    return dt.datetime.now().astimezone().tzinfo


def _local_date(s: str):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(_tz()).date().isoformat()
    except (ValueError, TypeError):
        return None


def _tags(p: Path) -> dict:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(p)],
                             capture_output=True, text=True, timeout=60).stdout
        return (json.loads(out or "{}").get("format") or {}).get("tags") or {}
    except Exception:
        return {}


def _photo_date(p: Path):
    try:
        from PIL import Image
        ex = Image.open(p).getexif()
        v = ex.get(36867) or (ex.get_ifd(0x8769) or {}).get(36867) or ex.get(306)
        if v:
            return dt.datetime.strptime(str(v)[:19], "%Y:%m:%d %H:%M:%S").date().isoformat()
    except Exception:
        pass
    try:   # Spotlight's content date, when it isn't just the file's own date (a photo with no date inside)
        out = subprocess.run(["mdls", "-raw", "-name", "kMDItemContentCreationDate", "-name", "kMDItemFSCreationDate",
                              str(p)], capture_output=True, text=True, timeout=30).stdout
        content, _, fs = out.partition("\0")
        content, fs = content.strip(), fs.strip()
        if content and content != "(null)" and content != fs:
            t = dt.datetime.strptime(content[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
            return t.astimezone(_tz()).date().isoformat()
    except Exception:
        pass
    return None


def file_date(p: Path, card: dict, shoot: str):
    """(YYYY-MM-DD, how) for a footage file: the day it was filmed."""
    rec = str(card.get("recorded") or "")
    if re.match(r"^\d{4}-\d{2}-\d{2}", rec):
        return rec[:10], "log card"
    suf = p.suffix.lower()
    if suf in H.PHOTO_EXT:
        d = _photo_date(p)
        if d:
            return d, "photo's own date"
    else:
        tags = _tags(p)
        d = _local_date(tags.get("com.apple.quicktime.creationdate") or "")
        if d:
            return d, "camera's creation date"
        m = re.search(r"(20\d{2})(\d{2})(\d{2})[_-]?(\d{2})(\d{2})(\d{2})", p.name)
        if m:
            try:
                return dt.date(int(m[1]), int(m[2]), int(m[3])).isoformat(), "file name"
            except ValueError:
                pass
        d = _local_date(tags.get("creation_time") or "")
        if d and not d.startswith("1970") and not d.startswith("1904"):
            return d, "file's creation time"
    m = H.DATED.match(shoot)
    if m:
        return m.group(1), "shoot folder (no date in the file)"
    return dt.date.fromtimestamp(p.stat().st_mtime).isoformat(), "file's modified date (no date anywhere else)"


# ---------------------------------------------------------------- the plan

def _card(raw_file: Path) -> dict:
    try:
        return json.loads(Path(str(raw_file) + ".log.json").read_text())
    except (OSError, ValueError):
        return {}


def _tracker_brands() -> dict:
    """{shoot: Counter(brand)} from the trackers as they are (old paths start with the shoot's name)."""
    out = {}
    files = [H.studio_log() / "video-tracker.json", H.studio_log() / BEFORE / "video-tracker.json"]
    files += [h.log / "video-tracker.json" for h in H.homes()]
    for f in files:
        try:
            rows = json.loads(f.read_text()).get("videos") or []
        except (OSError, ValueError):
            continue
        for v in rows:
            s = v.get("shoot") or str(v.get("file") or "").split("/")[0]
            if v.get("brand"):
                out.setdefault(s, Counter())[v["brand"]] += 1
    return out


def pick_home(S: Path, cards, forced, per_shoot, tbrands):
    if S.name in per_shoot:
        return H.home(per_shoot[S.name]), "--shoot-home"
    if forced:
        return H.home(forced), "--home"
    inside = H.home_of(S)
    if inside and inside.rel and S.parent == inside.root:
        return inside, "it's in that home's folder"
    votes = Counter(c.get("brand") for c in cards if c.get("brand")) or tbrands.get(S.name) or Counter()
    if votes:
        brand = votes.most_common(1)[0][0]
        h = H.home_for_brand(brand)
        return h, f"brand {brand}"
    return H.default_home(), "default home"


def _files(top: Path):
    for dirpath, dirnames, filenames in os.walk(top):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for f in sorted(filenames):
            if not f.startswith("."):
                yield Path(dirpath) / f


def _hidden(top: Path):
    """Hidden files and folders (other than .DS_Store) under a folder: they're left where they are."""
    out = []
    for dirpath, dirnames, filenames in os.walk(top):
        out += [Path(dirpath) / d for d in dirnames if d.startswith(".")]
        out += [Path(dirpath) / f for f in filenames if f.startswith(".") and f != ".DS_Store"]
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
    return out


def _folder_stats(p: Path):
    if p.is_file():
        return 1, p.stat().st_size
    n = sz = 0
    for f in p.rglob("*"):
        if f.is_file() and f.name != ".DS_Store":
            n += 1
            sz += f.stat().st_size
    return n, sz


def make_plan(forced=None, per_shoot=None):
    per_shoot = per_shoot or {}
    rows, notes, taken = [], [], set()
    tbrands = _tracker_brands()

    def claim(dst: Path):
        k = str(dst)
        if k in taken or dst.exists():
            return False
        taken.add(k)
        return True

    for S in H.old_layout():
        raw = S / "Raw"
        files = list(_files(raw)) if raw.is_dir() else []
        cards = [_card(f) for f in files if not SIDECAR.match(f.name)]
        h, why = pick_home(S, cards, forced, per_shoot, tbrands)
        notes.append(f"{S.name} -> {h.name} ({why})")
        by_name = {f: f for f in files}
        placed = {}                                     # raw file -> its new path (under h.footage)
        sidecars, previews = [], []
        for f in files:
            m = SIDECAR.match(f.name)
            if m and (f.parent / m["file"]) in by_name:
                sidecars.append((f, f.parent / m["file"]))
                continue
            if m:
                notes.append(f"left in place (a card or transcript whose file isn't there): {H.rel(f)}")
                continue
            if f.suffix.lower() in H.PREVIEW_EXT:
                previews.append(f)
                continue
            owner = next((o for o in by_name if o != f and o.parent == f.parent and f.name.startswith(o.name + ".")
                          and not SIDECAR.match(o.name)), None)
            if owner is not None:
                sidecars.append((f, owner))            # e.g. <clip>.notes.json: stays beside its clip
                continue
            r = f.relative_to(raw)
            card = _card(f)
            if len(r.parts) >= 2:
                cam, sub = r.parts[0], r.parts[1:-1]
            else:
                cam, sub = (str(card.get("camera") or "").strip() or "Other"), ()
            day, how = file_date(f, card, S.name)
            dst = H.day_dir(h, day, cam).joinpath(*sub) / f.name
            if not claim(dst):
                alt = H.day_dir(h, day, cam).joinpath(*sub) / S.name / f.name
                if not claim(alt):
                    notes.append(f"left in place (its name is taken in {H.rel(dst.parent)}): {H.rel(f)}")
                    continue
                notes.append(f"{f.name}: another file of that name is already in {H.rel(dst.parent)}, so it goes in "
                             f"a subfolder named after its shoot")
                dst = alt
            placed[f] = dst
            rows.append(dict(src=H.rel(f), dst=H.rel(dst), kind="footage", shoot=S.name, home=h.key, date=day, how=how,
                             size=f.stat().st_size))
        for f, owner in sidecars:
            if owner not in placed:
                notes.append(f"left in place (its file stays): {H.rel(f)}")
                continue
            r = placed[owner].relative_to(h.footage)
            if SIDECAR.match(f.name) and SIDECAR.match(f.name)["file"] == owner.name:
                dst, kind = h.cards / r.parent / f.name, "card"
            else:
                dst, kind = placed[owner].parent / f.name, "beside its clip"
            if not claim(dst):
                notes.append(f"left in place (already there): {H.rel(f)}")
                continue
            rows.append(dict(src=H.rel(f), dst=H.rel(dst), kind=kind, shoot=S.name, home=h.key,
                             date=H.day_of(placed[owner]), how="its clip", size=f.stat().st_size))
        for f in previews:
            twin = next((o for o in placed if o.parent == f.parent and o.stem == f.stem), None)
            if twin is not None:
                r = placed[twin].relative_to(h.footage)
                day, how = H.day_of(placed[twin]), "its clip"
            else:
                rr = f.relative_to(raw)
                cam = rr.parts[0] if len(rr.parts) >= 2 else "Other"
                day, how = file_date(f, {}, S.name)
                r = H.day_dir(h, day, cam).relative_to(h.footage) / f.name
            dst = h.previews / r.parent / f.name
            if not claim(dst):
                notes.append(f"left in place (already there): {H.rel(f)}")
                continue
            rows.append(dict(src=H.rel(f), dst=H.rel(dst), kind="preview", shoot=S.name, home=h.key, date=day, how=how,
                             size=f.stat().st_size))
        if raw.is_dir():
            for x in _hidden(raw):
                notes.append(f"hidden {'folder' if x.is_dir() else 'file'} left in place: {H.rel(x)}")
        project = h.videos / S.name
        for C in sorted(S.iterdir()):
            if C.name in ("Raw", ".DS_Store"):
                continue
            _plan_videos(C, project / C.name, S.name, h, rows, notes, claim)
    # the studio's Footage Log: with no home at the content folder, its old generated files step aside
    if not any(h.rel == "" for h in H.homes()):
        for name in GENERATED:
            f = H.studio_log() / name
            if f.is_file():
                dst = H.studio_log() / BEFORE / name
                if claim(dst):
                    rows.append(dict(src=H.rel(f), dst=H.rel(dst), kind="old log file", shoot="", home="",
                                     size=f.stat().st_size))
    return rows, notes


def _plan_videos(C: Path, dst: Path, shoot: str, h, rows, notes, claim):
    """A shoot's folder or file outside Raw/ goes to its project, whole; into an existing folder, one by one."""
    if dst.exists() and C.is_dir() and dst.is_dir():
        for x in sorted(C.iterdir()):
            if x.name != ".DS_Store":
                _plan_videos(x, dst / x.name, shoot, h, rows, notes, claim)
        return
    if not claim(dst):
        notes.append(f"left in place (already in the project): {H.rel(C)}")
        return
    n, sz = _folder_stats(C)
    rows.append(dict(src=H.rel(C), dst=H.rel(dst), kind="videos folder" if C.is_dir() else "videos file", shoot=shoot,
                     home=h.key, size=sz, files=n))


def cmd_plan(a):
    per = {}
    for s in a.shoot_home or []:
        name, _, key = s.rpartition("=")
        if not name or not key:
            sys.exit(f"--shoot-home takes \"SHOOT=KEY\", not {s!r}")
        H.home(key)
        per[name] = key
    if a.home:
        H.home(a.home)
    rows, notes = make_plan(a.home, per)
    if not rows:
        say("Nothing to move: no folder in the content folder is in the old per-shoot layout.")
        return 0
    mig_dir().mkdir(parents=True, exist_ok=True)
    plan_file().write_text(json.dumps({"made": dt.datetime.now().isoformat(timespec="seconds"),
                                       "content_root": str(H.root()), "moves": rows}, indent=1, ensure_ascii=False))
    for shoot in sorted({r["shoot"] for r in rows}):
        say(f"\n== {shoot or 'the studio Footage Log'}")
        for r in (x for x in rows if x["shoot"] == shoot):
            extra = f"  ({r['how']})" if r.get("how") and r["kind"] == "footage" else ""
            say(f"  {r['kind']:15s} {r['src']}\n  {'':15s} -> {r['dst']}{extra}")
    by = Counter((r["home"], r["kind"]) for r in rows)
    sizes = Counter()
    for r in rows:
        sizes[(r["home"], r["kind"])] += r.get("size", 0)
    say("\nSummary:")
    for (h, k), n in sorted(by.items()):
        say(f"  {h or '-':10s} {k:15s} {n:5d}   {sizes[(h, k)] / 1e9:6.2f} GB")
    guessed = [r for r in rows if r["kind"] == "footage" and not r["how"].startswith(("log card", "camera", "photo", "file name", "file's creation"))]
    if guessed:
        say(f"  {len(guessed)} file(s) dated from the shoot folder or the file's modified date (no date in the file)")
    for n in notes:
        say(f"  note: {n}")
    say(f"\nNothing has moved. The list is in {plan_file()}.\nNext: .venv/bin/python -I library/move_to_homes.py apply")
    return 0


# ---------------------------------------------------------------- apply, verify, undo

def _done_rows():
    try:
        return list(csv.DictReader(open(done_file())))
    except OSError:
        return []


def _write_moved_paths():
    files, folders = {}, {}
    for r in _done_rows():
        (folders if r.get("kind") == "videos folder" else files)[r["src"]] = r["dst"]
    try:
        plan = json.loads(plan_file().read_text())["moves"]
    except (OSError, ValueError, KeyError):
        plan = []
    done = {r["src"] for r in _done_rows()}
    for r in plan:                                     # anything else of a shoot: its project
        if r["src"] in done and r.get("shoot") and r["kind"].startswith("videos"):
            p = H.root() / r["dst"]
            h = H.home_of(p)
            old = Path(r["src"]).parts[0] if not h or not h.rel or not r["src"].startswith(h.rel + "/") \
                else "/".join(Path(r["src"]).parts[:len(Path(h.rel).parts) + 1])
            if h and H.project_of(p):
                folders.setdefault(old, H.rel(h.videos / H.project_of(p)))
    doc = {"about": "Where files went when library/move_to_homes.py moved this content folder into the homes layout: "
                    "old path -> new path, both relative to the content folder. library/homes.py abspath() reads it so "
                    "old paths in specs, notes and build records still find their file.",
           "updated": dt.datetime.now().isoformat(timespec="seconds"), "files": files, "folders": folders}
    f = moved_file()
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    os.replace(tmp, f)


def _backup_trackers():
    """A copy of every tracker before the first move (copied, so undo can put the statuses back as they were)."""
    b = mig_dir() / "trackers before"
    if b.is_dir():
        return
    b.mkdir(parents=True, exist_ok=True)
    seen = set()
    for f in [H.studio_log() / "video-tracker.json"] + [h.log / "video-tracker.json" for h in H.homes()]:
        if f.is_file() and str(f) not in seen:
            seen.add(str(f))
            shutil.copy2(f, b / (H.rel(f).replace("/", " » ")))


def _move(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(src, dst)
    except OSError as e:
        if e.errno != 18:                              # EXDEV: another drive; copy, then remove the original
            raise
        shutil.move(str(src), str(dst))


def _tidy(tops, keep=()):
    """Remove the folders the moves emptied (and the Finder's .DS_Store files in them). Never a file."""
    keep = {Path(k) for k in keep}
    for top in tops:
        if not top.exists():
            continue
        for dirpath, dirnames, filenames in sorted(os.walk(top), key=lambda x: -len(x[0])):
            d = Path(dirpath)
            names = [n for n in os.listdir(d)]
            if names and all(n == ".DS_Store" for n in names):
                (d / ".DS_Store").unlink()
                names = []
            if not names and d not in keep:
                try:
                    d.rmdir()
                except OSError:
                    pass


def refresh():
    for args in (["usage.py"], ["footage.py", "index"]):
        r = subprocess.run([sys.executable, "-I", str(HERE / args[0]), *args[1:]], capture_output=True, text=True)
        tail = (r.stdout + r.stderr).strip().splitlines()
        say(f"  {' '.join(args)}: " + ("done" if r.returncode == 0 else "failed") + ("" if not tail else f" ({tail[-1]})"))


def cmd_apply(a):
    try:
        plan = json.loads(plan_file().read_text())
    except (OSError, ValueError):
        sys.exit("No move list yet: run move_to_homes.py plan first.")
    if Path(plan.get("content_root", "")) != H.root():
        sys.exit(f"The list was made for {plan.get('content_root')}, but the content folder is now {H.root()}. "
                 "Run plan again.")
    rows = plan["moves"]
    done = {r["src"] for r in _done_rows()}
    dsts = Counter(r["dst"] for r in rows)
    twice = [d for d, n in dsts.items() if n > 1]
    if twice:
        sys.exit(f"Refused: the list sends two files to {twice[0]}. Run plan again.")
    _backup_trackers()
    new = not done_file().exists()
    n = skipped = 0
    with open(done_file(), "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["time", "src", "dst", "kind"])
        for r in rows:
            if r["src"] in done:
                continue
            src, dst = H.root() / r["src"], H.root() / r["dst"]
            if not src.exists():
                say(f"  not there any more, skipped: {r['src']}")
                skipped += 1
                continue
            if dst.exists():
                say(f"  already something at {r['dst']}, skipped: {r['src']}")
                skipped += 1
                continue
            _move(src, dst)
            w.writerow([dt.datetime.now().isoformat(timespec="seconds"), r["src"], r["dst"], r["kind"]])
            fh.flush()
            n += 1
    _write_moved_paths()
    done_now = {r["src"] for r in _done_rows()}
    H.note_filmed_for({r["dst"]: r["shoot"] for r in rows if r["kind"] == "footage" and r["src"] in done_now})
    shoots = {r["shoot"] for r in rows if r.get("shoot")}
    _tidy([H.root() / s for s in shoots] + [h.root / s for h in H.homes() if h.rel for s in shoots])
    say(f"{n} moves done" + (f", {skipped} skipped" if skipped else "") + f". Log: {done_file()}")
    if not a.no_index:
        say("Refreshing the Footage Log:")
        refresh()
    say("Next: .venv/bin/python -I library/move_to_homes.py verify")
    return 0


def cmd_verify(a):
    try:
        rows = json.loads(plan_file().read_text())["moves"]
    except (OSError, ValueError, KeyError):
        sys.exit("No move list: run move_to_homes.py plan first.")
    done = {r["src"]: r for r in _done_rows()}
    bad, waiting = [], []
    for r in rows:
        if r["src"] not in done:
            waiting.append(r["src"])
            continue
        p = H.root() / r["dst"]
        if not p.exists():
            bad.append(("missing", r["dst"]))
            continue
        if r.get("files") is not None:
            n, sz = _folder_stats(p)
            if (n, sz) != (r["files"], r["size"]):
                bad.append((f"now {n} files, {sz} bytes (was {r['files']}, {r['size']})", r["dst"]))
        elif r.get("size") is not None and p.is_file() and p.stat().st_size != r["size"]:
            bad.append(("size changed", r["dst"]))
        if (H.root() / r["src"]).exists():
            bad.append(("still at the old path too", r["src"]))
    left = H.old_layout()
    say(f"{len(rows)} moves in the list, {len(done)} done: {len(bad)} problem(s)")
    for b in bad[:40]:
        say("  ", *b)
    if waiting:
        say(f"  {len(waiting)} not moved yet (run apply): " + ", ".join(waiting[:8]))
    if left:
        say(f"  {len(left)} folder(s) still in the old layout:")
        for d in left:
            stuff = [H.rel(f) for f in _files(d)]
            say(f"    {H.rel(d)}: {len(stuff)} file(s)" + (f", e.g. {stuff[0]}" if stuff else ""))
    shoot_dirs = set()
    for r in rows:
        parts = Path(r["src"]).parts
        if r.get("shoot") and r["shoot"] in parts:
            shoot_dirs.add(H.root().joinpath(*parts[:parts.index(r["shoot"]) + 1]))
    hidden = [x for d in sorted(shoot_dirs) if d.is_dir() for x in _hidden(d)]
    if hidden:
        say(f"  {len(hidden)} hidden file(s) or folder(s) were left where they were: " + ", ".join(H.rel(x) for x in hidden[:6]))
    else:
        say("  nothing is left in the old layout")
    ok = not bad and not waiting and not left
    say("All good." if ok else "Not finished.")
    return 0 if ok else 1


def cmd_undo(a):
    moves = _done_rows()
    if not moves:
        sys.exit("Nothing to undo: no moves are logged.")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    back = skipped = 0
    for r in reversed(moves):
        dst, src = H.root() / r["dst"], H.root() / r["src"]
        if dst.exists() and not src.exists():
            _move(dst, src)
            back += 1
        else:
            say(f"  can't put back {r['dst']} ({'something is at ' + r['src'] if src.exists() else 'it is not there'})")
            skipped += 1
    b = mig_dir() / "trackers before"
    if b.is_dir():
        for f in b.iterdir():
            target = H.root() / f.name.replace(" » ", "/")
            if target.exists():
                shutil.copy2(target, target.with_name(f"{target.stem}.after-homes-{stamp}.json"))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            say(f"  tracker put back as it was: {H.rel(target)}")
        b.rename(b.with_name(f"trackers before.undone-{stamp}"))
    H.note_filmed_for({}, forget=[r["dst"] for r in moves if r.get("kind") == "footage"])
    done_file().rename(done_file().with_name(f"done.undone-{stamp}.csv"))
    if moved_file().exists():
        moved_file().rename(moved_file().with_name(f"moved-paths.undone-{stamp}.json"))
    made = set()                                       # the folders apply made for the moves, deepest first
    layout = {d for h in H.homes() for d in (h.root, h.footage, h.videos, h.log, h.cards, h.previews)} | {H.root()}
    for r in moves:
        d = (H.root() / r["dst"]).parent
        while d not in layout and H.root() in d.parents:
            made.add(d)
            d = d.parent
    for d in sorted(made, key=lambda x: -len(x.parts)):
        _tidy([d], keep=layout)
    _tidy([H.studio_log() / BEFORE])
    say(f"{back} moves undone" + (f", {skipped} couldn't be" if skipped else "") + ". The content folder is back in the "
        "old layout; run plan and apply again to move it.")
    return 0 if not skipped else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--home", help="put every shoot in this home (its key in studio.json homes)")
    p.add_argument("--shoot-home", action="append", help="\"SHOOT=KEY\": this shoot goes in that home")
    q = sub.add_parser("apply")
    q.add_argument("--no-index", action="store_true", help="don't run usage.py and footage.py index afterwards")
    sub.add_parser("verify")
    sub.add_parser("undo")
    a = ap.parse_args()
    try:
        if not H.root().is_dir():
            sys.exit(f"The content folder {H.root()} isn't there.")
        return {"plan": cmd_plan, "apply": cmd_apply, "verify": cmd_verify, "undo": cmd_undo}[a.cmd](a)
    except (KeyError, ValueError) as e:
        sys.exit(str(e).strip("'\""))


if __name__ == "__main__":
    sys.exit(main())
