# Video Studio for Mac

An optional Mac app for Video Review and the Studio pages. It has its own Dock icon, windows and menus, so no browser tab or Terminal is needed. Once it's built, open **Video Studio** from `~/Applications` (Spotlight finds it too).

The app is a window onto the same Video Review server (`review/review.py`), showing the same pages and reading and writing the same files. Notes are still saved next to each video as `<video file>.notes.json`, cards still go to `cards/`, and the tracker is unchanged. So **Claude works with it exactly as with the browser pages**: "apply my notes on …", "what needs me?", building and finishing videos. A note left in the app is a note Claude can read. The editor's Claude tab also talks to Claude from inside the app (`../review/README.md`, "Claude in the editor"); quitting the app or **Restart Server** stops a reply that's still in progress.

## What it does

- **On open:** starts Video Review on `review_port` from `studio.json` (8765 unless you changed it), or uses the copy already running there. The first window opens on the Studio page.
- **While open:** checks the server every 5 seconds. If the server stops (a Claude session closed the copy it was sharing, or it crashed), the app starts it again and the page comes back.
- **On quit:** stops the server it started. A copy someone else started is left running. Closing the last window keeps the app open, so a Dock click brings it back at once.
- **Links:** studio pages open in the app. Outside sites open in your browser. Cmd-click a studio link to open it in a new window.
- **Downloads** (the Assets page's CSV, for example) go to `~/Downloads`.

The server runs with the kit's own Python (`.venv/bin/python`, made at setup), or `python3` if there's no `.venv`, and gets the same PATH as Terminal, so ffmpeg, whisper-cli and the rest behave as they do for Claude.

## Menus and keys

| Menu | What's there |
|---|---|
| Go | Back ⌘[, Forward ⌘], then Studio ⌘1, Video Review ⌘2, Footage Log ⌘3, Grade ⌘4, Radar ⌘5, Assets ⌘6, Glossary ⌘7, Parts ⌘8 |
| View | Reload Page ⌘R, zoom ⌘= ⌘- ⌘0, full screen ⌃⌘F |
| File | New Window ⌘N, Close Window ⌘W |
| Server | **Restart Server ⇧⌘R** (after a change to `review.py` or the pages' Python; the window comes back to the same video and moment), Open This Page in Browser ⇧⌘O, Show Server Log, Show Studio Folder |

The toolbar has back, forward, reload and a house button for the Studio page.

## Installing it

Once per Mac, after the studio itself is set up (`START-HERE.md`). Claude can do every step except the clicks; just say **"install the Video Studio app"**.

1. **macOS 13.3 or newer** (Apple menu ▸ About This Mac).
2. **Xcode's command line tools** compile the app. Check with `xcode-select -p`. If it says they're missing, run `xcode-select --install`, click Install in the window that opens, and wait a few minutes. (Setup installs them already: `setup/INSTALL.md`, step 1.)
3. **Build and install**, from the kit folder:

   ```bash
   mac-app/build.sh --open
   ```

   It takes about a minute, puts **Video Studio** in `~/Applications` (replacing an older build there) and opens it on the Studio page. The icon is drawn with Pillow from the kit's `.venv`; without it the app still builds, with the plain app icon.
4. **The first time it opens,** macOS may ask whether Video Studio can open files in your content folder (for example a Google Drive or Dropbox folder). Click **Allow**: the server reads your footage and videos there.
5. **Keep it in the Dock:** while it's open, right-click its Dock icon ▸ Options ▸ **Keep in Dock**.
6. **Check it works:** Go ▸ Video Review (⌘2) lists your videos, and one plays. If the window says the server didn't start, Server ▸ Show Server Log says why (usually Python, or a content folder that isn't there yet).

**When to build again:** after `mac-app/VideoStudio.swift` changes (a `git pull` of a kit update may bring one) and after you move or rename the kit folder, because the app remembers where the kit is. `build.sh` quits the open copy first. Page changes only need View ▸ Reload Page (⌘R), and `review.py` changes need Server ▸ Restart Server (⇧⌘R). A second Mac builds its own copy; the built app isn't in git.

**Removing it:** quit it, then drag `~/Applications/Video Studio.app` to the Trash. Its logs are in `~/Library/Logs/Video Studio`. Nothing else is installed.

## For Claude

- **Show the owner a video or page in the app:** `.venv/bin/python mac-app/open_in_app.py "<path in the content folder, or full path>" [--at 12.5]`, or a page: `.venv/bin/python mac-app/open_in_app.py /studio` (also `/library`, `/grade`, `/radar`, `/assets`, `/studio/glossary`). It opens the app if it's closed. It uses `videostudio://` links:
  - `videostudio://video?path=<path in the content folder>&t=<seconds>`
  - `videostudio://<page>?<query>`
- **Your own checks still use the browser pane:** `preview_start` `video-review` as before. When the app holds the port, a session's server moves to the next free one, and every copy works on the same files.
- **What a page did in the app:** `~/Library/Logs/Video Studio/page.log` has the pages' errors, console warnings and video play and pause events (the browser pane's console doesn't see the app's windows). The server's own output is in `server.log` beside it.
- **After changing `review.py` or a page:** pages are served fresh, so Reload Page (⌘R) shows HTML changes. Python changes need Server ▸ Restart Server, or ask the owner to press ⇧⌘R. If you bump `APP_VERSION` in `review.py`, an older copy still running isn't reused: the app's server moves to the next free port until it's restarted.
- **Restart Server stops any Video Review copy on the app's port,** even one a Claude session started (it checks the process is `review/review.py` first). That session's browser pane then needs `preview_start` again.

## Building it

```bash
mac-app/build.sh             # build and install in ~/Applications
mac-app/build.sh --open      # ...and open it
mac-app/build.sh --out DIR   # only build, into DIR (nothing installed; for testing)
```

`build.sh` compiles `VideoStudio.swift` with Xcode's `swiftc` (there's no Xcode project), draws the icon (`make_icon.py`), writes `Info.plist` with this kit's folder (`VSStudioPath`), signs the app for this Mac only and installs it as `~/Applications/Video Studio.app`. The build goes in `mac-app/out/`, which git ignores.

- **The port** is `review_port` in `studio.json` (or the file `STUDIO_CONFIG` names, when the app is started with it set), read each time the server starts. To try the app on another port without changing `studio.json`: `defaults write local.videostudio.app VSPort 8790`; undo it with `defaults delete local.videostudio.app VSPort`.
- **The app's id** is `local.videostudio.app` and its link scheme is `videostudio://`. Only one build per Mac should be installed, or the links may open the wrong one.

## Files

| File | What it is |
|---|---|
| `VideoStudio.swift` | The whole app: server starter and watcher, windows, menus, links, page log |
| `build.sh` | Build and install |
| `make_icon.py` | Draws `AppIcon.icns` (change the drawing here, then run `build.sh` again) |
| `open_in_app.py` | Opens a video or page in the app (for Claude and Terminal) |
| `out/` | The built app and icon (not in git) |
