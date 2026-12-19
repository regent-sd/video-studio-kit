# Footage Log

A record of what's in every raw clip, down to the second, and a tracker of every finished video: what it used, and whether it's posted. Search both in Video Review (**Footage** and **Videos** tabs at http://127.0.0.1:8765/library, every home together), or open the CSVs in each home's `Footage Log/` in any spreadsheet.

This folder also holds **where things live** (the homes), the **build records** every builder keeps, the **finishing step** that puts an export in its project, the tool that keeps **only the versions you want**, and the one-time **move from the old layout**.

## What's in this folder

| File | What it is |
|---|---|
| `homes.py` | Where footage and videos live: the homes, their folders, how every file is named. Every tool asks it. `homes.py` (show), `make` (make the folders), `where FILE`. |
| `footage.py` | `scan`, `prep`, `index`, `where`, `check` (see its docstring): transcripts, frame sheets, the index, the tracker |
| `usage.py` | Works out which raw seconds each finished video used, from build records and lines added by hand, into `<content>/Footage Log/usage.json` |
| `buildrecord.py` | Build records: what a render shows over each stretch, the raw seconds it used, its song and its separate sound tracks. Every builder calls it at the end of a render. |
| `finish.py` | Puts a finished file in its project (never over an existing one), writes its sound and effects maps from the build record, then runs `usage.py` and `footage.py index` |
| `latest.py` | Keeps each video's newest version in `Latest/` and the ones before it in `Older Versions/`, and as many as `keep_versions` says (older ones go to the Trash); `place` puts a new version in |
| `move_to_homes.py` | Moves a content folder from the old one-folder-per-shoot layout into the homes (`plan`, `apply`, `verify`, `undo`). Nothing is deleted. |
| `shots.py` | Shot checker: `check CLIP a b` says OK or names the blur, camera jerks, whip pans, dark or blown stretches in a shot (exit 1 on problems); `best CLIP a b LEN` gives the steadiest, sharpest windows for B-roll; `scan CLIP` maps a whole clip. Limits: an empty, low-detail frame reads as blur; walking forward and zooming aren't seen; on a tripod a big object crossing the lens reads as a whip. |
| `cuts.py` | Cut checker: `snap CLIP T --side out\|in` moves a planned voice cut into a real pause, judged from the sound (a word ending in a stop, like "dropped", keeps its release); `pauses CLIP a b`; `check CLIP a b …` checks each kept piece's edges (`--hear` adds a Whisper second opinion). Transcripts' word times drift, so the sound decides. |
| `preflight.py` | `preflight.py SPEC`: every shot of a Hands-On spec through `shots.py` and every real voice cut through `cuts.py`, side by side, listing only what to look at. Run it before a full render. |

## Where things live: the homes

Your videos live in the **content folder** (`content_root` in `studio.json`). Inside it, footage and videos live in one or more **homes**, all laid out alike:

```
<home>/
  Footage/2026/2026-03-14/Camera/       camera originals, by the day they were filmed; never edited or renamed
  Footage/2026/2026-03-14/POV/          a camera folder of any name: Camera, POV, Phone, Screen, Photos, your own
  Videos/2026-03-14 Kitchen Remodel/    one folder per video project, named by its first day and a title
    Latest/                 the newest version of each video, with its .srt, chapters, maps, notes and cover
    Older Versions/         the versions before it (as many as keep_versions keeps)
    Finished/Instagram Reels/   approved videos, with their cover, caption and .srt beside them
    Finished/YouTube/
    Style Tests/            where the builders put a new render, and one-off looks
  Footage Log/              this home's index, tracker, CSVs and version-log.csv
  Footage Log/Cards/2026/2026-03-14/Camera/C0041.MP4.log.json and C0041.MP4.words.txt
  Footage Log/Previews/2026/2026-03-14/Camera/C0041.LRF     small preview copies some cameras write
  _To Delete/               broken or duplicate files for you to clear
```

**One home is the usual case**, and needs no setting: with no `homes` in `studio.json`, the content folder itself is the home, so you get `<content>/Footage/`, `<content>/Videos/` and `<content>/Footage Log/`. Brands that should stay apart (a business and a personal channel, a client's brand) can each have their own home, in its own folder inside the content folder:

```json
"homes": [
  {"key": "work", "name": "Work", "root": "Work", "brands": ["my-brand"]},
  {"key": "personal", "name": "Personal", "root": "Personal", "brands": ["personal"]}
],
"default_home": "work"
```

A new project goes in the home that lists its brand, else `default_home` (else the first home). The pages show every home together, each video labelled with its home.

- **Footage is by the day it was filmed, not by project.** One day can feed many videos, and a project can use clips from several days. Which project a clip was filmed for is on its log card (`shoot`). Find footage in the Footage tab or `footage-log.json`, not by browsing.
- **Videos are by project.** Tools take a project's name (`"2026-03-14 Kitchen Remodel"`) and find it in whichever home has it; a title alone (`"Kitchen Remodel"`) finds the newest project with that title.
- **Paths are relative to the content folder** everywhere (indexes, trackers, specs, notes): `Footage/2026/2026-03-14/Camera/C0041.MP4`, or `Work/Videos/2026-03-14 Kitchen Remodel/Latest/Kitchen-Reveal_v2.mp4` with several homes.
- **A project's footage**, for the builders (`--footage "<project>"`, a spec's `shoot`): the clips whose card names that project, plus clips with no project recorded yet filmed on the day the project's name starts with. `--footage` also takes a day (`"2026-03-14"`) or any folder.
- `<content>/Footage Log/` keeps the studio's own records whatever the homes: `builds.jsonl`, `usage.json`, `usage-added.json`, `effects-applied.json`, and after a move from the old layout `moved-paths.json` and `filmed-for.json`. With one home it's also that home's Footage Log.
- A finished video's posting status lives in the tracker, not in its folder.

`.venv/bin/python -I library/homes.py` shows the homes and their folders; `homes.py make` makes any that are missing; `homes.py where FILE` says which home, project, day and camera a file is in, and where its card goes.

## Versions: Latest, Older Versions, and how many to keep

A versioned video is named `NAME_vN.mp4` (the builders name them so). Put each new version in with

```bash
.venv/bin/python -I library/latest.py place WORK/NAME_sfx.mp4 "<project>/NAME_v3.mp4" --side WORK/NAME.srt WORK/cover.jpg
```

It puts the file in the project's `Latest/` (through `finish.py`, so it gets its maps), copies the side files beside it under the version's name, moves the version before it (with its notes, maps and transcript) to `Older Versions/`, and refreshes the tracker. Tracker rows follow a moved file by name, so statuses and notes carry over.

How many versions are kept is `keep_versions` in `studio.json`, counting the newest: `0` keeps every version (the default), `2` the newest and the one before it, `1` only the newest. Anything beyond goes to the **Trash**, never deleted outright: macOS's own Trash (the `trash` command, macOS 15 and later), or the home's `_To Delete/` folder where there's no `trash` command. Every move and trash is a line in the home's `Footage Log/version-log.csv`.

- `latest.py status [PROJECT]` lists what's where and what would go, changing nothing.
- `latest.py tidy PROJECT --apply` sorts a project's versions now (say a builder wrote `NAME_v4.mp4` into `Style Tests/`).
- `latest.py keep FILE` keeps one version for good (a `.keep` file beside it).
- `Finished/` is never touched, and neither is a version the tracker has as posted, scheduled or ready to post.

## Coming from the old layout

Before the homes, the kit kept one folder per shoot: `<content>/2026-03-14 Kitchen Remodel/Raw/<camera>/`, `Finished/`, `Style Tests/`, `Older Versions/`, with each clip's card and transcript beside it. `homes.py` lists any such folder it finds, and until they're moved `footage.py index` changes nothing (a new tracker would drop their statuses). To move them:

```bash
.venv/bin/python -I library/move_to_homes.py plan      # every move, nothing moves yet
.venv/bin/python -I library/move_to_homes.py apply     # do them, logged; then usage.py and footage.py index
.venv/bin/python -I library/move_to_homes.py verify    # every file where the list says, same size; nothing left behind
.venv/bin/python -I library/move_to_homes.py undo      # put everything back, and the trackers as they were
```

- Each camera original goes to `Footage/<YYYY>/<day>/<camera>/` by the day it was filmed: its card's `recorded`, else the date in the file (the camera's creation date, a date and time in its name, a photo's EXIF), else the shoot folder's date. Its card and transcript go to `Footage Log/Cards/` on the same path, `.LRF` previews to `Footage Log/Previews/`, its review notes stay beside it. Two files that would land on the same name get a subfolder named after their shoot (nothing is renamed).
- Everything else in a shoot folder goes, folder by folder, to `Videos/<shoot>/`, so every video keeps its notes, maps and transcripts.
- With several homes, a shoot goes in the home of the brand its cards (or tracked videos) name, else the default home; `plan --home KEY` or `--shoot-home "SHOOT=KEY"` decide it yourself.
- `moved-paths.json` maps every old path to its new one, so specs and records that name a file the old way still find it; `filmed-for.json` keeps which shoot each unlogged clip came from.
- Hidden files are left where they were (the plan lists them). The list, the move log and a copy of each tracker are in `<content>/Footage Log/move-to-homes/`.

## Files in each home's `Footage Log/`

| File | What it is |
|---|---|
| `footage-log.json` | Every log card in this home in one file, plus `used_in`, `home` and `filmed` (generated: don't edit) |
| `Footage Log.csv` | One row per moment, for a spreadsheet or a phone (generated) |
| `video-tracker.json` | Every finished video, latest and older version and style test in this home's Videos: status, posted date and link, clips used. Status, dates, links, titles, brand, style and notes are kept as set; everything else is refreshed. |
| `Video Tracker.csv` | The tracker as a sheet (generated) |
| `version-log.csv` | Every version `latest.py` moved or sent to the Trash |
| `Cards/<path under Footage>.log.json` | A clip's log card. Claude writes it; your corrections go here too. |
| `Cards/<path under Footage>.words.txt` | The clip's transcript (`start-end word` per line). Video Review and the builders read it. |
| `Previews/<path under Footage>` | Small preview copies (`.LRF`) |

In `<content>/Footage Log/` (the studio's records):

| File | What it is |
|---|---|
| `usage.json` | Raw seconds each video used (generated by `usage.py`) |
| `usage-added.json` | Raw seconds added by hand (`usage.py add` / `same`) for videos whose builder keeps no record |
| `builds.jsonl` | The build registry: one line per render and per file `finish.py` placed. The map tools search it by picture. |
| `effects-applied.json` | Written by `effects/fx.py apply`: what each effects export was made from |
| `moved-paths.json`, `filmed-for.json`, `move-to-homes/` | From `move_to_homes.py`, if you came from the old layout |

A finished video's transcript (`<video>.words.txt`), notes (`.notes.json`) and maps (`.sound.json`, `.effects.json`) sit beside the video. `~/.cache/footage-log/` holds the frame sheets and briefs used while logging. Safe to delete.

## Routine: "log new footage"

1. Put the clips in `Footage/<YYYY>/<YYYY-MM-DD>/<camera>/` of the right home, by the day they were filmed (make the folders if they're new; keep the camera's file names). A camera's `.LRF` preview copies go to `Footage Log/Previews/` on the same path, or leave them out.
2. `.venv/bin/python library/footage.py prep`: transcribes each new clip with whisper.cpp (into `Footage Log/Cards/`), makes frame sheets with time labels and writes a brief per clip.
3. For each clip, read `~/.cache/footage-log/<day>__<camera>__<clip>/brief.md` and look at every sheet it lists, then write the log card to the path the brief gives, in the format below. Its `shoot` is the project it was filmed for: the brief suggests one when the clip's day has one project; otherwise ask. For many clips, split them across subagents.
4. `.venv/bin/python library/footage.py check`: lists missing or broken cards, moments that leave gaps, overlap or run past the end, and people it doesn't know. Fix them.
5. `.venv/bin/python library/usage.py && .venv/bin/python library/footage.py index`: refreshes "used in", the trackers and the CSVs. Run this after every new export too (`finish.py` runs both). `footage.py index` also makes any sound or effects map a video is missing, from its build record, and prints a short list of any it couldn't, with the reason; a video that failed isn't tried again until its file changes.
6. Say what was logged and anything flagged (people who'd need permission, bad audio, a clip that's mostly unusable).

`footage.py where CLIP` prints where a clip is and where its card and transcript go.

## Log card format

```json
{
  "clip": "C0041.MP4",
  "shoot": "2026-03-14 Kitchen Remodel",
  "brand": "example-brand",
  "camera": "Camera",
  "recorded": "2026-03-14T10:12:08",
  "duration": 241.3,
  "orientation": "horizontal",
  "summary": "Talking to camera at the kitchen island about why the old layout didn't work, then walking through the new one.",
  "location": "kitchen",
  "people": ["owner"],
  "speech": "to camera, clear voice, whole clip",
  "audio_notes": "",
  "quality": 4,
  "flags": [],
  "tags": ["talking-to-camera", "before-after", "kitchen"],
  "moments": [
    {
      "start": 9.7, "end": 13.9,
      "what": "Seated at the island, says the old kitchen never worked",
      "said": "This kitchen never worked for us…",
      "people": ["owner"],
      "tags": ["talking-to-camera", "hook"],
      "use_for": ["hook", "story opener"],
      "flags": [],
      "best_still": 11.0
    }
  ],
  "logged": "2026-03-14 by Claude",
  "reviewed": false
}
```

- **shoot:** the video project the clip was filmed for (its folder name in `Videos/`). The brief suggests it; a clip filmed for no project yet can use its day.
- **brand:** the brand's folder name in `brands/` (`example-brand` until you add your own).
- **camera, recorded, duration, orientation:** copy them from the brief. `camera` is the camera folder. `recorded` is local time (`timezone` in `studio.json`, else this Mac's), or `null` if the file doesn't say.
- **Times** are seconds into the clip, from the sheet labels and the transcript. Moments run back to back and cover the whole clip, at most about 30 s each for action and longer for one continuous talk. Split wherever the action or the topic changes. A long static take can use longer moments, one per step or set.
- **what:** what you can see, in plain words. **said:** the key line, cleaned up from the transcript (fix obvious mishearings from context, and spell names and products the way the brand does). Leave it empty when nobody speaks.
- **people:** your first name (`owner` in `studio.json`; write `owner` if it isn't set), a name from `people` in `studio.json` (people who often appear and have agreed to be filmed), or a role: `staff`, `customer`, `guest`, `child`. **Never guess a name from a face.** If you film yourself with a head-mounted camera, your hands in frame count as you. `footage.py check` flags any other name.
- **tags:** lowercase, hyphenated. Kinds of shot: `talking-to-camera`, `voiceover`, `pov`, `b-roll`, `close-up`, `wide`, `process`, `reveal`, `reaction`, `tasting`, `establishing`, `timelapse-able`, `slow-motion` (high-fps clips), `selfie`, `screen`. Then the subject: the products, steps and places in the shot (`dough`, `pour`, `before-after`, `kitchen`, `workbench`…). Reuse tags that are already in the log; they're the Footage tab's filters.
- **use_for:** what an editor could use it for: `hook`, `b-roll`, `cover-still`, `story`, `tip`, `ending`, `transition`, `ad`.
- **flags:** `shaky`, `dark`, `blown-out`, `out-of-focus`, `hdr-flat`, `room-hum`, `background-music` (music playing in the room), `wind`, `muffled`, `loud-machine`, `hat-brim` (a cap brim or glasses frame in shot), `brand-on-screen` (another company's product or logo), `needs-permission` (a recognisable face of someone who hasn't agreed), `private` (family, kids, a screen with personal details), `keep-out` (something on the brand's keep-out list, `brands/<brand>/brand.json`).
- **quality:** 1 (unusable) to 5 (great), for the clip as a whole.
- **best_still:** a time with a clean frame for a cover or thumbnail, if there is one.
- Never record GPS or addresses from the file's metadata.
- `used_in` is added by `footage.py index`; don't write it on the card.

## The video tracker

`footage.py index` lists every video in each project's `Finished/`, `Latest/`, `Style Tests/` and `Older Versions/` folders, one tracker per home. A new one starts as **in review** (latest versions and style tests), **ready to post** (finished) or **superseded** (older versions). Statuses:

| Status | Means |
|---|---|
| `in review` | waiting for you to watch it |
| `ready to post` | approved, not posted yet |
| `scheduled` | set to go out later |
| `posted` | live, with the date and the link |
| `shelved` | kept, but not going to be posted |
| `superseded` | a newer version replaced it |

Change them in the Videos tab, or tell Claude "mark <video> posted". Only `status`, `posted_on`, `post_url`, `title`, `brand`, `style`, `platform` and `notes` are kept by hand; `footage.py index` refreshes the rest. A video's brand starts as the brand most of its project's log cards name, else its home's first brand, else `default_brand`. Each row says its `home` and `shoot` (the project).

## Build records (for builders)

Every builder keeps a record of each render, so the finished video gets its sound and effects rows in Video Review and the Footage Log knows which raw seconds it used. Standard library only; nothing in it can stop or change a render (a problem prints one line starting `[build record]`).

```python
import sys; sys.path.insert(0, "<kit>/library")
import buildrecord as BR

rec = BR.Record("my_builder.py", inputs=[spec_path])
rec.layout(0.0, 3.2, "fastcut", "split", detail="hook panel")   # a layout, by the builder's own name (BR.VOCAB)
rec.graphic({"type": "hook", "start": 0.0, "end": 2.5, "text": "The reveal"})
rec.effect("spotlight", 6.37, 8.89)                             # a library effect
rec.block(9.0, 11.0, "Tag", detail="“Fresh”")                   # anything else, by its Glossary name
rec.tags(12.0, 15.0, [(0.4, "Fresh"), (1.2, "Local")])         # a scene's pop-in tags as one block
rec.used(clip_path, 41.2, 44.6)                                 # raw clip seconds this render shows
rec.song(music_path)                                            # or rec.song(music_path, title="Title (Artist)")
rec.track("voice", [(voice_wav, 1.0)])                          # each sound track, at its level in the mix
rec.track("music", [(music_wav, 0.3)])
rec.save(render_path)                                           # after the render
```

| Function | What it does |
|---|---|
| `Record(builder, inputs=())` | Starts a record. `builder` is the script's name; `inputs` the spec or files it read. |
| `.layout(t0, t1, vocab, key, detail="")` | A scene layout by the builder's own name. `vocab` is a table in `BR.VOCAB` (`fastcut`, `talking-head`, `hands-on`, `shots`, `graphics`); an unknown name still makes a block, labelled with the name, and a note. Back-to-back stretches of the same layout join. |
| `.graphic(event)` | A graphic dict (`type`, `start`, `end`, `text`/`title`/`lines`) from `VOCAB["graphics"]`. |
| `.effect(name, t0, t1)` | A library effect (its catalog name). |
| `.block(t0, t1, label, entry=None, detail="", key="", group="graphic")` | Anything else on screen. `entry` is its Glossary name, if it has one. |
| `.tags(t0, t1, [(seconds into the scene, text)])` | One scene's tags as one block. |
| `.used(clip, t0, t1, approx=False)` | The raw clip and the seconds of it this render shows (clip seconds, not render seconds). Call it once per piece. |
| `.song(path, title=None)` | The song. Without `title`, its name comes from `music.json` (`{"<file name>": "Title (Artist)"}`) in the song's folder or the music library, else the tidied file name. |
| `.track(kind, [(file, level)], name=None)` | A sound track: the files that add up to it, each at its level in the mix. `kind`: `voice`, `voice_nat` (voice and footage sound in one), `mix` (everything but the effects), `music`, `nat` (footage sound). |
| `.track_cmd(kind, ffmpeg_args, name=None)` | A track made by an ffmpeg command whose filter graph ends in `[out]` (for builders that mix in a temporary folder). |
| `.tracks_from(other_render)` | Reuse another render's tracks and song (a picture-only re-render). |
| `.save(render, maps=True, keep_in=None)` | Writes `<render>.build.json` and `<render>.tracks/` (small mono 8 kHz copies) beside the render, or in `keep_in`, and a line in the build registry. When the render is already in the content folder it also writes both maps. |
| `register_vocab(name, table, plain=None)` | Adds a builder's own layout names: `{key: (label, glossary entry or None, detail) or None}`. |
| `find_records(picture_md5)`, `stream_md5(file, "v"/"a")`, `make_maps(video)`, `check_maps(root, files)`, `note_placed(dest, src)` | Used by `finish.py`, `soundmap.py`, `effectsmap.py`, `usage.py` and `footage.py`. |

The registry is `<content>/Footage Log/builds.jsonl` (or `~/.cache/video-studio/builds.jsonl` while the content folder isn't there). `VS_BUILD_REGISTRY` (a file) and `VS_CONTENT_ROOT` (a folder) point it elsewhere for tests; `STUDIO_CONFIG` points every tool at another `studio.json`.

## Finishing an export

```bash
.venv/bin/python -I library/latest.py place WORK/NAME_sfx.mp4 "<project>/NAME_v1.mp4"            # a versioned video: Latest/
.venv/bin/python -I library/finish.py WORK/NAME_sfx.mp4 "<project>/Style Tests/<Name>.mp4"        # anything else
.venv/bin/python -I library/finish.py --maps "<content>/Videos/<project>/Latest/<Name>_v1.mp4"   # maps only (--replace to redo)
```

`finish.py` takes the project's name first (found in whichever home has it; a new one goes in `--home KEY`, else `--brand`'s home, else the default home), a content-relative path, or a full path. It refuses a name that's already there (a new version always gets a new name), refuses anything outside a project in a home's `Videos/`, copies the file in safely, notes which render it came from, writes the sound map and the effects map from the build record, then runs `usage.py` and `footage.py index`. If a map can't be made it says why in one line, and the video stays where it was put. `--no-tracker` skips the last step.

## Raw seconds used (`usage.py`)

`usage.py` gives each video the raw seconds its build record lists (`rec.used`): the render's own name, every file `finish.py` placed from it, and any video in a project with the same picture (so a version `latest.py` moved keeps its seconds). For a video made without a record (edited in another app, say), add the seconds by hand:

```bash
.venv/bin/python library/usage.py add "Kitchen-Reveal_v1.mp4" C0041.MP4 9.7 13.9
.venv/bin/python library/usage.py same "Kitchen-Reveal-Short_v1.mp4" "Kitchen-Reveal_v1.mp4"   # a cut-down of it
.venv/bin/python library/usage.py show "Kitchen-Reveal_v1.mp4"
```

A builder that keeps no record can call `usage.register("Out_v1.mp4", [(clip, from, to), …], built_by="my_builder.py")`.

## What to say

- "log new footage"
- "find footage of <something>"
- "what's posted" / "what's still pending" / "mark <video> posted"
- "open the footage log"
- "move my videos to the new layout" (`move_to_homes.py`)
- "keep only the last two versions" (`keep_versions` in `studio.json`) / "keep this version" (`latest.py keep`)
