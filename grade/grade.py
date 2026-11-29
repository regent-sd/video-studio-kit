#!/usr/bin/env python3
"""Claude's grading command. The same engine as the Grade page.

A CLIP is a path inside the content folder ("Footage/2026/2026-03-14/Camera/clip.mp4"), a full path, or a clip's file name
(found among the shoots' Raw/ folders); add @seconds for a moment.

  .venv/bin/python grade/grade.py info CLIP [CLIP ...]
      -> camera, footage type (and whether that's a guess), size, bit depth, colour tags
  .venv/bin/python grade/grade.py looks
  .venv/bin/python grade/grade.py preview CLIP@3.5 [CLIP@8 ...] [--look NAME] [--set warmth=20 contrast=15]
                                         [--trim pov:temperature=8] [--input dlogm] [--out sheet.jpg]
      -> a sheet: each clip as the camera made it (converted to normal colour), then graded, then its
         brightness chart (waveform) and colour chart (vectorscope), with blown-out / crushed shares.
         Read the sheet to judge the grade.
  .venv/bin/python grade/grade.py match REF@t TARGET@t --look NAME [--save]
      -> the camera trim that makes TARGET look like REF under the look (same place and light works best)
  .venv/bin/python grade/grade.py save NAME [--look BASE] [--set ...] [--trim ...] [--notes "..."] [--by owner]
      -> grade/looks/<name>/look.json and a .cube for each kind of footage. A look Claude saves is
         "in review" until the owner approves it.
  .venv/bin/python grade/grade.py apply CLIP --look NAME [--start 2 --dur 6] [--8bit] [--out FILE]
      -> a graded copy (HEVC, 10-bit), by default in grade_renders_dir (~/Movies/Video Studio Grades)
  .venv/bin/python grade/grade.py approve NAME     (only when the owner says so)

--set names: exposure (stops), contrast, highlights, shadows, whites, blacks, temperature (or warmth), tint,
vibrance, saturation, shadow_hue, shadow_tint, highlight_hue, highlight_tint, fade, strength.
--trim cameras: the keys `looks` and `info` print (camera, pov, phone and other unless studio.json's grade_cameras
adds more).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import numpy as np  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import engine as E  # noqa: E402

ALIASES = {"warmth": "temperature", "warm": "temperature", "temp": "temperature", "sat": "saturation",
           "exp": "exposure", "lift": "blacks", "matte": "fade"}


def content_root():
    try:
        return E.sc.content_root().expanduser()
    except Exception:
        return Path.cwd()


def _find_by_name(name):
    import serve
    root = content_root()
    hits = [p for p in serve.raw_clips(root) if p.name == name or p.stem == name]
    if len(hits) == 1:
        return hits[0]
    if len(hits) > 1:
        sys.exit(f"{name}: {len(hits)} clips have that name; give its path inside the content folder:\n  "
                 + "\n  ".join(str(p.relative_to(root)) for p in hits[:10]))
    return None


def clip_arg(s):
    """'path@3.5' -> (Path, 3.5)."""
    t = None
    if "@" in s:
        a, b = s.rsplit("@", 1)
        try:
            t, s = float(b), a
        except ValueError:
            pass
    p = Path(s).expanduser()
    if not p.is_absolute():
        p = content_root() / s
        if not p.is_file():
            try:  # an older path that library/homes.py knows was moved, when the kit has it
                sys.path.insert(0, str(E.KIT / "library"))
                import homes as H
                p = Path(H.abspath(s))
            except Exception:
                pass
        if not p.is_file() and "/" not in s:
            p = _find_by_name(s) or p
    if not p.is_file():
        sys.exit(f"Not found: {p}")
    return p, t


def kv(items):
    out = {}
    for it in items or []:
        if not it:
            continue
        k, _, v = it.partition("=")
        k = ALIASES.get(k.strip().lower(), k.strip().lower())
        if k not in E.SPEC:
            sys.exit(f"Unknown setting: {k}. Known: {', '.join(E.SPEC)}")
        out[k] = float(v)
    return out


def trims_arg(items, base=None):
    t = {k: dict(v) for k, v in (base or {}).items()}
    for it in items or []:
        cam, _, rest = it.partition(":")
        if cam not in E.CAMERAS:
            sys.exit(f"Unknown camera {cam}. Known: {', '.join(E.CAMERAS)}")
        t.setdefault(cam, {}).update(kv(rest.split(",")))
    return E.clean_trims(t)


def settings_from(a):
    base = E.load_look(a.look) if getattr(a, "look", None) else {"settings": {}, "trims": {}}
    s = dict(E.clean_settings(base["settings"]))
    s.update(kv(getattr(a, "set", None)))
    return E.clean_settings(s), trims_arg(getattr(a, "trim", None), base.get("trims"))


# ---------------------------------------------------------------- charts

def stats(rgb):
    y = rgb @ E.LUMA
    ch = rgb.max(-1) - rgb.min(-1)
    return dict(bright=float(y.mean()), clipped=float((rgb.max(-1) > 0.985).mean()),
                crushed=float((y < 0.015).mean()), colour=float(ch.mean()))


def waveform(rgb, h=220):
    y = rgb @ E.LUMA
    H, W = y.shape
    cols = min(W, 360)
    xs = (np.arange(W) * cols // W)
    bins = np.clip((y * (h - 1)).astype(int), 0, h - 1)
    acc = np.zeros((h, cols))
    np.add.at(acc, (bins.ravel(), np.broadcast_to(xs, (H, W)).ravel()), 1)
    acc = np.log1p(acc) / max(1e-6, np.log1p(acc).max())
    img = np.zeros((h, cols, 3))
    img[:] = (0.09, 0.09, 0.1)
    img += acc[..., None] * np.array([0.55, 0.95, 0.6])
    img = (np.clip(img[::-1], 0, 1) * 255).astype(np.uint8)
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)
    for lvl in (0, 0.25, 0.5, 0.75, 1.0):
        yy = int((1 - lvl) * (h - 1))
        d.line([(0, yy), (cols, yy)], fill=(70, 70, 76) if 0 < lvl < 1 else (150, 60, 50))
    return im


def vectorscope(rgb, size=220):
    m = np.array([[-0.1146, -0.3854, 0.5], [0.5, -0.4542, -0.0458]])  # Cb, Cr (BT.709)
    cbcr = rgb.reshape(-1, 3) @ m.T
    px = ((cbcr[:, 0] * 1.6 + 0.5) * (size - 1)).astype(int)
    py = ((0.5 - cbcr[:, 1] * 1.6) * (size - 1)).astype(int)
    ok = (px >= 0) & (px < size) & (py >= 0) & (py < size)
    acc = np.zeros((size, size))
    np.add.at(acc, (py[ok], px[ok]), 1)
    acc = np.log1p(acc) / max(1e-6, np.log1p(acc).max())
    img = np.zeros((size, size, 3))
    img[:] = (0.09, 0.09, 0.1)
    img += acc[..., None] * np.array([0.95, 0.9, 0.75])
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    c = size // 2
    d.ellipse([c - size * 0.4, c - size * 0.4, c + size * 0.4, c + size * 0.4], outline=(70, 70, 76))
    skin = np.array([0.87, 0.65, 0.52]) @ m.T  # the skin-tone line
    ang = np.arctan2(skin[1], skin[0])
    d.line([(c, c), (c + np.cos(ang) * size * 0.45, c - np.sin(ang) * size * 0.45)], fill=(200, 120, 80))
    for col, lab in (((1, 0, 0), "R"), ((1, 1, 0), "Yl"), ((0, 1, 0), "G"), ((0, 1, 1), "Cy"), ((0, 0, 1), "B"), ((1, 0, 1), "Mg")):
        v = np.array(col, float) @ m.T * 0.75
        d.text((c + v[0] * 1.6 * size - 6, c - v[1] * 1.6 * size - 6), lab, fill=(120, 120, 128))
    return im


def font(n=14):
    for f in ("/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(f, n)
        except Exception:
            continue
    return ImageFont.load_default()


def pct(x):
    return f"{x * 100:.1f}%"


# ---------------------------------------------------------------- commands

def cmd_info(a):
    for s in a.clips:
        p, _ = clip_arg(s)
        i = E.probe(p)
        d = E.detect(p, i)
        print(f"{p.name}: {E.CAMERAS[d['camera']]} ({d['camera']}), {E.INPUTS[d['input']]['label']} "
              f"({d['sure']}: {d['why']}); {i['width']}x{i['height']} {i['bits']}-bit {i['fps']:.2f} fps, "
              f"{i['duration']:.1f}s; tags {i['transfer']}/{i['primaries']}/{i['color_space']}")
        if not E.input_available(d["input"]):
            print(f"   The {E.INPUTS[d['input']]['label']} LUT isn't installed: see grade/inputs/README.md")


def cmd_looks(a):
    looks = E.list_looks()
    if not looks:
        print("No saved looks yet.")
    for d in looks:
        tr = ", ".join(f"{E.CAMERAS[c]}: {v}" for c, v in (d.get("trims") or {}).items())
        changed = {k: v for k, v in d["settings"].items() if v != E.DEFAULTS[k]}
        print(f"{d['name']} [{d.get('status')}, by {d.get('made_by')}{', ' + d['updated'] if d.get('updated') else ''}]"
              f"\n   {changed}" + (f"\n   trims: {tr}" if tr else "") + (f"\n   {d['notes']}" if d.get("notes") else ""))
    missing = [i["label"] for i in E.inputs_info() if not i["available"]]
    if missing:
        print(f"\nNo .cube for {', '.join(missing)} yet (its LUT isn't installed: grade/inputs/README.md).")


def cmd_preview(a):
    settings, trims = settings_from(a)
    rows = []
    for s in a.clips:
        p, t = clip_arg(s)
        info = E.probe(p)
        d = E.detect(p, info)
        inp, cam = a.input or d["input"], a.camera or d["camera"]
        if not E.input_available(inp):
            sys.exit(f"{p.name} looks like {E.INPUTS[inp]['label']}, and that LUT isn't installed "
                     f"(grade/inputs/README.md). Or pass --input rec709 to grade it as normal colour.")
        if t is None:
            t = min(3.0, info["duration"] / 2)
        raw = E.frame(p, t, a.width, info, inp).astype(np.float64) / 65535
        neutral = E.sample_lut(E.build_lut(None, inp, neutral=True).astype(np.float64), raw)
        graded = E.sample_lut(E.build_lut(settings, inp, trims, cam).astype(np.float64), raw)
        rows.append(dict(name=p.name, t=t, inp=inp, cam=cam, guess=d["sure"] == "guess" and not a.input,
                         neutral=neutral, graded=graded, sn=stats(neutral), sg=stats(graded)))
    W = max(r["graded"].shape[1] for r in rows)
    Hs = [max(r["graded"].shape[0], 220) for r in rows]
    pad, head = 14, 46
    sheet = Image.new("RGB", (pad + (W + pad) * 2 + (360 + pad) + (220 + pad), sum(h + head for h in Hs) + pad),
                      (245, 243, 239))
    d = ImageDraw.Draw(sheet)
    f, fs = font(15), font(12)
    y = pad
    for r, h in zip(rows, Hs):
        d.text((pad, y), f"{r['name']} @ {r['t']:.1f}s - {E.CAMERAS[r['cam']]}, "
                         f"{E.INPUTS[r['inp']]['label']}{' (guessed)' if r['guess'] else ''}", fill=(20, 20, 24), font=f)
        sg, sn = r["sg"], r["sn"]
        d.text((pad, y + 22), f"camera: bright {sn['bright']:.2f}, colour {sn['colour']:.3f}   ->   graded: bright "
                              f"{sg['bright']:.2f}, colour {sg['colour']:.3f}, clipped {pct(sg['clipped'])}, "
                              f"crushed {pct(sg['crushed'])}", fill=(90, 92, 100), font=fs)
        x = pad
        for im, lab in ((r["neutral"], "camera"), (r["graded"], "graded")):
            sheet.paste(Image.fromarray((np.clip(im, 0, 1) * 255 + 0.5).astype(np.uint8)), (x, y + head))
            x += W + pad
        sheet.paste(waveform(r["graded"]), (x, y + head))
        x += 360 + pad
        sheet.paste(vectorscope(r["graded"]), (x, y + head))
        y += h + head
    out = Path(a.out) if a.out else E.CACHE / "sheets" / "preview.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)
    changed = {k: v for k, v in settings.items() if v != E.DEFAULTS[k]}
    print(f"Sheet: {out}\nSettings: {changed or 'neutral'}" + (f"\nTrims: {trims}" if trims else ""))
    for r in rows:
        g = r["sg"]
        print(f"  {r['name']}: bright {g['bright']:.2f}, colour {g['colour']:.3f}, clipped {pct(g['clipped'])}, "
              f"crushed {pct(g['crushed'])}")


def cmd_match(a):
    settings, trims = settings_from(a)
    (rp, rt), (tp, tt) = clip_arg(a.ref), clip_arg(a.target)
    ri, ti = E.probe(rp), E.probe(tp)
    rd, td = E.detect(rp, ri), E.detect(tp, ti)
    rcam, tcam = rd["camera"], a.camera or td["camera"]
    if rcam == tcam:
        sys.exit(f"Both clips are from the {E.CAMERAS[tcam]}: a trim would change the reference too. "
                 "Pass --camera for the target if it's really another camera.")
    rraw = E.frame(rp, rt if rt is not None else 3, 480, ri, rd["input"]).astype(float) / 65535
    ref = E.sample_lut(E.build_lut(settings, rd["input"], trims, rcam).astype(float), rraw)
    tin = a.input or td["input"]
    traw = E.frame(tp, tt if tt is not None else 3, 480, ti, tin).astype(float) / 65535
    trim = E.match(ref, traw, tin, tcam, settings, trims)
    print(f"Trim for {E.CAMERAS[tcam]} ({tcam}): {trim or 'none needed'}")
    if a.save and a.look:
        lk = E.load_look(a.look)
        tr = dict(lk.get("trims") or {})
        tr[tcam] = trim
        E.save_look(lk["name"], lk["settings"], tr, lk.get("notes"), made_by=lk.get("made_by", "Claude"))
        print(f"Saved into the look {lk['name']}.")


def cmd_save(a):
    settings, trims = settings_from(a)
    d = E.save_look(a.name, settings, trims, a.notes or "", made_by=a.by,
                    status=None if a.by == E.OWNER else "in review")
    print(f"Saved {d['name']} ({d['status']}) in grade/looks/{d['slug']}/:")
    for f in d["files"]:
        print("  ", f)


def cmd_approve(a):
    d = E.load_look(a.name)
    E.save_look(d["name"], d["settings"], d.get("trims"), d.get("notes"), made_by=d.get("made_by", "Claude"),
                status="approved")
    print(f"{d['name']} is approved.")


def cmd_apply(a):
    settings, trims = settings_from(a)
    p, t = clip_arg(a.clip)
    tag = E.slugify(a.look) if a.look else "graded"
    out = Path(a.out) if a.out else E.RENDERS / f"{p.stem}_{tag}.mp4"
    print(f"Rendering {p.name} -> {out} ...", flush=True)
    E.render(p, out, settings, a.input, trims, a.camera, start=a.start or t, dur=a.dur, ten_bit=not a.eight_bit)
    print(f"Done: {out}")


def main():
    ap = argparse.ArgumentParser(description="Video Studio grading", formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def grading(p):
        p.add_argument("--look", help="start from a saved look")
        p.add_argument("--set", nargs="*", default=[], help="name=value ...")
        p.add_argument("--trim", nargs="*", default=[], help="camera:name=value,name=value ...")
        p.add_argument("--input", choices=list(E.INPUTS), help="override the detected conversion")
        p.add_argument("--camera", choices=list(E.CAMERAS), help="override the detected camera")

    p = sub.add_parser("info"); p.add_argument("clips", nargs="+"); p.set_defaults(fn=cmd_info)
    p = sub.add_parser("looks"); p.set_defaults(fn=cmd_looks)
    p = sub.add_parser("preview"); p.add_argument("clips", nargs="+"); grading(p)
    p.add_argument("--width", type=int, default=420); p.add_argument("--out"); p.set_defaults(fn=cmd_preview)
    p = sub.add_parser("match"); p.add_argument("ref"); p.add_argument("target"); grading(p)
    p.add_argument("--save", action="store_true"); p.set_defaults(fn=cmd_match)
    p = sub.add_parser("save"); p.add_argument("name"); grading(p); p.add_argument("--notes")
    p.add_argument("--by", default="Claude", choices=["Claude", E.OWNER]); p.set_defaults(fn=cmd_save)
    p = sub.add_parser("approve"); p.add_argument("name"); p.set_defaults(fn=cmd_approve)
    p = sub.add_parser("apply"); p.add_argument("clip"); grading(p); p.add_argument("--out")
    p.add_argument("--start", type=float); p.add_argument("--dur", type=float)
    p.add_argument("--8bit", dest="eight_bit", action="store_true"); p.set_defaults(fn=cmd_apply)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
