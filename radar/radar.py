#!/usr/bin/env python3
"""Radar: which reels in the accounts the owner watches are breaking out.

Claude reads each account's Reels tab in the owner's own signed-in Chrome (collect/reels_tab.js), and the
top few reels' own pages (collect/reel_page.js). This file keeps what was read, scores it and reports it.
It never talks to Instagram itself. How it all fits, and the rules every check keeps: README.md.

  radar.py watch list | add HANDLE [--why TEXT] [--group NAME] | remove HANDLE
  radar.py due                      accounts to check now, with their links
  radar.py js tab|reel [--store]    the script to run in Chrome for that page (--store: keep it in the tab)
  radar.py ingest [FILE]            save one Reels-tab reading (the script's text, from stdin or FILE)
  radar.py candidates               reels whose own page is worth opening for sends and caption
  radar.py detail [FILE]            save one reel-page reading (JSON from stdin or FILE)
  radar.py breakdowns               reels to break down next (README, "Breaking down a reel")
  radar.py report [--top N] [--all] [--json]

Where it keeps things: the "radar" settings in studio.json (radar.dir). Empty = this folder, kept out of git.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
if str(KIT / "lib") not in sys.path:
    sys.path.insert(0, str(KIT / "lib"))
import studio_config as sc  # noqa: E402


def settings():
    """The "radar" block of studio.json: dir, metricool_brand_id, metricool_brand_name."""
    s = sc.get("radar") or {}
    return s if isinstance(s, dict) else {}


def _base():
    d = str(settings().get("dir") or "").strip()
    return Path(os.path.expandvars(os.path.expanduser(d))) if d else HERE


BASE = _base()                         # the owner's radar data: never in git
DATA = BASE / "data"                   # one file per watched account: every reading of its reels
WATCH = BASE / "watchlist.json"        # the accounts (made on the first add)
BREAKDOWNS = BASE / "breakdowns"       # one file per reel Claude has broken down
CONFIG = HERE / "config.json"          # the scoring settings: part of the kit
WATCH_EXAMPLE = HERE / "watchlist.example.json"
TEMPLATE = HERE / "breakdown-template.md"
COLLECT = HERE / "collect"
IG = "https://www.instagram.com"

DEFAULTS = {
    "weights": {"outlier": 35, "speed": 25, "sends": 20, "likes": 10, "comments": 10},
    "full_marks": {"outlier_x": 10, "pace_from": 2, "pace_x": 20, "send_rate": 0.01, "like_rate": 0.05, "comment_rate": 0.01},
    "window_days": 21, "settled_days": 3, "settle_hours": 72, "baseline_days": 120, "every_hours": 12,
    "detail_top": 10, "detail_min_score": 20, "detail_fresh_hours": 24, "max_accounts": 40,
    "breakdown_min_score": 35, "breakdown_per_run": 2, "breakdown_for": "",
}
HARD_MAX_ACCOUNTS = 40   # the watchlist never holds more
MIN_EVERY_HOURS = 12     # an account is read at most twice a day
HANDLE_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
# "Comment STACK", "Comment “OS” and I'll send you…": a giveaway for commenting, which inflates comments and views.
BAIT_QUOTED = re.compile(r"\bcomment\s+(?:the\s+word\s+)?[\"“”'‘’]\s*\w+", re.I)
BAIT_CAPS = re.compile(r"\b[Cc]omment\s+[A-Z0-9]{2,}\b")
# A giveaway ("tag a friend to enter") buys comments and sends the same way.
GIVEAWAY = re.compile(r"\bgiveaway\b|\btag\s+a\s+friend\b|\bhow\s+to\s+enter\b|\bto\s+enter\s*:", re.I)


# ---------- small helpers ----------

def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def parse_count(s):
    """'41.4K' -> 41400, '1.3M' -> 1300000, '7,226' -> 7226, '' -> None. Numbers pass through."""
    if s is None or isinstance(s, bool):
        return None
    if isinstance(s, (int, float)):
        return int(s)
    t = str(s).strip().replace(",", "").replace(" ", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([KkMmBb]?)", t)
    if not m:
        return None
    mult = {"": 1, "k": 1_000, "m": 1_000_000, "b": 1_000_000_000}[m.group(2).lower()]
    return int(round(float(m.group(1)) * mult))


def posted_from_code(code):
    """An Instagram link code holds the post time (the first 41 bits of its id). None if it doesn't look like one."""
    if len(code) != 11 or any(c not in ALPHABET for c in code):
        return None
    n = 0
    for c in code:
        n = n * 64 + ALPHABET.index(c)
    dt = datetime.fromtimestamp(((n >> 23) + 1314220021721) / 1000, timezone.utc)
    if not (datetime(2012, 1, 1, tzinfo=timezone.utc) < dt < now_utc() + timedelta(days=2)):
        return None
    return dt.replace(microsecond=0)


