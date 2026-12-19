# Video Studio

A video-editing studio run by Claude Code. The owner films; Claude logs the footage, plans and builds edits in named styles, adds effects and sound, and the owner reviews each cut on a local notes page and approves it. Everything here is the instructions, styles, tools and pages. The videos themselves live in the **content folder** that `studio.json` names.

**First time?** If `studio.json` or `rules/house-rules.md` is missing, the studio isn't set up yet: offer to run the setup (`.claude/skills/setup-studio`, "set up my studio").

**Run every Python tool with `.venv/bin/python`** from the kit root (setup makes that environment).

## Read before any edit

1. `rules/house-rules.md`: the owner's standing rules. They come before any style or brand rule.
2. `guides/storytelling.md`: how the owner likes a story told, learned from their notes.
3. The brand's folder, `brands/<brand>/` (`brand.json`, `BRAND.md`, `VOICE.md`). The brand is the one the video or card names, else `default_brand` in `studio.json`.
4. `STYLES.md` and the style's own README.

## Where things are

| Path | What it is |
|---|---|
| `studio.json` | The owner's settings: content folder, brand, sound and music libraries, asset folders, voice clone. Not in git. `studio.example.json` explains each key. |
| `lib/studio_config.py` | How every tool reads those settings and the brands. Nothing personal is ever written into code. |
| `rules/` | The house rules (`house-rules.md`), plus the starter and blank sets setup chose from |
| `brands/` | One folder per brand: colours, fonts, logo, keep-out list, people rules, voice |
| `STYLES.md`, `styles/` | The named styles (Fast Cut with Dark and Brand skins, Talking Head Classic, Hands-On Classic) and their builders |
| `effects/`, `.claude/skills/<effect>/` | 40+ named visual effects, each with a slash command; `/effects` lists them |
| `sound/` | The sound-effects pass every video gets, and sound maps |
| `library/` | Where footage and videos live (`homes.py`), the Footage Log (a card and transcript for every raw clip), the video tracker, build records, the finishing step, version keeping (`latest.py`) and the move from the older layout (`move_to_homes.py`). Three checkers: `shots.py` (blur, camera jerks, whip pans, dark or blown stretches in a shot; `best` picks the steadiest B-roll window), `cuts.py` (lands every voice cut in a real pause, a word's last consonant included) and `preflight.py` (both, over a whole Hands-On spec) |
| `review/` | Video Review (notes at exact moments), the Studio page (the front door) and the Footage Log pages |
| `assets/` | The Asset Library: a searchable, tagged catalog of the owner's photos, logos and print pieces |
| `walkthrough/` | Narrated product walkthrough videos: script, voiceover, scripted screen recording, film; plus a Remotion product-reel template |
| `demo/` | Free stock demo footage (downloaded on this Mac) and the sample renders |
| `guides/` | `storytelling.md`, `after-approval.md`, `what-to-say.md` (every phrase), `glossary-words.md` |
| `cards/`, `classroom/`, `ideas/` | Project cards from the Studio page; reels saved for their editing; reels saved for what they say |
| `parts/` | Each classroom reel split into its pieces (structure, hook, pacing, shots, grade, transitions, text, graphics, sound, ending), one file per part. `classroom/breakdown.py` measures a reference reel (cuts, shot lengths, transitions, colour, frame sheets) |
| `grade/` | **Grade**: the studio's own colour grader. The `/grade` page, the Grade tab in Video Review, `grade/grade.py` for Claude, saved looks in `grade/looks/` with a `.cube` LUT per kind of footage |
| `radar/` | **Radar**: which reels are breaking out in the accounts the owner watches, scored out of 100; breakdowns of reels worth remaking; the owner's own reels graded against their usual |
| `mac-app/` | **Video Studio for Mac**: the same pages in their own Mac app (Dock icon, windows, menus); it starts and stops the review server itself. Page errors are in `~/Library/Logs/Video Studio/page.log` |
| `setup/TWO-MACS.md`, `.claude/hooks/studio-sync.sh` | Optional: keeping the studio the same on two Macs through the owner's own private repo. Off until set up |
| `setup/` | Install guide, `doctor.py`, VoiceStudio, brand and sound-library guides |
| `UPDATING.md`, `VERSION` | How Claude updates an installed copy to the newest kit ("update my studio"): keep the owner's changes, merge, then each version's after-update steps. `VERSION` is the kit's date |
| `scripts/leak_check.py` | Stops private words, paths and media from going into git |

## Content (the video files)

Footage and videos live in one or more **homes** inside the content folder (`library/homes.py`; with no `homes` in `studio.json`, the content folder itself is the one home). Every home is laid out alike:

```
<home>/
  Footage/<YYYY>/<YYYY-MM-DD>/<camera>/   camera originals by the day filmed (Camera, POV, Phone, Screen, Photos, or any name); never edited or renamed
  Videos/<YYYY-MM-DD Title>/              one folder per video project: Latest/, Older Versions/, Finished/ (Instagram Reels, YouTube), Style Tests/
  Footage Log/                            footage-log.json, video-tracker.json, the CSVs, version-log.csv
  Footage Log/Cards/<path under Footage>  each clip's <clip>.log.json and <clip>.words.txt
  _To Delete/                             broken or duplicate files for the owner to clear
```

- **Footage is by the day filmed, videos by project.** One day can feed many videos; which project a clip was filmed for is on its card (`shoot`). Find footage in the Footage tab or `footage-log.json`, not by browsing.
- **Paths are relative to the content folder** everywhere (indexes, trackers, specs, notes). Tools take a project's name and find it in whichever home has it; a new project goes in the home that lists its brand (else `default_home`).
- **Versions**: the newest version of a video is in its project's `Latest/`, earlier ones in `Older Versions/`. `library/latest.py` keeps as many as `keep_versions` says (0 = all); older ones go to the Trash, never deleted outright, and never anything in `Finished/`, beside a `.keep` file, or marked posted, scheduled or ready to post.
- **An older kit layout** (one folder per shoot with `Raw/`, `Finished/`…): `.venv/bin/python library/move_to_homes.py plan`, then `apply`, then `verify` (`undo` puts it back). Until then `footage.py index` won't rewrite the trackers.
- Whether a video is posted lives in the video tracker, not in its folder.
- Review notes sit next to each video as `<video file>.notes.json`. Never delete one.

## Styles: ask which one

There's no default style. When the owner asks for a new video or a re-edit without naming a style, ask which one first, with a one-line description of each from `STYLES.md`. When they name one, use it.

**Building one:** follow "How to make one (for Claude)" in `STYLES.md` and the style's README: plan it with the owner, check `--sheet` (one frame per scene) before the full render, run the sound-effects pass, put it in the project's `Style Tests/` with `finish.py`, then open it in Video Review. Builders never overwrite a file and keep a build record so the maps and tracker fill themselves. Before a full render, check the shots and voice cuts: `library/preflight.py SPEC` for a Hands-On spec, `library/shots.py check` and `library/cuts.py check` shot by shot for the others; a flag is a prompt to look, not a verdict. Look at the frames you made (contact sheets, `--sheet` output) before handing anything over.

**Product walkthroughs** (narrated how-to videos of the owner's own app): `walkthrough/README.md`, or `/walkthrough-video`. Record only a local or test copy of the app with fake data.

## Footage Log and video tracker

Every raw clip has a log card (`<clip>.log.json`) and a transcript (`<clip>.words.txt`) in its home's `Footage Log/Cards/`, on the same path as the clip under `Footage/` (`.venv/bin/python library/footage.py where CLIP` prints both). Each home's `Footage Log/video-tracker.json` lists every finished video, test and older version with its status (in review, ready to post, scheduled, posted, shelved, superseded), posted date, link and the raw seconds it used. Details: `library/README.md`.

- **"log new footage"**: the clips go in a home's `Footage/<YYYY>/<YYYY-MM-DD>/<camera>/` (the day filmed); ask which project they were filmed for if it isn't clear. Then `.venv/bin/python library/footage.py prep`, write a card for each new clip from its brief and frame sheets (`library/README.md` has the card format), `.venv/bin/python library/footage.py check` and fix what it lists, then `.venv/bin/python library/usage.py && .venv/bin/python library/footage.py index`.
- **After every export**: a versioned video (`NAME_vN.mp4`) goes in with `.venv/bin/python library/latest.py place <file> "<project>/NAME_vN.mp4" --side <.srt> <cover.jpg>`: it lands in `Latest/`, the previous version moves to `Older Versions/`, and anything past `keep_versions` goes to the Trash (say in the hand-off what went). Anything else goes in with `.venv/bin/python library/finish.py <file> "<project>/<folder>/<name>.mp4" [--home KEY]`. Both never overwrite, write the sound and effects maps from the build record, and refresh the tracker. Say any map they couldn't make in the hand-off.
- **"find footage of …"**: search each home's `Footage Log/footage-log.json`, or point the owner to the Footage tab (every home together).
- **"what's posted / still pending"**, **"mark … posted"**: read or edit `Footage Log/video-tracker.json` (only status, posted_on, post_url, title and notes are hand-kept), then `footage.py index`.

## Video Review and the Studio page

- **"open the studio"** / **"open video review"**: `preview_start` with name `video-review` (`.claude/launch.json`), then `/studio` for the front door.
- **The Mac app** (`mac-app/README.md`): once built, the owner can open Video Studio from the Dock instead of a browser. Same pages, same files. To show the owner a video or page there: `.venv/bin/python mac-app/open_in_app.py "<path>" [--at s]` or `… open_in_app.py /studio`. Claude's own checks still use the browser pane.
- **"apply my notes on <video>"**: read `<video>.notes.json`, fix only the open notes, export a new version (v2, v3…, never overwrite the reviewed file), then mark each note done with a one-line reply and the new file. Steps: `review/README.md`, "For Claude".
- **The Claude tab in the editor**: the owner talks to Claude beside the video. Each message runs `claude -p` in this folder and resumes that video's conversation, saved beside it as `<video file>.chat.json`; it moves to a new version when Claude makes one. Messages from it start with `[Video Review · "<path>" · playhead m:ss.cc]`. There are no permission prompts there: ask for a yes in words, or point the owner to **Open in Claude app**. Run renders in the foreground, since the reply ends the run. The command line needs `claude auth login` once per Mac. `review/chat.py`; details in `review/README.md`, "Claude in the editor".
- **"start the card <name>"**: read the card in `cards/`, the house rules, `guides/storytelling.md`, the brand, the style (if the card says "Ask me", ask which style first) and any classroom cards and parts it names. Propose a plan: the story in order, the footage with times, each effect with its moment and why, any text Claude would write (flagged). Build only after the owner says go. Set the card to "in progress", and "in review" once it's in Video Review.
- **"break this down: <link>"** or **"add this to the classroom: <link>"** (a reel saved for its editing): watch it, measure it with `classroom/breakdown.py` (download it only with the owner's yes, or a standing yes in `rules/house-rules.md`), then write its card and its parts ("Parts" below). **"add this to ideas: <link>"** is a reel saved for what it says. If they don't say which, ask. Formats: `classroom/README.md`, `parts/README.md`, `ideas/README.md`. Write only what the reel shows and what the owner says.
- **"add to the guide: <rule>"**: add it to `guides/storytelling.md` under the right heading, with the date. Never add a rule the owner didn't give.
- **"add a house rule: …"**: add it to `rules/house-rules.md` under the right heading, with the date.
- **"what needs me?"**: cards not yet approved, videos with open notes, videos in review, videos ready to post.
- **When the owner approves a video**: do the routine in `guides/after-approval.md`.

## Parts

A reference reel isn't only saved as a whole: it's broken into parts, and each part is stored on its own so a new edit can take one piece without the rest (`classroom/README.md`, `parts/README.md`).

- **When the owner shares a reel for its editing** ("break this down: <link>"): watch it, measure it if the file can be on this Mac (`.venv/bin/python classroom/breakdown.py measure <file> --id <card name>`: cuts, shot lengths, transitions, colour numbers, frame sheets, the sound for Earshot), then write the reel's card in `classroom/` and one file in `parts/` for each kind that has something worth using again. Downloading a reference reel to measure it needs the owner's yes; they can give a standing yes for breakdowns. The file stays in `classroom/work/` and is never used in a video. If a reel can't be downloaded, the parts are by eye and say so.
- **The ten kinds**: structure, hook, pacing, shots, grade, transitions, text, graphics, sound, ending. Don't pad: a reel gives only the parts it has.
- **A part's status**: noted (written down), in review (built here, waiting for the owner), approved (the owner said it can be reused). A grade part gets built as a look (`grade/`), a transition or graphic as an effect (`effects/`); structure, hook, pacing, shots and ending are recipes read at planning time.
- **"use the structure from X and the colour from Y"**, or parts named on a project card: read each part and its reel's card, and say in the plan how each part shows up in this video and where one doesn't fit. The house rules win over any part. After the export, add the video to each part's "Used in".
- **"build the part <name>"**, **"approve the part <name>"**: `parts/README.md`, "For Claude". Parts put together are still not a style until the owner approves one.
- **Colour numbers from a reference** are what's on screen (scene, light, camera, grade, text), not slider settings. Matching means tuning a look on the owner's own footage and judging by eye; `breakdown.py colour` compares frames.

## Grade

Colour grading is done here (`grade/README.md`).

- **"open the grade page"**: open Video Review (above), then `/grade`.
- **The Grade tab in Video Review**: the same looks and sliders on any video open in the editor, on the player itself; live while normal-colour video plays, on paused frames for HLG, D-Log M and Apple Log. Its **Use in a video** button copies `Use the look "<name>" (look:<slug>) on "<video>" and make a new version`: that means rebuild with `"grade": "look:<slug>"` in the builder's spec (Hands-On Classic). A look the owner saved is theirs; one Claude made stays in review until they approve it. On a finished video a look sits on top of its existing grade, so judge it on a rebuild from the camera originals.
- **"grade <clip> with <look>"**, **"make a look that's <warmer, moodier…>"**: work with `.venv/bin/python grade/grade.py preview` and read the sheet it makes (picture, waveform, vectorscope, blown-out and crushed shares) before showing the owner; save with `grade.py save`. A look is never a style until the owner approves it as one.
- **"match camera A to camera B"**: `grade.py match REF@t TARGET@t --look NAME`, with both clips from the same place and light; it sets a trim for the target's camera. Show the before/after sheet.
- **Footage types**: normal colour and HDR (HLG) work out of the box. D-Log M and Apple Log need the camera maker's own LUT, which the owner downloads once (`grade/inputs/README.md`); until then those clips show as "needs its LUT". Check the first clips of a new kind on a preview sheet.
- The starter looks are all in review until the owner approves them (`grade/README.md` lists them).

## Radar

Finds reels that are breaking out in the accounts the owner watches, so they can make their own version while the format is still rising (`radar/README.md`).

- **"open the radar"**: open Video Review, then `/radar`.
- **"run the radar"**: read each due account's Reels tab in the owner's own signed-in Chrome (Claude in Chrome, not the built-in browser), save each reading with `.venv/bin/python radar/radar.py ingest`, open the top reels' own pages for sends and captions (`radar.py candidates`, then `detail`), and give the owner the top five from `radar.py report`. The steps are in `radar/README.md`.
- **Keep checks small.** Instagram has no official way to read other accounts' numbers and its terms don't allow automated reading, so: the watchlist only (40 accounts at most), twice a day at most, reading only. Never like, follow, comment or message from a check, and never call Instagram's private API. On a sign-in page, challenge or CAPTCHA, stop and tell the owner. No schedule ships; the owner can ask for a twice-a-day scheduled task (`radar/README.md`). An unattended check never downloads a reel.
- **"watch @handle on the radar"**, **"stop watching @handle"**: `radar.py watch add|remove`, or the page's Accounts tab.
- **Breakdowns**: the top reels get a breakdown file in the radar's `breakdowns/` folder (`radar.dir` in `studio.json`, else `radar/`), following `radar/breakdown-template.md`: the numbers, the hook, the structure by timestamp, why it's working (Claude's read, said to be Claude's), then the owner's own version with a script, a shot list and questions. Claude wrote the script, so the file says so and nothing is filmed or posted until the owner OKs the words. Remake the shape in the owner's own story; never copy the reel's lines, footage, music or look.
- **The score's weights are Claude's**, set to follow the order Instagram has stated (watch time, likes per reach, sends per reach). Instagram publishes none. They're in `radar/config.json`.
- **Comment bait** (more comments than likes, or "Comment WORD and I'll send…") is flagged and gets no comment points.
- **"check my reels"**: the owner's own reels graded out of 100 against their usual reel (50 is normal), from their Metricool numbers if they use Metricool (`radar/own.py`, `radar/README.md`, "Your reels"). If `own.py ask` says Metricool isn't set up, tell the owner how and stop.

## Sound, effects and voice

- Every new video and re-edit gets a **sound-effects pass** without being asked (`sound/README.md`, using the Real SFX skill and Earshot). List in the hand-off which effects went in so the owner can cut any. Repeated pops and ticks use the soft-tap palette, not one UI select sound everywhere (`sound/README.md`, "Soft taps").
- **Visual effects** go where they land on something said, proposed in the plan with their moment. `.claude/skills/effects/SKILL.md` says when to use which.
- **Voiceovers** use the owner's VoiceStudio clone (`setup/VOICE-STUDIO.md`) and only scripts the owner approved. Claude can't hear: transcribe every take to check the words, and the owner listens before it's used.
- Claude can't hear, so judge sound with **Earshot** (the `earshot` skill), never by guessing.

## Asset Library

If `asset_roots` is set, every file in those folders is in the catalog with a description, tags and flags (`assets/README.md`). Search it first when picking photos or logos. **Read a file's flags before using it publicly** (people visible, children, old logo, prices, dated info, sensitive). People are named only when a folder or file name gives the name, never from a face. Moving or renaming anything goes through `assets/moves.py` so it can be undone; nothing is deleted.

## Two Macs (optional)

If the owner turned on two-Mac sync (`setup/TWO-MACS.md`), the hooks in `.claude/settings.json` run `.claude/hooks/studio-sync.sh` at the start of every session and the end of every turn; with sync off they do nothing. **If the session-start line says the sync stopped, held something, or is waiting, sort that out first.** Kit updates come in on one Mac ("update my studio", `UPDATING.md`) and reach the other through the sync. Never push a synced copy anywhere but its `studio-sync` remote. Keep render output in folders named `work…` or `cache…`, and never commit secrets or raw footage.

## Sharing the kit

Before any commit, `scripts/leak_check.py` runs (a git hook) and blocks private words (from `~/.config/video-studio-kit/leak-terms.txt`), home-folder paths, emails and media. Never commit `studio.json`, footage, voice files or a brand the owner hasn't chosen to share.
