#!/usr/bin/env python3
"""Your reels: how the reels the owner posts are doing, graded against their own normal.

The numbers come from Metricool, a third-party service the owner may or may not use: Claude calls its
connector and hands the rows to `ingest`. This file keeps every reading, grades each reel out of 100, says in
plain words where it lost people, advises on trial reels, and works out what the numbers say so far. It reads
the video tracker but never writes to it. Without a Metricool brand in studio.json (radar.metricool_brand_id)
it says "not set up yet" and the rest of the radar works as before. How it fits: README.md, "Your reels".

  own.py ask                       the Metricool call to make (brand, dates, metrics, in order)
  own.py ingest [FILE]             save one Metricool answer (JSON with "rows", from stdin or FILE)
  own.py report [--json]           the grades, the trial reels and what the numbers say
  own.py lessons                   only what the numbers say (read before writing a breakdown)
  own.py trial CODE on|off         mark a reel as a trial reel, or not
  own.py match CODE "TRACKER FILE" tie a reel to a video in the tracker by hand ("" to clear)
  own.py name CODE "NAME"          give a reel a plain name (for reels that aren't in the tracker)
  own.py expect [FILE]             note reels that are scheduled (JSON list of {file, name, when, trial}), so each
                                   is named, matched and marked as a trial reel by itself when it appears
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import radar as R  # noqa: E402

sc = R.sc
OWN = R.BASE / "own"
STORE = OWN / "reels.json"       # every Metricool reading of the owner's reels
EXPECT = OWN / "expected.json"   # reels scheduled to go out, so they are recognised when they appear
FLAGS = OWN / "flags.json"       # {code: {"trial": true, "file": "<tracker file>", "name": "..."}}: set by hand
NOTES = OWN / "notes"            # closer looks Claude writes, shown on the Your reels tab

# The order Claude asks Metricool for, and so the order of each row it gets back.
METRICS = [
    ("IGRE02", "posted_text"), ("IGRE04", "media_id"), ("IGRE06", "url"),
    ("IGRE23", "views"), ("IGRE11", "reach"), ("IGRE10", "likes"), ("IGRE07", "comments"), ("IGRE12", "saves"),
    ("IGRE21", "sends"), ("IGRE29", "reposts"), ("IGRE24", "avg_watch"), ("IGRE25", "watch_total"),
    ("IGRE27", "retention"), ("IGRE28", "view_rate"), ("IGRE30", "skip_rate"), ("IGRE26", "duration"),
]
NUMBERS = [k for _, k in METRICS[3:]]   # captions are left out: they are long, and Claude has to pass each row along by hand
DEFAULTS = {
    "days_back": 120,
    # Views are the result; the rest are why. Without a views part, a reel few people saw could grade near normal
    # on its rates alone. Watch time and the rates follow the order Instagram has stated. The weights are Claude's.
    "weights": {"views": 25, "watch": 20, "hook": 20, "sends": 15, "likes": 10, "saves": 5, "comments": 5},
    "settled_days": 3, "min_for_usual": 5, "trial_min_hours": 24, "trial_min_reach": 80,
}
PART_NAMES = {"views": "Views", "watch": "Watch time", "hook": "Hook", "sends": "Sends", "likes": "Likes", "saves": "Saves", "comments": "Comments"}
NOT_SET_UP = ("Metricool isn't set up yet. If you use Metricool, put your brand's id in studio.json under "
              "\"radar\": {\"metricool_brand_id\": \"...\"} (ask Claude \"which Metricool brands do I have?\" to find it). "
              "If you don't use Metricool, leave it empty: the rest of the radar works without it.")


def cfg():
    """Grading settings (config.json "own" over the defaults), plus the Metricool brand from studio.json."""
    c = json.loads(json.dumps(DEFAULTS))
    for k, v in (R.config().get("own") or {}).items():
        if isinstance(v, dict) and isinstance(c.get(k), dict):
            c[k].update(v)
        else:
            c[k] = v
    s = R.settings()
    c["metricool_brand_id"] = str(s.get("metricool_brand_id") or "").strip()
    c["brand"] = str(s.get("metricool_brand_name") or "").strip() or R.brand_name()
    c["set_up"] = bool(c["metricool_brand_id"])
    return c


def _num(x):
    if x is None or x == "":
        return None
    try:
        f = float(str(x).replace(",", ""))
    except ValueError:
        return None
    return int(f) if f == int(f) else round(f, 3)


def code_of(url):
    m = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]+)", str(url or ""))
    return m.group(1) if m else None


# ---------- saving what Metricool said ----------

def ingest(payload, at=None):
    at = at or R.now_utc()
    rows = payload.get("rows") if isinstance(payload, dict) else payload
    if not rows:
        raise ValueError("no rows in the Metricool answer")
    store = R.read_json(STORE, {"reels": {}, "pulls": []})
    stamp, new, seen = R.iso(at), 0, 0
    for row in rows:
        if len(row) != len(METRICS):
            raise ValueError(f"a row has {len(row)} values, not {len(METRICS)}: ask Metricool for the metrics `own.py ask` lists, in that order")
        d = dict(zip((k for _, k in METRICS), row))
        code = code_of(d["url"])
        if not code:
            continue
        r = store["reels"].get(code)
        if r is None:
            posted = R.posted_from_code(code)
            r = store["reels"][code] = {"url": R.reel_url(code), "posted": R.iso(posted) if posted else None,
                                         "first_seen": stamp, "snaps": []}
            new += 1
        snap = {"at": stamp, **{k: _num(d[k]) for k in NUMBERS}}
        if snap["duration"]:
            r["duration"] = snap["duration"]
        # one reading every six hours is plenty; a newer one inside that replaces the last
        if r["snaps"] and (at - R.parse_iso(r["snaps"][-1]["at"])) < timedelta(hours=6):
            r["snaps"][-1] = snap
        else:
            r["snaps"].append(snap)
        seen += 1
    store["pulls"] = (store.get("pulls", []) + [stamp])[-200:]
    R.write_json(STORE, store)
    claimed = claim_expected(store)
    return {"reels_read": seen, "new": new, "at": stamp, "recognised": claimed}


def expected():
    return R.read_json(EXPECT, [])


def expect(items):
    """Reels that are scheduled to go out: [{file, name, when (UTC), trial}]. When one appears in a pull at that
    time, it is named, tied to its video and marked as a trial reel without anyone having to say so."""
    have = {e["file"]: e for e in expected()}
    for it in items:
        if not it.get("file") or not it.get("when"):
            raise ValueError("each expected reel needs a file and a when")
        R.parse_iso(it["when"])
        have[it["file"]] = {"file": it["file"], "name": it.get("name") or Path(it["file"]).stem, "when": it["when"], "trial": bool(it.get("trial", True))}
    R.write_json(EXPECT, sorted(have.values(), key=lambda e: e["when"]))
    return len(have)


def claim_expected(store):
    """Match newly seen reels to the scheduled list by when they were posted (within 30 minutes)."""
    exp, f, done = expected(), flags(), []
    if not exp:
        return done
    for code, r in store["reels"].items():
        if code in f or not r.get("posted"):
            continue
        posted = R.parse_iso(r["posted"])
        near = [e for e in exp if abs((posted - R.parse_iso(e["when"])).total_seconds()) <= 1800]
        if len(near) != 1:
            continue
        e = near[0]
        f[code] = {"file": e["file"], "name": e["name"], **({"trial": True} if e["trial"] else {})}
        exp = [x for x in exp if x is not e]
        done.append({"code": code, "name": e["name"], "trial": e["trial"]})
    if done:
        R.write_json(FLAGS, f)
        R.write_json(EXPECT, exp)
    return done


def flags():
    return R.read_json(FLAGS, {})


def set_flag(code, key, value):
    if not R.CODE_RE.match(code or ""):
        raise ValueError("not a reel code")
    if code not in R.read_json(STORE, {"reels": {}})["reels"]:
        raise ValueError(f"reel {code} isn't on record")
    f = flags()
    f.setdefault(code, {})
    if value in (None, "", False):
        f[code].pop(key, None)
    else:
        f[code][key] = value
    if not f[code]:
        f.pop(code)
    R.write_json(FLAGS, f)
    return f.get(code, {})


# ---------- the video tracker (read only) ----------

def tracker_videos():
    """Every video in the tracker (<content_root>/Footage Log/video-tracker.json). Never written to from here."""
    try:
        p = sc.content_root() / "Footage Log" / "video-tracker.json"
        t = json.loads(p.read_text())
    except (KeyError, OSError, ValueError):
        return []
    v = t.get("videos", t) if isinstance(t, dict) else t
    return list(v.values()) if isinstance(v, dict) else list(v)


STATUS_RANK = {"posted": 0, "scheduled": 1, "ready to post": 2, "in review": 3}


def match_tracker(reels, f):
    """Tie each reel to the tracker video it is: by hand if set, else the one video of the same length."""
    vids = [v for v in tracker_videos() if v.get("length") and v.get("file")]
    by_file = {v["file"]: v for v in vids}
    out = {}
    for code, r in reels.items():
        hand = (f.get(code) or {}).get("file")
        if hand:
            v = by_file.get(hand)
            out[code] = {"file": hand, "title": (v or {}).get("title") or Path(hand).stem, "style": (v or {}).get("style") or "",
                         "built_by": (v or {}).get("built_by") or "", "how": "set by hand"}
            continue
        dur = r.get("duration")
        if not dur:
            continue
        near = [v for v in vids if abs(float(v["length"]) - float(dur)) <= 0.6]
        if not near:
            continue
        near.sort(key=lambda v: (STATUS_RANK.get(v.get("status"), 9), abs(float(v["length"]) - float(dur))))
        best = [v for v in near if STATUS_RANK.get(v.get("status"), 9) == STATUS_RANK.get(near[0].get("status"), 9)]
        titles = {re.sub(r"\s+v\d+.*$", "", str(v.get("title") or "")) for v in best}
        if len(titles) > 1:
            continue  # two different videos of the same length: leave it for a hand match
        v = best[0]
        out[code] = {"file": v["file"], "title": v.get("title") or Path(v["file"]).stem, "style": v.get("style") or "",
                     "built_by": v.get("built_by") or "", "how": "same length"}
    return out


# ---------- grading ----------

def _frac(value, usual):
    """Half marks at the usual, full marks at twice it, none at half of it."""
    if value is None or usual is None:
        return None
    if usual <= 0:
        return 1.0 if value > 0 else 0.5
    if value <= 0:
        return 0.0
    return max(0.0, min(1.0, 0.5 + 0.5 * math.log2(value / usual)))


def _measures(s):
    reach = s.get("reach") or 0
    per = lambda k: (s[k] / reach) if (reach and s.get(k) is not None) else None  # noqa: E731
    dur = s.get("duration")
    return {
        "views": s.get("views"),
        "watch": s.get("avg_watch"),
        # the share of the reel the average viewer saw: seconds alone flatter a long reel
        "watched_share": (s["avg_watch"] / dur) if (s.get("avg_watch") is not None and dur) else None,
        "hook": (100 - s["skip_rate"]) if s.get("skip_rate") is not None else None,   # the share who stayed past 3 s
        "sends": per("sends"), "likes": per("likes"), "saves": per("saves"), "comments": per("comments"),
    }


def _median(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def build(now=None):
    now = now or R.now_utc()
    c = cfg()
    store = R.read_json(STORE, {"reels": {}, "pulls": []})
    f = flags()
    reels = {k: r for k, r in store["reels"].items() if r.get("snaps")}
    matches = match_tracker(reels, f)
    info = {}
    for code, r in reels.items():
        s = r["snaps"][-1]
        born = R.parse_iso(r["posted"] or r["first_seen"])
        info[code] = {"s": s, "m": _measures(s), "age_h": max((now - born).total_seconds() / 3600, 0.5),
                      "trial": bool((f.get(code) or {}).get("trial"))}

    def usual(skip=None):
        """The owner's normal: the middle value of their settled, regular (not trial) reels."""
        pool = [v for k, v in info.items() if k != skip and not v["trial"] and v["age_h"] >= c["settled_days"] * 24]
        if len(pool) < c["min_for_usual"]:
            return None, len(pool)
        u = {p: _median([v["m"][p] for v in pool]) for p in list(PART_NAMES) + ["watched_share"]}
        u.update({"views": _median([v["s"].get("views") for v in pool]), "reach": _median([v["s"].get("reach") for v in pool]),
                  "skip_rate": _median([v["s"].get("skip_rate") for v in pool]), "duration": _median([v["s"].get("duration") for v in pool])})
        return u, len(pool)

    W = c["weights"]
    rows = []
    for code, r in reels.items():
        s, m, v = info[code]["s"], info[code]["m"], info[code]
        u, n = usual(code)
        parts, parts_max = {}, {}
        if u:
            known = {p: _frac(m[p], u[p]) for p in PART_NAMES}
            # watch time is half the seconds watched and half the share of the reel watched
            both = [x for x in (known["watch"], _frac(m["watched_share"], u["watched_share"])) if x is not None]
            known["watch"] = sum(both) / len(both) if both else None
            live = {p: W[p] for p in PART_NAMES if known[p] is not None}
            scale = sum(W.values()) / sum(live.values()) if live else 0
            # A rate from a small audience can swing on one person, so the four rates count for less when
            # fewer people than usual were reached.
            small = min(1.0, (s.get("reach") or 0) / u["reach"]) if u.get("reach") else 1.0
            for p in PART_NAMES:
                parts_max[p] = round(W[p] * scale, 1) if known[p] is not None else 0
                got = known[p] * (small if p in ("sends", "likes", "saves", "comments") else 1.0) if known[p] is not None else 0
                parts[p] = round(parts_max[p] * got, 1)
        grade = round(sum(parts.values())) if u else None
        row = {
            "code": code, "url": r["url"], "posted": r.get("posted"), "age_hours": round(v["age_h"], 1),
            "name": (f.get(code) or {}).get("name") or "", "duration": r.get("duration"), "trial": v["trial"],
            **{k: s.get(k) for k in ("views", "reach", "likes", "comments", "saves", "sends", "reposts", "avg_watch", "retention", "skip_rate")},
            "rates": {p: m[p] for p in ("sends", "likes", "saves", "comments")},
            "usual": u, "usual_from": n, "parts": parts, "parts_max": parts_max, "grade": grade,
            "video": matches.get(code), "readings": len(r["snaps"]), "last_reading": s["at"],
        }
        row["says"] = diagnose(row, c)
        row["trial_advice"] = trial_advice(row, c) if v["trial"] else None
        rows.append(row)
    rows.sort(key=lambda r: r["posted"] or "", reverse=True)
    u_all, n_all = usual()
    public = {k: v for k, v in c.items() if k != "metricool_brand_id"}
    return {"generated": R.iso(now), "last_pull": store["pulls"][-1] if store.get("pulls") else None, "config": public,
            "set_up": c["set_up"], "not_set_up": None if c["set_up"] else NOT_SET_UP, "expected": expected(),
            "usual": u_all, "usual_from": n_all, "rows": rows, "lessons": lessons(rows, u_all, n_all, c)}


