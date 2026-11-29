---
name: update-studio
description: Bring in the newest version of the video studio kit from GitHub, keeping the owner's own files and changes, then do whatever the new version needs (moving folders, new settings, rebuilding the Mac app). Use when the person says "update my studio", "update the kit", "get the latest version", "is there an update?", or pastes the update prompt from the README.
---

# Update the studio

Run `git fetch origin`, then read the guide **from the new version**: `git show origin/main:UPDATING.md`. The copy on disk may be older. Follow it from step 1.

In short, it says:
- Keep their changes safe first.
- Merge, keeping both sides of any conflict.
- Do the after-update steps of every version they skipped.
- Run `setup/doctor.py` at the end.
- Never reset, clean, force or push to `origin`.
- Ask before moving footage or downloading anything.
