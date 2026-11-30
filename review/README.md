# Video Review

A page on your Mac for reviewing a cut. Watch it, pause at the exact moment something is off, press **N** and type what to change. Claude reads the notes, fixes only those moments and writes back what it changed.

The same small server also runs the **Studio page** (the front door), the **Footage Log** pages and, once it's set up, the **Asset Library** page. It works on every video in your content folder (`content_root` in `studio.json`): raw clips in every home's `Footage/`, and finished videos, latest and older versions and style tests in its `Videos/`.

## What's in this folder

| File | What it is |
|---|---|
| `review.py` | The server: Video Review, the Footage Log API, and the routes for the Studio and Asset Library pages. Standard library only. |
| `editor.html` | Video Review: the library of videos and the review page (player, beats, notes, timeline) |
| `studio.py`, `studio.html` | The Studio page and its API |
| `library.html` | The Footage Log pages: **Footage** and **Videos** tabs |
| `theme/` | The look every page shares: colours for light and dark, the top bar, the page menu and the light/dark switch (`kit.css`, `kit.js`, and `apply.py`, which copies them into the pages) |

## Open it

Pick one:

- **The Mac app:** open **Video Studio** from the Dock or `~/Applications`, once it's built (`../mac-app/README.md`). It's the same pages in their own windows, and it starts the server itself.
- **Ask Claude:** "open the studio" or "open video review". Claude starts it in the browser pane (the `video-review` entry in `.claude/launch.json`).
- **Terminal**, from the kit folder:

  ```bash
  .venv/bin/python review/review.py
  ```

  It opens http://127.0.0.1:8765 in your browser. To open one video straight away, add its path after `review.py`. To review a different folder, give that folder instead. `--port N` picks another port, `--no-browser` doesn't open a window.

The port is `review_port` in `studio.json` (8765 unless you change it). If that port is busy, it takes the next free one and says which. If you change `review_port`, change the `port` in `.claude/launch.json` to match.

It only answers on this Mac (127.0.0.1). Nothing is uploaded anywhere.

## The pages

| Address | Page |
|---|---|
| `/studio` | The **Studio page**: the front door (below) |
| `/` | **Video Review**: every video, then one video at a time |
| `/library` | The **Footage Log**: Footage and Videos tabs |
| `/assets` | The **Asset Library** search page, once it's set up (`assets/README.md`) |
| `/grade` | **Grade**: colour looks on any clip, camera conversions, LUTs (`grade/README.md`) |
| `/radar` | **Radar**: reels breaking out in the accounts you watch (`radar/README.md`) |

## Studio page

http://127.0.0.1:8765/studio is the front door to the whole studio. It greets you by name (`owner` in `studio.json`) and reads everything fresh each time it loads, so it never needs updating by hand.