def diagnose(r, c):
    """One or two plain sentences on where this reel won or lost people. Claude's reading of the numbers."""
    u = r["usual"]
    if not u or r["grade"] is None:
        return f"Not graded yet: it needs {c['min_for_usual']} regular reels on record to compare with."
    out = []
    skip, watch, dur = r.get("skip_rate"), r.get("avg_watch"), r.get("duration")
    views = r.get("views")
    if views is not None and u.get("views"):
        if views < 0.5 * u["views"]:
            out.append(f"{views:,} views, against your usual {u['views']:,.0f}.")
        elif views > 1.5 * u["views"]:
            out.append(f"{views:,} views, well over your usual {u['views']:,.0f}.")
    if skip is not None and u["skip_rate"] is not None and skip >= u["skip_rate"] + 12:
        out.append(f"The opening loses people: {skip:.0f}% swiped away in the first 3 seconds, against your usual {u['skip_rate']:.0f}%.")
    elif skip is not None and u["skip_rate"] is not None and skip <= u["skip_rate"] - 8:
        out.append(f"The opening holds: only {skip:.0f}% swiped away in the first 3 seconds (your usual is {u['skip_rate']:.0f}%).")
    if watch is not None and u["watch"]:
        if watch < 0.7 * u["watch"]:
            out.append(f"People leave early: {watch:.1f} s watched on average, against your usual {u['watch']:.1f} s.")
        elif watch > 1.3 * u["watch"]:
            out.append(f"People stay: {watch:.1f} s watched on average, against your usual {u['watch']:.1f} s.")
    if dur and watch is not None and dur > 60 and watch / dur < 0.10:
        out.append(f"At {dur:.0f} s it is long for what people give it: the average viewer saw {100 * watch / dur:.0f}% of it.")
    lo = [PART_NAMES[p].lower() for p in ("sends", "likes", "saves") if r["parts_max"].get(p) and r["parts"][p] < 0.25 * r["parts_max"][p]]
    hi = [PART_NAMES[p].lower() for p in ("sends", "likes", "saves", "comments") if r["parts_max"].get(p) and r["parts"][p] > 0.75 * r["parts_max"][p]]
    if hi:
        out.append("Above your usual per person reached: " + ", ".join(hi) + ".")
    if lo and not out:
        out.append("Watched, but few people acted on it: low " + ", ".join(lo) + " per person reached.")
    if (r.get("reach") or 0) < 150:
        out.append(f"Only {r.get('reach') or 0} people have seen it, so every rate here can swing on one person.")
    if not r["trial"] and u.get("reach") and (r.get("reach") or 0) < 0.25 * u["reach"] and r["age_hours"] > 48:
        out.append("It reached far fewer people than your usual. If it was a trial reel, mark it as one so it stops counting toward your usual.")
    return " ".join(out) or "About your usual across the board."


