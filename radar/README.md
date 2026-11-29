# Radar

Which reels are breaking out in the Instagram accounts the owner watches, scored out of 100, so they can make their own version while the format is still rising. A second, optional half, **Your reels**, grades the reels the owner posts against their own normal, from Metricool's numbers.

The page is http://127.0.0.1:8765/radar (the Radar tile on the Studio page). It shows what was read last; it never reads Instagram itself.

## The rules every check keeps

Instagram has no official way to read other accounts' numbers, and its terms don't allow automated collection. So the radar stays small, and these rules hold on every check, asked for or scheduled:

- **The watchlist only.** Claude reads only the accounts on the watchlist, 40 at most. `radar.py` refuses a 41st and refuses a reading from an account that isn't on the list.
- **Twice a day at most.** An account isn't read again within 11 hours of its last check (`radar.py due` leaves it out). An extra check needs the owner to ask for it, and still keeps to twice a day.
- **Reading only.** Never like, follow, comment, message, save or post from a check. Never call Instagram's private API. The two scripts in `collect/` only read what the page already shows.
- **In the owner's own Chrome, by Claude.** Claude does each check in the owner's own signed-in Chrome with Claude in Chrome, when the owner asks or on a schedule they set up. It's not a bot or a scraper running on a server, and it never uses anyone else's account. The built-in browser pane isn't signed in to Instagram, so it isn't used.
- **Stop on any wall.** If Instagram shows a sign-in page, a "try again later" notice, a challenge or a CAPTCHA, stop that check and tell the owner. Don't retry more than once, and never try to get past a challenge.
- **Comment bait and giveaways are flagged.** A reel that asks for a comment in return for a freebie, or runs a giveaway, gets a flag and no points for comments, because those numbers were bought.
- **No downloads on an unattended check.** A reel is downloaded for measuring only when the owner is in the conversation and says yes.

`config.json` can tighten the first two (`max_accounts`, `every_hours`) but can't loosen them: `radar.py` caps them at 40 accounts and 12 hours.

## How it works

1. **The watchlist** is the accounts to watch. The owner adds and removes them on the page's Accounts tab, or says "watch @handle on the radar". It's kept in `watchlist.json`, made on the first add (`watchlist.example.json` is the empty one the kit ships).
2. **A check** is Claude opening each account's Reels tab in the owner's Chrome and reading what's on the page: each reel's views, and its likes and comments.
3. **The top reels** of a check (10 at most) also get their own page opened, for sends, reposts and the caption.
4. **`radar.py`** saves each reading in `data/<handle>.json`, scores every reel and writes the report. The page reads the same scores.

A reel's post date comes from its link code, so no extra page is opened for it.

Where the radar keeps the owner's data (the watchlist, `data/`, `breakdowns/`, `own/`) is `radar.dir` in `studio.json`. Empty means this folder. All of it stays out of git: who the owner watches, what was read and what Claude wrote about it are theirs.

## The score

Instagram has said the signals that matter most are watch time, likes per reach and sends per reach, judged as rates (Adam Mosseri, January 2025). For other people's reels only views, likes, comments, sends and reposts can be seen, so views stand in for reach. Watch time, saves and the skip rate can't be seen. Instagram publishes no weights. **The weights here are Claude's own choice**, set to follow that stated order, in `config.json`.

| Part | Points | Measured as | Full marks at |
|---|---|---|---|
| Outlier | 35 | Views ÷ the account's usual views | 10× |
| Speed | 25 | Views gained per hour since the last check ÷ the account's normal pace | 20× (points start at 2×) |
| Sends | 20 | Sends ÷ views | 1% |
| Likes | 10 | Likes ÷ views | 5% |
| Comments | 10 | Comments ÷ views | 1% |

