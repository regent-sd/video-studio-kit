# Updating the studio

**This page is for Claude.** The owner has said "update my studio" or "update the kit", or pasted the update prompt from the README. Bring the newest kit in from GitHub without losing anything of theirs. Then do the after-update steps for every version they skipped. The owner may not know git, so say what you're doing in plain words, a line at a time, and never paste raw git output at them.

**Read this page from the new version, not the copy on disk**, which may be older: `git fetch origin`, then `git show origin/main:UPDATING.md`. If the two differ, follow the new one.

## The rules

- **Their things stay theirs.** That means `studio.json`, `brands/` (all but the example brand), `rules/house-rules.md`, `cards/`, `classroom/`, `ideas/`, `parts/`, the Radar's watchlist and readings, saved looks, effects they made, their Claude settings (`.claude/settings.local.json`), and all their footage and videos. Most are kept out of git. An update can still land on one when it adds a file at the same path, so step 2 checks for that.
- **Never throw a change away.**
  - Don't use `git reset --hard`, `git checkout -- <file>`, `git restore`, `git clean`, `git stash drop` or any `--force`.
  - Don't delete or overwrite a file to make an update go through.
  - If something is in the way, stop and tell the owner what it is.
- **Never push to `origin`.** The kit's repo is where updates come from, and this copy only takes them in. If two-Mac sync is on, it has its own remote (`studio-sync`) and carries the update to their other Mac by itself.
- **Ask first** before anything that moves their footage or videos, downloads something, or installs something. Say what it is and how big.

## 1. See where they are

From the kit folder:

1. `git rev-parse --is-inside-work-tree`. If this isn't a git clone (they downloaded a zip), skip to **"Installed from a zip"** below.
2. `git remote -v`. `origin` should be the kit's GitHub repo they cloned from (`…/video-studio-kit.git`), or the copy they were given. If there's no `origin`, ask where they got the kit before adding one.
3. `git fetch origin`, then `git log --oneline HEAD..origin/main`. If that lists nothing, they're up to date. Say so, run `setup/doctor.py` (step 5) and stop.
   Otherwise note the commit they're on (`git rev-parse --short HEAD`). Steps 4 and 5 compare against it, as `<old>`.
4. Find their version with `cat VERSION`. No file means they're on a version from before 2026-11-29. The newest is `git show origin/main:VERSION`.
5. In a few lines, tell them what the update brings (from **"What's new"** below, every version after theirs), and that their own files and changes stay.

## 2. Keep their own changes safe

1. Run `git status --short`.
2. **Their own files in the update's way.** Their files that git doesn't track are safe until the update adds a file at the same path. Then git refuses to run for an untracked file, and silently overwrites an ignored one. List every such file, untracked or ignored, including ones inside folders:
   ```bash
   comm -12 <(git diff --name-only --diff-filter=A HEAD...origin/main | sort) <(git ls-files --others | sort)
   ```
   - **`.claude/settings.json`** (their Claude permissions, say): the kit ships this file now. Move their settings into `.claude/settings.local.json`, Claude Code's per-Mac settings file, which git ignores. If that file already exists, merge the two. Then rename theirs to `.claude/settings.json.mine`. This way their settings and the kit's never clash again.
   - **Any other file**: rename it to `<name>.mine`, tell them, and merge it back in step 3.
3. **Changed kit files** (`M`) are edits they made to files the kit ships. Typical ones:
   - a rule added to `CLAUDE.md` or `STYLES.md`
   - a look in `guides/glossary-words.md`
   - a recipe in `library/usage.py`
   - a skill they tuned

   Show them the list (`git diff --stat`), then save the changes as a commit on this Mac:
   - Check `git config user.name`. A name set for the whole Mac is fine. If it's empty, set a name for this folder only: `git config user.name "Studio owner"` and `git config user.email "owner@localhost"`. Tell them this name stays on this Mac and never goes anywhere.
   - `git add -u && git commit -m "My changes before updating"`
   - If a leak-check hook blocks the commit, that's because the changes name their own brand or people. Show them what it found. If this copy is only theirs (they don't share it from a repo others can see), `git commit --no-verify` is fine. If they do share it, ask them how to handle it before going on.

## 3. Bring the update in

1. Run `git merge --no-edit origin/main`, which is the same as `git pull --no-rebase origin main`. With no changes of their own, this is a plain fast-forward.
2. **If files conflict, keep both sides.** Keep the update's new text and their own lines.
   - **Docs and lists** (`CLAUDE.md`, `STYLES.md`, the guides, `usage.py` recipes, a skill): put their lines back in the new text, in the same section.
   - **Their words added to a kit line the update rewrote or dropped**: keep every word they added, next to the new text on the same topic. Tell them which kit words they'd built on have changed, so they can trim what no longer fits.
   - **Code**: take the update's version, then put their change back on top only where it still fits. If you're not sure, show them both and ask.
   - After each file: `git add <file>`. When all are done: `git commit --no-edit`.
   - Tell them in one line per file what was kept from each side.