def trial_advice(r, c):
    """Should this trial reel go to followers? Claude's rule of thumb, not Instagram's."""
    u = r["usual"]
    if r["age_hours"] < c["trial_min_hours"] or (r.get("reach") or 0) < c["trial_min_reach"]:
        return {"call": "too early", "why": f"Give it {c['trial_min_hours']} hours and {c['trial_min_reach']} people reached before judging."}
    if not u or r.get("skip_rate") is None or r.get("avg_watch") is None:
        return {"call": "can't say", "why": "Not enough regular reels on record to compare with."}
    skip, watch = r["skip_rate"], r["avg_watch"]
    if skip <= u["skip_rate"] + 5 and watch >= 0.9 * u["watch"]:
        views = r.get("views") or 0
        spread = (f"And it spread: {views:,} views, over your usual {u['views']:,.0f}." if u.get("views") and views >= u["views"]
                  else f"It stopped at {views:,} views, so it didn't spread: safe to share, not a hit.")
        return {"call": "ok to share", "why": f"Strangers stayed about as well as your followers do: {skip:.0f}% skipped (your usual {u['skip_rate']:.0f}%), "
                                              f"{watch:.1f} s watched (usual {u['watch']:.1f} s). {spread}"}
    if skip <= u["skip_rate"] + 15:
        return {"call": "borderline", "why": f"{skip:.0f}% skipped against your usual {u['skip_rate']:.0f}%, {watch:.1f} s watched against {u['watch']:.1f} s. Worth a new opening before it goes to followers."}
    return {"call": "rework the opening", "why": f"{skip:.0f}% of strangers swiped away in the first 3 seconds (your usual {u['skip_rate']:.0f}%). The first shot and line aren't stopping them."}


