# The studio on two Macs

Optional. If you edit on two Macs (a desk Mac and a laptop, say), the studio can stay the same on both through a **private git repo of your own**. It's off until you set it up, and while it's off it does nothing at all.

Once it's on, Claude syncs at the start of every session and, in the background, at the end of every turn: it saves this Mac's changes as a commit, brings in the other Mac's, and sends this Mac's up. The script is `.claude/hooks/studio-sync.sh`, run by the two hooks in `.claude/settings.json`.

## What syncs

| What | How the other Mac gets it |
|---|---|
| The kit's files and your changes to them: house rules, storytelling guide, glossary words, anything Claude built or changed | The sync |
| Your own files that the public kit leaves out: `studio.json`, `rules/house-rules.md`, `brands/`, `cards/`, `classroom/`, `ideas/`, `parts/` (the list is `sync.include`) | The sync |
| Footage, finished videos, review notes, the Footage Log and the tracker | Your content folder. Put it on a synced drive (Google Drive, Dropbox) if both Macs need it |
| Render scratch and caches, `.venv`, the built Mac app, any video, audio, photo or voice file, `.env` files and keys, `.claude/settings.local.json`, any file over 45 MB | Never. Each Mac makes or keeps its own |

Both Macs share one `studio.json`, so keep its paths the same on both. Paths starting with `~` work even when the two Macs have different user names.

## How it stays private

