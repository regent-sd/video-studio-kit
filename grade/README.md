# Grade: colour grading and looks

The studio's own colour grader, so looks don't need Premiere, Photoshop or a phone app. It needs nothing beyond what the kit already installs: Python with numpy and scipy, ffmpeg, and Chrome's built-in graphics (WebGL 2) for the live preview.

- **The Grade page**: `/grade` in Video Review (the Grade tile on the Studio page). Sliders, a live before/after on any clip, clips side by side for matching cameras, brightness and colour charts, saving looks, rendering a graded copy.
- **The Grade tab in Video Review**: the same looks and sliders on whatever video is open in the editor, shown on the player itself. It uses this page's routes and maths, so a look looks the same in both. On a finished video the look goes on top of the grade it already has, so judge a look on a rebuild from the camera originals.
- **Claude's command**: `.venv/bin/python grade/grade.py` (preview sheets, matching, saving, rendering). Its help lists everything.
- **The builders**: a grade written as `look:<name>` uses a saved look (see "Builders" below).

## How it works

One piece of maths (`engine.py`) turns a look into a 3D LUT (a `.cube` file, 33 points a side):

    the clip as filmed  ->  camera conversion  ->  the look  ->  normal colour (Rec.709)

The page asks the server for that LUT on every slider move (about 10–15 ms) and applies it to the frame on the graphics chip. ffmpeg's `lut3d` applies the same LUT when it renders, so **what the page shows is what the render gets**: the page and ffmpeg agree to well under one step out of 255 on average (a few steps at most, on hard edges, from the two ways of interpolating); a compressed render adds about one more.

## Footage types (the camera conversion)

| Type | What records it | How it's converted |
|---|---|---|
| Normal colour | Most cameras and phones in their normal mode, 8-bit | Nothing to convert |
| HDR (HLG) | iPhone HDR video, glasses or action cameras that record HLG | HLG to light, BT.2020 to Rec.709 colours, a soft roll-off so HLG's peak lands on white. Read as-is, HLG clips look flat and washed out |
| D-Log M | DJI cameras in D-Log M (10-bit) | DJI's own LUT (`inputs/README.md`) |
| Apple Log | iPhone Pro models in Apple Log | Apple's own LUT (`inputs/README.md`) |

The page and the command guess the type from the file (`detect()`): the HLG tag, or a 10-bit clip from a camera that records log (probably that log). A guess is shown as one, and can be changed on each clip. Without its LUT, a log clip shows as "needs its LUT" and grades as normal colour until the LUT is in `grade/inputs/`. HDR10 (PQ) files aren't converted yet.

## Cameras and trims

A look applies to every camera. A **trim** nudges it for one camera only: exposure, contrast, highlights, shadows, whites, blacks, warmth, tint, vibrance, saturation, added to the look's own values. On the page, pick "<camera> only" under Adjusting.

A clip's camera comes from its camera folder (`Footage/<year>/<day>/<camera>/`, or an older kit's `Raw/<camera>/`), then from words in its file name and tags. The cameras, and which folders and makers mean each, are `grade_cameras` in `studio.json`; without it the grader uses:

| Key | Label | Folders | Makers | Records log |
|---|---|---|---|---|
| `camera` | Main camera | `Camera`, `Osmo`, `DJI` | DJI | D-Log M |
| `pov` | Glasses or POV camera | `POV`, `Glasses` | Meta | |
| `phone` | Phone | `Phone`, `iPhone` | Apple, iPhone | Apple Log |
| `other` | Other camera | anything else | | |

Add a camera (a drone, a second phone) or change a label in `studio.json`:

```json
"grade_cameras": {
  "drone": {"label": "Drone", "folders": ["Drone"], "makers": ["MAVIC"], "log": "dlogm"}
}
```

`log` is the log format the camera records when set to log (`dlogm` or `applelog`): a 10-bit clip from it that isn't marked HDR is guessed to be that log, and every look gets a `.cube` for it.