def lessons(rows, u, n, c):
    """What the numbers say so far, each with how many reels it rests on. Small counts are said out loud."""
    out = []
    graded = [r for r in rows if r["grade"] is not None]
    if not u:
        return [{"text": f"Not enough to say anything yet: {n} regular reels on record, and it takes {c['min_for_usual']}.", "n": n}]
    out.append({"text": f"Your usual reel: {u['views']:.0f} views, {u['reach']:.0f} people reached, {u['skip_rate']:.0f}% skip it in the first 3 seconds, "
                        f"{u['watch']:.1f} s watched, {u['duration']:.0f} s long.", "n": n})
    trials = [r for r in rows if r["trial"] and r.get("skip_rate") is not None]
    if trials:
        ts, tw, tr = _median([r["skip_rate"] for r in trials]), _median([r["avg_watch"] for r in trials]), _median([r["reach"] for r in trials])
        shared = [r for r in trials if (r["trial_advice"] or {}).get("call") == "ok to share"]
        top = max(r["views"] or 0 for r in trials)
        spread = [r for r in trials if u.get("views") and (r["views"] or 0) >= u["views"]]
        spread_text = (f"{len(spread)} of {len(trials)} reached your usual views or more (the most: {top:,})." if spread
                       else f"None reached your usual {u['views']:,.0f} views: the most any got was {top:,}.")
        out.append({"text": f"Trial reels: {ts:.0f}% of strangers skip in the first 3 seconds (your followers' usual is {u['skip_rate']:.0f}%), "
                            f"{tw:.1f} s watched, about {tr:.0f} people reached each. {spread_text} "
                            f"{len(shared)} of {len(trials)} held strangers about as well as your followers hold.", "n": len(trials)})
    buckets = [("45 s or shorter", lambda d: d <= 45), ("46 to 90 s", lambda d: 45 < d <= 90), ("over 90 s", lambda d: d > 90)]
    lines, counted = [], 0
    for name, test in buckets:   # regular reels only: trial reels go to strangers, so they'd make long look worse than it is
        grp = [r for r in rows if not r["trial"] and r.get("duration") and test(r["duration"]) and r.get("skip_rate") is not None]
        if grp:
            counted += len(grp)
            lines.append(f"{name}: {_median([r['skip_rate'] for r in grp]):.0f}% skip, {_median([r['avg_watch'] for r in grp]):.1f} s watched, "
                         f"{_median([r['views'] for r in grp]):.0f} views ({len(grp)} reel{'s' if len(grp) != 1 else ''})")
    if len(lines) > 1:
        out.append({"text": "Regular reels by length. " + "; ".join(lines) + ".", "n": counted})
    best = sorted([r for r in graded if not r["trial"]], key=lambda r: -r["grade"])[:3]
    if best:
        out.append({"text": "Your strongest regular reels: " + "; ".join(f"{name_of(r)} ({r['grade']})" for r in best) + ".", "n": len(best)})
    if len(graded) < 30:
        out.append({"text": f"All of this rests on {len(rows)} reels. Treat it as a first look: patterns start to mean something at around 30.", "n": len(rows)})
    return out