def reel_url(code):
    return f"{IG}/reel/{code}/"


def read_json(p, default):
    try:
        return json.loads(Path(p).read_text())
    except FileNotFoundError:
        return default


def write_json(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, p)


def shown_path(p):
    """A path as the docs write it: from the kit root when it's inside the kit, else in full."""
    try:
        return str(Path(p).relative_to(KIT))
    except ValueError:
        return str(p)


def brand_name():
    """The default brand's name (brands/<default_brand>/brand.json), for "<brand> version" in a breakdown."""
    try:
        return sc.brand().get("name") or "your brand"
    except (FileNotFoundError, ValueError, OSError):
        return "your brand"


def config():
    c = read_json(CONFIG, {})
    out = json.loads(json.dumps(DEFAULTS))
    for k, v in c.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    out["breakdown_for"] = out.get("breakdown_for") or brand_name()
    # The guard-rails (README, "The rules every check keeps"): config.json can tighten them, never loosen them.
    out["max_accounts"] = max(1, min(int(out.get("max_accounts") or HARD_MAX_ACCOUNTS), HARD_MAX_ACCOUNTS))
    out["every_hours"] = max(float(out.get("every_hours") or MIN_EVERY_HOURS), MIN_EVERY_HOURS)
    return out


def clean_handle(h):
    h = str(h or "").strip().lstrip("@").strip("/")
    m = re.search(r"instagram\.com/([A-Za-z0-9._]+)", h)
    if m:
        h = m.group(1)
    if not HANDLE_RE.match(h):
        raise ValueError(f"not an Instagram handle: {h!r}")
    return h.lower()


# ---------- watchlist ----------

def watchlist():
    w = read_json(WATCH, None)
    if w is None:  # nothing added yet: start from the kit's empty example
        w = read_json(WATCH_EXAMPLE, {})
        w = {k: v for k, v in w.items() if k.startswith("_")}
        w["accounts"] = []
    w.setdefault("accounts", [])
    return w


def watch_add(handle, why="", group=""):
    handle = clean_handle(handle)
    w = watchlist()
    for a in w["accounts"]:
        if a["handle"] == handle:
            if why:
                a["why"] = why
            if group:
                a["group"] = group
            write_json(WATCH, w)
            return a
    if len(w["accounts"]) >= config()["max_accounts"]:
        raise ValueError(f"the watchlist is full ({config()['max_accounts']} accounts); remove one first")
    a = {"handle": handle, "why": why, "group": group, "added": now_utc().strftime("%Y-%m-%d")}
    w["accounts"].append(a)
    write_json(WATCH, w)
    return a


def watch_remove(handle):
    handle = clean_handle(handle)
    w = watchlist()
    n = len(w["accounts"])
    w["accounts"] = [a for a in w["accounts"] if a["handle"] != handle]
    if len(w["accounts"]) == n:
        raise ValueError(f"@{handle} isn't on the watchlist")
    write_json(WATCH, w)
    return {"removed": handle, "note": f"its readings are kept in {shown_path(DATA)}"}


def account_file(handle):
    return DATA / f"{clean_handle(handle)}.json"


