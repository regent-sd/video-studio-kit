#!/bin/bash
# Two-Mac sync: keeps this studio the same on two Macs through the owner's own private git repo.
# Optional, and off until it's set up (setup/TWO-MACS.md). Off, it does nothing at all.
#
#   studio-sync.sh start    start of every Claude session (prints a line only if something needs saying)
#   studio-sync.sh end      end of every Claude turn (runs in the background, silent)
#   studio-sync.sh status   is it on, where it syncs, what the last syncs did
#   studio-sync.sh check    check the setup before the first sync: nothing is saved or sent
#
# It's on when studio.json has "sync": {"remote": "<URL of your private repo>"}. Then each run saves
# this Mac's changes as a commit, brings in the other Mac's, and sends this Mac's up. It talks only to
# the git remote named "studio-sync" (made from that URL) and never to origin, the public kit: the URL
# must differ from every other remote's, and a GitHub repo must be private. It never deletes, rewrites
# history or forces. It stops and says so when both Macs changed the same lines, when a batch of new
# files looks like render scratch, or when a file looks like it holds a key or token.
#
# What goes to the private repo: everything git tracks, plus the owner's own files the kit's .gitignore
# keeps out of the public repo (sync.include; studio.json, rules/house-rules.md, brands, cards, classroom, ideas and parts by
# default). Never: video, audio, photos or voice files, render scratch and caches, .env files and keys,
# .claude/settings.local.json, or any file over 45 MB.

set -u
MODE="${1:-end}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd -P)" || exit 0
cd "$ROOT" || exit 0

REMOTE=studio-sync
DEFAULT_INCLUDE="studio.json rules/house-rules.md brands cards classroom ideas parts"
BIG=$((45 * 1024 * 1024))         # git hosts refuse files over 100 MB; big files stay on this Mac
HOLD_FILES=1500                    # this many new files at once looks like render scratch
HOLD_BYTES=$((300 * 1024 * 1024))
SKIP_PARTS="work cache out recordings node_modules __pycache__ .venv"
# Same list as MEDIA in scripts/leak_check.py: media never goes in any repo.
MEDIA_EXT="mp4 mov m4v mkv webm wav mp3 m4a aac aif aiff flac ovsvoice jpg jpeg heic psd gif"

# ---- the settings: off unless studio.json (or $STUDIO_CONFIG) names a sync remote

CONF="${STUDIO_CONFIG:-studio.json}"
case "$CONF" in "~/"*) CONF="$HOME/${CONF#\~/}" ;; esac

off() {
  if [ "$MODE" = status ] || [ "$MODE" = check ]; then
    echo "Studio sync is off${1:+ ($1)}. To keep two Macs the same, see setup/TWO-MACS.md."
  fi
  exit 0
}

# The fast way out, for everyone who hasn't set it up: no settings file, or no "sync" in it.
[ -f "$CONF" ] || off "no $CONF"
grep -q '"sync"' "$CONF" 2>/dev/null || off "no \"sync\" in $CONF"
setting() { plutil -extract "$1" raw -o - "$CONF" 2>/dev/null; }
URL="$(setting sync.remote)"
[ -n "$URL" ] || off "sync.remote is empty"
BRANCH="$(setting sync.branch)"
BRANCH="${BRANCH:-main}"
GITDIR="$(git rev-parse --absolute-git-dir 2>/dev/null)" || off "this folder isn't a git clone"
[ "$(git rev-parse --show-toplevel 2>/dev/null)" = "$ROOT" ] || off "the kit isn't the top of its git repo"

LOG="$GITDIR/studio-sync.log"
CHECKED="$GITDIR/studio-sync.checked"
MAC="$(scutil --get ComputerName 2>/dev/null || hostname -s)"
export GIT_TERMINAL_PROMPT=0 GCM_INTERACTIVE=never   # never wait for a password nobody is there to type
if [ -z "${GIT_SSH_COMMAND:-}" ] && [ -z "$(git config core.sshCommand)" ]; then
  export GIT_SSH_COMMAND="ssh -o BatchMode=yes"
fi

log() { echo "$(date '+%F %T') [$MAC] $*" >> "$LOG"; }
say() { if [ "$MODE" = start ] || [ "$MODE" = check ]; then echo "$*"; fi; }