def name_of(r):
    """The name the owner or Claude gave it, else the tracker video's title, else its code."""
    if r.get("name"):
        return r["name"]
    if r.get("video"):
        return r["video"]["title"]
    return "Reel " + r["code"]


def notes():
    """The closer looks in own/notes/, newest first."""
    files = sorted(NOTES.glob("*.md"), reverse=True) if NOTES.is_dir() else []
    return [{"file": f.name, "title": next((ln[2:].strip() for ln in f.read_text().splitlines() if ln.startswith("# ")), f.stem),
             "text": f.read_text()} for f in files]


# ---------- the report ----------

def ask_text():
    c = cfg()
    if not c["set_up"]:
        raise ValueError(NOT_SET_UP)
    now = R.now_utc()
    start = (now - timedelta(days=c["days_back"])).strftime("%Y-%m-%dT00:00:00+00:00")
    end = (now + timedelta(days=1)).strftime("%Y-%m-%dT00:00:00+00:00")
    return json.dumps({"tool": "Metricool getAnalyticsDataByMetrics", "brandId": c["metricool_brand_id"], "from": start, "to": end,
                       "metrics": [m for m, _ in METRICS]}, indent=1)


def report_text():
    b = build()
    lines = []
    if not b["set_up"]:
        lines += [b["not_set_up"], ""]
    lines += [f"Your reels ({b['config']['brand']}): {len(b['rows'])} on record, last pulled {b['last_pull'] or 'never'}", ""]
    if not b["rows"]:
        return "\n".join(lines + ["No numbers yet." + (" Say \"check my reels\"." if b["set_up"] else "")])
    for le in b["lessons"]:
        lines.append("- " + le["text"])
    lines.append("")
    for r in b["rows"]:
        g = "  –" if r["grade"] is None else f"{r['grade']:>3}"
        tag = " [trial: " + r["trial_advice"]["call"] + "]" if r["trial"] else ""
        lines.append(f"{g}  {(r['posted'] or '')[:10]}  {name_of(r)[:52]:<52} {r['views'] or 0:>5} views  skip {r['skip_rate'] if r['skip_rate'] is not None else '?'}%  "
                     f"{r['avg_watch'] if r['avg_watch'] is not None else '?'} s of {r['duration'] or '?'} s{tag}")
        lines.append(f"       {r['says']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Your reels: Metricool numbers, graded against your own normal.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ask")
    i = sub.add_parser("ingest")
    i.add_argument("file", nargs="?")
    r = sub.add_parser("report")
    r.add_argument("--json", action="store_true")
    sub.add_parser("lessons")
    t = sub.add_parser("trial")
    t.add_argument("code")
    t.add_argument("state", choices=["on", "off"])
    m = sub.add_parser("match")
    m.add_argument("code")
    m.add_argument("file")
    ex = sub.add_parser("expect")
    ex.add_argument("file", nargs="?")
    nm = sub.add_parser("name")
    nm.add_argument("code")
    nm.add_argument("name")
    a = ap.parse_args()
    try:
        if a.cmd == "ask":
            print(ask_text())
        elif a.cmd == "ingest":
            raw = Path(a.file).read_text() if a.file else sys.stdin.read()
            data = json.loads(raw)
            if isinstance(data, str):
                data = json.loads(data)
            print(json.dumps(ingest(data), indent=1))
        elif a.cmd == "report":
            print(json.dumps(build(), indent=1, ensure_ascii=False) if a.json else report_text())
        elif a.cmd == "lessons":
            b = build()
            if not b["rows"]:
                print("- No numbers on record yet." + ("" if b["set_up"] else " " + NOT_SET_UP))
            for le in (b["lessons"] if b["rows"] else []):
                print("- " + le["text"])
        elif a.cmd == "trial":
            print(json.dumps(set_flag(a.code, "trial", a.state == "on")))
        elif a.cmd == "match":
            print(json.dumps(set_flag(a.code, "file", a.file)))
        elif a.cmd == "expect":
            raw = Path(a.file).read_text() if a.file else sys.stdin.read()
            print(json.dumps({"expected": expect(json.loads(raw))}))
        elif a.cmd == "name":
            print(json.dumps(set_flag(a.code, "name", a.name.strip()[:80])))
    except ValueError as e:
        sys.exit(f"own: {e}")


if __name__ == "__main__":
    main()