**Match to the first clip** (on the page) or `grade.py match REF@t TARGET@t` works out a trim that makes one camera look like the other: brightness and contrast from the spread of tones, warmth and tint from neutral surfaces only (whites, greys, steel), so skin and food don't pull it. Saturation is left to the eye. It only means something when both clips show the same place in the same light. Whichever clip is first is the reference, so put the camera whose colour is right first.

## Saved looks

`looks/<slug>/look.json` holds the name, the settings, the trims, notes, status and who made it. Beside it are ready-made `.cube` files, one per kind of footage, for Premiere (Lumetri, Creative or Input LUT), CapCut and anything else that reads LUTs:

- `<look> - normal colour.cube`
- `<look> - <camera> D-Log M.cube`, `<look> - <camera> Apple Log.cube` (for each camera that records log, once its LUT is installed)
- `<look> - <camera> normal colour.cube` (only when that camera has a trim)

In Premiere and CapCut, use the normal-colour or camera file on HDR clips: those apps convert HDR files themselves.

The `.cube` files are made from `look.json`, so they stay out of git (`.gitignore`); the grader makes them whenever they're missing or older than `look.json`.

**Status**: a look the owner saves on the page is theirs (`approved`). A look Claude makes is `in review` until the owner approves it, on the page (Approve) or by saying so (`grade.py approve NAME`). A look isn't a style: a style still needs the owner's approval as a style.

### Starter looks (all in review until the owner approves them)

| Look | What it is |
|---|---|
| Hands-On Bright | Hands-On Classic's own grade (the brand grade `warm` in `styles/stylekit/media.py`) as a look: bright, airy, warm, a soft matte. Fitted to that ffmpeg chain with `fit.py` |
| Talking Head Punch | Talking Head Classic's colour (`punchy`) as a look, with its gentler POV grade as the `pov` trim. Fitted with `fit.py` (the builder's sharpening isn't part of a LUT) |
| Warm Soft | Warm, soft and slightly matte: white walls rolled off, blacks lifted a touch |
| Clean Natural | A light neutral finish; a good first step on log footage |
| Golden Hour | Warm and soft, amber highlights |
| Moody Night | Darker, cooler, less colour, teal shadows |
| Teal and Orange | Teal shadows, warm skin and highlights, more contrast |
| Film Matte | Lifted, slightly green blacks, muted colour, creamy highlights |
| Cinema Deep | Low-key and dense, cool navy shadows, rich skin that's less orange, less colour overall |
| Cinema Gold | Strong contrast, deep blues and teals, golden highlights, warm browns |
| Cinema Cyan | Cool cyan-teal backgrounds and shadows, crisp whites. Strongest on warm scenes |
| Cinema 2383 Print | In the spirit of Kodak 2383 print-film emulations: denser middles, soft shoulder, teal shadows, warm highlights. Set by eye |

The fitted looks make a builder's colour usable on any camera, log footage included. Look at a preview sheet on your own footage before using any of them.

**Turning any ffmpeg grade into a look**: `.venv/bin/python grade/fit.py --chain "<filters>" --clips CLIP@t … [--save NAME]` finds the sliders that come closest on those frames and prints the error. Frame-adaptive filters (normalize) are averaged over the frames given and spatial ones (unsharp) can't be in a LUT, so give it typical frames from real footage. `--base LOOK --trim CAMERA` fits only that camera's trim.

## Builders

