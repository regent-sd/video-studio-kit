"""Claude in the editor: one conversation per video, run by the Claude command line on this Mac.

Loaded by review.py on first use. The page talks to /api/chat?path=<path of the video in the content folder>:

    GET                     the conversation, what Claude is doing right now, and whether the command line is signed in
    POST {op: "send", text, t}   add the owner's message and run Claude (or queue it while Claude is busy)
    POST {op: "stop"}       stop the run
    POST {op: "new"}        put the conversation away under "earlier" and start a fresh one
    POST {op: "desktop"}    open the conversation in the Claude app (claude --desktop --resume <id>)

Each video keeps its conversation beside it in "<video file>.chat.json" (in the content folder, so a second Mac can read it too).
Every message runs `claude -p` in the studio folder: the first one starts a session with a new id, later ones
resume it, so Claude remembers everything said before. When Claude makes a newer version of the same video
(NAME-v3 after NAME-v2), the conversation moves to the new version and the old file says where it went.

A session lives on the Mac that started it (~/.claude/projects). On another Mac the next message starts a new
session and hands Claude the conversation so far as text.

The command line must be signed in once per Mac (`claude auth login`); the Claude app's own sign-in is separate.
Set VIDEO_REVIEW_CLAUDE to another program to test without Claude (see README.md).
"""
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs

STUDIO = Path(__file__).resolve().parent.parent
VIDEO_EXT = {".mp4", ".mov", ".m4v"}
VERSIONED = re.compile(r"^(?P<fam>.+?)[-_]v(?P<n>\d+)\.(mp4|mov|m4v)$", re.I)
MAX_TEXT = 8000

RUNS = {}  # str(chat file) -> the run in progress for that conversation
LOCK = threading.RLock()
_AUTH = {"at": 0.0, "ok": None}
_FROM = {}  # str(video) -> (when looked, chat file of another version or None)

ABOUT = (
    "A conversation with Claude from the Claude panel in Video Review's editor, about this video. "
    "session.id is the Claude Code session (claude --resume <id>, on the Mac in session.mac); "
    "messages are what the owner and Claude said. See review/README.md, \"Claude in the editor\"."
)

SYSTEM = """You are talking with the studio's owner in the Claude panel of Video Review's editor, beside the video they are watching.
Each of their messages starts with a line in square brackets naming that video (a path relative to the content folder in studio.json) and where the playhead is.

- Keep replies short and plain: the panel is narrow. Lead with what you did or found. Name moments as m:ss so they can click them.
- This chat has no permission prompts. If something needs the owner's yes (posting, sending, deleting, downloading a file, buying, anything the studio rules say to confirm), don't do it: say what you would do and ask them to say yes in their next message. If a tool was blocked, tell them they can press "Open in Claude app" to carry on there.
- Your reply ends the run, and anything still running in the background is stopped with it. Run builds and renders in the foreground with a long timeout, and wait for them.
- The owner is already looking at the video in Video Review: don't open Video Review, the browser pane or the Mac app for them. When you make a new version, place it in the content folder as CLAUDE.md says and give its path; the panel offers to open it and moves this conversation to it.
- The video's notes are in "<video file>.notes.json". "Apply my notes" and "Approve this one" mean what CLAUDE.md says.
"""


def now():
    return datetime.now().isoformat(timespec="seconds")


def fmt_tc(t):
    cs = int(round(max(0.0, float(t or 0)) * 100))
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{m}:{s:02d}.{cs:02d}"


_MAC = None


def mac_name():
    global _MAC
    if _MAC is None:
        try:
            _MAC = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True, timeout=5).stdout.strip()
        except Exception:
            _MAC = ""
        _MAC = _MAC or os.uname().nodename
    return _MAC


# ---------- the Claude command line ----------

def claude_bin():
    test = os.environ.get("VIDEO_REVIEW_CLAUDE")
    if test:
        return test
    path = os.environ.get("PATH", "") + os.pathsep + str(Path.home() / ".local" / "bin")
    return shutil.which("claude", path=path) or str(Path.home() / ".local" / "bin" / "claude")