# A URL without its scheme, user, .git and case, so two spellings of one repo compare equal.
norm() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]' |
    sed -E 's#^[a-z+]+://##; s#^[^/@]+@##; s#^([^/:]+):([^/])#\1/\2#; s#/+$##; s#\.git$##'
}
# owner/repo for a GitHub URL, or nothing.
github_slug() {
  norm "$1" | sed -nE 's#^github\.com/([^/]+/[^/]+)$#\1#p'
}

# ---- safety: the sync remote is never origin or any other remote, and never a public GitHub repo

refuse() {
  log "off: $1"
  say "STUDIO SYNC OFF: $1 Nothing was saved or sent. Fix sync.remote in $CONF (setup/TWO-MACS.md), then run .claude/hooks/studio-sync.sh check. Tell the owner in one line."
  exit 0
}

if git remote | grep -qxF -- "$URL"; then
  refuse "sync.remote is \"$URL\", the name of a remote; it must be the URL of your private repo."
fi
NURL="$(norm "$URL")"
for r in $(git remote); do
  [ "$r" = "$REMOTE" ] && continue
  for u in $(git remote get-url --all "$r" 2>/dev/null) $(git remote get-url --push --all "$r" 2>/dev/null); do
    if [ "$(norm "$u")" = "$NURL" ]; then
      refuse "sync.remote is the same repo as the \"$r\" remote. Two-Mac sync needs its own private repo, never the kit's. (A second Mac cloned from the private repo: git remote rename $r $REMOTE, then git remote add origin <the kit's repo URL>.)"
    fi
  done
done

# Is a GitHub repo private? 0 yes (or at least hidden from the world), 1 public, 2 can't tell.
# gh answers when it's signed in; otherwise GitHub's API without signing in shows only public repos.
private_check() {
  local slug v code
  slug="$(github_slug "$URL")"
  [ -n "$slug" ] || return 2
  if command -v gh >/dev/null 2>&1 && v="$(gh repo view "$slug" --json isPrivate -q .isPrivate 2>/dev/null)"; then
    [ "$v" = true ] && return 0
    [ "$v" = false ] && return 1
  fi
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 8 -H 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/$slug" 2>/dev/null)"
  case "$code" in
    200) return 1 ;;   # anyone can see it
    404) return 0 ;;   # the world can't see it: private (or not made yet)
  esac
  return 2
}
# A GitHub repo is checked at every session start (and until it has passed once), and is never sent
# to until GitHub has said it isn't public. Any other host can't be checked: the owner is told once.
PRIVACY=unchecked      # private | unknown (GitHub didn't answer) | unchecked (not on GitHub)
cached="$(cat "$CHECKED" 2>/dev/null)"
if [ -n "$(github_slug "$URL")" ]; then
  if [ "$MODE" = end ] && [ "$cached" = "$NURL private" ]; then
    PRIVACY=private
  else
    private_check
    case $? in
      0) PRIVACY=private; echo "$NURL private" > "$CHECKED" ;;
      1) echo "$NURL public" > "$CHECKED"
         refuse "$URL is a public repo. Your settings, brands and cards would be visible to anyone. Make it private on GitHub, or use another repo." ;;
      *) if [ "$cached" = "$NURL private" ]; then
           PRIVACY=private   # offline: it was private at the last check
         else
           PRIVACY=unknown
           log "waiting: couldn't check that $URL is private"
           if [ "$MODE" = start ] || [ "$MODE" = end ]; then
             say "Studio sync is waiting: GitHub didn't say whether $URL is private (offline?). Nothing was saved or sent; it checks again next time."
             exit 0
           fi
         fi ;;
    esac
  fi
elif [ "$cached" != "$NURL unchecked" ]; then
  echo "$NURL unchecked" > "$CHECKED"
  log "$URL isn't on GitHub, so it can't be checked for privacy"
  say "Studio sync: $URL isn't a GitHub repo, so it can't be checked for privacy. Make sure only you can read it; it holds your settings, brands and cards."
fi

# ---- what goes in besides tracked files: the owner's own files from sync.include

include_paths() {
  local i=0 v
  if ! plutil -extract sync.include json -o - "$CONF" >/dev/null 2>&1; then
    printf '%s\n' $DEFAULT_INCLUDE
    return
  fi
  while v="$(plutil -extract "sync.include.$i" raw -o - "$CONF" 2>/dev/null)"; do
    case "$v" in
      /*|..|../*|*/../*|*/..) log "sync.include: left out \"$v\" (paths are inside the kit)" ;;
      *) printf '%s\n' "${v%/}" ;;
    esac
    i=$((i + 1))
  done
}

