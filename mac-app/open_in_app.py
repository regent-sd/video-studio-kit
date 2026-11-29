#!/usr/bin/env python3
"""Show a video or a studio page in the Video Studio Mac app (it opens the app if it's closed).

  .venv/bin/python mac-app/open_in_app.py "2026-03-14 Kitchen Remodel/Style Tests/remodel-v1.mp4"
  .venv/bin/python mac-app/open_in_app.py /full/path/to/video.mp4 --at 12.5
  .venv/bin/python mac-app/open_in_app.py /studio      (or /library, /grade, /radar, /assets, /studio/glossary)

A video is a path inside the content folder (content_root in studio.json) or the full path
to a file in it. A page starts with "/" and isn't a file. Uses the app's videostudio://
links; see mac-app/README.md.
"""
import argparse
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "lib"))
import studio_config as sc  # noqa: E402


def video_path(target: str) -> str:
    """The video as Video Review names it: its path inside the content folder."""
    p = Path(target).expanduser()
    if not p.is_absolute():
        return target
    p = p.resolve()
    try:
        root = sc.content_root().expanduser().resolve()
    except KeyError:
        return str(p)
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        print(f"note: {p} isn't in the content folder ({root}), so Video Review may not find it.", file=sys.stderr)
        return str(p)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("target", help="a video (path in the content folder, or full path) or a page starting with /")
    ap.add_argument("--at", type=float, help="seconds into the video")
    a = ap.parse_args()

    t = a.target
    if t.startswith("/") and not Path(t).exists():
        url = "videostudio://" + quote(t.lstrip("/"), safe="/?&=#%:+,.-_~")
    else:
        q = {"path": video_path(t)}
        if a.at is not None:
            q["t"] = f"{a.at:.2f}"
        url = "videostudio://video?" + urlencode(q, quote_via=quote)
    r = subprocess.run(["open", url])
    if r.returncode:
        sys.exit("Couldn't open the Video Studio app. Is it installed? Build it with mac-app/build.sh (mac-app/README.md).")
    print(url)


if __name__ == "__main__":
    main()