def load_account(handle):
    return read_json(account_file(handle), {"handle": clean_handle(handle), "followers": None, "checks": [], "reels": {}})


# ---------- saving what Chrome read ----------

def ingest(payload, at=None, allow_new=False):
    """One Reels-tab reading: {handle, followers, rows: [[code, views, likes, comments, pinned], ...]}."""
    at = at or now_utc()
    handle = clean_handle(payload.get("handle"))
    if handle not in {a["handle"] for a in watchlist()["accounts"]}:
        if not allow_new:
            raise ValueError(f"@{handle} isn't on the watchlist (radar.py watch add {handle})")
        watch_add(handle)
    rows = payload.get("rows") or []
    if not rows:
        raise ValueError(f"no reels in the reading for @{handle}: is the Reels tab loaded and signed in?")
    cfg = config()
    acct = load_account(handle)
    f = parse_count(payload.get("followers"))
    if f:
        acct["followers"] = f
    stamp, new, seen = iso(at), 0, 0
    for row in rows:
        code = str(row[0])
        if not CODE_RE.match(code):
            continue
        views = parse_count(row[1])
        if views is None:
            continue
        likes = parse_count(row[2]) if len(row) > 2 else None
        comments = parse_count(row[3]) if len(row) > 3 else None
        r = acct["reels"].get(code)
        if r is None:
            p = posted_from_code(code)
            r = acct["reels"][code] = {"posted": iso(p) if p else None, "first_seen": stamp, "series": []}
            new += 1
        r["pinned"] = bool(row[4]) if len(row) > 4 else False
        pt = [stamp, views, likes, comments]
        if r["series"] and (at - parse_iso(r["series"][-1][0])) < timedelta(minutes=30):
            r["series"][-1] = pt
        else:
            r["series"].append(pt)
        seen += 1
    if not seen:
        raise ValueError(f"none of the rows for @{handle} could be read")
    # Old reels only need their first and latest reading.
    for r in acct["reels"].values():
        born = parse_iso(r["posted"] or r["first_seen"])
        if (at - born).days > cfg["window_days"] + 7 and len(r["series"]) > 2:
            r["series"] = [r["series"][0], r["series"][-1]]
    acct["checks"] = (acct["checks"] + [stamp])[-60:]
    write_json(account_file(handle), acct)
    return {"handle": handle, "reels_read": seen, "new": new, "checks": len(acct["checks"]), "at": stamp}


def find_reel(code, handle=None):
    handles = [clean_handle(handle)] if handle else [a["handle"] for a in watchlist()["accounts"]]
    for h in handles:
        acct = load_account(h)
        if code in acct["reels"]:
            return acct
    if handle:
        return find_reel(code)
    return None


def detail(payload, at=None):
    """One reel-page reading: {code, handle, likes, comments, reposts, sends, caption}."""
    if payload.get("error"):
        raise ValueError(payload["error"])
    at = at or now_utc()
    code = str(payload.get("code") or "")
    if not CODE_RE.match(code):
        raise ValueError("no reel code in the reading")
    acct = find_reel(code, payload.get("handle") or None)
    if acct is None:
        raise ValueError(f"reel {code} isn't in any watched account's readings yet (ingest its Reels tab first)")
    d = {"at": iso(at)}
    for k in ("likes", "comments", "reposts", "sends"):
        d[k] = parse_count(payload.get(k))
    d["caption"] = re.sub(r"\s+", " ", str(payload.get("caption") or "")).strip()[:600]
    # A collab post sits on the watched account's Reels tab but belongs to someone else.
    owner = str(payload.get("handle") or "").strip().lower()
    d["owner"] = owner if HANDLE_RE.match(owner) and owner != acct["handle"] else None
    acct["reels"][code]["detail"] = d
    write_json(account_file(acct["handle"]), acct)
    return {"handle": acct["handle"], "code": code, **{k: d[k] for k in ("likes", "comments", "reposts", "sends")}}


# ---------- scoring ----------

def _log_scale(x, lo, hi):
    """0 at lo, 1 at hi, logarithmic in between."""
    if x is None or x <= lo:
        return 0.0
    return min(1.0, math.log(x / lo) / math.log(hi / lo))


