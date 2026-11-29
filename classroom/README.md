# Classroom

Reels you saved for their **editing**: a look, a cut, an effect, a sound. Each one is kept two ways:

- **The reel as a whole**, one card here: what it does, why it works, what to take, what to leave, what it led to.
- **Its parts**, one small file each in `parts/`: the structure, the hook, the pacing, the shots, the grade, the transitions, the text, the graphics, the sound, the ending. A part can be used without the rest of the reel, so an edit can take the structure from one reel and the colour from another. `parts/README.md` has the ten kinds and the format.

The Classroom tab on the Studio page (`/studio/classroom`) lists the reels with tag filters, each with its parts; the Parts tab (`/studio/parts`) lists every part by kind. Claude reads the reels and parts a project card names before planning an edit, to pitch ideas that fit your script, not to copy them.

This shelf starts empty. Add a reel with **"break this down: <link>"** (or "add this to the classroom: <link>").

A reel saved for **what it says** (a strategy, a shooting method, a way of working) is not an editing reference. It goes in `ideas/` instead (`ideas/README.md`). If you send a reel and don't say which, Claude asks: saved for its editing, or for what it says?

## What's in this folder

| File | What it is |
|---|---|
| `README.md` | This page: the breakdown routine and the card format |
| `breakdown.py` | Measures a reference video: cuts and shot lengths, transitions, colour, frame sheets, and its sound for earshot |
| `<creator>-<topic>.md` | Your reel cards. They stay yours: git leaves them out |
| `work/<card name>/` | A downloaded reference reel and its measurements. Never in git, never used in a video |

## "break this down: <link>" (for Claude)

1. **Watch it.** Open the link (the browser pane, or Chrome if the site needs a sign-in) and read the caption, the slides and the on-screen text. Step through the frames. Claude can't hear the audio, so say so if the words only come from captions.
2. **Measure it.** Measuring needs the video file, so it means downloading the reel with `yt-dlp` (optional, `setup/INSTALL.md`) into `classroom/work/<card name>/source.mp4`. **Ask the owner first**, naming the reel and the site. The owner can give a standing yes for reference reels measured in a breakdown; if `rules/house-rules.md` records one, don't ask each time. That yes covers only reference reels for breakdowns. The file stays in `classroom/work/`: it never goes in git or the content folder, and it is never used in a video. If the site refuses the download, tell the owner rather than working around it.
   ```
   .venv/bin/python classroom/breakdown.py measure classroom/work/<card name>/source.mp4 --id <card name>
   ```
   It writes `breakdown.json` and four kinds of sheet beside the file. Read every sheet:
   - `shots-N.jpg`: one frame per shot with its start and length. For the structure, the hook, the shots, the text, the graphics, the ending.
   - `cuts-N.jpg`: the frames either side of each change. For the transitions. Each one is the tool's first guess (cut, same-scene cut, dissolve, fade through black, flash through white); the unsure ones say "check this one". A "maybe" is a burst of movement that could be a slide, wipe or whip, or only the camera moving: decide by looking. A cut to a black or white screen that things then build on can read as a fade, so look at those too.
   - `colour.jpg`: sample frames, brightness waveforms, a vectorscope, the palette and the numbers. For the grade.
   - `audio.wav`: run earshot on it (`timeline`, then `describe`) for the sound: what kind of music, where the effects land, how the voice sits.

   Without the file (no yes, or the download failed), everything is by eye from the frames. Say so on each part ("By eye, not measured").
3. **Write the reel's card**, `classroom/<creator>-<topic>.md` (lowercase, hyphens), in the format below. Fill in only what you saw, measured, or what the owner said. Where nothing is known, write "Not written down" or "Nothing recorded". "Why it works" is in the owner's words when they gave any; your own read is fine, but say it's yours.
4. **Write the parts**, one file each in `parts/` (`parts/README.md`, "Format"). Only the kinds where the reel does something worth using again; don't pad to ten. Before writing a new one, look for a part that already says the same thing and add this reel to its From line instead.
5. **Tags.** Reuse tags that are already there (they're the filters on the page). Starter tags: `effects`, `talking-head`, `cutout`, `hook`, `pacing`, `layout`, `captions`, `ending`, `pov`, `product`, `sound`, `tools`, `review`, `workflow`.
6. "What it led to here" starts as "Nothing yet." When something is built from it, add it there. Put effect names in backticks (`` `spotlight` ``) and the Glossary links each effect back to this card.
7. **Tell the owner** in a few lines: the parts saved, which were measured and which are by eye, and any that look worth building (a look, an effect). Nothing gets built from a breakdown until the owner asks.

These cards and parts are your notes on someone else's work: describe what the reel does in your own words, don't copy its captions, script, footage or music, and keep the link so it's clear whose it is.

### What the numbers can and can't say

- **Cuts and pacing** are measured from the picture and hold up well on ordinary reels. A layout change in a graphics-heavy video counts as a change, which is what pacing means there.
- **Colour** is what ends up on screen: the scene, the light, the camera and the grade together, and any text or graphics over it. It tells you where a look sits (bright or moody, warm or cool, matte or deep blacks), not which sliders made it. Matching it means tuning a look on your own footage until the numbers and the feel sit close (`breakdown.py colour <your graded frame>@<seconds> <their frame>@<seconds>` prints both side by side), then judging by eye.
- **Words, text styles, graphics and sound** aren't measured by the tool. They come from reading the sheets and from earshot.
- HDR files (HLG or PQ) are read without converting them, so their colour numbers are rough; the tool says so.

## Format

```
# <Creator>: <what the reel is>

- **Creator:** <name or handle>
- **Link:** <the link, or "not recorded">
- **Added:** <YYYY-MM-DD>
- **Tags:** <tag>, <tag>

## What it does
## Why it works
## What we take
## What we leave
## What it led to here
```

The page reads the four fields at the top (`Creator`, `Link`, `Added`, `Tags`) and every `##` section. A file whose name starts with `_` is skipped.

The card doesn't list its parts: each part names its reel on its own From line, and the page puts them together. To see a reel's parts without the page, search `parts/` for the card's name.