- **Usual views** is the middle value of the account's unpinned reels that are 3 to 120 days old. An account needs three other reels on record before its reels get a score.
- **Normal pace** is the usual views spread over a reel's first 72 hours. On a reel's first check there's no earlier reading, so speed uses views per hour since it was posted.
- **Sends not read yet:** their 20 points go to outlier and speed in proportion, so a reel isn't marked down for it.
- **Comment bait:** a reel with more comments than likes, or a caption like "Comment STACK and I'll send…", gets no comment points and a flag. Its views are partly bought with the giveaway.
- **Giveaway:** a caption with "giveaway", "tag a friend" or "how to enter" gets the same treatment, with its own flag.
- **Collab with @x:** the reel sits on the watched account's Reels tab but belongs to another account (a shared post), so its views come partly from that account's audience. Flagged, not marked down. Only known once the reel's own page has been read.
- **Breaking out** lists reels posted in the last 21 days, pinned ones left out. "All tracked" lists everything on record.
- **Still climbing / Steady / Flattened** is the speed since the last check: at least 2× the normal pace, at least half of it, or less.
- Instagram rounds counts over 10,000 (41.4K), so small changes between checks don't show.

To change the weights or thresholds, edit `config.json` and reload the page. Say what changed and why, and update the table above.

## For Claude

### "run the radar"

Needs the Mac awake and Chrome open and signed in to Instagram. Use Claude in Chrome (the `chrome-browser` skill), not the built-in browser.

1. `.venv/bin/python radar/radar.py due` lists the accounts to check (those not read in the last 11 hours). If none are due, say so and show the report. If the watchlist is empty, say so and stop.
2. Load the Chrome tools in one ToolSearch call, then open one new tab.
3. Go to the first account's `url` and wait 3 s. Keep the reading script in the tab: run the one line that `.venv/bin/python radar/radar.py js tab --store` prints, with `javascript_tool`. It stays for every Instagram page opened in that tab.
   - Then for each account, a few per `browser_batch`: go to its `url`, wait 3 s, and run `await eval(sessionStorage.getItem('radarTab'))(0)`. Use `(2)` on an account's first check, so it has enough reels for a usual-views figure.
   - The result is plain text starting `radar1 <handle> …`. If it ends with `MORE`, read `window.__radar.slice(900)`, then `.slice(1800)`, and join the pieces.
   - Save it: `.venv/bin/python radar/radar.py ingest <<'EOF'` … `EOF`, one reading per call (or put several in a file and ingest each). It refuses a reading with a missing piece or an account that isn't on the watchlist.
   - If an account shows a sign-in page, "this page isn't available" or no reels (`radar1 <handle> … 0`), skip it and tell the owner; don't retry more than once. A wrong handle looks like this. A challenge or "try again later" stops the whole check (see the rules above).
4. `.venv/bin/python radar/radar.py candidates` lists the reels worth opening. Store the second script the same way (`radar.py js reel --store`), then for each reel: go to its `url`, wait 3 s, and run `eval(sessionStorage.getItem('radarReel'))()`. Save what comes back, as a JSON list, with `radar.py detail <<'EOF'` … `EOF`.
5. Break down the reels `.venv/bin/python radar/radar.py breakdowns` lists (see "Breaking down a reel" below).
6. Close the tab. Run `.venv/bin/python radar/radar.py report` and give the owner the top five: score, account, views, how many times the usual, and the link. Say which accounts were skipped and which breakdowns are new.

Only read. Never like, follow, comment, message or post from a check, never call Instagram's private API, and never read more accounts than the watchlist holds.

### Breaking down a reel

A breakdown is two halves: what the reel is, and the owner's own version of it, with a script and a shot list for their brand.

It happens two ways, and both follow the steps below:

- **At the end of every check**: `.venv/bin/python radar/radar.py breakdowns` lists the reels to do (in the window, score 35 or more, sends read, no breakdown yet, not a giveaway; two a check at most, set in `config.json`). Each entry says which file to write and which brand it's for (`breakdown_for` in `config.json`, else the default brand).
- **When the owner asks**: "break down radar reel <link>" (the page copies the phrase), for any reel at all.