def _lin(x, full):
    if x is None or x <= 0:
        return 0.0
    return min(1.0, x / full)


def is_bait(caption, likes, comments):
    if likes and comments and comments > likes:
        return True
    return bool(caption and (BAIT_QUOTED.search(caption) or BAIT_CAPS.search(caption)))


def score_account(acct, cfg, now):
    reels = acct.get("reels") or {}
    info = {}
    for code, r in reels.items():
        if not r.get("series"):
            continue
        born = parse_iso(r["posted"] or r["first_seen"])
        info[code] = {"age_h": max((now - born).total_seconds() / 3600, 0.5), "views": r["series"][-1][1], "pinned": bool(r.get("pinned"))}

    def usual(skip=None):
        """The account's usual views: the middle value of its settled, unpinned reels."""
        pool = [v["views"] for c, v in info.items() if c != skip and not v["pinned"]
                and cfg["settled_days"] * 24 <= v["age_h"] <= cfg["baseline_days"] * 24]
        if len(pool) < 4:
            pool = [v["views"] for c, v in info.items() if c != skip and not v["pinned"]]
        return statistics.median(pool) if len(pool) >= 3 else None

    W, F = cfg["weights"], cfg["full_marks"]
    rows = []
    for code, r in reels.items():
        if code not in info:
            continue
        last = r["series"][-1]
        age_h, views = info[code]["age_h"], last[1]
        d = r.get("detail") or {}
        likes = d.get("likes") if d.get("likes") is not None else last[2]
        comments = d.get("comments") if d.get("comments") is not None else last[3]
        sends, reposts, caption = d.get("sends"), d.get("reposts"), d.get("caption") or ""
        base = usual(code)

        # Speed: views gained per hour since the check before, or since posting on a first check.
        prev = None
        for pt in reversed(r["series"][:-1]):
            if (parse_iso(last[0]) - parse_iso(pt[0])).total_seconds() >= 3600:
                prev = pt
                break
        vph_life = views / age_h
        vph_recent = None
        if prev:
            hours = (parse_iso(last[0]) - parse_iso(prev[0])).total_seconds() / 3600
            vph_recent = max(0, views - prev[1]) / hours
        vph = vph_recent if vph_recent is not None else vph_life
        normal_vph = base / cfg["settle_hours"] if base else None
        outlier = views / base if base else None
        pace = vph / normal_vph if normal_vph else None
        rate = lambda n: (n / views) if (n is not None and views) else None  # noqa: E731
        like_rate, comment_rate, send_rate = rate(likes), rate(comments), rate(sends)
        giveaway = bool(caption and GIVEAWAY.search(caption))
        bait = is_bait(caption, likes, comments) and not giveaway
        bought = bait or giveaway

        w = dict(W)
        if sends is None:  # not read yet: its points go to outlier and speed, in proportion
            extra, both = w["sends"], w["outlier"] + w["speed"]
            w["outlier"] += extra * W["outlier"] / both
            w["speed"] += extra * W["speed"] / both
            w["sends"] = 0
        parts = {
            "outlier": w["outlier"] * _log_scale(outlier, 1, F["outlier_x"]),
            "speed": w["speed"] * _log_scale(pace, F["pace_from"], F["pace_x"]),
            "sends": w["sends"] * _lin(send_rate, F["send_rate"]),
            "likes": w["likes"] * _lin(like_rate, F["like_rate"]),
            "comments": 0.0 if bought else w["comments"] * _lin(comment_rate, F["comment_rate"]),
        }
        flags = []
        if bait:
            flags.append("comment bait")
        if giveaway:
            flags.append("giveaway")
        if d.get("owner"):
            flags.append(f"collab with @{d['owner']}")
        if info[code]["pinned"]:
            flags.append("pinned")
        if vph_recent is None:
            flags.append("first check")
        if sends is None:
            flags.append("sends not read")
        if base is None:
            flags.append("needs more history")
        if vph_recent is None:
            trend = "new"
        elif normal_vph and vph_recent >= 2 * normal_vph:
            trend = "climbing"
        elif normal_vph and vph_recent >= 0.5 * normal_vph:
            trend = "steady"
        else:
            trend = "flat"
        rows.append({
            "handle": acct["handle"], "code": code, "url": reel_url(code),
            "posted": r.get("posted"), "age_hours": round(age_h, 1),
            "views": views, "likes": likes, "comments": comments, "sends": sends, "reposts": reposts,
            "caption": caption, "usual_views": round(base) if base else None,
            "outlier": round(outlier, 2) if outlier else None,
            "views_per_hour": round(vph), "views_per_hour_since_posting": round(vph_life),
            "pace": round(pace, 2) if pace is not None else None, "trend": trend,
            "like_rate": like_rate, "comment_rate": comment_rate, "send_rate": send_rate,
            "flags": flags, "parts": {k: round(v, 1) for k, v in parts.items()},
            "parts_max": {k: round(v, 1) for k, v in w.items()},
            "score": round(sum(parts.values())) if base else None,
            "checks": len(r["series"]), "last_check": last[0],
            "breakdown": breakdown_file(acct["handle"], code).exists(),
        })
    summary = {
        "handle": acct["handle"], "followers": acct.get("followers"), "reels": len(info),
        "usual_views": round(usual()) if usual() else None,
        "last_check": acct["checks"][-1] if acct.get("checks") else None, "checks": len(acct.get("checks") or []),
    }
    return summary, rows


