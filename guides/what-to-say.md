# What to say to Claude

The phrases that work. Swap the part in angle brackets for your own words. You don't have to say them exactly: Claude understands the same request in other words, these are just the ones it's sure of. The Studio page's **What to say** tab shows this list; click a phrase to copy it.

## Get started

- `set up my studio`: installs the tools (asking before each download), writes your settings, sets up the house rules, a brand, a sound library, your voice clone and the demo. `continue the setup` picks it up again after a restart.
- `set up my brand` / `add a brand for <name>`: Claude interviews you about a brand's colours, fonts, logo, voice and what must never be on screen, and shows a preview card.
- `change my brand colours` / `change my brand voice`: the same interview, for one part.
- `show me the house rules`
- `add a house rule: <rule>` / `drop the house rule about <topic>`

## Open things

- `open the studio`: opens the Studio page, the front door.
- `open video review`: opens Video Review, where you watch a cut and leave notes.
- `open the footage log`: opens the Footage and Videos tabs.
- `install the Video Studio app`: Claude builds the Mac app and puts it in `~/Applications` (once per Mac, and again when the app's code changes). Then open **Video Studio** from the Dock: the same pages in their own windows, no browser needed. `show me <video> in the app`: Claude opens it there.
- `turn on two-Mac sync` / `set up the studio on my other Mac`: Claude walks you through keeping two Macs the same through your own private repo (`setup/TWO-MACS.md`). `sync status` says whether it's on and what the last syncs did.
- `update my studio` (or `update the kit`): Claude brings in the newest kit from GitHub, keeps your own files and changes, and does whatever the new version needs, asking before it moves any footage (`UPDATING.md`).
- `open the radar`: reels breaking out in the accounts you watch.

## Make an edit

- `start a new edit`: opens a new project card (or fill one in on the Studio page).
- `start the card <name>`: Claude reads the card, your rules, your brand, the storytelling guide, the style, the glossary and any parts it names, then shows you a plan, with any effects and the moment each one lands on. Nothing gets built until you say go.
- `make this a Fast Cut` / `do <project> as Talking Head Classic` / `Hands-On Classic, please`: names the style. If you don't name one, Claude asks.
- `apply my notes on <video>`: Claude fixes only your open notes and exports a new version (v2, v3…).
- `approve this one`: Claude finishes the package (Finished folder, cover, caption, tracker, a copy in Downloads), names anything new it made and adds what your notes taught it to your storytelling guide.
- `call it <name>`: when Claude asks you to name something new it made.
- `use that again`: lets a look or effect made for one video be reused (it comes off the in-review list).
- `what needs me?`: Claude lists what the Studio home shows: edits in progress, open notes, videos in review and ready to post.

## Footage

- `log new footage`: Claude logs every new clip, moment by moment.
- `find footage of <something>`: Claude searches the Footage Log.
- `move my videos to the new layout`: for a studio set up before the homes layout: Claude shows every move first, then moves your shoots into `Footage/` (by the day filmed) and `Videos/` (by project). Nothing is deleted, and it can be undone.
- `keep only the last two versions` (or any number): from now on, older versions of a video go to the Trash when a new one comes in. `keep every version` turns it off.
- `keep this version`: this version is never cleared away, however many come after it.

## Posting

- `what's posted`
- `what's still pending`
- `mark <video> posted`
- `mark <video> scheduled` / `shelve <video>`

## Effects

- `/effects`: shows every effect and when each one fits.
- `/spotlight <video> at "<word>"`: puts one effect on a video. Every effect has its own command; they're listed on the What to say tab and in the Glossary.
- `put a <kind of> effect on the line about <something>`: Claude picks the effect and shows you where it would go.
- `show the effects line for <video>`: Claude saves the video's effects map, so Video Review shows a row naming the effect or layout on screen over each stretch. New videos get one when they're exported; this is for any that don't.

## Sound

- `show the sound tracks for <video>`: Claude saves the video's sound map, so Video Review shows its voice, music, footage sound and each sound effect on separate rows. New videos get one when they're exported; this is for any that don't.
- `no effects`: the video without sound effects.
- `quieter effects` / `louder effects`
- `build me a starter sound library`: Claude finds free CC0 sounds, listens to them with Earshot and shows you the list before downloading.
- `make my soft-tap palette`: Claude cuts single soft taps and knocks out of your sound library, so repeated clicks and ticks in a video aren't all the same sound (`sound/README.md`, "Soft taps").

## Voice

- `write a voiceover for <video>`: Claude drafts the script for you to approve, then makes it in your own voice (VoiceStudio) only after you OK the words.

## Walkthroughs and the demo

- `make a walkthrough video of <app or site>`: a narrated product walkthrough (`walkthrough/`).
- `set up the demo shoot`: downloads 14 free stock clips (about 163 MB, it asks first) into a demo shoot and gives the talking clip a narration track (`demo/README.md`).
- `make the demo samples` (or `run the demo`): renders a sample of every style and effect from the demo shoot, so you can see what each looks like.

## Colour grading (the Grade page)

- `open the grade page`: sliders with a live before and after on any clip, cameras side by side, and Save to keep a look. Or use the Grade tile on the Studio page.
- Or the **Grade tab** in Video Review: the same looks and sliders right on the video you're watching, finished videos included. **Use in a video** copies the words that ask Claude to rebuild it with the look.
- `make a look that's <warmer, moodier, brighter…>`: Claude builds a look, checks it on your clips and shows you a before and after. It stays "in review" until you approve it.
- `match <camera> to <camera>`: Claude works out an adjustment for one camera so both look alike. Works best on clips from the same place and light.
- `grade <clip> with <look>`: a graded copy of the clip.
- `use <look> on this video`: the builder uses your saved look instead of its built-in colour.
- `approve the look <name>`: a look Claude made can now be used in videos.

## Radar (what's breaking out)

- `open the radar`: the reels breaking out in the accounts you watch, each scored out of 100. Or use the Radar tile on the Studio page.
- `run the radar`: Claude reads each account's Reels tab in your Chrome, scores what it finds and gives you the top five. Chrome has to be open and signed in to Instagram.
- `watch @<handle> on the radar` / `stop watching @<handle>`: adds or removes an account. You can also do it on the Radar page's Accounts tab.
- `break down radar reel <link>`: Claude watches the reel and writes up its hook and structure, then a script and shot list for your own version. They're on the Radar page's Breakdowns tab.
- `make a card from the radar breakdown <name>`: turns a breakdown into a project card and asks you its open questions.
- `check my reels`: Claude pulls your numbers from Metricool (if you use it) and grades each reel against your usual one, with a call on every trial reel: OK to share, borderline or rework the opening. It's the Your reels tab on the Radar page.
- `change the radar weights`: changes how much outlier, speed, sends, likes and comments count.

## Photos, logos and brand files (the Asset Library)

- `open the asset library`: the search page for everything in your asset folders, with pictures.
- `find a photo of <something>` / `find the <logo, menu, label>`: Claude searches the Asset Library and gives you the links.
- `make a post about <something>`: Claude picks pictures from the Asset Library, skipping old logos and anyone who hasn't given an OK, and shows you the picks first.
- `log new assets`: after you add files to your asset folders, Claude lists, previews and tags the new ones.

## Teach the studio

- `break this down: <link>` (or `add this to the classroom: <link>`): a reel you like for its editing. Claude saves the reel as a whole in the Classroom, and splits it into its parts: structure, hook, pacing, shots, colour, transitions, text, graphics, sound, ending. Each part is saved on its own in Parts.
- `use the structure from <reel> and the colour from <reel>`: mixes parts from different reels in one edit. You can also pick them on a project card. Claude says in its plan how each part will show up.
- `build the part <name>`: turns a part that's only written down into something reusable, such as a saved look for a colour part or an effect for a transition. It stays in review until you approve it.
- `approve the part <name>`: marks a part as fine to reuse.
- `add this to ideas: <link>`: a reel you like for what it says, such as a strategy or a way to shoot. Claude writes an idea card, kept apart from the editing references.
- `add to the guide: <rule>`: Claude adds the rule to your storytelling guide, with today's date.