is_media() {
  local ext="${1##*.}" e
  [ "$ext" = "$1" ] && return 1
  ext="$(printf '%s' "$ext" | tr '[:upper:]' '[:lower:]')"
  for e in $MEDIA_EXT; do [ "$ext" = "$e" ] && return 0; done
  return 1
}

in_skip_dir() {
  local p
  for p in $SKIP_PARTS; do
    case "/$1" in */"$p"/*) return 0 ;; esac
  done
  case "/$1" in */*.nosync/*) return 0 ;; esac
  return 1
}

# Keys, tokens and this Mac's own Claude settings: never sent, whatever .gitignore says.
is_never() {
  case "$1" in
    .claude/settings.local.json) return 0 ;;
    *.env.example) return 1 ;;
    .env|*/.env|.env.*|*/.env.*) return 0 ;;
    *.pem|*.p12|*.pfx|*.key|*.keychain|*.keychain-db) return 0 ;;
    id_rsa*|*/id_rsa*|id_ed25519*|*/id_ed25519*|id_ecdsa*|*/id_ecdsa*) return 0 ;;
  esac
  return 1
}

fsize() { stat -f %z "$1" 2>/dev/null || echo 0; }

# The owner's ignored files under sync.include, minus media, scratch, keys and big files (NUL-separated).
personal_files() {
  local paths=() p f
  while IFS= read -r p; do [ -n "$p" ] && [ -e "$p" ] && paths+=("$p"); done < <(include_paths)
  [ ${#paths[@]} -gt 0 ] || return 0
  while IFS= read -r -d '' f; do
    [ -f "$f" ] || continue
    case "$f" in .DS_Store|*/.DS_Store|Icon?|*/Icon?) continue ;; esac
    in_skip_dir "$f" && continue
    is_media "$f" && continue
    is_never "$f" && continue
    [ "$(fsize "$f")" -gt "$BIG" ] && continue
    printf '%s\0' "$f"
  done < <(git ls-files -z --others --ignored --exclude-standard -- "${paths[@]}")
}

# ---- the pre-push guard: with private files in its history, this copy pushes only to studio-sync

HOOKS="$(git rev-parse --git-path hooks)"
GUARD="$HOOKS/pre-push"
GUARD_MARK="studio-sync guard"
guard_state() {
  if [ ! -e "$GUARD" ]; then echo missing
  elif grep -q "$GUARD_MARK" "$GUARD" 2>/dev/null; then echo installed
  else echo other
  fi
}
install_guard() {
  mkdir -p "$HOOKS"
  cat > "$GUARD" <<'HOOK'
#!/bin/sh
# studio-sync guard (made by .claude/hooks/studio-sync.sh; setup/TWO-MACS.md).
# Two-Mac sync puts the owner's private files (studio.json, brands, cards...) in this copy's history,
# so it pushes only to the private "studio-sync" remote, never to origin or anywhere else.
[ "$1" = "studio-sync" ] && exit 0
echo "Not pushed: two-Mac sync is on in this copy, so its history holds your private files." >&2
echo "It pushes only to the studio-sync remote (your private repo). To share a change with the kit," >&2
echo "make it in a separate clone of the kit (setup/TWO-MACS.md, \"Sharing a change with the kit\")." >&2
exit 1
HOOK
  chmod 755 "$GUARD"
  log "installed the pre-push guard ($GUARD)"
}

# ---- status and check: say how things stand, change nothing

privacy_line() {
  case "$PRIVACY" in
    private) echo "  GitHub says the repo isn't public." ;;
    unknown) echo "  GITHUB DIDN'T SAY whether the repo is private (offline?), so nothing is sent until it does." ;;
    *) echo "  It isn't a GitHub repo, so it can't be checked for privacy: make sure only you can read it." ;;
  esac
}