def build(now=None):
    now = now or now_utc()
    cfg = config()
    accounts, rows = [], []
    for a in watchlist()["accounts"]:
        summary, rs = score_account(load_account(a["handle"]), cfg, now)
        accounts.append({**a, **summary})
        rows += rs
    rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0), -r["views"]))
    for r in rows:
        r["in_window"] = r["age_hours"] <= cfg["window_days"] * 24 and "pinned" not in r["flags"]
    checks = [a["last_check"] for a in accounts if a["last_check"]]
    return {"generated": iso(now), "last_check": max(checks) if checks else None, "config": cfg, "accounts": accounts,
            "rows": rows, "breakdowns": breakdown_list(rows)}


def due(now=None):
    now = now or now_utc()
    cfg = config()
    out = []
    for a in watchlist()["accounts"][: cfg["max_accounts"]]:
        acct = load_account(a["handle"])
        last = parse_iso(acct["checks"][-1]) if acct.get("checks") else None
        if last is None or (now - last) >= timedelta(hours=cfg["every_hours"] - 1):
            out.append({"handle": a["handle"], "url": f"{IG}/{a['handle']}/reels/",
                        "first_check": last is None, "last_check": iso(last) if last else None})
    return out


def candidates(now=None):
    """Reels whose own page is worth opening: the top of the window, where sends haven't been read lately."""
    now = now or now_utc()
    cfg = config()
    out = []
    for r in build(now)["rows"]:
        if not r["in_window"] or r["score"] is None or r["score"] < cfg["detail_min_score"]:
            continue
        acct = load_account(r["handle"])
        d = acct["reels"][r["code"]].get("detail")
        if d and (now - parse_iso(d["at"])) < timedelta(hours=cfg["detail_fresh_hours"]):
            continue
        out.append({"handle": r["handle"], "code": r["code"], "url": r["url"], "score": r["score"]})
        if len(out) >= cfg["detail_top"]:
            break
    return out


def breakdown_file(handle, code):
    return BREAKDOWNS / f"{clean_handle(handle)}-{code}.md"


