"""Shared bits for the demo scripts: the clip list, where the demo shoot is, small helpers.

The demo shoot is a normal video project in your default home (library/homes.py), named by the day it was made,
with its clips filed as footage of that day:
    <home>/Videos/<YYYY-MM-DD> Demo Shoot/                  CREDITS.txt, .stock/, Style Tests/Samples, Style Tests/Effects
    <home>/Footage/<YYYY>/<YYYY-MM-DD>/<camera>/<clip>.mp4   the clips (Camera, POV, Phone, Screen)
    <home>/Footage Log/Cards/<YYYY>/<YYYY-MM-DD>/<camera>/<clip>.mp4.words.txt   transcripts, where the Footage Log keeps them
Every demo script finds the newest one by itself, so you can run them on different days. A folder outside the homes
given with --out/--shoot is laid out the old way (<folder>/Raw/<camera>/<clip>).
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent
KIT_ROOT = DEMO_DIR.parent
sys.path.insert(0, str(KIT_ROOT / "lib"))
import studio_config as sc  # noqa: E402
sys.path.insert(0, str(KIT_ROOT / "library"))
import homes as H  # noqa: E402

CLIPS_FILE = DEMO_DIR / "clips.json"
SCRIPT_FILE = DEMO_DIR / "narration.md"
STOCK_DIR = ".stock"          # inside the demo project: clips as downloaded, when a script replaced the footage copy
SHOOT_RE = re.compile(r"^\d{4}-\d{2}-\d{2} (.+)$")


def load_clips() -> dict:
    return json.loads(CLIPS_FILE.read_text())


def shoot_title() -> str:
    return load_clips().get("shoot_title") or "Demo Shoot"


def demo_home():
    """The home the demo goes in: the default brand's home (studio.json homes), else the default home."""
    return H.home_for_brand(sc.load().get("default_brand"))


def find_shoots(root: Path | None, title: str) -> list[Path]:
    """Every '<date> <title>' project in the homes (and, for a content folder not moved yet, every old-layout shoot
    folder of that name in root), oldest first."""
    out = [d for d in H.projects() if (m := SHOOT_RE.match(d.name)) and m.group(1) == title]
    if root and Path(root).is_dir():
        for p in Path(root).iterdir():
            m = SHOOT_RE.match(p.name)
            if p.is_dir() and m and m.group(1) == title and (p / "Raw").is_dir():
                out.append(p)
    return sorted(out, key=lambda p: (p.name, str(p)))


def shoot_dir(out: str | None = None, create: bool = False) -> Path:
    """The demo shoot (its project folder): --out if given, else the newest '<date> Demo Shoot' project, else a new
    one named for today in the default home (made only when create is True)."""
    if out:
        p = Path(out).expanduser().resolve()
    else:
        title = shoot_title()
        found = find_shoots(sc.content_root(), title)
        p = found[-1] if found else demo_home().videos / f"{_dt.date.today().isoformat()} {title}"
    if create:
        p.mkdir(parents=True, exist_ok=True)
    return p


def _new_layout(shoot: Path) -> bool:
    h = H.home_of(shoot)
    return bool(h) and Path(shoot).resolve().parent == h.videos and not (Path(shoot) / "Raw").is_dir()


def footage_dir(shoot: Path) -> Path:
    """Where the demo's clips are: the footage folder for the day the demo shoot is named for, in its home
    (Footage/<YYYY>/<YYYY-MM-DD>/), or <shoot>/Raw for a folder outside the homes."""
    shoot = Path(shoot)
    if not _new_layout(shoot):
        return shoot / "Raw"
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", shoot.name)
    day = m.group(1) if m else _dt.date.today().isoformat()
    return H.home_of(shoot).footage / day[:4] / day


def camera_dir(shoot: Path, camera: str) -> Path:
    """A camera folder of the demo's footage. clips.json may name it "Camera" or the old way, "Raw/Camera"."""
    cam = camera[4:] if camera.startswith("Raw/") else camera
    return footage_dir(shoot) / cam


def clip_path(shoot: Path, clip: dict) -> Path:
    return camera_dir(shoot, clip["camera"]) / clip["file"]


def stock_path(shoot: Path, clip: dict) -> Path:
    return Path(shoot) / STOCK_DIR / clip["file"]


def have_clip(shoot: Path, clip: dict) -> Path | None:
    """The downloaded file if it's there: in .stock once make_narration has voiced it, else in the footage folder.
    Downloads land under their final name only when complete, so a file there is a whole one
    (or one you saved by hand, which may be a different size than listed)."""
    for p in (stock_path(shoot, clip), clip_path(shoot, clip)):
        if p.is_file() and p.stat().st_size > 0:
            return p
    return None


def size_note(path: Path, clip: dict) -> str:
    want = int(clip.get("bytes") or 0)
    got = path.stat().st_size
    return "" if not want or got == want else f"{mb(got)}, not the {mb(want)} listed"


def mb(n: int | float) -> str:
    return f"{n / 1_000_000:.1f} MB"


def tool(name: str) -> str | None:
    return shutil.which(name)


def probe(path: Path) -> dict:
    """Duration, size and whether there's sound, from ffprobe. {} if ffprobe is missing or fails."""
    if not tool("ffprobe"):
        return {}
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return {}
    d = json.loads(r.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    return {
        "duration": float(d.get("format", {}).get("duration") or 0),
        "width": v.get("width"),
        "height": v.get("height"),
        "has_video": bool(v),
        "has_audio": any(s.get("codec_type") == "audio" for s in d.get("streams", [])),
    }


def read_script(path: Path = SCRIPT_FILE) -> list[str]:
    """The narration lines: every non-empty line under '## Script' in narration.md, up to the next heading."""
    lines, on = [], False
    for raw in path.read_text().splitlines():
        s = raw.strip()
        if s.startswith("## "):
            on = s[3:].strip().lower() == "script"
            continue
        if on and s and not s.startswith("<!--"):
            lines.append(s)
    if not lines:
        raise SystemExit(f"No lines under '## Script' in {path}.")
    return lines


def words_path(media: Path) -> Path:
    """A file's transcript, one 'start-end word' per line (seconds): for footage, beside its log card in the
    home's Footage Log/Cards (where the Footage Log and the builders look); anywhere else, <file>.words.txt."""
    return H.words_path(media)


def write_words(media: Path, words: list[tuple[float, float, str]]) -> Path:
    p = words_path(media)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(f"{a:.2f}-{b:.2f} {w}\n" for a, b, w in words))
    return p