if [ "$MODE" = status ]; then
  echo "Studio sync is on: $URL (remote \"$REMOTE\"), branch $BRANCH."
  privacy_line
  echo "  Pre-push guard: $(guard_state)."
  if git rev-parse -q --verify "refs/remotes/$REMOTE/$BRANCH" >/dev/null; then
    echo "  Not sent yet: $(git rev-list --count "refs/remotes/$REMOTE/$BRANCH..HEAD" 2>/dev/null) commit(s); not brought in yet: $(git rev-list --count "HEAD..refs/remotes/$REMOTE/$BRANCH" 2>/dev/null) (as of the last fetch)."
  fi
  echo "  Uncommitted here: $(git status --porcelain | wc -l | tr -d ' ') path(s)."
  echo "Last syncs:"
  tail -n 15 "$LOG" 2>/dev/null || echo "  (none yet)"
  exit 0
fi

if [ "$MODE" = check ]; then
  echo "Studio sync settings: $URL, branch $BRANCH, from $CONF."
  echo "  It's not the same repo as any other remote (origin is $(git remote get-url origin 2>/dev/null || echo 'not set'))."
  privacy_line
  ls_out="$(git ls-remote "$URL" "refs/heads/$BRANCH" 2>&1)"; rc=$?
  if [ $rc -ne 0 ]; then
    echo "  CAN'T REACH IT: git said: $(printf '%s' "$ls_out" | tail -n 1)"
    echo "  Check the URL, and that this Mac is signed in to git there (gh auth login, then gh auth setup-git)."
  elif [ -z "$ls_out" ]; then
    echo "  It's reachable and has no $BRANCH branch yet: the first sync sends this copy."
    if [ -n "$(git ls-remote --heads "$URL" 2>/dev/null)" ]; then
      echo "  But it has other branches. Use an empty repo (no README or license), or set sync.branch."
    fi
  else
    echo "  It's reachable and has a $BRANCH branch: the first sync brings that in and merges it with this copy."
  fi
  cur="$(git symbolic-ref --quiet --short HEAD 2>/dev/null || echo '(detached)')"
  [ "$cur" = "$BRANCH" ] || echo "  This copy is on branch $cur; the sync only runs on $BRANCH."
  echo "  Pre-push guard: $(guard_state) (the first sync installs it if it's missing)."
  [ "$(guard_state)" = other ] && echo "  You have a pre-push hook of your own, so add the guard's check to it by hand (setup/TWO-MACS.md)."
  n="$(git status --porcelain | wc -l | tr -d ' ')"
  echo "  Changes git already tracks or sees: $n path(s)."
  echo "  Your own files from sync.include ($(include_paths | paste -sd' ' -)) not in git yet:"
  mine="$(personal_files | tr '\0' '\n' | awk -F/ '{print "    " (NF>1 ? $1"/" : $1)}' | sort | uniq -c |
    sed 's/^ *//; s/^\([0-9]*\) \(.*\)/\2 (\1 files)/')"
  echo "${mine:-    none}"
  echo "Nothing was saved or sent. Run .claude/hooks/studio-sync.sh start for the first sync."
  exit 0
fi

# ---- one sync at a time (a lock older than 15 minutes is a leftover)

LOCK="$GITDIR/studio-sync.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +15 2>/dev/null)" ]; then
    rmdir "$LOCK" 2>/dev/null; mkdir "$LOCK" 2>/dev/null || exit 0
  else
    exit 0
  fi
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

for f in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD; do
  if [ -e "$GITDIR/$f" ]; then
    log "paused: a git rebase, merge, cherry-pick or revert is half done"
    say "STUDIO SYNC PAUSED: a git rebase, merge, cherry-pick or revert is half done in $ROOT. Finish or abort it (never force-push), then run .claude/hooks/studio-sync.sh start. Tell the owner in one line."
    exit 0
  fi
done

cur="$(git symbolic-ref --quiet --short HEAD 2>/dev/null || echo '(detached)')"
if [ "$cur" != "$BRANCH" ]; then
  say "Studio sync is waiting: this copy is on branch $cur and the sync only runs on $BRANCH (git switch $BRANCH to sync again)."
  exit 0
fi

case "$(guard_state)" in
  missing) install_guard ;;
  other) say "Studio sync: you have a pre-push hook of your own, so the guard that keeps this copy from pushing to origin isn't in it. Add it by hand (setup/TWO-MACS.md)." ;;
esac

if ! git config user.email >/dev/null 2>&1; then
  export GIT_AUTHOR_NAME="Video Studio sync" GIT_AUTHOR_EMAIL="studio-sync@localhost"
  export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
fi

exclude() {   # keep a file on this Mac only from now on
  printf '/%s\n' "$1" >> "$GITDIR/info/exclude"
}