- **Home:** big buttons for Start a new edit, Review a video, Footage, Videos, Assets, Grade, Radar, Glossary, Classroom, Parts, Ideas, Guides and What to say. Under them, **what needs you**: edits in progress, videos with open notes, videos in review and videos ready to post (from the notes files and the video tracker). At the bottom: what Claude does when you approve a video (`guides/after-approval.md`). If the house rules aren't there yet, it says to run the setup.
- **Edits:** the project cards. **Start a new edit** opens a card: title, brand (one button per folder in `brands/`), style (one per style in `STYLES.md`, Fast Cut once per skin; there's no default, so pick "Ask me" and Claude asks), the video projects and clip refs (paste them from the Footage tab's **Copy ref**), what the video is for, the script, length and platform, what to keep and avoid, classroom reels and effects you want, and a status. **Save card** (or Cmd+S) writes it to `../cards/`. Then tell Claude `start the card <name>`.
- **Glossary:** every effect (with its command, when it fits, whether it's approved or in review, a strip of frames and its preview), the styles, skins and Fast Cut layouts, the studio's own words and the tracker statuses. It's built from the files that define each one (`effects/catalog/`, the effects skill, `effects/README.md`, `STYLES.md`, `guides/glossary-words.md`, the video tracker), so to change what it says, change those files.
- **Classroom:** the editing references in `../classroom/` (reels saved for how they're cut), with tag filters. Each one lists the parts it was split into.
- **Parts:** every classroom reel split into its pieces (`../parts/`): structure, hook, pacing, shots, grade, transitions, text, graphics, sound and ending, each with its status (noted, in review, approved) and what it was built as (a look, an effect, a style). A project card can pick parts from different reels.
- **Ideas:** the content references in `../ideas/` (reels saved for what they say), with tag filters.
- **Guides:** your guides first (storytelling, house rules, after approval, what to say, glossary words, each brand's guide and voice), then every README, shown as pages.
- **What to say:** every phrase Claude knows (`guides/what-to-say.md`), and every effect command. Click one to copy it.

The only files the Studio page writes are `../cards/<date>-<title>.card.json` (names are made from the date and title; anything else is refused).

## Video Review

- **Light and dark:** the sun and moon at the top right. The choice is kept on this Mac and shared by every Studio page (switch it in one window and the others follow); until you pick one, the pages follow the Mac's own light or dark setting. Every colour is a variable at the top of `editor.html` (the timeline's are the `--tl-…` ones).
- **The other pages** (Studio, Footage log, Grade, Radar, Assets) have the same look, top bar and menu. Their shared part lives in `theme/kit.css` and `theme/kit.js`; each page holds a copy between `<!-- studio-theme:start -->` and `<!-- studio-theme:end -->`. Change the kit, then run `.venv/bin/python -I review/theme/apply.py` to update every copy. The editor has the same colours written out in full, so change it by hand to match. The Asset Library takes the Studio look only when Video Review serves it; a copy built to share keeps its own colours.
- **Top bar:** back to the library, the video's name with its status from the video tracker (In review, Posted, Superseded…), and a menu for the other Studio pages (Studio, Review, Footage, Grade, Radar, Assets). The keyboard button lists the keys. **Hand to Claude** sends `Apply my notes on "<video>"` to Claude in the Claude tab and shows how many notes are open.
- **Library:** the 8 most recently changed videos as picture cards at the top, with every folder below. Pink and green badges count the open and done notes; the corner chip is the length from the video tracker.
- **This project** (left, on wide windows): every video in the same project (`Videos/<project>`), or the same filming day for raw footage (`Footage/<year>/<day>`), grouped as Latest, Finished, Style tests and Older versions, with a still from each, its note counts and status. The video you're on is outlined. Under it, the four most recently changed videos elsewhere. On narrower windows the panel hides and the menu beside the title switches between videos in the same folder.
- **Player:** click the video or press Space to play. The glow around it is the video itself, blurred. The bar under it has the previous and next beat, the time, a scrub bar (drag it; the ticks are beats, the dots are notes), the speed and **Add note**. The chips at the top say what's on screen now and which beat and shot you're on.
- **Beats:** one row per spoken line, with the words lighting up as they're said. They come from the video's transcript: a `.words.txt` file, or the video's `.srt`. With no transcript, each shot is a beat, and **Transcribe the speech** makes a transcript in a few seconds with whisper.cpp.
- **Timeline:** frames, beats, sound and notes, each row named on the left. Lines mark the shot changes and the shot under the playhead is outlined. Notes are numbered pins (pink open, green done). Click or drag to move around. Zoom with **+**, **−** and **Fit**, or pinch on the trackpad.
- **On screen:** when a video has an effects map (`../effects/README.md`), a row between the ruler and the frames names what's on screen over each stretch: a Fast Cut layout (Split screen, Card, Big number, Punch-in…), a library effect (spotlight, arch-text…) or a graphic (hook title, tag, end card). Plain footage stays empty. Hover a block for what it is, click it to jump there; while it's on screen, the chip over the video names it, with a link to its Glossary entry. The **On screen** tab lists every stretch. A note you add there records what was on screen. Videos without a map have no row and no tab.
- **Sound tracks:** when a video has a sound map (`../sound/README.md`, "Sound maps"), the sound shows as one row per track: voice, music (with the song's name), the footage's own sound and the sound effects. Each row is drawn at its level in the finished mix, so a quiet track looks quiet. Every sound effect is a block at its time and length; hover for its name, time and level, click it to jump there. **Tracks** and **One row** switch between the two views. A note you add while the playhead is on a sound effect records which one.
- **Notes:** each has its time, the line being spoken and your text. Click a note to jump to it, click its text to edit it, and **Open / Done** switches its status. Claude's replies show under each note as soon as Claude writes them.
- **Grade** (a tab beside Notes and Beats): the Grade page's saved looks and sliders on the video in the player. Split (drag the line on the picture), Graded and Camera compare it with the camera's own colour; hold <kbd>\</kbd> to see the camera's colour. Normal-colour video stays graded while it plays; HDR, D-Log M and Apple Log clips are graded when paused. The tab stays open as you move between videos, so one look can be tried on several. **Save** and **Approve** save the look as the Grade page does (with its `.cube` files); **Open in Grade** opens the full Grade page on this clip, moment and look; **Use in a video** sends `Use the look "<name>" (look:<slug>) on "<video>" and make a new version` to Claude in the Claude tab. Details: `../grade/README.md`.
- **Claude** (the Claude tab, and the box at the bottom right): talk to Claude about this video without leaving the page. Type in the box and press Enter (Shift+Enter for a new line); Claude is told which video you're on and where the playhead is. Its reply appears in the Claude tab as it writes, with the steps it took folded under "N steps", times you can click (0:12), a **Stop** button while it works, and **Open it** on any new version it makes. **Apply my notes** and **Approve this one** send those requests (Approve takes a second press, since it moves files). See "Claude in the editor" below.

### Keys

| Key | Does |
|---|---|
| Space or K | Play / pause |
| N | New note at this moment (Enter saves, Shift+Enter is a new line, Esc cancels) |
| ← → | Back / forward 1 second (hold Shift for 5) |
| , . | Back / forward 1 frame |
| [ ] | Previous / next beat |
| + − Z | Zoom in, zoom out, fit the whole video |
| \ (hold) | On the Grade tab: the camera's own colour while held |

## Footage Log pages

**Footage log & video tracker →** at the top of the library (or http://127.0.0.1:8765/library) opens two tabs:

- **Footage:** every raw clip and its moments. Search what happens, what's said or a tag; filter by project, camera (the camera folder), person or tag; or show only moments that haven't been used yet or have no flags. **Open** plays the raw clip from that second; **Copy ref** copies something like `C0041.MP4 0:09.7–0:13.9 (2026-03-14 Kitchen Remodel)` to paste to Claude or into a card.
- **Videos:** every finished video, style test and older version by shoot, with its status, posted date, link and notes (changes save straight away) and the raw seconds it used.

The data comes from `<content>/Footage Log/` (`../library/README.md`).

## Where things are saved

- **Notes:** `<video file>.notes.json`, next to the video. For example `Kitchen-Reveal-v2.mp4.notes.json`. Never delete one.
- **Conversations with Claude:** `<video file>.chat.json`, next to the video (see "Claude in the editor").
- **Transcripts:** `<video file>.words.txt`, next to the video (the Footage Log's format).
- **Sound maps:** `<video file>.sound.json`, written by `../sound/soundmap.py`. This page only reads them; delete one and the video goes back to one sound row.
- **Effects maps:** `<video file>.effects.json`, written by `../effects/effectsmap.py`. This page only reads them.
- Both maps are written by themselves when an export is put in its project with `../library/finish.py` or `../library/latest.py`, from the record the builder kept. `footage.py index` makes any that are missing.
- **Frames, sound and shot changes:** a cache in `~/.cache/video-review`. It's safe to delete; it rebuilds itself.

## Claude in the editor

The editor talks to Claude itself, so there's one window to work in. `chat.py` runs it; `review.py` only adds `/api/chat` and loads `chat.py` on first use.

**How it works.** Each message runs the Claude command line on this Mac (`claude -p`) in the kit folder, so Claude has CLAUDE.md, the house rules, the skills and the tools, just as in the Claude app. The first message starts a conversation with a new session id, and every later one resumes it (`--resume`), so Claude remembers everything said before. Nothing runs between messages. Messages sent while Claude is working wait, and Claude reads them together when it finishes.

- **One conversation per video**, saved beside it as `<video file>.chat.json`: who said what, when, at which moment, and the session id. **New chat** puts the conversation away (kept in the file under `earlier`) and starts a fresh one.
- **It follows new versions.** When Claude makes `NAME_v3` while talking on `NAME_v2`, the conversation moves to v3 (the v2 file says where it went, and its box is locked). When a newer version was made some other way, opening it offers the older version's conversation, and the first message carries it over.
- **No permission prompts.** It runs in auto mode with nobody to ask (`--permission-mode auto --permission-prompts none`), so anything that would need a yes is refused, and the reply says what was blocked. Say yes in your next message, or press **Open in Claude app**, which opens the same conversation in the Claude app, where Claude can ask. The button runs `claude --desktop --resume <id>` in a pseudo-terminal, because that command won't run unless it's talking to a terminal. If the app already has the conversation open, the button brings it to the front with the app's own link. If it's open in a Terminal window instead, the button says so.
- **Open in both places.** Claude lists every conversation open in the app or a terminal in `~/.claude/sessions/<pid>.json`. A message typed in the editor while the app has the conversation open carries on in a copy (`--fork-session`). The copy has everything said so far in both places, the editor follows the copy from then on, and the reply says so. The two never write into one session; what's said next in the app stays in the app.
- **Two Macs** (`../setup/TWO-MACS.md`). The conversation file is in the content folder, so both Macs show it. The session itself lives on the Mac that started it (`~/.claude/projects`), so on the other Mac the next message starts a new session and hands Claude the conversation so far as text.
- **Sign in once per Mac.** The command line signs in separately from the Claude app: run `claude auth login` in Terminal and finish in the browser. Until then the Claude tab says so. `../setup/doctor.py` checks it.
- **Its own conversation.** It doesn't share a conversation with the Claude app. It starts its own (named "Video Review · <video>"), which the Claude app opens with **Open in Claude app**.
- **Builds run in the foreground.** A reply ends the run and stops anything left in the background, so Claude is told to wait for renders. The Stop button stops the run, and whatever Claude had finished stays done. Stopping the server (quitting the Mac app, **Restart Server**) stops a run too; the tab then says the message got no reply.
- **Usage** is the same Claude plan as the Claude app.

**Testing without Claude:** set `VIDEO_REVIEW_CLAUDE` to a stand-in program and `CLAUDE_CONFIG_DIR` to a scratch folder before starting `review.py` on a scratch content folder. The stand-in answers `auth status` with `{"loggedIn": true}` and, for `-p`, reads the message on stdin and prints `stream-json` lines the way `claude -p` does (a `system` `init` line with a `session_id`, `stream_event` text deltas, then a `result` line).

**For Claude, when a message comes from the panel:** it starts with `[Video Review · "<path>" · playhead m:ss.cc]`, the path relative to the content folder. The rest of the panel's rules are in `SYSTEM` in `chat.py`: short replies, no background renders, ask for a yes in words, don't open Video Review.

## For Claude: applying notes

When you're told "apply my notes on <video>":

1. Read `<video>.notes.json` next to that video. Work only on notes with `"status": "open"`. Each note has `t` (seconds into **that file**), `timecode`, the `beat_text` being spoken there, and the owner's `text`.
   - **Notes on a sound effect.** On a video with a sound map, a note made while the playhead was on a sound effect also has `sfx`: a list (usually one) of the effects playing there, each with `name`, `what` (the kind: whoosh, pop, chime…), `file` (the sound's file), `t` and `len` (where it starts and how long it plays, in this file's seconds), `at` (Real SFX's own cue time) and `i` (its place in the map's effects list). So "cut this one" means that effect. The map (`<video>.sound.json`) names the Real SFX run in `cues_from`. From `~/.claude/skills/real-sfx`, change that cue with `python3 scripts/sheet.py set <run folder>/cues.json --at <at> KEY=VALUE`, or take it out with `sheet.py drop … --at <at>` (add `--label` when two cues sit within 30 ms), then run `mix.py` again, export the new version and make its sound map (`../sound/README.md`). Notes without `sfx` are about the picture or the mixed sound.
   - **Notes on a visual effect.** On a video with an effects map, a note made while something was on screen also has `on_screen`: a list (usually one) of what was there, each with `label` (as the row shows it), `entry` (its Glossary name, when it has one), `detail`, `t` and `len` (where that stretch starts and how long it lasts) and `i` (its place in the map's `blocks`). So "remove this effect" means that one. The map (`<video>.effects.json`) lists in `made_from` the build record it came from: change that scene's layout, effect or graphic in the builder's script or spec, export the new version, and the maps come with it.
2. Map `t` back to the edit: find the shot in the builder's script or spec (or its build record, `<render>.build.json`) that covers that time. Fix **only** what the note asks, and leave everything else alone.
3. Export a new version next to the old one (`v2`, `v3`…) with `../library/finish.py`. Never overwrite the file the notes point at, because their timestamps belong to it.
4. In the old video's notes file, set each fixed note to `"status": "done"`. Write one short line in `"reply"` saying what changed (for example "Trimmed 0.4 s of pause before this line"), and put the new file's name in `"done_in"`. If you couldn't do a note, leave it open and say why in `"reply"`. Edit the JSON in place and keep the other fields. The page picks the changes up within about 4 seconds.
5. Say the new file's name. It shows at the top of the library under Recently changed.

## How it's built

`review.py` is one standard-library server. It loads `studio.py` the first time a `/studio` page or `/api/studio/` call is asked for, and `../assets/browser/serve.py` the first time `/assets`, `/assets/data` or `/assets/thumb/<name>` is asked for (it calls that module's `handle(handler, method, url)`), so nothing else depends on either. POST requests need the `X-Video-Review: 1` header the pages send, and any request whose Host isn't 127.0.0.1 or localhost is refused. Settings come from `../lib/studio_config.py`; set `STUDIO_CONFIG=/path/to/other.json` to run it against another settings file (tests do this).