def child_env():
    """This server's environment, minus what a Claude session passes to the programs it starts.

    When the server was started from inside a Claude session (preview_start), those variables would make the
    command line think it is nested in that session, or send it through the Claude app's own connection."""
    env = dict(os.environ)
    nested = "CLAUDECODE" in env
    for k in list(env):
        if k == "CLAUDE_CONFIG_DIR":
            continue
        if k.startswith("CLAUDE") or (nested and (k.startswith("ANTHROPIC_") or k.startswith("MCP_"))):
            env.pop(k)
    local_bin = str(Path.home() / ".local" / "bin")
    if local_bin not in env.get("PATH", "").split(os.pathsep):
        env["PATH"] = env.get("PATH", "") + os.pathsep + local_bin
    return env


def signed_in():
    """True when `claude auth status` says this Mac's command line is signed in (checked at most every 30 s)."""
    if time.time() - _AUTH["at"] < (30 if _AUTH["ok"] else 8):
        return _AUTH["ok"]
    ok = False
    try:
        r = subprocess.run([claude_bin(), "auth", "status"], capture_output=True, text=True, timeout=20,
                           env=child_env(), cwd=STUDIO)
        ok = bool(json.loads(r.stdout or "{}").get("loggedIn"))
    except Exception:
        ok = False
    _AUTH.update(at=time.time(), ok=ok)
    return ok


def session_here(sid):
    """True when this Mac has the session's transcript, so --resume can pick it up."""
    if not sid or not re.fullmatch(r"[0-9a-fA-F-]{36}", sid):
        return False
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    return any(base.glob(f"*/{sid}.jsonl"))


def holder(sid):
    """The Claude that has this session open right now (the Claude app, or `claude` in a terminal), or None.
    Each one lists itself in ~/.claude/sessions/<pid>.json; `claude -p` runs like ours don't count."""
    base = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "sessions"
    for f in base.glob("*.json"):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or d.get("sessionId") != sid or d.get("kind") != "interactive":
            continue
        try:
            os.kill(int(d.get("pid")), 0)
        except ProcessLookupError:  # left behind by a Claude that has quit
            continue
        except (TypeError, ValueError):
            continue
        except OSError:
            pass  # running, but not ours to signal
        return d
    return None


def app_link(held):
    """The Claude app's own link to a session it has open, or None."""
    host = (held or {}).get("hostSessionId") or ""
    if held and held.get("entrypoint") == "claude-desktop" and re.fullmatch(r"local_[0-9a-fA-F-]{36}", host):
        return "claude://claude.ai/epitaxy/" + host
    return None


_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\r")


def open_in_app(sid, wait=30):
    """Open the session in the Claude app with `claude --desktop --resume`. That command refuses to run unless it is
    talking to a terminal, so it gets a pseudo-terminal. Returns (exit code, what it said, minus terminal codes)."""
    import pty
    import select
    master, slave = pty.openpty()
    try:
        proc = subprocess.Popen([claude_bin(), "--desktop", "--resume", sid], cwd=STUDIO, env=child_env(),
                                stdin=slave, stdout=slave, stderr=slave, start_new_session=True, close_fds=True)
    except OSError as e:
        os.close(master)
        os.close(slave)
        return 1, f"Couldn't start the Claude command line: {e}"
    os.close(slave)
    out, deadline = b"", time.time() + wait
    try:
        while time.time() < deadline:
            ready, _, _ = select.select([master], [], [], 0.25)
            if ready:
                try:
                    chunk = os.read(master, 4096)
                except OSError:  # the command finished and closed the terminal
                    break
                if not chunk:
                    break
                out += chunk
            elif proc.poll() is not None:
                break
        else:
            _signal(proc, signal.SIGTERM)
    finally:
        os.close(master)
    try:
        code = proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        _signal(proc, signal.SIGKILL)
        code = 1
    said = _ANSI.sub("", out.decode("utf-8", "replace")).strip()
    return code, said.splitlines()[-1].strip() if said else ""


# ---------- the conversation file ----------

def chat_file(p):
    return Path(str(p) + ".chat.json")