3. To back out before that last commit, `git merge --abort` puts everything back as it was after step 2.
4. If you renamed any of their files to `<name>.mine` in step 2, merge each one into the new file by the same rule, keeping both sides, and check with them.
   - If the merged file is one git tracks, commit it: `git commit -m "My files merged back after updating"`.
   - Leave the `.mine` copy where it is. Tell them it can go to the Trash once they're happy.

## 4. After updating

1. **Python packages.** Check `git diff <old> HEAD -- requirements.txt`. If it changed, say which packages are new, ask, then run `.venv/bin/pip install -r requirements.txt`. If it didn't change, skip this.
2. **New house rules.** Their `rules/house-rules.md` is their own copy, so an update never changes it. Check `git diff <old> HEAD -- rules/house-rules.starter.md`. If the starter set has changed:
   - Show them each new or changed rule, with its reason, one at a time.
   - Ask whether to add it to their rules, change theirs to match, or leave it out.
   - Only write the ones they say yes to.
   - If they started clean, still offer the new ones, but briefly.
3. Do the **"After updating"** steps of every version newer than theirs in **"What's new"** below, oldest first.
4. **Video Review.** Check whether their copy is running: `curl -s http://127.0.0.1:<review_port>/api/ping`, with `review_port` from `studio.json` (8765 if it isn't set).
   - It answers with their content folder as `root`: stop it (the Terminal or preview running it), then open it again ("open the studio"). The new server won't reuse an older copy, but that copy keeps holding its port until it's stopped.
   - It doesn't answer, or answers with another `root`: nothing to do. The other one belongs to some other copy.
   - If they have the Video Studio app, quit it and open it again.

## 5. Check and hand over

1. Run `.venv/bin/python setup/doctor.py` and list anything marked missing or attention, with its fix.
2. Tell them in a few lines:
   - what's new
   - what you merged of theirs
   - the new things they can say, from `git diff <old> HEAD -- guides/what-to-say.md`
3. If something was left undone (a step they said not now to, a conflict they want to think about), list it.
4. git will now say their copy is "ahead of origin" and suggest pushing. Ignore that: their own commits stay on this Mac.

## Installed from a zip (no git)

1. Ask where they downloaded the zip. It's the kit's GitHub page; its green **Code** button gives the address to clone. Ask first, then clone the new kit next to theirs: `git clone <that address> <their kit folder>-new`. It's a few MB.
2. **Find their version.** Their `VERSION` file, or with no file, the first version (`git -C <new> log --reverse --format=%h | head -1`).
3. **Find their edits to kit files.** For each file that version shipped (`git -C <new> ls-tree -r --name-only <version commit>`), compare their copy with `git -C <new> show <version commit>:<path>`. List the ones that differ.
4. **Copy their own things into the new folder**:
   - `studio.json`
   - their brands in `brands/`
   - `rules/house-rules.md`
   - `cards/`, `classroom/`, `ideas/` and `parts/`
   - the Radar data, saved looks in `grade/looks/`, and effects they made
5. **Put their edits back** on top of the new files, as in step 3.
6. **Set up the new folder**:
   - Make its Python: `python3.14 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
   - Build the effects helpers: `bash effects/build_helpers.sh`.
7. **Swap the folders**, so every path, setting and note that names the kit folder still works:
   - Rename theirs to `<name>-old`.
   - Rename the new one to their old name.
   - They delete the old folder themselves once they've checked everything.
8. Carry on from step 4 above. From now on they're on git, and updates take one sentence.

---

## What's new, and what to do after updating

Newest first. Do the "After updating" steps of every version newer than theirs, oldest first. A version is the date it came out; a second one on the same day ends in `.2`, so `2026-11-29.2` is newer than `2026-11-29`.

### 2026-12-18.2

**What's new:**
- **A shot past the end of its clip stops the build at once, and says which one.** A shot whose start time is past the end of its clip used to come out empty, and the build only failed at the very end, with an ffmpeg error that named no shot. It now stops at that shot: "no picture came out of <clip> from <s> s: does the shot start past the end of the clip?" (`styles/stylekit/media.py`, `run_piece`). A shot that only runs a little past the end still holds its last frame, as before.

**After updating:** nothing to do.

### 2026-12-18

**What's new:**
- **Faster renders.** Footage pieces are cut side by side and decoded on the Mac's media engine (the same picture pixel for pixel, 2 to 9 times faster on 4K HEVC). A Hands-On test reel built in 10.5 s instead of 16.7 s with the same frames. When the media engine can't take a file, the piece is decoded in software instead.
- **No frozen frames from cloud drives.** A clip still downloading from a cloud drive can hand ffmpeg damaged data mid-read; it used to carry on and keep frozen or skipped frames. Those reads are now retried, and a piece that stays damaged stops the build with a clear message (`styles/stylekit/media.py`, `run_piece`).
- **Checkers for picking shots and cuts** (`library/`): `shots.py` (blur, camera jerks, whip pans, dark or blown stretches; the steadiest B-roll window), `cuts.py` (every voice cut in a real pause, a word's last consonant included) and `preflight.py` (both, over a whole Hands-On spec). `CLAUDE.md` now says to run them before a full render.
- **Auto balance** (`grade/auto.py`): any saved look with each shot white-balanced from its own neutral surfaces and exposed to a common middle, for mixed light and cutting between cameras. `"grade": "auto:<look>"` in a Hands-On spec.
- **Grade fixes**: LUT files are written whole before anything reads them (builders preparing pieces side by side could read a half-written one), and the Grade page's frame grabs decode on the media engine.

**After updating:** nothing to do. Restart the review server if it's running, so the Grade page picks up the faster frame grabs.

### 2026-11-29.2

**What's new:**
- **Claude in the editor**: a Claude tab in Video Review, so the owner can talk to Claude about the video they're watching without switching windows. Each video keeps its own conversation beside it (`<video file>.chat.json`), and it follows the video to each new version. **Apply my notes**, **Approve this one** and the Grade tab's **Use in a video** now send their words to Claude there instead of copying them. **Open in Claude app** carries the same conversation on in the Claude app. Details: `review/README.md`, "Claude in the editor".

**After updating:**

1. **Sign in the command line.** The Claude tab runs the `claude` command itself, which signs in separately from the Claude app. Run `setup/doctor.py`: if "command line signed in" isn't ready, they run `claude auth login` in Terminal and finish in the browser (once per Mac; on a second Mac too).
2. **Restart the review server** if it's running, so the new page and `/api/chat` load: in the Mac app, Server ▸ Restart Server; otherwise stop and start `review/review.py`.

### 2026-11-29

**What's new:**
- **Grade**:
  - the studio's own colour grader at `/grade`, with live preview, before and after, and camera matching
  - saved looks as LUTs, and 12 starter looks
  - a Grade tab in Video Review
  - `"grade": "look:<name>"` in the Hands-On builder
- **Radar** (`/radar`): reels breaking out in the accounts the owner watches, scored, with breakdowns of the ones worth remaking. It also grades their own reels if they use Metricool.
- **Parts**: a reference reel is broken into its pieces (hook, pacing, grade, sound…) and each piece is kept on its own. `classroom/breakdown.py` measures a reel's cuts and colour.
- **A new folder layout**, and an option to keep fewer versions:
  - footage by the day it was filmed, videos by project
  - optionally a separate home per brand
  - `library/latest.py` keeps a video's newest version in `Latest/` and the one before in `Older Versions/`
- **The Video Studio Mac app** (`mac-app/`): the pages in their own windows, from the Dock.
- **Two-Mac sync** (`setup/TWO-MACS.md`), off until they set it up.
- **Video Review's new look**, light and dark, with the same top bar on every page.
- **Smaller changes**:
  - music joins no longer jump in volume
  - sound maps are faster
  - a soft-tap sound palette (`sound/palette.py`)

**After updating:**

1. **Move the content folder to the new layout. This step is needed.**
   - Until it's done, the Footage Log stops updating: `footage.py index` stops and says why, so it can't wipe the tracker.
   - `.venv/bin/python -I library/homes.py` shows where things are now.
   - **Look in `brands/` first.** With one brand of their own (or only the example), there's nothing to set.
   - **With two or more brands, ask whether any should be kept apart** (a business and a personal channel, say). If so, set up `homes` in `studio.json` first, as `.claude/skills/setup-studio/SKILL.md` step 3 explains.
   - Make sure nothing is rendering (`pgrep -fl 'ffmpeg|build_reel|reelkit|make_samples|engine.py'` prints nothing), then run `.venv/bin/python -I library/move_to_homes.py plan`. It prints every move and moves nothing yet.
   - Tell them how many clips and video folders would move, where to, and any notes it printed.
   - **Ask.** On their OK, run `apply`, then `verify`.
   - Nothing is deleted. `move_to_homes.py undo` puts everything back.
   - Old paths in notes, specs and build records still find their files through `Footage Log/moved-paths.json`.
2. **Settings.** Nothing new is needed in `studio.json`, because every new setting has a default. Ask one thing: when a new version of a video is made, keep every version (the default) or only the newest two (`"keep_versions": 2`)? Older ones would go to the Trash, and approved or posted videos are always kept. Add only what they choose, and never rewrite their `studio.json`.
3. **The new hook.** `.claude/settings.json` now runs `.claude/hooks/studio-sync.sh` when a session starts and when a turn ends. With sync off, it does nothing. Claude Code may ask them to approve the project's hooks; tell them that's what it is.
4. **Offer the extras**, one line each, and set up only what they want:
   - the Mac app (`mac-app/build.sh --open`)
   - the camera LUTs, if they film in D-Log M or Apple Log (`grade/inputs/README.md`; they download these themselves)
   - the Radar (`radar/README.md`)
   - two-Mac sync (`setup/TWO-MACS.md`)

### 2026-11-23

The first version. Nothing to do.