# ---- 1. save this Mac's changes

git add -A 2>>"$LOG"
LIST="$GITDIR/studio-sync.add"
personal_files > "$LIST"
if [ -s "$LIST" ]; then
  git add -f --pathspec-from-file="$LIST" --pathspec-file-nul 2>>"$LOG"
fi
rm -f "$LIST"

while IFS= read -r -d '' f; do
  if is_never "$f"; then
    git reset -q -- "$f"
    exclude "$f"
    log "left out (keys or this Mac's settings): $f"
    say "Studio sync left out $f (keys, tokens and this Mac's own settings never go in the repo). It stays on this Mac only."
  fi
done < <(git diff --cached --name-only -z --diff-filter=A)
while IFS= read -r -d '' f; do
  if is_never "$f"; then
    git reset -q -- "$f"
    log "not sent: changes to $f (git tracks it, but keys and this Mac's settings never go in the repo)"
    say "Studio sync didn't send the changes to $f: git already tracks it, and keys, tokens and this Mac's own settings never go in the repo. Untrack it with git rm --cached (ask the owner first)."
  fi
done < <(git diff --cached --name-only -z --diff-filter=M)

media=0
while IFS= read -r -d '' f; do
  [ -f "$f" ] || continue
  if is_media "$f"; then   # what .gitignore doesn't already keep out (a .gif, say)
    git reset -q -- "$f"
    exclude "$f"
    log "left out a media file: $f"
    media=$((media + 1))
    continue
  fi
  sz="$(fsize "$f")"
  if [ "$sz" -gt "$BIG" ]; then
    git reset -q -- "$f"
    exclude "$f"
    log "left out a big file ($((sz / 1048576)) MB): $f"
    say "Studio sync left out a file too big for the repo ($((sz / 1048576)) MB): $f. It stays on this Mac only (listed in .git/info/exclude)."
  fi
done < <(git diff --cached --name-only -z --diff-filter=A)
if [ "$media" -gt 0 ]; then
  say "Studio sync left out $media media file(s) (video, audio, photos and voice never go in the repo; .git/studio-sync.log lists them). They stay on this Mac only."
fi

new_files="$(git diff --cached --name-only --diff-filter=A | wc -l | tr -d ' ')"
new_bytes="$(git diff --cached --name-only -z --diff-filter=A | xargs -0 stat -f %z 2>/dev/null | awk '{s+=$1} END {print s+0}')"
if [ "$new_files" -gt "$HOLD_FILES" ] || [ "$new_bytes" -gt "$HOLD_BYTES" ]; then
  top="$(git diff --cached --name-only --diff-filter=A | awk -F/ 'NF==1 {print "(top level)"; next} {d=$1; if (NF>2) d=d"/"$2; if (NF>3) d=d"/"$3; print d"/"}' | sort | uniq -c | sort -rn | head -3 | awk '{n=$1; $1=""; sub(/^ /,""); print $0" ("n" files)"}' | paste -sd, -)"
  git reset -q
  log "held: $new_files new files, $((new_bytes / 1048576)) MB, mostly in $top"
  say "STUDIO SYNC HELD: $new_files new files ($((new_bytes / 1048576)) MB) appeared, mostly in $top. That looks like render scratch. Add that folder to .gitignore (or ask the owner), then sync again. Nothing was saved or sent."
  exit 0
fi

# Anything that looks like a key or token holds the whole sync until it's out.
# (The patterns are written so this file doesn't match itself.)
S1='(^|[^A-Za-z0-9_])(gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}'
S2='(^|[^A-Za-z0-9_-])sk-(ant-|proj-)?[A-Za-z0-9_-]{32,}'
S3='(^|[^A-Za-z0-9])(AKIA[0-9A-Z]{16}|xox[abpr]-[0-9A-Za-z-]{10,}|AIza[0-9A-Za-z_-]{35})'
S4='-----BEGIN ([A-Z]+ )?PRIVATE'' KEY-----'
secrets="$(git diff --cached --name-only -z --diff-filter=AM |
  xargs -0 git grep --cached -l -I -E -e "$S1" -e "$S2" -e "$S3" -e "$S4" -- 2>/dev/null | paste -sd, -)"
if [ -n "$secrets" ]; then
  git reset -q
  log "held: looks like a key or token in $secrets"
  say "STUDIO SYNC HELD: $secrets looks like it holds a key, token or password. Take it out (keep keys in .env, which never syncs) or ask the owner, then sync again. Nothing was saved or sent."
  exit 0