def breakdowns_due(now=None):
    """Reels worth breaking down next: in the window, at or over the score line, sends already read, no
    breakdown yet. Giveaways are left out: there is nothing in them to remake."""
    cfg = config()
    out = []
    for r in build(now)["rows"]:
        if not r["in_window"] or r["score"] is None or r["score"] < cfg["breakdown_min_score"]:
            continue
        if r["breakdown"] or "giveaway" in r["flags"] or "sends not read" in r["flags"]:
            continue
        out.append({"handle": r["handle"], "code": r["code"], "url": r["url"], "score": r["score"],
                    "views": r["views"], "outlier": r["outlier"], "flags": r["flags"], "caption": r["caption"],
                    "write_to": shown_path(breakdown_file(r["handle"], r["code"])),
                    "template": shown_path(TEMPLATE), "for": cfg["breakdown_for"]})
        if len(out) >= cfg["breakdown_per_run"]:
            break
    return out


def breakdown_list(rows):
    """Every saved breakdown, newest first, with its reel's current numbers when the reel is still on record."""
    by_key = {(r["handle"], r["code"]): r for r in rows}
    out = []
    files = sorted(BREAKDOWNS.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True) if BREAKDOWNS.is_dir() else []
    for f in files:
        handle, _, code = f.stem.partition("-")
        # a handle can't hold a dash, so the first dash is the split; a code can
        if not (HANDLE_RE.match(handle) and CODE_RE.match(code)):
            continue
        text = f.read_text()
        first = next((ln for ln in text.splitlines() if ln.startswith("# ")), "# " + f.stem)
        r = by_key.get((handle, code)) or {}
        out.append({"handle": handle, "code": code, "title": first[2:].strip(), "file": f.name,
                    "written": iso(datetime.fromtimestamp(f.stat().st_mtime, timezone.utc)),
                    "score": r.get("score"), "views": r.get("views"), "outlier": r.get("outlier"),
                    "url": reel_url(code)})
    return out


# ---------- the report ----------

def short(n):
    if n is None:
        return "?"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n / 1000:.0f}K"
    if n >= 1000:
        return f"{n / 1000:.1f}K"
    return str(n)


def age_text(hours):
    if hours < 36:
        return f"{hours:.0f} h old"
    return f"{hours / 24:.0f} days old"


def times(x):
    if x is None:
        return "?"
    return f"{x:.0f}x" if x >= 10 else f"{x:.1f}x"


def pct(x):
    return "?" if x is None else f"{x * 100:.1f}%"


def report_text(top=10, everything=False):
    b = build()
    rows = [r for r in b["rows"] if r["score"] is not None and (everything or r["in_window"])]
    lines = [f"Radar: {len(b['accounts'])} accounts, last check {b['last_check'] or 'never'}"]
    if not b["accounts"]:
        lines.append("No accounts on the watchlist yet (radar.py watch add HANDLE, or the Radar page's Accounts tab).")
    elif not rows:
        lines.append("Nothing scored yet. Run a check first (radar.py due).")
    for i, r in enumerate(rows[:top], 1):
        lines.append(
            f"{i:>2}. {r['score']:>3}  @{r['handle']}  {short(r['views'])} views, {times(r['outlier'])} usual, "
            f"{short(r['views_per_hour'])}/h ({r['trend']}), {age_text(r['age_hours'])}"
        )
        lines.append(
            f"        likes {pct(r['like_rate'])}  comments {pct(r['comment_rate'])}  sends {pct(r['send_rate'])}"
            + (f"  [{', '.join(r['flags'])}]" if r["flags"] else "")
        )
        if r["caption"]:
            lines.append(f"        {r['caption'][:110]}")
        lines.append(f"        {r['url']}")
    return "\n".join(lines)


def parse_tab_text(raw):
    """The plain text collect/reels_tab.js returns: 'radar1 handle followers rows', then a line per reel."""
    lines = [ln.strip() for ln in raw.replace("MORE", "").splitlines() if ln.strip()]
    head = lines[0].split()
    if len(head) != 4 or head[0] != "radar1":
        raise ValueError("the reading doesn't start with a 'radar1 handle followers rows' line")
    rows = []
    for ln in lines[1:]:
        f = ln.split()
        if len(f) < 4:
            raise ValueError(f"a cut-off line in the reading: {ln!r} (join the pieces from window.__radar)")
        rows.append([f[0]] + [None if x == "-" else x for x in f[1:4]] + [1 if len(f) > 4 and f[4] == "p" else 0])
    if len(rows) != int(head[3]):
        raise ValueError(f"the reading says {head[3]} reels but has {len(rows)}: a piece is missing (window.__radar.slice(900))")
    return {"handle": head[1], "followers": None if head[2] == "-" else head[2], "rows": rows}


