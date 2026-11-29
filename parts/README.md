# Parts

A reel saved in the Classroom is kept two ways: the whole reel as one card in `classroom/`, and its **parts**, each saved here on its own. An edit can then take the structure from one reel, the colour from another and the transitions from a third.

- The reel as a whole stays in `classroom/`: what it does, why it works, what to take and leave.
- Each part is one small file here, `parts/<kind>-<name>.md`. It says which reel it came from.
- The Parts tab on the Studio page (`/studio/parts`) lists them by kind. A project card can name the parts an edit should use.

This shelf starts empty. Parts are written when a reel is broken down ("break this down: <link>", `classroom/README.md`). Your parts stay yours: git leaves them out, as it does the classroom cards.

## The ten kinds

| Kind | What it covers | How it's read from a reel |
|---|---|---|
| `structure` | The order the story is told in, and how long each section runs | The shots sheet and the words |
| `hook` | The first one to three seconds: what's shown and said | The first shots, the caption, the words |
| `pacing` | How long shots last, and where the edit speeds up or slows | Measured: shot lengths, changes every 10 s |
| `shots` | How it's filmed: framing, angle, movement, light | The shots sheet |
| `grade` | The colour: brightness, contrast, warmth, how strong the colours are | Measured: the colour sheet and its numbers |
| `transitions` | How one shot turns into the next | Measured, then checked on the cuts sheet |
| `text` | Captions and titles: wording, size, place, how they move | The shots sheet, frame by frame |
| `graphics` | What's added on top of the footage: cards, split screens, cut-outs, effects | The shots sheet |
| `sound` | Music, sound effects, how the voice sits | earshot on the reel's sound |
| `ending` | The last few seconds: the payoff, the ask, the end card | The last shots and the words |

The sheets and numbers come from `classroom/breakdown.py`. A reel doesn't have to give ten parts. Save a part only when there's something in it worth using again; write nothing for the rest.

## Where a part ends up

A part starts as a description. When it's worth using, it gets built with the tool that kind already has:

| Kind | Built as |
|---|---|
| `grade` | A look (`look:<name>`), tuned on your own footage with the Grade tool (`grade/`) |
| `graphics`, `transitions`, `text` | An effect in `effects/`, or a setting in a builder |
| `sound` | Sounds in your sound library (`sound/README.md`), or a brief for the music |
| `structure`, `hook`, `pacing`, `shots`, `ending` | Nothing to build: the part is the recipe, read when an edit is planned |

Status says how far it's got:

- **noted**: written down, nothing built.
- **in review**: built here as something reusable, waiting for the owner.
- **approved**: the owner said it can be reused. Only the owner moves a part here.

A part is never a style. Parts can be put together into a look for one video, and that look still isn't a style until the owner approves it as one (`STYLES.md`).

## Format

```
# <Name of the part, in plain words>

- **Kind:** <one of the ten>
- **From:** <classroom card name>[, <another>]
- **Added:** <YYYY-MM-DD>
- **Status:** noted | in review | approved
- **Built as:** not built | `look:<name>` | `<effect-name>` | `<style name>`
- **Tags:** <tag>, <tag>

## What it is
## The numbers
## How we make it here
## Used in
```

- The file name is `<kind>-<short-name>.md`, lower case with dashes, 60 characters at most. That name is what a project card saves.
- **From** is the file name of the reel's card in `classroom/`, without `.md`. Two reels that do the same thing share one part: add the second reel to the From line and say what differs.
- **The numbers** holds what was measured, in the tool's own words ("a shot lasts 2.0 s", "blacks 0.10"). If the reel was only watched, write "By eye, not measured." Never a guessed number.
- **Built as** names things in backticks so the page can link them: a look, an effect, a style.
- **Used in** starts as "Nothing yet." Add each video that uses the part.
- The page reads the fields at the top and every `##` section. A file whose name starts with `_` is skipped, and so is this README.

## For Claude

**Breaking a reel down** is in `classroom/README.md` ("break this down"). The measuring tool is `classroom/breakdown.py`.

**Using parts in an edit.** When a project card names parts, or the owner says "use the structure from X and the colour from Y":

1. Read each part's file, and its reel's card in `classroom/` for what to leave.
2. In the plan, say for each part how it will show up in this video: the sections and their lengths for a structure, the look for a grade, where each transition lands. A part that isn't built yet (status noted) needs building or doing by hand: say which, and that the result is a first try.
3. Parts are a guide to fit the script and footage, not a mould. Say where a part doesn't fit this video rather than forcing it.
4. The house rules (`rules/house-rules.md`), the style's own rules and the brand (`brands/<brand>/`) win over any part: only real numbers on screen, keep-outs, people rules.
5. After the export, add the video to each part's "Used in".

**Building a part** ("build the part <name>"): make the real thing with the kind's own tool. A grade becomes a look (`grade/`): tune it against your own footage, compare numbers with `breakdown.py colour`, and judge by eye, because a reference's colour is its scene and light as much as its grade. A transition or a graphic becomes an effect (`effects/README.md`). Set the part to "in review", fill in "Built as", and show the owner a sample.

**"approve the part <name>"**: set Status to approved, only when the owner says so. If it was built as a look or an effect, that has its own approval too; say which are still in review.