fi

if ! git diff --cached --quiet; then
  n="$(git diff --cached --name-only | wc -l | tr -d ' ')"
  # --no-verify: the leak check guards the public kit; this commit only ever goes to the private repo.
  if git commit -q --no-verify -m "Studio sync from $MAC: $n file(s)" >>"$LOG" 2>&1; then
    log "saved $n changed file(s)"
  else
    log "couldn't commit (see above)"
    say "Studio sync couldn't save this Mac's changes; see .git/studio-sync.log."
    exit 0
  fi
fi

# ---- 2. bring in the other Mac's changes (only ever from the studio-sync remote)

if git remote get-url "$REMOTE" >/dev/null 2>&1; then
  [ "$(git remote get-url "$REMOTE")" = "$URL" ] || { git remote set-url "$REMOTE" "$URL"; log "pointed the $REMOTE remote at $URL"; }
else
  git remote add "$REMOTE" "$URL"
  log "added the $REMOTE remote: $URL"
fi

TRACK="refs/remotes/$REMOTE/$BRANCH"
if git fetch -q "$REMOTE" "$BRANCH" 2>>"$LOG"; then
  have_remote=1
else
  git ls-remote --exit-code "$REMOTE" "refs/heads/$BRANCH" >/dev/null 2>&1
  if [ $? -eq 2 ]; then
    have_remote=0
    log "the private repo has no $BRANCH branch yet: sending this copy"
  else
    log "offline: could not reach $URL"
    say "Studio sync: the private repo can't be reached (offline, or this Mac isn't signed in to git there). Working from this Mac's copy; it catches up next time."
    exit 0
  fi
fi

if [ "$have_remote" = 1 ] && ! git merge-base --is-ancestor "$TRACK" HEAD; then
  before="$(git rev-parse HEAD)"
  if ! git merge-base HEAD "$TRACK" >/dev/null 2>&1; then
    log "stopped: the private repo's history is unrelated to this copy"
    say "STUDIO SYNC STOPPED: the private repo has history this copy doesn't share (was it made with a README or license?). Nothing was lost or sent. Empty that repo or use a new empty one (setup/TWO-MACS.md). Tell the owner in one line."
    exit 0
  fi
  if git merge-base --is-ancestor HEAD "$TRACK"; then
    git merge -q --ff-only "$TRACK" >>"$LOG" 2>&1
  else
    git merge -q --no-edit --no-verify -m "Studio sync: the other Mac's changes" "$TRACK" >>"$LOG" 2>&1
  fi
  if [ $? -ne 0 ]; then
    files="$(git diff --name-only --diff-filter=U | paste -sd, -)"
    [ -e "$GITDIR/MERGE_HEAD" ] && git merge --abort >>"$LOG" 2>&1
    if [ -n "$files" ]; then
      log "conflict: both Macs changed $files"
      say "STUDIO SYNC STOPPED: both Macs changed the same lines in: $files. Nothing was lost or sent. Look at both versions (git diff HEAD $REMOTE/$BRANCH), merge them by hand with git merge $REMOTE/$BRANCH (never force-push), then run .claude/hooks/studio-sync.sh start. Tell the owner in one line."
    else
      log "couldn't bring in the other Mac's changes (see above)"
      say "STUDIO SYNC STOPPED: the other Mac's changes couldn't be brought in; see .git/studio-sync.log. Nothing was lost or sent. Tell the owner in one line."
    fi
    exit 0
  fi
  changed="$(git diff --name-only "$before" HEAD | wc -l | tr -d ' ')"
  log "brought in the other Mac's changes ($changed file(s))"
  say "Studio sync: brought in the other Mac's latest ($changed file(s) changed)."
fi

# ---- 3. send this Mac's changes up (only ever to the studio-sync remote, never forced)

if [ "$have_remote" = 0 ] || [ -n "$(git rev-list "$TRACK..HEAD" 2>/dev/null)" ]; then
  if git push -q "$REMOTE" "HEAD:refs/heads/$BRANCH" >>"$LOG" 2>&1; then
    log "sent to the private repo"
  else
    log "push failed (see above)"
    say "Studio sync: sending to the private repo failed; see .git/studio-sync.log. This Mac's changes are saved here and go next time."
  fi
fi
exit 0