def _payload(path):
    raw = Path(path).read_text() if path else sys.stdin.read()
    if raw.lstrip().startswith("radar1 "):
        return parse_tab_text(raw)
    data = json.loads(raw)
    if isinstance(data, str):  # the Chrome tool hands back the JSON as a quoted string
        data = json.loads(data)
    return data


def main():
    ap = argparse.ArgumentParser(description="Radar: which watched reels are breaking out.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("watch")
    w.add_argument("action", choices=["list", "add", "remove"])
    w.add_argument("handle", nargs="?")
    w.add_argument("--why", default="")
    w.add_argument("--group", default="")
    sub.add_parser("due")
    j = sub.add_parser("js")
    j.add_argument("page", choices=["tab", "reel"])
    j.add_argument("--scrolls", type=int, default=0)
    j.add_argument("--store", action="store_true", help="print a line that keeps the script in the tab, to call on every page")
    i = sub.add_parser("ingest")
    i.add_argument("file", nargs="?")
    i.add_argument("--add", action="store_true", help="add the account to the watchlist if it isn't there")
    sub.add_parser("candidates")
    sub.add_parser("breakdowns", help="reels to break down next (top of the window with no breakdown yet)")
    d = sub.add_parser("detail")
    d.add_argument("file", nargs="?")
    r = sub.add_parser("report")
    r.add_argument("--top", type=int, default=10)
    r.add_argument("--all", action="store_true", help="include reels older than the window and pinned ones")
    r.add_argument("--json", action="store_true")
    a = ap.parse_args()

    try:
        if a.cmd == "watch":
            if a.action == "list":
                accounts = watchlist()["accounts"]
                if not accounts:
                    print("The watchlist is empty. Add an account: radar.py watch add HANDLE --why \"...\"")
                for x in accounts:
                    print(f"@{x['handle']:<24} {x.get('group') or '-':<16} {x.get('why') or ''}")
                return
            if not a.handle:
                sys.exit("give a handle")
            out = watch_add(a.handle, a.why, a.group) if a.action == "add" else watch_remove(a.handle)
        elif a.cmd == "due":
            out = due()
        elif a.cmd == "js":
            text = (COLLECT / ("reels_tab.js" if a.page == "tab" else "reel_page.js")).read_text()
            if a.store:
                # Keep the script in the tab's sessionStorage, so each page after the first needs one short line.
                body = "\n".join(ln for ln in text.splitlines() if not ln.startswith("//")).strip()
                body = re.sub(r"^await\s+", "", body)
                body = re.sub(r"\(\d*\)\s*$", "", body)
                key = "radarTab" if a.page == "tab" else "radarReel"
                print(f"sessionStorage.setItem('{key}', {json.dumps(body)}); 'stored {key}'")
                return
            if a.page == "tab":
                text = re.sub(r"\}\)\(\d+\)\s*$", f"}})({max(0, min(a.scrolls, 4))})\n", text)
            print(text, end="")
            return
        elif a.cmd == "ingest":
            data = _payload(a.file)
            out = [ingest(p, allow_new=a.add) for p in (data if isinstance(data, list) else [data])]
        elif a.cmd == "candidates":
            out = candidates()
        elif a.cmd == "breakdowns":
            out = breakdowns_due()
        elif a.cmd == "detail":
            data = _payload(a.file)
            out = [detail(p) for p in (data if isinstance(data, list) else [data])]
        elif a.cmd == "report":
            if a.json:
                out = build()
            else:
                print(report_text(a.top, a.all))
                return
        print(json.dumps(out, indent=1, ensure_ascii=False))
    except ValueError as e:
        sys.exit(f"radar: {e}")


if __name__ == "__main__":
    main()