- **It never touches the public kit.** It talks only to a git remote named `studio-sync`, made from `sync.remote`, and never fetches from or pushes to `origin`.
- **It refuses the wrong repo.** A URL that is the same repo as any other remote (`origin` included, however it's spelled) is refused. So is a GitHub repo that is public: it asks GitHub at every session start, with `gh` when you're signed in or GitHub's public API otherwise, and **sends nothing to a GitHub repo until GitHub has said it isn't public**. A repo on another host can't be checked, so it tells you once to make sure only you can read it.
- **A guard stops pushes anywhere else.** Your private files are now in this copy's git history, so the first sync puts a small `pre-push` hook in `.git/hooks` that refuses `git push` to anything but `studio-sync`. It stays even if you turn the sync off later, because the history still holds those files.
- **Keys and media never go.** The sync's commits skip the leak check, which guards the public kit, but anything that looks like a key or token holds the whole sync until it's taken out, and media files are always left out.

## Turning it on (the first Mac)

Say **"turn on two-Mac sync"** and Claude walks through these steps. Signing in is yours to do.

1. **Make an empty private repo.** On GitHub: New repository, choose **Private**, and add nothing (no README, .gitignore or license). Any git host works, but a private GitHub repo is the one the sync can check for you.
2. **Sign this Mac in to it:** `gh auth login`, then `gh auth setup-git`.
3. **Add it to `studio.json`:**

   ```json
   "sync": { "remote": "https://github.com/<you>/<private-repo>.git" }
   ```

4. **Check it:** `.claude/hooks/studio-sync.sh check`. It says whether the repo can be reached, that it isn't public and isn't the kit, and what the first sync will send. Nothing is saved or sent.
5. **Sync for the first time:** `.claude/hooks/studio-sync.sh start`. From then on it runs by itself.

Decide `sync.include` before the first sync. A path taken out of it later keeps syncing, because git tracks it by then; untracking it deletes it on the other Mac at the next sync, so ask Claude to do that with care.

| Setting in `studio.json` | What it does |
|---|---|
| `sync.remote` | The private repo's URL. Empty or missing: the sync is off |
| `sync.branch` | The branch it syncs, `main` unless you set it. On any other branch the sync waits |
| `sync.include` | Your own files to send although the kit's `.gitignore` leaves them out. Default `["studio.json", "rules/house-rules.md", "brands", "cards", "classroom", "ideas", "parts"]`. Setting it replaces the default |

## The second Mac

1. **Install the tools** from `setup/INSTALL.md` (or ask Claude: "install the studio's tools on this Mac"), and sign in to git there (`gh auth login`, `gh auth setup-git`). Skip the interview part of "set up my studio": your settings, house rules and brands come with the clone.
2. **Clone your private repo**, not the public kit, and name its remote `studio-sync`. Then add the kit as `origin` (on the first Mac, `git remote get-url origin` prints its URL):

   ```bash
   git clone -o studio-sync https://github.com/<you>/<private-repo>.git ~/Developer/video-studio-kit
   cd ~/Developer/video-studio-kit
   git remote add origin <the kit's repo URL>
   ```

3. **Make the kit's Python** (`setup/INSTALL.md`, step 5) and the effects' helpers (step 6). The `.venv` and helpers are made on each Mac and never sync.
4. **Check the content folder** named in `studio.json` is there on this Mac (sign in to the same Drive or Dropbox).
5. **Check the sync:** `.claude/hooks/studio-sync.sh check`. Then open Claude Code in the folder; the session start syncs.
6. **The Mac app**, if you use it, is built on each Mac: `mac-app/build.sh --open` (`mac-app/README.md`).
7. **Sign in the Claude command line** for Video Review's Claude tab: you run `claude auth login` in Terminal (the Claude app's own sign-in doesn't cover it).

## Kit updates

New versions of the kit still come from the public repo. On **one** of the Macs:

```bash
git pull --no-rebase origin main
```

That merges the kit's new version with your own changes. If you both changed the same lines, git asks which to keep, and Claude can help. The sync then carries the merge to the other Mac, so there's no need to pull there too. Use `--no-rebase`: a rebase would rewrite commits the other Mac already has. If the update changed `mac-app/VideoStudio.swift`, build the app again on each Mac.

## When the sync stops

It never deletes, rewrites history or forces. When it can't go on, the session-start line says why, and nothing was lost:

| It says | What to do |
|---|---|
| **STOPPED: both Macs changed the same lines in …** | `git merge studio-sync/main`, keep the right lines in each file, commit, then `.claude/hooks/studio-sync.sh start` |
| **STOPPED: the private repo has history this copy doesn't share** | The repo was made with a README or license. Use a new, empty one |
| **HELD: … new files appeared, mostly in …** | Render scratch outside a `work`, `cache` or `out` folder. Add the folder to `.gitignore`, then sync again |
| **HELD: … looks like it holds a key, token or password** | Take the key out of that file (keys belong in `.env`, which never syncs) |
| **OFF: …** | `sync.remote` is the kit, another remote, a remote's name, or a public repo. Fix it, then run `check` |
| **waiting: GitHub didn't say whether … is private** | Usually offline. It tries again next time; nothing was sent |
| **PAUSED: a git rebase, merge … is half done** | Finish or abort it, then `.claude/hooks/studio-sync.sh start` |
| **left out a file too big for the repo** | It stays on that Mac only (listed in `.git/info/exclude`) |

`.claude/hooks/studio-sync.sh status` shows whether it's on, what hasn't been sent, and the last syncs (from `.git/studio-sync.log`).

## Sharing a change with the kit

A synced copy can't push to the kit: the guard refuses, and its history holds your private files. To send a fix or a new effect back, make a separate clone of the kit (or your fork of it), copy the change in, run `python3 scripts/leak_check.py`, and push or open a pull request from there.

## Turning it off

Delete `"sync"` from `studio.json` on each Mac. The sync stops at once, and `git remote remove studio-sync` removes the remote. Leave the `pre-push` guard in place: this copy's history still holds your private files.

## For Claude

- If the session-start line says the sync stopped, held something, is off or is waiting, sort that out before other work, and tell the owner in one line.
- Keep render output in folders named `work`, `cache` or `out`, or add the new folder to `.gitignore` in the same change, so scratch never reaches the repo.
- Never force-push, never push a synced copy to `origin` or anywhere but `studio-sync`, and never get around the guard with `--no-verify`.
- Never put keys or tokens in a tracked file; they go in `.env`.
- Kit updates: `git pull --no-rebase origin main` on one Mac only.
