"""The Radar page's routes. review/review.py hands /radar and /api/radar/ here.

GET  /radar                          the page (radar/page.html)
GET  /api/radar/state                accounts, scored reels and the scoring settings
POST /api/radar/watch                {add: handle, why, group} or {remove: handle}
GET  /api/radar/breakdown?handle=&code=   a saved breakdown (<radar dir>/breakdowns/<handle>-<code>.md)
GET  /api/radar/own                  the owner's own reels: grades, trial advice, what the numbers say, notes (own.py)
POST /api/radar/own/trial            {code, on}: mark one of their reels as a trial reel, or not

The page only shows what radar.py has saved. Reading Instagram is Claude's job, in the owner's own Chrome.
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import parse_qs

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import radar as R  # noqa: E402


def handle(h, method, u):
    q = parse_qs(u.query)
    one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
    if u.path == "/radar":
        return h.send_bytes((HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
    api = u.path[len("/api/radar/"):]
    if api == "state":
        return h.send_json(R.build())
    if api == "watch":
        if method != "POST":
            raise ValueError("use POST")
        d = h.read_body()
        if d.get("add"):
            R.watch_add(d["add"], str(d.get("why") or "")[:200], str(d.get("group") or "")[:40])
        elif d.get("remove"):
            R.watch_remove(d["remove"])
        else:
            raise ValueError("give add or remove")
        return h.send_json(R.build())
    if api == "own":
        import own as O
        b = O.build()
        b["notes"] = O.notes()
        return h.send_json(b)
    if api == "own/trial":
        if method != "POST":
            raise ValueError("use POST")
        import own as O
        d = h.read_body()
        O.set_flag(str(d.get("code") or ""), "trial", bool(d.get("on")))
        return h.send_json({"ok": True})
    if api == "breakdown":
        handle_, code = R.clean_handle(one("handle")), one("code")
        if not R.CODE_RE.match(code):
            raise ValueError("bad reel code")
        f = R.breakdown_file(handle_, code)
        if not f.is_file():
            raise FileNotFoundError("breakdown")
        return h.send_json({"text": f.read_text()})
    raise FileNotFoundError(u.path)