- `styles/hands-on/build_reel.py` (Hands-On Classic): a source's `"grade": "look:<name>"` uses a saved look, with each clip's camera conversion and trim.
- **Auto balance** (`auto.py`): `"grade": "auto:<name>"` (Hands-On, on a source or as the spec's grade), or `auto.filter_at(clip, t, look=...)` in any builder, puts the look on with each 20 s stretch of each clip white-balanced from its own neutral surfaces (counters, cups, walls; never skin or food), 60% of the way, and exposed to a common middle grey. Use it for mixed light and for cutting between cameras. It replaces the look's camera trims (the balance does that job). A 10-bit DJI file can be D-Log M or 10-bit Normal and nothing in the file says which, so pass `inp="rec709"` or `"dlogm"` for that shoot. `.venv/bin/python grade/auto.py sheet CLIP@t … --look NAME` shows before and after.
- Anything else: `engine.look_filter(name, clip)` gives the ffmpeg filter chain for one clip (camera conversion and trim included, Rec.709 `yuv420p` out). Put it first in the clip's filters, on the clip as filmed. The Talking Head and Fast Cut builders don't take looks yet; they'd need the same few lines.

The builders' own grade names (`warm`, `neutral`, `cool`, `punchy`) work as before.

## Renders and caches

`grade.py apply` and the page's Render button write HEVC 10-bit, tagged Rec.709, to `~/Movies/Video Studio Grades` (never into the kit or the content folder). Frames, LUTs and preview sheets are cached in `~/.cache/video-review/grade`. Both stay off git because frames show people. Change them with `grade_renders_dir` and `grade_cache_dir` in `studio.json` (the cache path can't contain spaces or colons: ffmpeg's filter reads LUTs from it).

## Commands for Claude

    .venv/bin/python grade/grade.py info CLIP                       # camera, footage type, size, bit depth
    .venv/bin/python grade/grade.py looks                           # saved looks
    .venv/bin/python grade/grade.py preview CLIP@4 CLIP@9 --look NAME --set warmth=15 contrast=10 --trim pov:tint=8
    .venv/bin/python grade/grade.py match REF@10 TARGET@10 --look NAME [--save]
    .venv/bin/python grade/grade.py save NAME --look BASE --set ... --notes "why"
    .venv/bin/python grade/grade.py apply CLIP --look NAME --start 8 --dur 6
    .venv/bin/python grade/grade.py approve NAME                    # only when the owner says so

CLIP is a path inside the content folder (`Footage/2026/2026-03-14/Camera/clip.mp4`), a full path, or a clip's file name; `@seconds` picks the moment. The page's clip picker lists the Footage Log plus any camera original in a `Footage/` folder that isn't logged yet ("Not in the Footage Log yet"), so a new or test clip can be graded straight away. `preview` writes a sheet (each clip as the camera made it, graded, its waveform and vectorscope, blown-out and crushed shares) to `~/.cache/video-review/grade/sheets/preview.jpg`; read it to judge the grade.

## Shooting for grading

- **DJI cameras, D-Log M**: set Color to D-Log M (it records 10-bit). Expose normally or a little bright: shadows in log get noisy when lifted. Lock white balance. The footage looks grey and flat until it's converted.
- **iPhone Pro, Apple Log**: in the Camera app's video formats, or a pro camera app. Lock exposure and white balance.
- **Smart glasses**: no log mode; the colour is mostly fixed when they record. Gentle adjustments only (warmth, brightness, saturation); pushed hard, they show banding and noise.

## Settings (`studio.json`, all optional)

| Key | Default | What |
|---|---|---|
| `grade_cameras` | the table above | Cameras for trims, how a clip's camera is recognised, which log each records |
| `grade_luts_dir` | `grade/inputs` | Where the camera conversion LUTs are |
| `grade_renders_dir` | `~/Movies/Video Studio Grades` | Where graded copies go |
| `grade_cache_dir` | `~/.cache/video-review/grade` | Frames, LUTs and preview sheets |

## Files

| File | What |
|---|---|
| `engine.py` | The maths: controls, camera conversions, the look, LUTs, frames, render, matching, saved looks |
| `grade.py` | Claude's command |
| `fit.py` | Turns an ffmpeg grade chain into a look |
| `serve.py` | The page's routes (`review/review.py` hands `/grade` and `/api/grade/` to it) |
| `page.html` | The Grade page |
| `inputs/` | Camera conversion LUTs you download (`inputs/README.md`) |
| `looks/` | Saved looks |