def blank():
    return {"about": ABOUT, "video": "", "session": None, "messages": [], "earlier": []}


def read_chat(f):
    try:
        d = json.loads(Path(f).read_text())
        if isinstance(d, dict) and isinstance(d.get("messages"), list):
            d.setdefault("earlier", [])
            return d
    except FileNotFoundError:
        pass
    except Exception:
        pass
    return blank()


def write_chat(f, d):
    f = Path(f)
    d["about"], d["updated"] = ABOUT, now()
    d["video"] = f.name[: -len(".chat.json")]
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, f)


def family(p):
    m = VERSIONED.match(Path(p).name)
    return (m["fam"] if m else Path(p).stem).lower()


def version_no(p):
    m = VERSIONED.match(Path(p).name)
    return int(m["n"]) if m else 0


def project_root(p, root):
    """Videos/<project> for a video in a home, the filming day for footage, else the video's folder."""
    try:
        parts = Path(p).relative_to(root).parts
    except ValueError:
        return Path(p).parent
    if "Videos" in parts:
        i = parts.index("Videos")
        if len(parts) > i + 2:
            return Path(root, *parts[: i + 2])
    if "Footage" in parts:
        i = parts.index("Footage")
        if len(parts) > i + 3:
            return Path(root, *parts[: i + 3])
    return Path(p).parent


def project_videos(p, root):
    top = project_root(p, root)
    out = []
    try:
        for q in top.rglob("*"):
            if q.suffix.lower() in VIDEO_EXT and q.is_file() and not q.name.startswith("."):
                out.append(q)
    except OSError:
        pass
    return out


def other_version_chat(p, root):
    """The conversation kept with another version of this video (NAME-v2's, when this is NAME-v3), if any."""
    key = str(p)
    hit = _FROM.get(key)
    if hit and time.time() - hit[0] < 10:
        return hit[1]
    fam, best, best_t = family(p), None, 0.0
    for q in project_videos(p, root):
        if q == p or family(q) != fam:
            continue
        f = chat_file(q)
        if f.exists():
            d = read_chat(f)
            if d["messages"] and not d.get("continued_in"):
                t = f.stat().st_mtime
                if t > best_t:
                    best, best_t = f, t
    _FROM[key] = (time.time(), best)
    return best


# ---------- what Claude is doing ----------

def _base(path):
    return Path(str(path)).name if path else ""