1. **Watch it** in Chrome, frame by frame: open the reel, wait 3 s, and find the video that's on screen (a reel page can hold more than one `<video>`) and its `.duration`. Move the mouse off it with `hover` so the cursor doesn't cover the captions. Then, in `browser_batch`, seek it (pause, set `currentTime`, wait for `seeked`) and `zoom` on the video area. Take a frame every 2.5 s for a reel under 60 s, every 5 s for a longer one. Skip a reel over 3 minutes and say so.
2. **Get the words** from the captions burned into the frames, and the post's caption from `radar.py report --json`. Claude can't hear the sound, so say that in the file. Never download a reel in an unattended check. With the owner in the conversation and their OK, `yt-dlp` into `<radar dir>/work/<handle>-<code>/` (out of git) gives a file to measure (real cut counts and pacing, with `classroom/breakdown.py measure` if this kit has it) and transcribe; that file never goes in a video.
3. **Read what the brand needs**: `.venv/bin/python radar/own.py lessons` and the notes in `own/notes/` (what the owner's own reels show, if Your reels is set up), `rules/house-rules.md`, `guides/storytelling.md`, and the brand's folder (`brands/<brand>/BRAND.md`, `VOICE.md`, `brand.json`). Search the Footage Log (`<content_root>/Footage Log/footage-log.json`: shoot, clip, moments with start, end and what) for shots that already exist.
4. **Write `<radar dir>/breakdowns/<handle>-<code>.md`** from `breakdown-template.md`, with its headings in its order:
   - `# @handle: "what it is, in a few words"`, then the link, post date and length, when and how it was watched, and who it's for.
   - `## The numbers`: score, views and times the usual, likes, sends, reposts, comments, flags.
   - `## What it is`: three or four sentences.
   - `## The hook (first 3 seconds)`: what's shown and what the caption says.
   - `## The structure`: a table of time, picture and caption.
   - `## How it's made`: set-ups, inserts, captions, anything on screen. Say what wasn't measured.
   - `## Why it's working`: Claude's read, said to be Claude's. Say what was bought with a giveaway or a comment prompt, and how big the account is.
   - `## <Brand> version: "<a title>"`: the idea in a short paragraph and the length, then:
     - `### Script`: a table of numbered lines (captions or spoken lines), with a note on any line that needs a fact confirmed.
     - `### Shot list`: a table of shot, camera, length, and "Have it?" with the shoot, clip and times when the Footage Log has it, or "New".
     - `### How we'd build it`: style (the owner picks; name the nearest from `STYLES.md`), captions, effects from the library with the moment each lands on, sound, music, people who'd need to say yes.
     - `### What we leave`.
     - `### Questions for the owner`: everything that had to be guessed.
5. **Rules for the remake half.**
   - Claude wrote it, so the section opens by saying so, and nothing in it is filmed or posted until the owner has OK'd the words.
   - Remake the shape in the brand's own story. Never reuse the reel's lines, footage, music or look.
   - Only real numbers and facts, each with where it came from (a log card, something the owner said on camera, the brand's files). What isn't known goes in the questions, not in the script.
   - The house rules and the brand's rules hold (length, voice, keep-out list, anyone clearly visible has to agree). No giveaway or comment-for-a-freebie as the idea.
   - Never name a person from their face.
6. In a conversation, tell the owner it's on the Breakdowns tab. In an unattended check, list it in the report.

A breakdown isn't a Classroom or Ideas card, unless the owner asks for one too.

### "make a card from the radar breakdown <handle>-<code>"

The Breakdowns tab copies this phrase. Read the breakdown and write a project card in `cards/` (`cards/README.md` has the fields): the title from the remake, the brand it was written for, style "Ask me" unless the owner named one, `vision` from the idea, `script` from the script table, `references` with the reel's link and the breakdown file, `must_avoid` from "What we leave", status "new". Ask the breakdown's open questions, and put the answers on the card. From there it's "start the card <name>".

### Other phrases

- **"watch @handle on the radar"** / **"stop watching @handle"**: `radar.py watch add <handle> --why "<their reason>" --group "<niche>"` / `watch remove <handle>`. Readings are kept when an account is removed.
- **"what's on the radar?"**: `radar.py report` (add `--all` for older and pinned reels).
- **"change the radar weights"**: edit `config.json`; say what changed and why, and update the score table above.

## Your reels (optional, with Metricool)

The second half of the radar: track the reels the owner posts, grade them, and use what the numbers say to make the next ones better, trial reels most of all. It's the **Your reels** tab on the Radar page; the tool is `own.py`.

**It needs Metricool**, a third-party social media service the owner may or may not use, connected to Claude as a connector. Without it, the tab says "not set up yet" and everything else on the radar works the same.

**Setting it up:** in `studio.json`, under `"radar"`, set `metricool_brand_id` to the brand's id in Metricool (ask Claude "which Metricool brands do I have?"; its connector lists them) and, if you like, `metricool_brand_name` (else the default brand's name is shown). Only the brand's Instagram reels are read.

- **The numbers** are views, reach, likes, comments, saves, sends, average watch time, and the share of viewers who skipped in the first 3 seconds.
- **The grade is out of 100, against the owner's own normal.** 50 is their usual reel. Each part gets half marks at the usual, full marks at twice it, none at half of it.

  | Part | Points | Measured as |
  |---|---|---|
  | Views | 25 | Views |
  | Watch time | 20 | Half the average seconds watched, half the share of the reel watched |
  | Hook | 20 | The share who stayed past 3 seconds (100 minus the skip rate) |
  | Sends | 15 | Sends per person reached |
  | Likes | 10 | Likes per person reached |
  | Saves | 5 | Saves per person reached |
  | Comments | 5 | Comments per person reached |

  Sends, likes, saves and comments count for proportionally less when a reel reached fewer people than usual, because a rate from a small audience can swing on one person.

  Views are the result and the other parts are why. Views are in the grade so that a reel few people saw can't grade near normal on its rates alone, and watch time counts the share of the reel watched because seconds alone flatter a long reel. So a trial reel grades low unless it spreads, and its call says how it did with strangers.
  The order follows what Instagram has said matters; **the weights are Claude's own choice** (`config.json`, under `own`, if they ever need changing).
- **The usual** is the middle value of the owner's regular reels older than 3 days. Trial reels don't count toward it, because they're shown to strangers. It takes five regular reels before anything is graded.
- **Each reel gets a sentence or two** on where it won or lost people: the opening (skip rate), staying power (seconds watched), or what people did after watching. That's Claude's reading of the numbers.
- **Trial reels get a call**: OK to share, borderline, rework the opening, or too early. OK to share means strangers skipped no more than 5 points above the usual and watched at least 90% as long; it says the reel is safe to show followers, not that it's a hit. **It's Claude's rule of thumb, not Instagram's**, and it waits for 24 hours and 80 people reached.
- **"What the numbers say so far"** is worked out from the owner's own reels, with how many each line rests on. Under about 30 reels it's a first look.
- **Closer looks** are notes Claude writes in `own/notes/`, shown on the tab.
- **Which video a reel is** comes from the video tracker (`<content_root>/Footage Log/video-tracker.json`), matched by length (`own.py match` by hand when two videos share a length; `own.py name` for a reel that isn't in the tracker). `own.py` reads the tracker and never writes to it: marking a video posted is still "mark <video> posted".
- **Scheduled reels are recognised by themselves.** When reels are scheduled to go out, note them with `own.py expect` (the tracker file, a plain name, the time each goes out in UTC, trial or not). When a reel posted within 30 minutes of that time shows up in a pull, it's named, tied to its video and marked as a trial reel if it is one. What's still to come is in `own/expected.json`.

### "check my reels" (for Claude)

1. `.venv/bin/python radar/own.py ask` prints the Metricool call: the brand, the dates and the metrics, in order. If it says Metricool isn't set up, tell the owner how (above) and stop. Otherwise make that call with the Metricool connector's `getAnalyticsDataByMetrics`.
2. Save the answer: `.venv/bin/python radar/own.py ingest <<'EOF'` with `{"rows": [...]}` exactly as Metricool gave them. It refuses rows that aren't in the asked order.
3. For a new reel: if it went out as a trial reel, `own.py trial <code> on`. If it isn't matched to a tracker video, `own.py match <code> "<tracker file>"` or `own.py name <code> "<plain name>"`.
4. `.venv/bin/python radar/own.py report`. Tell the owner the new reels' grades, each trial reel's call, and any line of "what the numbers say" that changed.

### "look at the openings of <these reels>" (for Claude)

When several reels lose people in the first 3 seconds, compare what's on screen: a frame at 0.1, 1, 2 and 3 seconds of each video file, side by side, lowest skip rate first, with each one's first lines from its `.srt`. Write what the sheet shows as a note in `own/notes/<date>-<what>.md`: the numbers, what it says, how sure it is, what to change. Say how many viewers each number rests on.

### Feeding it back

Before writing the remake half of a breakdown, run `.venv/bin/python radar/own.py lessons` and read the notes in `own/notes/`. What the owner's own reels show outranks what a stranger's reel suggests. Say how few reels a lesson rests on.

## A twice-a-day check (optional)

The kit doesn't schedule anything by itself. To have the radar checked twice a day, the owner can ask Claude in the Claude desktop app to set up a scheduled task, for example: "every day at 7 am and 7 pm, run the radar (radar/README.md), breakdowns included; if Chrome or Instagram can't be reached, stop and say so". Keep the two times at least 12 hours apart.

- It runs while the Claude app is open; if the app is closed at that time, it runs when the app next opens.
- It needs Chrome open and signed in to Instagram. If it can't reach either, it stops and says so; it doesn't try another way.
- An unattended check keeps every rule above and never downloads a reel.
- To pause it, change the times or stop it, ask Claude ("pause the radar schedule", "turn off the radar schedule").
- On two Macs, schedule it on one only, and check from one Mac at a time.

## Settings and files

In `studio.json` (`studio.example.json` explains each):

| Key | What it is |
|---|---|
| `radar.dir` | Where the owner's radar data lives. Empty = this folder (kept out of git) |
| `radar.metricool_brand_id` | The brand's id in Metricool, for Your reels. Empty = not set up |
| `radar.metricool_brand_name` | The name shown on Your reels. Empty = the default brand's name |

| File | What it is |
|---|---|
| `radar.py` | Watchlist, saving readings, scoring, the report |
| `collect/reels_tab.js`, `collect/reel_page.js` | The two scripts Claude runs in Chrome. They only read |
| `config.json` | Weights, thresholds, how often, how many |
| `watchlist.example.json` | The empty watchlist the kit ships, with a note |
| `breakdown-template.md` | The headings every breakdown follows |
| `serve.py`, `page.html` | The Radar page, served by `review/review.py` |
| `own.py` | Your reels: the owner's own reels, graded |
| Owner's data, out of git (in `radar.dir`, else here) | |
| `watchlist.json` | The accounts |
| `data/<handle>.json` | Every reading of that account's reels |
| `breakdowns/<handle>-<code>.md` | One file per reel Claude has broken down, with the remake's script and shot list |
| `own/reels.json`, `own/flags.json`, `own/expected.json`, `own/notes/` | Metricool readings, trial marks and names, scheduled reels, closer looks |
| `work/` | Downloads for measuring a reel, when the owner allows one. Never used in a video |

## Not built yet

- **A phone report.**
- **Accounts Metricool doesn't have.** Only the brand set in `radar.metricool_brand_id` is graded.
- **Writing post links into the video tracker.** `own.py` only reads it.
- **Keywords and hashtags.** The radar watches accounts only.