def step_label(name, inp):
    """A short, plain line for one thing Claude did, or None for bookkeeping not worth showing."""
    inp = inp if isinstance(inp, dict) else {}
    if name in ("TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "ToolSearch", "ExitPlanMode", "EnterPlanMode"):
        return None
    if name == "Bash":
        d = (inp.get("description") or "").strip()
        return d or "Ran " + " ".join(str(inp.get("command") or "").split())[:80]
    if name == "Read":
        return "Read " + _base(inp.get("file_path"))
    if name in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        return ("Wrote " if name == "Write" else "Changed ") + _base(inp.get("file_path") or inp.get("notebook_path"))
    if name == "Grep":
        return f"Searched for “{str(inp.get('pattern') or '')[:50]}”"
    if name == "Glob":
        return "Looked for files"
    if name in ("Agent", "Task"):
        return "Helper: " + str(inp.get("description") or "a side task")[:80]
    if name == "WebSearch":
        return "Searched the web: " + str(inp.get("query") or "")[:70]
    if name == "WebFetch":
        return "Read a web page"
    if name == "Skill":
        return "Used " + str(inp.get("skill") or "a skill")
    if name.startswith("mcp__"):
        bits = name.split("__")
        server = bits[1] if len(bits) > 2 else ""
        tool = bits[-1].replace("_", " ").strip()
        if re.fullmatch(r"[0-9a-f-]{20,}", server) or not server:
            return tool[:1].upper() + tool[1:]
        return f"{server.replace('_', ' ')}: {tool}"
    return name


def _bump(run):
    run["rev"] += 1


def _text(run, s):
    if run["parts"] and run["parts"][-1]["k"] == "text":
        run["parts"][-1]["text"] += s
    else:
        run["parts"].append({"k": "text", "text": s})


def handle_event(run, ev):
    """Fold one line of `claude -p --output-format stream-json` into the run."""
    if not isinstance(ev, dict):
        return
    kind = ev.get("type")
    if ev.get("parent_tool_use_id"):  # a helper's own work: the helper's step already shows
        return
    with LOCK:
        if kind == "system":
            if ev.get("subtype") == "init":
                run["status"] = "running"
                run["session"] = ev.get("session_id") or run.get("session")
            elif ev.get("subtype") == "compact_boundary":
                run["parts"].append({"k": "step", "label": "Summarized the conversation so far"})
            _bump(run)
        elif kind == "stream_event":
            e = ev.get("event") or {}
            et = e.get("type")
            if et == "message_start":
                run["msg"] = (e.get("message") or {}).get("id")
            elif et == "content_block_delta" and (e.get("delta") or {}).get("type") == "text_delta":
                run["seen"].add(run.get("msg"))
                _text(run, e["delta"].get("text") or "")
                run["step"] = ""
                _bump(run)
            elif et == "content_block_start" and (e.get("content_block") or {}).get("type") == "text":
                if run["parts"] and run["parts"][-1]["k"] == "text" and run["parts"][-1]["text"].strip():
                    _text(run, "\n\n")
        elif kind == "assistant":
            m = ev.get("message") or {}
            for b in m.get("content") or []:
                if b.get("type") == "tool_use":
                    label = step_label(b.get("name") or "", b.get("input"))
                    if label:
                        run["parts"].append({"k": "step", "label": label[:140], "id": b.get("id")})
                        run["step"] = label[:140]
                elif b.get("type") == "text" and m.get("id") not in run["seen"] and (b.get("text") or "").strip():
                    if run["parts"] and run["parts"][-1]["k"] == "text":
                        _text(run, "\n\n")
                    _text(run, b["text"])
            _bump(run)
        elif kind == "user":
            content = ((ev.get("message") or {}).get("content")) or []
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                    for part in run["parts"]:
                        if part.get("id") == b.get("tool_use_id"):
                            part["err"] = True
            _bump(run)
        elif kind == "result":
            run["result"] = ev.get("result") or ""
            run["is_error"] = bool(ev.get("is_error"))
            run["session"] = ev.get("session_id") or run.get("session")
            seen = set()
            for d in ev.get("permission_denials") or []:
                label = step_label(d.get("tool_name") or "", d.get("tool_input")) or d.get("tool_name") or "a tool"
                if label not in seen:
                    seen.add(label)
                    run["denials"].append(label[:140])
            _bump(run)


def public_run(run):
    if not run:
        return None
    return {k: run.get(k) for k in ("id", "status", "parts", "rev", "step", "started", "video", "denials", "error")} | {
        "queue": [m["text"] for m in run["queue"]], "chat": run.get("chat_rel")}


# ---------- running Claude ----------

def _prompt(msgs, rel):
    out = []
    for m in msgs:
        where = f'[Video Review · "{m.get("rel") or rel}" · playhead {fmt_tc(m.get("t"))}]'
        out.append(where + "\n" + m["text"])
    if len(out) > 1:
        return "The owner sent these while you were working:\n\n" + "\n\n".join(out)
    return out[0]


def _recap(chat):
    """The conversation so far as text, for a new session on another Mac."""
    lines = []
    for m in chat["messages"][-16:]:
        if m.get("role") == "you":
            lines.append("Owner: " + m.get("text", "")[:900])
        else:
            text = "\n\n".join(p.get("text", "").strip() for p in m.get("parts", []) if p.get("k") == "text").strip()
            lines.append("Claude: " + (text or "(worked without a written reply)")[:900])
    return ("(This conversation started on another Mac, so you don't have it. What was said so far, oldest first:)\n\n"
            + "\n\n".join(lines) + "\n\n(End of the earlier conversation.)\n\n")


def start_run(f, p, rel, msgs, root):
    run = {"id": uuid.uuid4().hex[:10], "status": "starting", "started": time.time(), "parts": [], "rev": 1, "step": "",
           "queue": [], "video": rel, "denials": [], "error": "", "seen": set(), "proc": None, "stopping": False,
           "chat_rel": None, "file": str(f), "video_path": str(p)}
    try:
        run["chat_rel"] = Path(f).relative_to(root).as_posix()
    except ValueError:
        pass
    RUNS[str(f)] = run
    threading.Thread(target=_run, args=(run, Path(f), Path(p), rel, msgs, root), daemon=True).start()
    return run


def _run(run, f, p, rel, msgs, root):
    stderr_tail = []
    try:
        with LOCK:
            chat = read_chat(f)
            s = chat.get("session") or {}
            preface = ""
            if s.get("id") and session_here(s["id"]):
                sid, resume = s["id"], True
            else:
                if s.get("id") and chat["messages"][:-len(msgs)]:
                    preface = _recap({"messages": chat["messages"][:-len(msgs)]})
                sid, resume = str(uuid.uuid4()), False
                chat["session"] = {"id": sid, "mac": mac_name(), "started": now()}
                write_chat(f, chat)
            run["session"] = sid
        cmd = [claude_bin(), "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
               "--permission-mode", "auto", "--permission-prompts", "none", "--append-system-prompt", SYSTEM]
        if resume and holder(sid):
            # the Claude app (or a terminal) has this session open: carry on in a copy, so the two never write
            # into one session. The copy has everything said so far, there too; the reply records its new id.
            cmd += ["--resume", sid, "--fork-session", "--name", f"Video Review · {p.name}"]
            run["forked"] = True
        else:
            cmd += ["--resume", sid] if resume else ["--session-id", sid, "--name", f"Video Review · {p.name}"]
        proc = subprocess.Popen(cmd, cwd=STUDIO, env=child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True)
        run["proc"] = proc
        if run["stopping"]:
            _signal(proc, signal.SIGINT)
        proc.stdin.write((preface + _prompt(msgs, rel)).encode())
        proc.stdin.close()

        def read_err():
            for line in proc.stderr:
                stderr_tail.append(line.decode(errors="replace").rstrip())
                del stderr_tail[:-12]
        threading.Thread(target=read_err, daemon=True).start()

        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            handle_event(run, ev)
        rc = proc.wait()
        if run["stopping"]:
            run["status"] = "stopped"
        elif run.get("result") is None and rc != 0:
            run["status"] = "error"
            run["error"] = "\n".join(x for x in stderr_tail if x.strip())[-800:] or f"Claude stopped (exit {rc})."
        else:
            run["status"] = "error" if run.get("is_error") else "done"
            if run.get("is_error"):
                run["error"] = (run.get("result") or "")[:800]
        if re.search(r"not logged in|/login|log ?in again|authenticat", run["error"], re.I):
            _AUTH["at"] = 0  # check the sign-in again, so the panel can say what to do
    except Exception as e:  # shown in the panel
        run["status"] = "error"
        run["error"] = str(e) or e.__class__.__name__
    finally:
        _finish(run, f, p, rel, root)


def _signal(proc, sig):
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def stop(run):
    run["stopping"] = True
    proc = run.get("proc")
    if not proc:
        return
    _signal(proc, signal.SIGINT)

    def harder():
        for sig, wait in ((signal.SIGTERM, 4), (signal.SIGKILL, 6)):
            time.sleep(wait)
            if proc.poll() is not None:
                return
            _signal(proc, sig)
    threading.Thread(target=harder, daemon=True).start()


def _finish(run, f, p, rel, root):
    """Write Claude's reply into the conversation, move the conversation to a newer version, start what was queued."""
    try:
        new = sorted((q for q in project_videos(p, root) if q != p and q.stat().st_mtime >= run["started"] - 2),
                     key=lambda q: q.stat().st_mtime)
    except OSError:
        new = []
    new_rel = []
    for q in new:
        try:
            new_rel.append(q.relative_to(root).as_posix())
        except ValueError:
            pass
    parts = [x for x in run["parts"] if x["k"] != "text" or x["text"].strip()]
    if run["error"]:  # the error is shown once, below, not also as Claude's words
        parts = [x for x in parts if x["k"] != "text" or x["text"].strip() != run["error"].strip()]
    for x in parts:
        x.pop("id", None)
        if x["k"] == "text":
            x["text"] = x["text"].strip()[:20000]
    if not any(x["k"] == "text" for x in parts) and (run.get("result") or "").strip() and not run.get("is_error"):
        parts.append({"k": "text", "text": run["result"].strip()[:20000]})
    msg = {"role": "claude", "at": now(), "status": run["status"], "parts": parts}
    if run["error"]:
        msg["error"] = run["error"]
    if run["denials"]:
        msg["denials"] = run["denials"]
    if new_rel:
        msg["new_videos"] = new_rel
    if run.get("forked") and run.get("session"):
        msg["forked"] = True
    with LOCK:
        target = f
        try:
            chat = read_chat(f)
            if run.get("session"):
                s = chat.get("session") or {}
                if s.get("id") != run["session"]:
                    chat["session"] = {"id": run["session"], "mac": mac_name(), "started": now()}
            # the reply goes before any messages the owner sent while Claude was working (they're answered next)
            at = len(chat["messages"])
            for i, m in enumerate(chat["messages"]):
                if run["queue"] and m.get("role") == "you" and m.get("at") == run["queue"][0].get("at") \
                        and m.get("text") == run["queue"][0].get("text"):
                    at = i
                    break
            chat["messages"].insert(at, msg)
            # a newer version of this same video was made: the conversation goes with it
            newer = [q for q in new if family(q) == family(p) and version_no(q) > version_no(p)
                     and not chat_file(q).exists()]
            if newer:
                q = max(newer, key=version_no)
                msg["moved_to"] = q.relative_to(root).as_posix()
                moved = dict(chat, continued_from=rel)
                moved.pop("continued_in", None)
                moved.pop("fresh", None)
                write_chat(chat_file(q), moved)
                chat["continued_in"] = msg["moved_to"]
                target = chat_file(q)
                _FROM.clear()
            write_chat(f, chat)
        except Exception as e:
            run["status"], run["error"] = "error", f"Couldn't save the reply: {e}"
            msg = None
        queue = run["queue"]
        RUNS.pop(str(f), None)
        if queue:
            if target != f:  # the queued messages moved with the conversation
                tq = Path(str(target)[: -len(".chat.json")])
                start_run(target, tq, tq.relative_to(root).as_posix(), queue, root)
            else:
                start_run(f, p, rel, queue, root)


# ---------- the page's calls ----------

def state(p, rel, root):
    f = chat_file(p)
    with LOCK:
        chat = read_chat(f)
        run = RUNS.get(str(f))
        src = None
        if not chat["messages"] and not run and not chat.get("fresh"):
            other = other_version_chat(p, root)
            if other:
                src = other
                chat = read_chat(other)
                run = RUNS.get(str(other))
        out = {
            "chat": {"messages": chat["messages"], "earlier": len(chat.get("earlier") or []),
                     "continued_in": chat.get("continued_in"), "continued_from": chat.get("continued_from"),
                     "session": chat.get("session")},
            "run": public_run(run),
            "from": Path(str(src)[: -len(".chat.json")]).relative_to(root).as_posix() if src else None,
            "here": mac_name(),
        }
    s = out["chat"]["session"] or {}
    out["session_here"] = session_here(s.get("id"))
    out["signed_in"] = signed_in()
    return out


def send(p, rel, body, root):
    text = str(body.get("text") or "").strip()
    if not text:
        raise ValueError("empty message")
    if len(text) > MAX_TEXT:
        raise ValueError(f"message too long (over {MAX_TEXT} characters)")
    if not signed_in():
        raise PermissionError("signin")
    try:
        t = float(body.get("t") or 0)
    except (TypeError, ValueError):
        t = 0.0
    msg = {"role": "you", "at": now(), "t": round(t, 2), "video": p.name, "rel": rel, "text": text}
    f = chat_file(p)
    with LOCK:
        chat = read_chat(f)
        if chat.get("continued_in"):
            raise ValueError("This conversation carried on with " + Path(chat["continued_in"]).name + ". Open that version, or start a new chat here.")
        target, tp, trel = f, p, rel
        if not chat["messages"] and str(f) not in RUNS and not chat.get("fresh"):
            other = other_version_chat(p, root)
            if other:
                orun = RUNS.get(str(other))
                if orun and orun["status"] in ("starting", "running"):
                    # Claude is still busy in the older version's conversation: queue it there
                    target = other
                else:
                    # carry the conversation over to this version
                    old = read_chat(other)
                    chat = dict(old, continued_from=Path(str(other)[: -len(".chat.json")]).relative_to(root).as_posix())
                    chat.pop("continued_in", None)
                    old["continued_in"] = rel
                    write_chat(other, old)
                    _FROM.clear()
        if target == f:
            chat["messages"].append(msg)
            write_chat(f, chat)
        else:
            oc = read_chat(target)
            oc["messages"].append(msg)
            write_chat(target, oc)
        run = RUNS.get(str(target))
        if run and run["status"] in ("starting", "running"):
            run["queue"].append(msg)
            _bump(run)
        else:
            if target != f:
                tp = Path(str(target)[: -len(".chat.json")])
                trel = tp.relative_to(root).as_posix()
            start_run(target, tp, trel, [msg], root)
    return state(p, rel, root)


def handle(h, method, u, resolve, root):
    q = parse_qs(u.query)
    rel = (q.get("path") or [""])[0]
    p = resolve(rel)
    if method == "GET":
        return h.send_json(state(p, rel, root))
    body = h.read_body()
    op = body.get("op")
    if op == "send":
        try:
            return h.send_json(send(p, rel, body, root))
        except PermissionError as e:
            if str(e) == "signin":
                return h.send_json({"error": "signin", "signed_in": False}, 403)
            raise
    f = chat_file(p)
    if op == "stop":
        with LOCK:
            run = RUNS.get(str(f))
            if not run:
                other = other_version_chat(p, root)
                run = RUNS.get(str(other)) if other else None
            if run:
                stop(run)
        return h.send_json(state(p, rel, root))
    if op == "new":
        with LOCK:
            if str(f) in RUNS:
                raise ValueError("Claude is still working. Stop it first, or wait for the reply.")
            chat = read_chat(f)
            if chat["messages"]:
                chat["earlier"].append({"session": chat.get("session"), "messages": chat["messages"], "ended": now(),
                                        "continued_in": chat.get("continued_in"), "continued_from": chat.get("continued_from")})
            chat.update(session=None, messages=[])
            chat.pop("continued_in", None)
            chat.pop("continued_from", None)
            chat["fresh"] = True  # don't pick up another version's conversation
            write_chat(f, chat)
            _FROM.pop(str(p), None)
        return h.send_json(state(p, rel, root))
    if op == "desktop":
        src = f
        chat = read_chat(f)
        if not chat["messages"] and not chat.get("fresh"):
            other = other_version_chat(p, root)
            if other:
                src, chat = other, read_chat(other)
        sid = (chat.get("session") or {}).get("id")
        if not sid:
            raise ValueError("There's no conversation to open yet.")
        if not session_here(sid):
            raise ValueError("This conversation started on another Mac, so the Claude app here can't open it.")
        if str(src) in RUNS:
            raise ValueError("Claude is still replying here. Open it in the Claude app once the reply is in, or press Stop first.")
        held = holder(sid)
        if held:  # already open somewhere: the command line won't open it twice
            link = app_link(held)
            if not link:
                raise ValueError("This conversation is open in a Terminal window. Carry on there, or close it there first.")
            subprocess.run(["open", link], timeout=15, stdin=subprocess.DEVNULL, capture_output=True)
            return h.send_json({"ok": True})
        code, said = open_in_app(sid)
        if code != 0:
            raise ValueError(said or "The Claude app didn't open. Try again, or check the Claude app is installed.")
        return h.send_json({"ok": True})
    raise ValueError("unknown op")
